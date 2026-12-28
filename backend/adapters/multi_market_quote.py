from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Callable

import httpx

from backend.adapters.base import BaseMarketAdapter
from backend.core.bus import AsyncEventBus
from backend.core.models import (
    MarketType,
    OrderBookLevel,
    TradeSide,
    UnifiedOrderBook,
    UnifiedTick,
)

logger = logging.getLogger(__name__)


class MultiMarketQuoteAdapter(BaseMarketAdapter):
    """
    Live real-time multi-market quote adapter (no API key required):
      - CN_STOCK / HK_STOCK / US_STOCK: Tencent batch quote API (qt.gtimg.cn) with real price,
        prev_close, Chinese stock name, limit-up/down prices, and 5-level orderbook.
      - CRYPTO: OKX public ticker + 10-level orderbook API (www.okx.com).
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
        self._client: httpx.AsyncClient | None = None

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

        if tencent_map:
            try:
                await self._poll_tencent_batch(client, tencent_map)
            except Exception as exc:
                logger.warning("[%s] Tencent batch poll failed: %s", self.name, exc)

        # 2. OKX quotes + depth for Crypto
        crypto_syms = [s for s in target_syms if s.startswith("CRYPTO:")]
        if crypto_syms:
            await asyncio.gather(
                *(self._poll_okx_one(client, sym) for sym in crypto_syms),
                return_exceptions=True,
            )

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

            # Parse 5-level orderbook (indices 9..28)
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
