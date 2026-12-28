from __future__ import annotations

import asyncio
import json
import logging
import math
import random
import time
from pathlib import Path
from typing import Any

from backend.adapters.base import BaseMarketAdapter
from backend.core.bus import AsyncEventBus
from backend.core.models import (
    MarketRuleProfile,
    MarketType,
    OrderBookLevel,
    TradeSide,
    UnifiedNews,
    UnifiedOrderBook,
    UnifiedTick,
)

logger = logging.getLogger(__name__)

SEED_PRICES: dict[str, float] = {
    "CRYPTO:BTCUSDT": 98_420.0,
    "CRYPTO:ETHUSDT": 3_485.0,
    "CN:600519": 1_562.0,
    "CN:300750": 268.5,
    "US:NVDA": 146.8,
    "HK:00700": 428.6,
    "FUT:SHFE.rb2605": 3_385.0,
}

SIMULATED_NEWS_TEMPLATES: list[dict[str, Any]] = [
    {
        "source": "财联社电报",
        "title": "【算力产业链异动】北美头部云厂商上调2027年AI资本开支指引，GPU集群采购超预期",
        "content": "据供应链最新调研，新一代 Blackwell Ultra 机柜交付节奏加快，液冷与高端服务器需求显著提升。",
        "symbols": ["US:NVDA"],
        "tags": ["AI算力", "半导体", "美股"],
    },
    {
        "source": "金十数据",
        "title": "【加密市场快讯】比特币现货 ETF 单日净流入突破 8.2 亿美元，创近两月新高",
        "content": "机构买盘持续承接，永续合约资金费率小幅回升至 0.018%，未平仓合约量同步扩大。",
        "symbols": ["CRYPTO:BTCUSDT", "CRYPTO:ETHUSDT"],
        "tags": ["BTC ETF", "资金流向"],
    },
    {
        "source": "财联社电报",
        "title": "【新能源重磅】工信部发布下一代固态电池产业化路线图，龙头电池厂获主机厂大额长单",
        "content": "高能量密度电芯量产节点提前，产业链上游材料及电芯龙头午后资金明显抢筹。",
        "symbols": ["CN:300750"],
        "tags": ["固态电池", "新能源", "A股"],
    },
    {
        "source": "港股快讯",
        "title": "【港股科技】腾讯控股宣布新一轮 10 亿港元日度回购计划，AI 商业化广告增速超市场预期",
        "content": "南向资金连续 6 个交易日净买入，大行上调目标价并维持超配评级。",
        "symbols": ["HK:00700"],
        "tags": ["回购", "港股互联网"],
    },
    {
        "source": "期货快讯",
        "title": "【黑色系异动】唐山地区环保限产预期升温，五大材厂库超预期去化",
        "content": "螺纹钢主力合约增仓放量拉升，现货市场情绪回暖。",
        "symbols": ["FUT:SHFE.rb2605"],
        "tags": ["螺纹钢", "黑色系"],
    },
]


class TapeRecorder:
    """Records live ticks & orderbooks to local JSONL for offline replay."""

    def __init__(self, output_dir: str = "/tmp/recordings") -> None:
        self.output_dir = Path(output_dir)
        self._active_file: Path | None = None
        self._fp: Any = None

    def start(self, name: str | None = None) -> str:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        fname = name or f"tape_{int(time.time())}.jsonl"
        self._active_file = self.output_dir / fname
        self._fp = self._active_file.open("a", encoding="utf-8")
        return str(self._active_file)

    def record(self, topic: str, payload: Any) -> None:
        if not self._fp:
            return
        data = payload.model_dump() if hasattr(payload, "model_dump") else payload
        self._fp.write(json.dumps({"ts": time.time(), "topic": topic, "data": data}, ensure_ascii=False) + "\n")
        self._fp.flush()

    def stop(self) -> None:
        if self._fp:
            self._fp.close()
            self._fp = None


class MockMarketSimulator(BaseMarketAdapter):
    """
    High-fidelity multi-market simulator & scenario injector.
    Produces realistic continuous ticks, 10-level orderbooks, and supports on-demand anomaly scenarios:
      - LARGE_SWEEP: consecutive aggressive large buy sweeps
      - BOOK_WALL_SPOOF: giant ask/bid wall appears then vanishes as price approaches
      - LIMIT_SEAL_CHANGE: CN_STOCK limit-up seal drops sharply (炸板预警)
      - RAPID_MOVE: 10-second sharp surge or flash crash with volume spike
      - FLASH_NEWS: breaking financial news headline
    """

    name = "mock_simulator"

    def __init__(self, bus: AsyncEventBus, profiles: list[MarketRuleProfile]) -> None:
        super().__init__(bus)
        self._profiles: dict[str, MarketRuleProfile] = {p.symbol: p for p in profiles}
        self._prices: dict[str, float] = {}
        self._prev_closes: dict[str, float] = {}
        self._oi: dict[str, float] = {}
        for p in profiles:
            base = SEED_PRICES.get(p.symbol, 100.0)
            self._prices[p.symbol] = base
            self._prev_closes[p.symbol] = round(base * (1.0 + random.uniform(-0.015, 0.015)), 4)
            self._oi[p.symbol] = random.uniform(50_000, 300_000)
        self.subscribe(list(self._profiles.keys()))

    def register_profile(self, profile: MarketRuleProfile) -> None:
        self._profiles[profile.symbol] = profile
        if profile.symbol not in self._prices:
            base = SEED_PRICES.get(profile.symbol, 100.0)
            self._prices[profile.symbol] = base
            self._prev_closes[profile.symbol] = base
            self._oi[profile.symbol] = 100_000.0
        self.subscribe([profile.symbol])

    def _build_orderbook(
        self,
        profile: MarketRuleProfile,
        mid: float,
        obi_bias: float = 0.0,
        wall_side: str | None = None,
        wall_mult: float = 1.0,
        limit_up_seal: float | None = None,
    ) -> UnifiedOrderBook:
        ts = profile.tick_size
        base_vol = max(profile.large_order_threshold / max(mid, 1.0) * 0.08, 10.0)
        bids: list[OrderBookLevel] = []
        asks: list[OrderBookLevel] = []

        bid_factor = max(0.2, 1.0 + obi_bias)
        ask_factor = max(0.2, 1.0 - obi_bias)

        for i in range(1, 11):
            b_px = round(mid - i * ts, 4)
            a_px = round(mid + i * ts, 4)
            b_vol = round(base_vol * bid_factor * random.uniform(0.6, 1.6), 3)
            a_vol = round(base_vol * ask_factor * random.uniform(0.6, 1.6), 3)
            if wall_side == "BID" and i == 2:
                b_vol = round(base_vol * wall_mult, 3)
            if wall_side == "ASK" and i == 2:
                a_vol = round(base_vol * wall_mult, 3)
            bids.append(OrderBookLevel(price=b_px, volume=b_vol, order_count=random.randint(3, 35)))
            asks.append(OrderBookLevel(price=a_px, volume=a_vol, order_count=random.randint(3, 35)))

        limit_up = None
        limit_down = None
        if profile.price_limit_pct:
            prev = self._prev_closes[profile.symbol]
            limit_up = round(prev * (1.0 + profile.price_limit_pct), 2)
            limit_down = round(prev * (1.0 - profile.price_limit_pct), 2)
            if limit_up_seal is not None:
                bids[0] = OrderBookLevel(price=limit_up, volume=limit_up_seal, order_count=120)
                asks = []

        return UnifiedOrderBook(
            symbol=profile.symbol,
            market=profile.market,
            bids=bids,
            asks=asks,
            timestamp=time.time(),
            limit_up_price=limit_up,
            limit_down_price=limit_down,
        )

    async def _run(self) -> None:
        self._connected = True
        step = 0
        while self._running:
            step += 1
            now = time.time()
            self._last_event_ts = now
            symbols = [s for s in self._symbols if s in self._profiles]
            if not symbols:
                await asyncio.sleep(0.5)
                continue

            # Emit 2-3 symbol ticks per 350ms cycle for lively but smooth tape
            batch = random.sample(symbols, min(3, len(symbols)))
            for sym in batch:
                profile = self._profiles[sym]
                px = self._prices[sym]
                drift = random.gauss(0.0, 0.00065)
                new_px = max(profile.tick_size, round((px * (1.0 + drift)) / profile.tick_size) * profile.tick_size)
                new_px = round(new_px, 4)
                self._prices[sym] = new_px

                side = TradeSide.BUY if new_px >= px else TradeSide.SELL
                normal_turnover = profile.large_order_threshold * random.uniform(0.03, 0.25)
                vol = round(normal_turnover / max(new_px * profile.contract_multiplier, 1e-6), 4)
                turnover = round(new_px * vol * profile.contract_multiplier, 2)

                oi_delta = None
                funding = None
                if profile.market in (MarketType.FUTURES, MarketType.CRYPTO):
                    oi_delta = round(random.gauss(0, 120), 2)
                    self._oi[sym] = max(1000.0, self._oi[sym] + oi_delta)
                if profile.market == MarketType.CRYPTO:
                    funding = round(0.0001 + math.sin(now / 600.0) * 0.00015, 6)

                tick = UnifiedTick(
                    symbol=sym,
                    market=profile.market,
                    price=new_px,
                    volume=vol,
                    turnover=turnover,
                    side=side,
                    timestamp=now,
                    prev_close=self._prev_closes[sym],
                    open_interest=self._oi.get(sym),
                    oi_delta=oi_delta,
                    funding_rate=funding,
                    is_simulated=True,
                )
                self.bus.publish_nowait("tick", tick)

                if step % 2 == 0:
                    book = self._build_orderbook(profile, new_px, obi_bias=random.uniform(-0.35, 0.35))
                    self.bus.publish_nowait("orderbook", book)

            # Occasionally emit background news every ~75s
            if step % 210 == 15:
                await self.trigger_scenario("FLASH_NEWS")

            await asyncio.sleep(0.35)

    async def trigger_scenario(self, scenario: str, symbol: str | None = None) -> dict[str, Any]:
        """Inject a realistic market anomaly scenario on demand for testing & live demo."""
        scenario = scenario.upper()
        target_sym = symbol or ("CN:300750" if scenario == "LIMIT_SEAL_CHANGE" else "CRYPTO:BTCUSDT")
        if target_sym not in self._profiles:
            target_sym = next(iter(self._profiles.keys()))
        profile = self._profiles[target_sym]
        px = self._prices[target_sym]

        if scenario == "LARGE_SWEEP":
            # 4 consecutive aggressive buy sweeps pushing price upward
            for i in range(4):
                px = round(px + profile.tick_size * (2 + i), 4)
                self._prices[target_sym] = px
                turnover = profile.large_order_threshold * random.uniform(1.3, 2.2)
                vol = round(turnover / max(px * profile.contract_multiplier, 1e-6), 4)
                self.bus.publish_nowait(
                    "tick",
                    UnifiedTick(
                        symbol=target_sym,
                        market=profile.market,
                        price=px,
                        volume=vol,
                        turnover=round(turnover, 2),
                        side=TradeSide.BUY,
                        timestamp=time.time(),
                        prev_close=self._prev_closes[target_sym],
                        is_simulated=True,
                    ),
                )
                await asyncio.sleep(0.12)
            self.bus.publish_nowait("orderbook", self._build_orderbook(profile, px, obi_bias=0.78))
            return {"scenario": scenario, "symbol": target_sym, "status": "injected"}

        if scenario == "BOOK_WALL_SPOOF":
            # Giant ask wall appears at level 2, price nudges toward it, then wall vanishes
            book_wall = self._build_orderbook(profile, px, obi_bias=-0.55, wall_side="ASK", wall_mult=18.0)
            self.bus.publish_nowait("orderbook", book_wall)
            await asyncio.sleep(0.25)
            px = round(px + profile.tick_size * 1.5, 4)
            self._prices[target_sym] = px
            book_pulled = self._build_orderbook(profile, px, obi_bias=0.15, wall_side="ASK", wall_mult=0.2)
            self.bus.publish_nowait("orderbook", book_pulled)
            return {"scenario": scenario, "symbol": target_sym, "status": "injected"}

        if scenario == "LIMIT_SEAL_CHANGE":
            if not profile.price_limit_pct:
                profile = self._profiles.get("CN:300750", profile)
                target_sym = profile.symbol
            prev = self._prev_closes[target_sym]
            limit_up = round(prev * (1.0 + (profile.price_limit_pct or 0.20)), 2)
            self._prices[target_sym] = limit_up
            # Heavy seal first, then drops by 70%
            seal_high = round(profile.large_order_threshold * 12 / max(limit_up, 1.0), 2)
            seal_low = round(seal_high * 0.25, 2)
            self.bus.publish_nowait("orderbook", self._build_orderbook(profile, limit_up, limit_up_seal=seal_high))
            await asyncio.sleep(0.25)
            self.bus.publish_nowait("orderbook", self._build_orderbook(profile, limit_up, limit_up_seal=seal_low))
            return {"scenario": scenario, "symbol": target_sym, "status": "injected"}

        if scenario == "RAPID_MOVE":
            # Sharp 1.8% flash drop with 5x volume spike
            for _ in range(5):
                px = round(px * 0.9962, 4)
                self._prices[target_sym] = px
                turnover = profile.large_order_threshold * 1.1
                vol = round(turnover / max(px * profile.contract_multiplier, 1e-6), 4)
                self.bus.publish_nowait(
                    "tick",
                    UnifiedTick(
                        symbol=target_sym,
                        market=profile.market,
                        price=px,
                        volume=vol,
                        turnover=round(turnover, 2),
                        side=TradeSide.SELL,
                        timestamp=time.time(),
                        prev_close=self._prev_closes[target_sym],
                        is_simulated=True,
                    ),
                )
                await asyncio.sleep(0.08)
            return {"scenario": scenario, "symbol": target_sym, "status": "injected"}

        if scenario == "FLASH_NEWS":
            tpl = random.choice(SIMULATED_NEWS_TEMPLATES)
            news = UnifiedNews(
                source=tpl["source"],
                title=tpl["title"],
                content=tpl["content"],
                symbols=list(tpl["symbols"]),
                tags=list(tpl["tags"]),
                timestamp=time.time(),
            )
            self.bus.publish_nowait("news", news)
            return {"scenario": scenario, "news_title": news.title, "status": "injected"}

        return {"scenario": scenario, "status": "unknown_scenario"}
