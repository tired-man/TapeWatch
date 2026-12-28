from __future__ import annotations

import asyncio
import json
import logging
import time

import websockets

from backend.adapters.base import BaseMarketAdapter
from backend.core.bus import AsyncEventBus
from backend.core.models import MarketType, OrderBookLevel, TradeSide, UnifiedOrderBook, UnifiedTick

logger = logging.getLogger(__name__)


class BinanceCryptoAdapter(BaseMarketAdapter):
    """Public Binance WebSocket adapter (aggTrade + depth20@100ms + markPrice@1s), no API key needed."""

    name = "binance_ws"

    def __init__(self, bus: AsyncEventBus, futures: bool = False) -> None:
        super().__init__(bus)
        self.futures = futures
        self._base_url = "wss://fstream.binance.com/stream" if futures else "wss://stream.binance.com:9443/stream"
        self._funding_rates: dict[str, float] = {}

    def _to_binance_symbol(self, unified_symbol: str) -> str | None:
        if not unified_symbol.startswith("CRYPTO:"):
            return None
        return unified_symbol.split(":", 1)[1].lower()

    async def _run(self) -> None:
        raw_syms = [s for s in (self._to_binance_symbol(sym) for sym in self._symbols) if s]
        if not raw_syms:
            self._connected = False
            await asyncio.sleep(2.0)
            return

        streams: list[str] = []
        for rs in raw_syms:
            streams.append(f"{rs}@aggTrade")
            streams.append(f"{rs}@depth20@100ms")
            if self.futures:
                streams.append(f"{rs}@markPrice@1s")

        url = f"{self._base_url}?streams={'/'.join(streams)}"
        logger.info("[%s] Connecting to %s", self.name, url)
        async with websockets.connect(url, ping_interval=20, ping_timeout=20) as ws:
            self._connected = True
            self._last_error = None
            async for raw in ws:
                if not self._running:
                    break
                msg = json.loads(raw)
                stream = msg.get("stream", "")
                data = msg.get("data", {})
                now = time.time()
                self._last_event_ts = now

                if "@aggTrade" in stream:
                    sym = f"CRYPTO:{data['s']}"
                    price = float(data["p"])
                    qty = float(data["q"])
                    # Binance m=True means buyer is market maker -> taker is SELL
                    side = TradeSide.SELL if data.get("m") else TradeSide.BUY
                    tick = UnifiedTick(
                        symbol=sym,
                        market=MarketType.CRYPTO,
                        price=price,
                        volume=qty,
                        turnover=price * qty,
                        side=side,
                        timestamp=data.get("T", now * 1000) / 1000.0,
                        funding_rate=self._funding_rates.get(sym),
                    )
                    self.bus.publish_nowait("tick", tick)
                elif "@depth20" in stream:
                    raw_sym = stream.split("@", 1)[0].upper()
                    sym = f"CRYPTO:{raw_sym}"
                    bids = [OrderBookLevel(price=float(p), volume=float(q)) for p, q in data.get("bids", data.get("b", []))]
                    asks = [OrderBookLevel(price=float(p), volume=float(q)) for p, q in data.get("asks", data.get("a", []))]
                    book = UnifiedOrderBook(
                        symbol=sym,
                        market=MarketType.CRYPTO,
                        bids=bids,
                        asks=asks,
                        timestamp=now,
                    )
                    self.bus.publish_nowait("orderbook", book)
                elif "@markPrice" in stream:
                    sym = f"CRYPTO:{data['s']}"
                    if "r" in data:
                        self._funding_rates[sym] = float(data["r"])
