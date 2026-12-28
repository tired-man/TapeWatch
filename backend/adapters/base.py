from __future__ import annotations

import abc
import asyncio
import logging
import time
from typing import Any

from backend.core.bus import AsyncEventBus

logger = logging.getLogger(__name__)


class BaseMarketAdapter(abc.ABC):
    """Abstract base class for all market data and news adapters with exponential backoff reconnect."""

    name: str = "base"

    def __init__(self, bus: AsyncEventBus) -> None:
        self.bus = bus
        self._running = False
        self._task: asyncio.Task[None] | None = None
        self._symbols: set[str] = set()
        self._connected: bool = False
        self._last_event_ts: float = 0.0
        self._last_error: str | None = None
        self._reconnects: int = 0

    def subscribe(self, symbols: list[str]) -> None:
        self._symbols.update(symbols)

    def unsubscribe(self, symbols: list[str]) -> None:
        for s in symbols:
            self._symbols.discard(s)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._supervise(), name=f"adapter-{self.name}")

    async def stop(self) -> None:
        self._running = False
        self._connected = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _supervise(self) -> None:
        backoff = 1.0
        while self._running:
            try:
                await self._run()
                backoff = 1.0
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._connected = False
                self._last_error = str(exc)
                self._reconnects += 1
                logger.warning("[%s] Adapter error: %s. Reconnecting in %.1fs", self.name, exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)

    @abc.abstractmethod
    async def _run(self) -> None:
        """Adapter main loop."""

    def health(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "running": self._running,
            "connected": self._connected,
            "symbols_count": len(self._symbols),
            "last_event_ts": self._last_event_ts,
            "last_error": self._last_error,
            "reconnects": self._reconnects,
        }
