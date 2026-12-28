from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from backend.adapters.base import BaseMarketAdapter
from backend.core.bus import AsyncEventBus
from backend.core.models import UnifiedNews

logger = logging.getLogger(__name__)
TZ_SHANGHAI = ZoneInfo("Asia/Shanghai")


class FlashNewsAdapter(BaseMarketAdapter):
    """Real-time 7x24 financial flash news adapter (EastMoney 7x24 live wire, no API key required)."""

    name = "flash_news_724"

    def __init__(self, bus: AsyncEventBus, poll_interval: float = 25.0) -> None:
        super().__init__(bus)
        self.poll_interval = poll_interval
        self._seen_ids: set[str] = set()

    async def _run(self) -> None:
        async with httpx.AsyncClient(
            timeout=10.0,
            headers={"User-Agent": "Mozilla/5.0 TapeWatch/1.0"},
        ) as client:
            self._connected = True
            while self._running:
                try:
                    await self._poll_once(client)
                except Exception as exc:
                    logger.warning("[%s] News poll failed: %s", self.name, exc)
                await asyncio.sleep(self.poll_interval)

    async def _poll_once(self, client: httpx.AsyncClient) -> None:
        url = "https://np-weblist.eastmoney.com/comm/web/getFastNewsList"
        params = {
            "client": "web",
            "biz": "web_724",
            "fastColumn": "102",
            "sortEnd": "",
            "pageSize": "15",
            "req_trace": str(int(time.time() * 1000)),
        }
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        items = resp.json().get("data", {}).get("fastNewsList") or []
        now = time.time()
        self._last_event_ts = now

        # Process oldest-to-newest so newest ends up at top of buffer
        for raw in reversed(items):
            code = str(raw.get("code") or raw.get("id") or "")
            if not code or code in self._seen_ids:
                continue
            self._seen_ids.add(code)
            if len(self._seen_ids) > 500:
                self._seen_ids = set(list(self._seen_ids)[-300:])

            title = (raw.get("title") or "").strip()
            summary = (raw.get("summary") or "").strip()
            if not title and summary:
                title = summary[:60]
            if not title:
                continue

            ts = now
            show_time = raw.get("showTime")
            if show_time:
                try:
                    dt = datetime.strptime(show_time, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ_SHANGHAI)
                    ts = dt.timestamp()
                except ValueError:
                    pass

            news = UnifiedNews(
                id=f"em-{code}",
                source="东财7x24快讯",
                title=title,
                content=summary,
                url=raw.get("url") or "",
                timestamp=ts,
                tags=["7x24快讯"],
            )
            self.bus.publish_nowait("news", news)
