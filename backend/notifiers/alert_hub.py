from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from backend.core.bus import AsyncEventBus
from backend.core.models import AlertEvent, AlertTier, NotifierConfig
from backend.engines.ai_attribution import AIAttributionEngine
from backend.engines.technical_engine import TechnicalEngine
from backend.storage.store import TapeWatchStore

logger = logging.getLogger(__name__)

TIER_RANK = {AlertTier.P0: 0, AlertTier.P1: 1, AlertTier.P2: 2}
TIER_COOLDOWN_SEC = {AlertTier.P0: 25.0, AlertTier.P1: 90.0, AlertTier.P2: 300.0}


class AlertHub:
    """
    Central alert deduplication, cooldown throttling, AI enrichment, persistence,
    WebSocket broadcasting, and multi-channel webhook routing (Telegram / Feishu / DingTalk / Bark).
    """

    def __init__(
        self,
        bus: AsyncEventBus,
        store: TapeWatchStore,
        ai_engine: AIAttributionEngine,
        tech_engine: TechnicalEngine,
        config: NotifierConfig | None = None,
    ) -> None:
        self.bus = bus
        self.store = store
        self.ai_engine = ai_engine
        self.tech_engine = tech_engine
        self.config = config or store.get_notifier_config()
        self._cooldowns: dict[tuple[str, str, str], tuple[float, int]] = {}

    def update_config(self, cfg: NotifierConfig) -> NotifierConfig:
        self.config = self.store.save_notifier_config(cfg)
        return self.config

    async def on_raw_alert(self, _topic: str, alert: AlertEvent) -> AlertEvent | None:
        fp = (alert.symbol, alert.rule_type, alert.direction)
        now = time.time()
        cooldown = TIER_COOLDOWN_SEC.get(alert.tier, 90.0)
        last = self._cooldowns.get(fp)
        if last and (now - last[0]) < cooldown:
            self._cooldowns[fp] = (last[0], last[1] + 1)
            return None

        merged = (last[1] + 1) if last else 1
        self._cooldowns[fp] = (now, 0)
        alert.merged_count = merged

        # Enrich P0/P1 with AI attribution
        tech_snap = self.tech_engine.snapshots.get(alert.symbol)
        alert = await self.ai_engine.enrich_alert(alert, tech_snap=tech_snap)

        # Persist and broadcast to frontend clients
        self.store.save_alert(alert)
        self.bus.publish_nowait("alert", alert)

        # Dispatch external webhooks if tier meets minimum threshold
        if TIER_RANK[alert.tier] <= TIER_RANK[self.config.min_tier]:
            await self.dispatch_external(alert)

        return alert

    async def dispatch_external(self, alert: AlertEvent) -> dict[str, Any]:
        results: dict[str, Any] = {}
        text = self._format_text(alert)

        async with httpx.AsyncClient(timeout=8.0) as client:
            if self.config.telegram_enabled and self.config.telegram_bot_token and self.config.telegram_chat_id:
                try:
                    url = f"https://api.telegram.org/bot{self.config.telegram_bot_token}/sendMessage"
                    r = await client.post(url, json={"chat_id": self.config.telegram_chat_id, "text": text})
                    results["telegram"] = r.status_code
                except Exception as exc:
                    results["telegram"] = f"error: {exc}"

            if self.config.feishu_enabled and self.config.feishu_webhook_url:
                try:
                    r = await client.post(
                        self.config.feishu_webhook_url,
                        json={"msg_type": "text", "content": {"text": text}},
                    )
                    results["feishu"] = r.status_code
                except Exception as exc:
                    results["feishu"] = f"error: {exc}"

            if self.config.dingtalk_enabled and self.config.dingtalk_webhook_url:
                try:
                    r = await client.post(
                        self.config.dingtalk_webhook_url,
                        json={"msgtype": "text", "text": {"content": text}},
                    )
                    results["dingtalk"] = r.status_code
                except Exception as exc:
                    results["dingtalk"] = f"error: {exc}"

            if self.config.bark_enabled and self.config.bark_url:
                try:
                    level = "critical" if alert.tier == AlertTier.P0 else "active"
                    r = await client.post(
                        self.config.bark_url,
                        json={"title": f"[{alert.tier.value}] {alert.title}", "body": text, "level": level},
                    )
                    results["bark"] = r.status_code
                except Exception as exc:
                    results["bark"] = f"error: {exc}"

        return results

    @staticmethod
    def _format_text(alert: AlertEvent) -> str:
        lines = [
            f"[{alert.tier.value}] {alert.title}",
            f"标的: {alert.symbol} | 现价: {alert.price} | 方向: {alert.direction}",
            f"详情: {alert.message}",
        ]
        if alert.ai_attribution:
            lines.append(f"AI归因: {alert.ai_attribution.attribution_summary}")
            if alert.ai_attribution.risks:
                lines.append(f"风险提示: {alert.ai_attribution.risks[0]}")
        return "\n".join(lines)
