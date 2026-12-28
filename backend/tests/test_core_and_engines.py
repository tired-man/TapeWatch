from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from backend.core.bus import AsyncEventBus
from backend.core.models import (
    MarketRuleProfile,
    MarketType,
    OrderBookLevel,
    PositionItem,
    TradeSide,
    UnifiedOrderBook,
    UnifiedTick,
)
from backend.core.sessions import TradingSessionManager
from backend.engines.portfolio_risk import PortfolioRiskEngine
from backend.engines.tape_engine import TapeEngine
from backend.engines.technical_engine import TechnicalEngine


def test_trading_session_manager() -> None:
    # Monday 2026-12-28 02:00 UTC = 10:00 Asia/Shanghai (CN regular), 21:00 Sun NY
    dt_cn_regular = datetime(2026, 12, 28, 2, 0, tzinfo=timezone.utc)
    assert TradingSessionManager.get_session(MarketType.CRYPTO, dt_cn_regular).value == "ALWAYS_ON"
    assert TradingSessionManager.get_session(MarketType.CN_STOCK, dt_cn_regular).value == "REGULAR"

    # Monday 2026-12-28 04:00 UTC = 12:00 Asia/Shanghai (CN lunch break)
    dt_cn_break = datetime(2026, 12, 28, 4, 0, tzinfo=timezone.utc)
    assert TradingSessionManager.get_session(MarketType.CN_STOCK, dt_cn_break).value == "BREAK"

    # Monday 2026-12-28 15:00 UTC = 10:00 America/New_York (US regular)
    dt_us_regular = datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)
    assert TradingSessionManager.get_session(MarketType.US_STOCK, dt_us_regular).value == "REGULAR"


@pytest.mark.asyncio
async def test_event_bus_pub_sub() -> None:
    bus = AsyncEventBus(max_queue_size=10)
    received: list[int] = []

    async def handler(_topic: str, payload: int) -> None:
        received.append(payload)

    bus.subscribe("tick", handler)
    bus.start()
    for i in range(5):
        await bus.publish("tick", i)
    await asyncio.sleep(0.05)
    await bus.stop()
    assert received == [0, 1, 2, 3, 4]


@pytest.mark.asyncio
async def test_tape_engine_large_sweep_and_spoof_and_limit_seal() -> None:
    bus = AsyncEventBus()
    profile = MarketRuleProfile(
        symbol="CN:300750",
        name="宁德时代",
        market=MarketType.CN_STOCK,
        price_limit_pct=0.20,
        large_order_threshold=1_000_000.0,
    )
    engine = TapeEngine(bus, {"CN:300750": profile})

    # 1. Large sweep
    alerts = await engine.on_tick(
        "tick",
        UnifiedTick(
            symbol="CN:300750",
            market=MarketType.CN_STOCK,
            price=270.0,
            volume=5000,
            turnover=1_350_000.0,
            side=TradeSide.BUY,
            timestamp=1000.0,
        ),
    )
    assert any(a.rule_type == "LARGE_SWEEP" for a in alerts)

    # 2. Spoofing wall
    book1 = UnifiedOrderBook(
        symbol="CN:300750",
        market=MarketType.CN_STOCK,
        bids=[OrderBookLevel(price=270.0 - i * 0.1, volume=100.0) for i in range(5)],
        asks=[
            OrderBookLevel(price=270.1, volume=100.0),
            OrderBookLevel(price=270.2, volume=2000.0),  # Giant wall
            OrderBookLevel(price=270.3, volume=100.0),
            OrderBookLevel(price=270.4, volume=100.0),
            OrderBookLevel(price=270.5, volume=100.0),
        ],
        timestamp=1001.0,
    )
    await engine.on_orderbook("orderbook", book1)

    book2 = UnifiedOrderBook(
        symbol="CN:300750",
        market=MarketType.CN_STOCK,
        bids=[OrderBookLevel(price=270.0 - i * 0.1, volume=100.0) for i in range(5)],
        asks=[
            OrderBookLevel(price=270.1, volume=100.0),
            OrderBookLevel(price=270.2, volume=50.0),  # Pulled > 95%
            OrderBookLevel(price=270.3, volume=100.0),
            OrderBookLevel(price=270.4, volume=100.0),
            OrderBookLevel(price=270.5, volume=100.0),
        ],
        timestamp=1003.0,
    )
    spoof_alerts = await engine.on_orderbook("orderbook", book2)
    assert any(a.rule_type == "BOOK_WALL_SPOOF" for a in spoof_alerts)

    # 3. Limit-up seal drop
    seal_high = UnifiedOrderBook(
        symbol="CN:300750",
        market=MarketType.CN_STOCK,
        bids=[OrderBookLevel(price=300.0, volume=100_000.0)],
        asks=[],
        limit_up_price=300.0,
        timestamp=1005.0,
    )
    await engine.on_orderbook("orderbook", seal_high)
    seal_low = UnifiedOrderBook(
        symbol="CN:300750",
        market=MarketType.CN_STOCK,
        bids=[OrderBookLevel(price=300.0, volume=30_000.0)],
        asks=[],
        limit_up_price=300.0,
        timestamp=1007.0,
    )
    seal_alerts = await engine.on_orderbook("orderbook", seal_low)
    assert any(a.rule_type == "LIMIT_SEAL_CHANGE" for a in seal_alerts)


@pytest.mark.asyncio
async def test_technical_and_portfolio_engines() -> None:
    bus = AsyncEventBus()
    tech = TechnicalEngine(bus)
    portfolio = PortfolioRiskEngine(bus)
    portfolio.upsert_position(
        PositionItem(
            id="p1",
            symbol="US:NVDA",
            market=MarketType.US_STOCK,
            direction="LONG",
            avg_price=150.0,
            quantity=10,
            stop_loss=145.0,
        )
    )

    for i in range(20):
        px = 150.0 - i * 0.3
        t = UnifiedTick(
            symbol="US:NVDA",
            market=MarketType.US_STOCK,
            price=px,
            volume=100.0,
            turnover=px * 100.0,
            side=TradeSide.SELL,
            timestamp=2000.0 + i * 60,
        )
        snap = await tech.on_tick("tick", t)
        alerts = await portfolio.on_tick(t, snap)
        if px <= 145.0:
            assert any(a.rule_type == "STOP_LOSS_BREACH" for a in alerts)
            break

    assert tech.snapshots["US:NVDA"].vwap is not None
    assert tech.snapshots["US:NVDA"].rsi14 is not None
    assert portfolio.get_portfolio_summary()["breach_count"] == 1
