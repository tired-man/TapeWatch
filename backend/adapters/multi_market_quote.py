from __future__ import annotations

import asyncio
import logging
import time

import httpx

from backend.adapters.base import BaseMarketAdapter
from backend.core.bus import AsyncEventBus
from backend.core.models import MarketType, OrderBookLevel, TradeSide, UnifiedOrderBook, UnifiedTick

logger = logging.getLogger(__name__)


class MultiMarketQuoteAdapter(BaseMarketAdapter):
    """
    Polling adapter for CN_STOCK / HK_STOCK / US_STOCK / FUTURES via public EastMoney snapshot endpoints.
    Synthesizes incremental pseudo-ticks from cumulative volume deltas.
    Cleanly isolated so Futu OpenD / LongPort / MiniQMT / TqSdk providers can be plugged in.
    """

    name = "multi_market_poll"

    def __init__(self, bus: AsyncEventBus, poll_interval: float = 2.0) -> None:
        super().__init__(bus)
        self.poll_interval = poll_interval
        self._last_vol: dict[str, float] = {}
        self._last_price: dict[str, float] = {}

    @staticmethod
    def _to_secid(symbol: str) -> tuple[str, MarketType] | None:
        if symbol.startswith("CN:"):
            code = symbol.split(":", 1)[1]
            prefix = "1" if code.startswith(("6", "9")) else "0"
            return f"{prefix}.{code}", MarketType.CN_STOCK
        if symbol.startswith("HK:"):
            code = symbol.split(":", 1)[1].zfill(5)
            return f"116.{code}", MarketType.HK_STOCK
        if symbol.startswith("US:"):
            code = symbol.split(":", 1)[1]
            return f"105.{code}", MarketType.US_STOCK
        return None

    async def _run(self) -> None:
        async with httpx.AsyncClient(timeout=8.0) as client:
            self._connected = True
            while self._running:
                targets = [(s, self._to_secid(s)) for s in list(self._symbols)]
                valid = [(s, meta) for s, meta in targets if meta is not None]
                for sym, (secid, market) in valid:
                    try:
                        await self._poll_one(client, sym, secid, market)
                    except Exception as exc:
                        logger.debug("[%s] poll failed for %s: %s", self.name, sym, exc)
                await asyncio.sleep(self.poll_interval)

    async def _poll_one(self, client: httpx.AsyncClient, symbol: str, secid: str, market: MarketType) -> None:
        url = "https://push2.eastmoney.com/api/qt/stock/get"
        params = {
            "secid": secid,
            "fields": "f43,f47,f48,f60,f19,f20,f17,f18,f15,f16,f13,f14,f11,f12,f31,f32,f33,f34,f35,f36,f37,f38,f39,f40",
        }
        resp = await client.get(url, params=params)
        data = resp.json().get("data")
        if not data or data.get("f43") in (None, "-"):
            return

        scale = 100.0 if market != MarketType.HK_STOCK else 1000.0
        price = float(data["f43"]) / scale
        prev_close = float(data["f60"]) / scale if data.get("f60") not in (None, "-") else None
        cum_vol = float(data.get("f47") or 0)
        prev_vol = self._last_vol.get(symbol, cum_vol)
        delta_vol = max(cum_vol - prev_vol, 0.0)
        self._last_vol[symbol] = cum_vol

        prev_px = self._last_price.get(symbol, price)
        side = TradeSide.BUY if price >= prev_px else TradeSide.SELL
        self._last_price[symbol] = price
        now = time.time()
        self._last_event_ts = now

        if delta_vol > 0 or symbol not in self._last_vol:
            vol = delta_vol if delta_vol > 0 else 1.0
            tick = UnifiedTick(
                symbol=symbol,
                market=market,
                price=price,
                volume=vol,
                turnover=price * vol * (100.0 if market == MarketType.CN_STOCK else 1.0),
                side=side,
                timestamp=now,
                prev_close=prev_close,
            )
            self.bus.publish_nowait("tick", tick)

        # Build 5-level orderbook when available
        bids: list[OrderBookLevel] = []
        asks: list[OrderBookLevel] = []
        bid_fields = [("f19", "f20"), ("f17", "f18"), ("f15", "f16"), ("f13", "f14"), ("f11", "f12")]
        ask_fields = [("f39", "f40"), ("f37", "f38"), ("f35", "f36"), ("f33", "f34"), ("f31", "f32")]
        for pf, vf in bid_fields:
            if data.get(pf) not in (None, "-") and data.get(vf) not in (None, "-"):
                bids.append(OrderBookLevel(price=float(data[pf]) / scale, volume=float(data[vf])))
        for pf, vf in ask_fields:
            if data.get(pf) not in (None, "-") and data.get(vf) not in (None, "-"):
                asks.append(OrderBookLevel(price=float(data[pf]) / scale, volume=float(data[vf])))
        if bids or asks:
            self.bus.publish_nowait(
                "orderbook",
                UnifiedOrderBook(symbol=symbol, market=market, bids=bids, asks=asks, timestamp=now),
            )
