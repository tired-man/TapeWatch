from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

import httpx

from backend.adapters.base import BaseMarketAdapter
from backend.core.bus import AsyncEventBus
from backend.core.models import (
    MarketType,
    OrderBookLevel,
    TradeSide,
    UnifiedKline,
    UnifiedOrderBook,
    UnifiedTick,
)

logger = logging.getLogger(__name__)
TZ_SHANGHAI = ZoneInfo("Asia/Shanghai")
TZ_NEW_YORK = ZoneInfo("America/New_York")


class MultiMarketQuoteAdapter(BaseMarketAdapter):
    """
    Live real-time multi-market quote & historical K-line adapter (no API key required):
      - CN_STOCK / HK_STOCK / US_STOCK: Tencent batch quote API (qt.gtimg.cn) + mkline historical K-lines
      - CRYPTO: OKX public ticker, 10-level orderbook, and historical candles (www.okx.com)
      - FUTURES: Sina domestic futures live quote + 5-level orderbook + open interest (hq.sinajs.cn)
    """

    name = "live_multi_market"

    def __init__(
        self,
        bus: AsyncEventBus,
        poll_interval: float = 2.0,
        on_name_resolved: Callable[[str, str], None] | None = None,
    ) -> None:
        super().__init__(bus)
        self.poll_interval = poll_interval
        self.on_name_resolved = on_name_resolved
        self._last_vol: dict[str, float] = {}
        self._last_price: dict[str, float] = {}
        self._last_oi: dict[str, float] = {}
        self._client: httpx.AsyncClient | None = None
        self._kline_cache: dict[tuple[str, str], tuple[float, list[UnifiedKline]]] = {}

    @staticmethod
    def _to_tencent_code(symbol: str) -> tuple[str, MarketType] | None:
        if symbol.startswith("CN:"):
            code = symbol.split(":", 1)[1].strip()
            if code.startswith(("6", "9", "5")):
                return f"sh{code}", MarketType.CN_STOCK
            if code.startswith(("4", "8")) or code.startswith("92"):
                return f"bj{code}", MarketType.CN_STOCK
            return f"sz{code}", MarketType.CN_STOCK
        if symbol.startswith("HK:"):
            code = symbol.split(":", 1)[1].strip().zfill(5)
            return f"hk{code}", MarketType.HK_STOCK
        if symbol.startswith("US:"):
            code = symbol.split(":", 1)[1].strip().upper()
            return f"us{code}", MarketType.US_STOCK
        return None

    @staticmethod
    def _to_okx_inst(symbol: str) -> str | None:
        if not symbol.startswith("CRYPTO:"):
            return None
        raw = symbol.split(":", 1)[1].strip().upper()
        if "-" in raw:
            return raw
        for quote in ("USDT", "USDC", "USD", "BTC", "ETH"):
            if raw.endswith(quote) and len(raw) > len(quote):
                return f"{raw[:-len(quote)]}-{quote}"
        return f"{raw}-USDT"

    @staticmethod
    def _to_sina_future(symbol: str) -> str | None:
        if not symbol.startswith("FUT:"):
            return None
        raw = symbol.split(":", 1)[1].strip()
        if "." in raw:
            raw = raw.split(".", 1)[1]
        # Extract commodity letters (e.g. rb2605 -> RB0 continuous main contract for reliable live quote)
        m = re.match(r"^([A-Za-z]+)", raw)
        if not m:
            return None
        return f"nf_{m.group(1).upper()}0"

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=8.0,
                headers={"User-Agent": "Mozilla/5.0 TapeWatch/1.0"},
            )
        return self._client

    async def fetch_now(self, symbols: list[str] | None = None) -> None:
        """Fetch live quotes immediately for the given symbols (or all subscribed symbols)."""
        target_syms = symbols if symbols is not None else list(self._symbols)
        if not target_syms:
            return
        client = await self._get_client()

        # 1. Batch Tencent quotes for CN / HK / US stocks
        tencent_map: dict[str, tuple[str, MarketType]] = {}
        for sym in target_syms:
            mapped = self._to_tencent_code(sym)
            if mapped:
                tencent_map[mapped[0]] = (sym, mapped[1])

        futures_map: dict[str, str] = {}
        for sym in target_syms:
            sina_code = self._to_sina_future(sym)
            if sina_code:
                futures_map[sina_code] = sym

        tasks = []
        if tencent_map:
            tasks.append(self._poll_tencent_batch(client, tencent_map))
        if futures_map:
            tasks.append(self._poll_sina_futures_batch(client, futures_map))
        for sym in target_syms:
            if sym.startswith("CRYPTO:"):
                tasks.append(self._poll_okx_one(client, sym))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(self) -> None:
        self._connected = True
        while self._running:
            await self.fetch_now()
            await asyncio.sleep(self.poll_interval)

    async def _poll_tencent_batch(
        self,
        client: httpx.AsyncClient,
        code_map: dict[str, tuple[str, MarketType]],
    ) -> None:
        codes = ",".join(code_map.keys())
        resp = await client.get(f"https://qt.gtimg.cn/q={codes}")
        resp.raise_for_status()
        text = resp.content.decode("gbk", errors="ignore")
        now = time.time()

        for match in re.finditer(r'v_([a-zA-Z0-9._]+)="([^"]*)"', text):
            raw_code, payload = match.group(1), match.group(2)
            if raw_code not in code_map or not payload:
                continue
            symbol, market = code_map[raw_code]
            parts = payload.split("~")
            if len(parts) < 30:
                continue

            try:
                name = parts[1].strip()
                price = float(parts[3]) if parts[3] else 0.0
                prev_close = float(parts[4]) if parts[4] else price
                if price <= 0:
                    continue
                cum_vol = float(parts[6]) if parts[6] else 0.0
            except ValueError:
                continue

            if name and self.on_name_resolved:
                self.on_name_resolved(symbol, name)

            prev_vol = self._last_vol.get(symbol)
            delta_vol = max(cum_vol - prev_vol, 0.0) if prev_vol is not None else 0.0
            self._last_vol[symbol] = cum_vol

            prev_px = self._last_price.get(symbol, prev_close)
            side = TradeSide.BUY if price >= prev_px else TradeSide.SELL
            self._last_price[symbol] = price
            self._last_event_ts = now

            vol = delta_vol if delta_vol > 0 else max(cum_vol * 0.0005, 1.0)
            mult = 100.0 if market == MarketType.CN_STOCK else 1.0
            tick = UnifiedTick(
                symbol=symbol,
                market=market,
                price=price,
                volume=round(vol, 4),
                turnover=round(price * vol * mult, 2),
                side=side,
                timestamp=now,
                prev_close=prev_close,
            )
            self.bus.publish_nowait("tick", tick)

            bids: list[OrderBookLevel] = []
            asks: list[OrderBookLevel] = []
            for idx in range(5):
                bp = float(parts[9 + idx * 2]) if parts[9 + idx * 2] else 0.0
                bv = float(parts[10 + idx * 2]) if parts[10 + idx * 2] else 0.0
                if bp > 0:
                    bids.append(OrderBookLevel(price=bp, volume=bv))
                ap = float(parts[19 + idx * 2]) if parts[19 + idx * 2] else 0.0
                av = float(parts[20 + idx * 2]) if parts[20 + idx * 2] else 0.0
                if ap > 0:
                    asks.append(OrderBookLevel(price=ap, volume=av))

            limit_up = None
            limit_down = None
            if market == MarketType.CN_STOCK and len(parts) > 48:
                try:
                    lu = float(parts[47])
                    ld = float(parts[48])
                    if lu > 0:
                        limit_up = lu
                    if ld > 0:
                        limit_down = ld
                except ValueError:
                    pass

            if bids or asks:
                self.bus.publish_nowait(
                    "orderbook",
                    UnifiedOrderBook(
                        symbol=symbol,
                        market=market,
                        bids=bids,
                        asks=asks,
                        timestamp=now,
                        limit_up_price=limit_up,
                        limit_down_price=limit_down,
                    ),
                )

    async def _poll_sina_futures_batch(
        self,
        client: httpx.AsyncClient,
        futures_map: dict[str, str],
    ) -> None:
        codes = ",".join(futures_map.keys())
        resp = await client.get(
            f"https://hq.sinajs.cn/list={codes}",
            headers={"Referer": "https://finance.sina.com.cn"},
        )
        resp.raise_for_status()
        text = resp.content.decode("gbk", errors="ignore")
        now = time.time()

        for match in re.finditer(r'hq_str_([a-zA-Z0-9_]+)="([^"]*)"', text):
            sina_code, payload = match.group(1), match.group(2)
            symbol = futures_map.get(sina_code)
            if not symbol or not payload:
                continue
            parts = payload.split(",")
            if len(parts) < 16:
                continue
            try:
                name = parts[0].strip()
                price = float(parts[8]) if parts[8] else 0.0
                prev_close = float(parts[10]) if parts[10] else price
                if price <= 0:
                    continue
                oi = float(parts[13]) if parts[13] else 0.0
                cum_vol = float(parts[14]) if parts[14] else 0.0
            except ValueError:
                continue

            if name and self.on_name_resolved:
                self.on_name_resolved(symbol, name)

            prev_vol = self._last_vol.get(symbol)
            delta_vol = max(cum_vol - prev_vol, 0.0) if prev_vol is not None else 0.0
            self._last_vol[symbol] = cum_vol

            prev_oi = self._last_oi.get(symbol, oi)
            oi_delta = round(oi - prev_oi, 2)
            self._last_oi[symbol] = oi

            prev_px = self._last_price.get(symbol, prev_close)
            side = TradeSide.BUY if price >= prev_px else TradeSide.SELL
            self._last_price[symbol] = price
            self._last_event_ts = now

            vol = delta_vol if delta_vol > 0 else 1.0
            tick = UnifiedTick(
                symbol=symbol,
                market=MarketType.FUTURES,
                price=price,
                volume=vol,
                turnover=round(price * vol * 10.0, 2),
                side=side,
                timestamp=now,
                prev_close=prev_close,
                open_interest=oi,
                oi_delta=oi_delta,
            )
            self.bus.publish_nowait("tick", tick)

            bids: list[OrderBookLevel] = []
            asks: list[OrderBookLevel] = []
            if parts[6] and float(parts[6]) > 0:
                bids.append(OrderBookLevel(price=float(parts[6]), volume=float(parts[11] or 0)))
            if parts[7] and float(parts[7]) > 0:
                asks.append(OrderBookLevel(price=float(parts[7]), volume=float(parts[12] or 0)))
            if len(parts) >= 44:
                for idx in range(4):
                    bp = float(parts[28 + idx * 2] or 0)
                    bv = float(parts[29 + idx * 2] or 0)
                    if bp > 0:
                        bids.append(OrderBookLevel(price=bp, volume=bv))
                for idx in range(4):
                    ap = float(parts[36 + idx * 2] or 0)
                    av = float(parts[37 + idx * 2] or 0)
                    if ap > 0:
                        asks.append(OrderBookLevel(price=ap, volume=av))
            if bids or asks:
                self.bus.publish_nowait(
                    "orderbook",
                    UnifiedOrderBook(
                        symbol=symbol,
                        market=MarketType.FUTURES,
                        bids=bids,
                        asks=asks,
                        timestamp=now,
                    ),
                )

    async def _poll_okx_one(self, client: httpx.AsyncClient, symbol: str) -> None:
        inst_id = self._to_okx_inst(symbol)
        if not inst_id:
            return
        now = time.time()
        r_tick = await client.get("https://www.okx.com/api/v5/market/ticker", params={"instId": inst_id})
        data_list = r_tick.json().get("data") or []
        if not data_list:
            return
        d = data_list[0]
        price = float(d.get("last") or 0)
        if price <= 0:
            return
        open24 = float(d.get("open24h") or price)
        last_sz = float(d.get("lastSz") or 0.01)
        prev_px = self._last_price.get(symbol, open24)
        side = TradeSide.BUY if price >= prev_px else TradeSide.SELL
        self._last_price[symbol] = price
        self._last_event_ts = now

        tick = UnifiedTick(
            symbol=symbol,
            market=MarketType.CRYPTO,
            price=price,
            volume=last_sz,
            turnover=round(price * last_sz, 2),
            side=side,
            timestamp=now,
            prev_close=open24,
        )
        self.bus.publish_nowait("tick", tick)

        r_book = await client.get("https://www.okx.com/api/v5/market/books", params={"instId": inst_id, "sz": "10"})
        b_list = r_book.json().get("data") or []
        if b_list:
            bd = b_list[0]
            bids = [OrderBookLevel(price=float(lvl[0]), volume=float(lvl[1])) for lvl in bd.get("bids", [])]
            asks = [OrderBookLevel(price=float(lvl[0]), volume=float(lvl[1])) for lvl in bd.get("asks", [])]
            self.bus.publish_nowait(
                "orderbook",
                UnifiedOrderBook(
                    symbol=symbol,
                    market=MarketType.CRYPTO,
                    bids=bids,
                    asks=asks,
                    timestamp=now,
                ),
            )

    @staticmethod
    def _aggregate_yearly(monthly_bars: list[UnifiedKline]) -> list[UnifiedKline]:
        by_year: dict[int, list[UnifiedKline]] = {}
        for b in monthly_bars:
            yr = datetime.fromtimestamp(b.open_time, tz=TZ_SHANGHAI).year
            by_year.setdefault(yr, []).append(b)
        yearly: list[UnifiedKline] = []
        for yr in sorted(by_year.keys()):
            grp = by_year[yr]
            vol = sum(x.volume for x in grp)
            turnover = sum(x.turnover for x in grp)
            yearly.append(
                UnifiedKline(
                    symbol=grp[0].symbol,
                    market=grp[0].market,
                    interval="1Y",
                    open_time=int(datetime(yr, 1, 1, tzinfo=TZ_SHANGHAI).timestamp()),
                    open=grp[0].open,
                    high=max(x.high for x in grp),
                    low=min(x.low for x in grp),
                    close=grp[-1].close,
                    volume=round(vol, 4),
                    turnover=round(turnover, 2),
                    vwap=round(sum((x.high + x.low + x.close) / 3.0 for x in grp) / len(grp), 4),
                    is_closed=True,
                )
            )
        return yearly

    async def fetch_historical_klines(
        self,
        symbol: str,
        interval: str = "5m",
        limit: int = 120,
    ) -> list[UnifiedKline]:
        """Fetch real historical K-lines (1m/5m/15m/1h/1d/1w/1M/1Y) with caching."""
        cache_key = (symbol, interval)
        now = time.time()
        ttl = 120.0 if interval in ("1d", "1w", "1M", "1Y") else 25.0
        cached = self._kline_cache.get(cache_key)
        if cached and now - cached[0] < ttl:
            return cached[1][-limit:]

        client = await self._get_client()
        bars: list[UnifiedKline] = []

        if symbol.startswith("CRYPTO:"):
            inst_id = self._to_okx_inst(symbol)
            bar_map = {
                "1m": "1m",
                "5m": "5m",
                "15m": "15m",
                "1h": "1H",
                "1d": "1D",
                "1w": "1W",
                "1M": "1M",
                "1Y": "1M",
            }
            okx_bar = bar_map.get(interval, "5m")
            fetch_lim = 100 if interval == "1Y" else min(limit, 100)
            try:
                r = await client.get(
                    "https://www.okx.com/api/v5/market/candles",
                    params={"instId": inst_id, "bar": okx_bar, "limit": str(fetch_lim)},
                )
                raw_bars = r.json().get("data") or []
                cum_pv = 0.0
                cum_v = 0.0
                for row in reversed(raw_bars):
                    ts = int(int(row[0]) / 1000)
                    o, h, l, c, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                    typ = (h + l + c) / 3.0
                    cum_pv += typ * max(v, 1e-6)
                    cum_v += max(v, 1e-6)
                    bars.append(
                        UnifiedKline(
                            symbol=symbol,
                            market=MarketType.CRYPTO,
                            interval="1M" if interval == "1Y" else interval,  # type: ignore[arg-type]
                            open_time=ts,
                            open=o,
                            high=h,
                            low=l,
                            close=c,
                            volume=v,
                            turnover=round(c * v, 2),
                            vwap=round(cum_pv / cum_v, 4),
                            is_closed=True,
                        )
                    )
                if interval == "1Y" and bars:
                    bars = self._aggregate_yearly(bars)
            except Exception as exc:
                logger.debug("OKX kline fetch failed for %s: %s", symbol, exc)
        else:
            mapped = self._to_tencent_code(symbol)
            if mapped:
                t_code, market = mapped
                tz = TZ_NEW_YORK if market == MarketType.US_STOCK else TZ_SHANGHAI
                if interval in ("1d", "1w", "1M", "1Y"):
                    fq_map = {"1d": "day", "1w": "week", "1M": "month", "1Y": "month"}
                    fq_iv = fq_map[interval]
                    req_cnt = 180 if interval == "1Y" else min(limit, 160)
                    try:
                        r = await client.get(
                            "https://ifzq.gtimg.cn/appstock/app/fqkline/get",
                            params={"param": f"{t_code},{fq_iv},,,{req_cnt},qfq"},
                        )
                        data = r.json().get("data", {}).get(t_code, {})
                        raw_bars = data.get(f"qfq{fq_iv}") or data.get(fq_iv) or []
                        cum_pv = 0.0
                        cum_v = 0.0
                        for row in raw_bars:
                            if len(row) < 6:
                                continue
                            try:
                                dt = datetime.strptime(str(row[0])[:10], "%Y-%m-%d").replace(tzinfo=tz)
                                ts = int(dt.timestamp())
                            except ValueError:
                                continue
                            o, c, h, l, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                            typ = (h + l + c) / 3.0
                            cum_pv += typ * max(v, 1.0)
                            cum_v += max(v, 1.0)
                            bars.append(
                                UnifiedKline(
                                    symbol=symbol,
                                    market=market,
                                    interval="1M" if interval == "1Y" else interval,  # type: ignore[arg-type]
                                    open_time=ts,
                                    open=o,
                                    high=h,
                                    low=l,
                                    close=c,
                                    volume=v,
                                    turnover=round(c * v, 2),
                                    vwap=round(cum_pv / cum_v, 4),
                                    is_closed=True,
                                )
                            )
                        if interval == "1Y" and bars:
                            bars = self._aggregate_yearly(bars)
                    except Exception as exc:
                        logger.debug("Tencent fqkline fetch failed for %s: %s", symbol, exc)
                else:
                    iv_map = {"1m": "m1", "5m": "m5", "15m": "m15", "1h": "m60"}
                    t_iv = iv_map.get(interval, "m5")
                    try:
                        r = await client.get(
                            "https://ifzq.gtimg.cn/appstock/app/kline/mkline",
                            params={"param": f"{t_code},{t_iv},,{min(limit, 120)}"},
                        )
                        data = r.json().get("data", {}).get(t_code, {})
                        raw_bars = data.get(t_iv) or []
                        cum_pv = 0.0
                        cum_v = 0.0
                        for row in raw_bars:
                            if len(row) < 6:
                                continue
                            try:
                                dt = datetime.strptime(str(row[0])[:12], "%Y%m%d%H%M").replace(tzinfo=tz)
                                ts = int(dt.timestamp())
                            except ValueError:
                                continue
                            o, c, h, l, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                            typ = (h + l + c) / 3.0
                            cum_pv += typ * max(v, 1.0)
                            cum_v += max(v, 1.0)
                            bars.append(
                                UnifiedKline(
                                    symbol=symbol,
                                    market=market,
                                    interval=interval,  # type: ignore[arg-type]
                                    open_time=ts,
                                    open=o,
                                    high=h,
                                    low=l,
                                    close=c,
                                    volume=v,
                                    turnover=round(c * v, 2),
                                    vwap=round(cum_pv / cum_v, 4),
                                    is_closed=True,
                                )
                            )
                    except Exception as exc:
                        logger.debug("Tencent mkline fetch failed for %s: %s", symbol, exc)

        if bars:
            self._kline_cache[cache_key] = (now, bars)
        return bars[-limit:]
