from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

EventHandler = Callable[[str, Any], Awaitable[None]]


@dataclass
class _Subscription:
    topic: str
    handler: EventHandler
    queue: asyncio.Queue[tuple[str, Any]]
    worker: asyncio.Task[None] | None = None
    dropped: int = 0


class AsyncEventBus:
    """High-throughput in-memory async pub/sub event bus with per-subscriber backpressure."""

    def __init__(self, max_queue_size: int = 2000) -> None:
        self._max_queue_size = max_queue_size
        self._subs: dict[str, list[_Subscription]] = defaultdict(list)
        self._all_subs: list[_Subscription] = []
        self._running = False

    def subscribe(self, topic: str, handler: EventHandler) -> _Subscription:
        """Subscribe to exact topic (e.g. 'tick', 'orderbook', 'alert') or '*' for all."""
        sub = _Subscription(
            topic=topic,
            handler=handler,
            queue=asyncio.Queue(maxsize=self._max_queue_size),
        )
        self._subs[topic].append(sub)
        self._all_subs.append(sub)
        if self._running:
            sub.worker = asyncio.create_task(self._run_worker(sub))
        return sub

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        for sub in self._all_subs:
            if sub.worker is None or sub.worker.done():
                sub.worker = asyncio.create_task(self._run_worker(sub))

    async def stop(self) -> None:
        self._running = False
        tasks = [sub.worker for sub in self._all_subs if sub.worker and not sub.worker.done()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def publish_nowait(self, topic: str, payload: Any) -> int:
        """Non-blocking publish; drops oldest item on slow subscribers to protect market feed."""
        delivered = 0
        targets = list(self._subs.get(topic, ())) + list(self._subs.get("*", ()))
        for sub in targets:
            if sub.queue.full():
                try:
                    sub.queue.get_nowait()
                    sub.dropped += 1
                except asyncio.QueueEmpty:
                    pass
            try:
                sub.queue.put_nowait((topic, payload))
                delivered += 1
            except asyncio.QueueFull:
                sub.dropped += 1
        return delivered

    async def publish(self, topic: str, payload: Any) -> int:
        return self.publish_nowait(topic, payload)

    async def _run_worker(self, sub: _Subscription) -> None:
        while self._running:
            try:
                topic, payload = await sub.queue.get()
                try:
                    await sub.handler(topic, payload)
                except Exception:
                    logger.exception("Error in event handler for topic=%s", topic)
                finally:
                    sub.queue.task_done()
            except asyncio.CancelledError:
                break

    def stats(self) -> dict[str, Any]:
        return {
            "subscribers": len(self._all_subs),
            "dropped_total": sum(s.dropped for s in self._all_subs),
            "queue_depths": {f"{s.topic}#{i}": s.queue.qsize() for i, s in enumerate(self._all_subs)},
        }
