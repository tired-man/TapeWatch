from __future__ import annotations

from backend.core.models import MarketType, UnifiedKline
from backend.engines.pattern_engine import PatternDetector


def _bar(i: int, o: float, h: float, l: float, c: float, v: float = 1000.0) -> UnifiedKline:
    return UnifiedKline(
        symbol="CN:600519",
        market=MarketType.CN_STOCK,
        interval="1d",
        open_time=1_700_000_000 + i * 86400,
        open=o,
        high=h,
        low=l,
        close=c,
        volume=v,
        turnover=c * v,
    )


def test_bullish_engulfing_and_box_breakout() -> None:
    bars = [_bar(i, 100.0, 102.0, 99.0, 100.5, 1000.0) for i in range(22)]
    # Red bar followed by strong green engulfing bar breaking above 102 box
    bars.append(_bar(22, 101.8, 102.0, 99.8, 100.0, 1100.0))
    bars.append(_bar(23, 99.9, 104.5, 99.7, 104.0, 2600.0))

    sigs = PatternDetector.scan("CN:600519", MarketType.CN_STOCK, "1d", bars, lookback=5)
    codes = {s.pattern_code for s in sigs}
    assert "BULLISH_ENGULFING" in codes
    assert "BOX_BREAKOUT" in codes


def test_double_bottom_breakout() -> None:
    # Build a clean 24-bar W-bottom: low1 at 90, neckline at 100, low2 at 90.5, breakout at 102
    prices = [
        100, 98, 95, 92, 90, 93, 96, 98, 100, 99, 97,
        95, 93, 91, 90.5, 92, 94, 96, 98, 99, 99.5, 99.8, 99.9, 102.5,
    ]
    bars = [_bar(i, p - 0.5, p + 0.5, p - 0.8, p, 1500.0) for i, p in enumerate(prices)]
    sigs = PatternDetector.scan("CN:600519", MarketType.CN_STOCK, "1d", bars, lookback=3)
    codes = {s.pattern_code for s in sigs}
    assert "DOUBLE_BOTTOM" in codes
