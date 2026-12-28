from __future__ import annotations

import json
import logging
import time
from collections import deque
from typing import Any

import httpx

from backend.core.bus import AsyncEventBus
from backend.core.config import settings
from backend.core.models import (
    AIAttributionResult,
    AlertEvent,
    AlertTier,
    MarketRuleProfile,
    TechnicalSnapshot,
    UnifiedNews,
)
from backend.engines.prompts import ANOMALY_ATTRIBUTION_PROMPT, FLASH_NEWS_EXTRACTOR_PROMPT

logger = logging.getLogger(__name__)


class AIAttributionEngine:
    """
    Event-driven AI Attribution & Flash News Engine:
      - Maintains a 60-minute ring buffer of financial news
      - On P0/P1 alert: gathers recent news + technical snapshot and calls LLM (or graceful rule fallback)
      - Enforces per-symbol cooldown lock to avoid burning API quota during volatile spikes
    """

    def __init__(self, bus: AsyncEventBus, profiles: dict[str, MarketRuleProfile] | None = None) -> None:
        self.bus = bus
        self.profiles = profiles or {}
        self.news_buffer: deque[UnifiedNews] = deque(maxlen=200)
        self._last_llm_ts: dict[str, float] = {}

    def _prune_news(self, now: float) -> None:
        while self.news_buffer and now - self.news_buffer[0].timestamp > 3600.0:
            self.news_buffer.popleft()

    def find_related_news(self, symbol: str, window_sec: float = 1200.0) -> list[UnifiedNews]:
        now = time.time()
        self._prune_news(now)
        prof = self.profiles.get(symbol)
        keywords = {symbol.lower()}
        if prof:
            keywords.add(prof.name.lower())
            if prof.sector:
                keywords.add(prof.sector.lower())
            for alias in prof.aliases:
                keywords.add(alias.lower())

        matched: list[UnifiedNews] = []
        for item in reversed(self.news_buffer):
            if now - item.timestamp > window_sec:
                continue
            text = f"{item.title} {item.content} {' '.join(item.tags)}".lower()
            if symbol in item.symbols or any(k and k in text for k in keywords):
                matched.append(item)
            if len(matched) >= 5:
                break
        return matched

    async def on_news(self, _topic: str, news: UnifiedNews) -> UnifiedNews:
        now = time.time()
        self._prune_news(now)

        # Match against watchlist profiles
        text = f"{news.title} {news.content} {' '.join(news.tags)}".lower()
        for sym, prof in self.profiles.items():
            if sym in news.symbols:
                continue
            keys = [prof.name.lower(), *[a.lower() for a in prof.aliases]]
            if any(k and k in text for k in keys):
                news.symbols.append(sym)

        # Lightweight sentiment heuristic or LLM enrichment
        if news.sentiment_score is None:
            bullish_words = ("超预期", "净流入", "回购", "大额长单", "上调", "突破", "利好", "降息", "去化")
            bearish_words = ("减持", "调查", "暴雷", "下调", "制裁", "违约", "利空", "爆仓", "停产")
            score = 0
            for w in bullish_words:
                if w in text:
                    score += 2
            for w in bearish_words:
                if w in text:
                    score -= 2
            news.sentiment_score = max(-5, min(5, score))
            news.ai_summary = news.title[:45]
            news.impact_horizon = "INTRADAY_TREND" if abs(news.sentiment_score) >= 2 else "SCALP_PULSE"

        if settings.llm_api_key and news.symbols:
            llm_res = await self._call_llm(
                FLASH_NEWS_EXTRACTOR_PROMPT,
                json.dumps({"news": news.model_dump(), "watchlist": list(self.profiles.keys())}, ensure_ascii=False),
            )
            if llm_res:
                news.sentiment_score = int(llm_res.get("sentiment_score", news.sentiment_score or 0))
                news.ai_summary = llm_res.get("core_takeaway") or news.ai_summary
                news.impact_horizon = llm_res.get("impact_horizon") or news.impact_horizon

        self.news_buffer.append(news)

        # Emit alert if news directly hits watchlist with strong sentiment
        if news.symbols and abs(news.sentiment_score or 0) >= 2:
            direction = "BULLISH" if (news.sentiment_score or 0) > 0 else "BEARISH"
            self.bus.publish_nowait(
                "alert_raw",
                AlertEvent(
                    symbol=news.symbols[0],
                    market=self.profiles[news.symbols[0]].market if news.symbols[0] in self.profiles else self.profiles[next(iter(self.profiles))].market,
                    tier=AlertTier.P1,
                    rule_type="FLASH_NEWS",
                    direction=direction,
                    title=f"快讯催化 | {news.source}",
                    message=news.title,
                    price=0.0,
                    timestamp=news.timestamp,
                    snapshot={"sentiment_score": news.sentiment_score, "symbols": news.symbols, "tags": news.tags},
                    ai_attribution=AIAttributionResult(
                        driver_category="NEWS_CATALYST",
                        attribution_summary=news.ai_summary or news.title[:35],
                        confluence_level="HIGH_CONFLUENCE",
                        sentiment_score=news.sentiment_score or 0,
                        fakeout_probability=0.25,
                        supporting=[f"来源: {news.source}", f"关联标的: {', '.join(news.symbols)}"],
                        risks=["需结合盘口承接量能确认是否利好兑现"],
                        model_used=settings.llm_model if settings.llm_api_key else "rule-fallback",
                    ),
                ),
            )
        return news

    async def enrich_alert(
        self,
        alert: AlertEvent,
        tech_snap: TechnicalSnapshot | None = None,
    ) -> AlertEvent:
        """Attach AI attribution to P0/P1 alerts (with per-symbol cooldown and rule fallback)."""
        if alert.ai_attribution is not None or alert.tier == AlertTier.P2:
            return alert

        related_news = self.find_related_news(alert.symbol, window_sec=1200.0)
        now = time.time()
        last_ts = self._last_llm_ts.get(alert.symbol, 0.0)
        can_call_llm = bool(settings.llm_api_key) and (now - last_ts >= settings.llm_cooldown_seconds)

        if can_call_llm:
            self._last_llm_ts[alert.symbol] = now
            payload = {
                "alert": alert.model_dump(exclude={"ai_attribution"}),
                "technical": tech_snap.model_dump() if tech_snap else None,
                "related_news": [n.model_dump() for n in related_news[:3]],
            }
            parsed = await self._call_llm(ANOMALY_ATTRIBUTION_PROMPT, json.dumps(payload, ensure_ascii=False))
            if parsed:
                factors = parsed.get("bull_bear_factors", {})
                alert.ai_attribution = AIAttributionResult(
                    driver_category=parsed.get("driver_category", "PURE_ORDERFLOW"),
                    attribution_summary=parsed.get("attribution_summary", alert.title),
                    confluence_level=parsed.get("confluence_level", "MODERATE"),
                    sentiment_score=int(parsed.get("sentiment_score", 0)),
                    fakeout_probability=float(parsed.get("fakeout_probability", 0.3)),
                    supporting=factors.get("supporting", []),
                    risks=factors.get("risks", []),
                    model_used=settings.llm_model,
                )
                return alert

        # Deterministic rule-based attribution fallback
        alert.ai_attribution = self._rule_fallback(alert, tech_snap, related_news)
        return alert

    def _rule_fallback(
        self,
        alert: AlertEvent,
        tech_snap: TechnicalSnapshot | None,
        related_news: list[UnifiedNews],
    ) -> AIAttributionResult:
        supporting: list[str] = []
        risks: list[str] = []

        if related_news:
            top_news = related_news[0]
            driver = "NEWS_CATALYST"
            summary = f"消息+资金共振：{top_news.title[:28]}"
            confluence = "HIGH_CONFLUENCE"
            supporting.append(f"近20分钟关联快讯：{top_news.source}")
        elif alert.rule_type == "BOOK_WALL_SPOOF":
            driver = "PURE_ORDERFLOW"
            summary = f"盘口大额挂单撤单异动，警惕主力诱多/诱空陷阱"
            confluence = "DIVERGENT_WARNING"
            risks.append("挂单墙在价格逼近前撤单，假突破概率偏高")
        elif alert.rule_type == "LIMIT_SEAL_CHANGE":
            driver = "PURE_ORDERFLOW"
            summary = "涨停板封单量快速松动，存在炸板分歧风险"
            confluence = "DIVERGENT_WARNING"
            risks.append("封单骤减往往伴随获利盘集中兑现")
        else:
            driver = "PURE_ORDERFLOW"
            summary = f"纯盘口资金驱动（近20分钟无公开快讯催化）：{alert.title}"
            confluence = "MODERATE"
            supporting.append(f"盘口信号：{alert.rule_type}")

        if tech_snap and tech_snap.vwap:
            pos_str = "位于日内 VWAP 上方" if alert.price >= tech_snap.vwap else "位于日内 VWAP 下方"
            supporting.append(f"现价 {pos_str}（VWAP={tech_snap.vwap}）")
            if tech_snap.rsi14 is not None and (tech_snap.rsi14 > 78 or tech_snap.rsi14 < 22):
                risks.append(f"短周期 RSI({tech_snap.rsi14}) 处于极端区，注意追单盈亏比")

        if not risks:
            risks.append("关注后续 1~3 分钟成交量持续性以验证真伪")

        sentiment = 3 if alert.direction == "BULLISH" else (-3 if alert.direction == "BEARISH" else 0)
        fakeout = 0.68 if alert.rule_type in ("BOOK_WALL_SPOOF", "LIMIT_SEAL_CHANGE") else 0.28

        return AIAttributionResult(
            driver_category=driver,
            attribution_summary=summary,
            confluence_level=confluence,
            sentiment_score=sentiment,
            fakeout_probability=fakeout,
            supporting=supporting,
            risks=risks,
            model_used="rule-fallback",
        )

    async def _call_llm(self, system_prompt: str, user_content: str) -> dict[str, Any] | None:
        url = f"{settings.llm_api_base.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": settings.llm_model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(url, headers=headers, json=body)
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                return json.loads(content)
        except Exception as exc:
            logger.warning("LLM call failed (%s); falling back to deterministic attribution", exc)
            return None
