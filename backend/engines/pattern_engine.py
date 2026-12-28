from __future__ import annotations

import math
import time
from typing import Any, Literal

from pydantic import BaseModel

from backend.core.models import AlertEvent, AlertTier, MarketType, UnifiedKline


class PatternSignal(BaseModel):
    symbol: str
    market: MarketType
    interval: str
    pattern_code: str
    name_cn: str
    category: Literal["CANDLESTICK", "STRUCTURE", "INDICATOR"]
    direction: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    tier: AlertTier = AlertTier.P1
    confidence: float = 0.75
    open_time: int
    price: float
    key_level: float | None = None  # 颈线/箱体沿/均线交叉等关键确认价位
    invalid_level: float | None = None  # 形态失效防守价位
    target_hint: str = ""  # 价位观察说明
    description: str


class PatternDetector:
    """
    Deterministic technical chart pattern & candlestick formation recognizer.
    Detects:
      - Candlestick: BULLISH_ENGULFING, BEARISH_ENGULFING, HAMMER, SHOOTING_STAR,
                     MORNING_STAR, EVENING_STAR, DOJI_REVERSAL
      - Chart Structure: DOUBLE_BOTTOM_BREAKOUT (W底), DOUBLE_TOP_BREAKDOWN (M头),
                         BOX_BREAKOUT / BOX_BREAKDOWN (平台突破)
      - Indicator Cross/Squeeze: MA_GOLDEN_CROSS / MA_DEATH_CROSS,
                                 MACD_GOLDEN_CROSS / MACD_DEATH_CROSS,
                                 BOLL_SQUEEZE_BREAKOUT
    """

    @classmethod
    def scan(
        cls,
        symbol: str,
        market: MarketType,
        interval: str,
        bars: list[UnifiedKline],
        lookback: int = 35,
    ) -> list[PatternSignal]:
        if len(bars) < 5:
            return []

        signals: list[PatternSignal] = []
        n = len(bars)
        start_idx = max(3, n - lookback)

        # Precompute closes, MA5, MA20, MACD, BOLL
        closes = [b.close for b in bars]
        vols = [b.volume for b in bars]
        ma5 = cls._sma_series(closes, 5)
        ma20 = cls._sma_series(closes, 20)
        dif, dea = cls._macd_series(closes)
        boll_u, boll_m, boll_l, boll_bw = cls._boll_series(closes, 20, 2.0)

        for i in range(start_idx, n):
            b = bars[i]
            p1 = bars[i - 1]
            p2 = bars[i - 2]

            body = abs(b.close - b.open)
            rng = max(b.high - b.low, 1e-6)
            upper_shadow = b.high - max(b.open, b.close)
            lower_shadow = min(b.open, b.close) - b.low

            p1_body = abs(p1.close - p1.open)
            avg_vol = sum(vols[max(0, i - 10) : i]) / max(min(i, 10), 1)
            vol_ratio = b.volume / max(avg_vol, 1e-6)

            recent_high = max(x.high for x in bars[max(0, i - 12) : i])
            recent_low = min(x.low for x in bars[max(0, i - 12) : i])
            is_near_low = b.low <= recent_low * 1.015
            is_near_high = b.high >= recent_high * 0.985

            # 1. Bullish / Bearish Engulfing
            if (
                p1.close < p1.open
                and b.close > b.open
                and b.open <= p1.close * 1.002
                and b.close >= p1.open * 0.998
                and body > p1_body * 1.15
                and body / rng >= 0.45
            ):
                signals.append(
                    PatternSignal(
                        symbol=symbol,
                        market=market,
                        interval=interval,
                        pattern_code="BULLISH_ENGULFING",
                        name_cn="看涨吞没",
                        category="CANDLESTICK",
                        direction="BULLISH",
                        tier=AlertTier.P1 if vol_ratio >= 1.2 else AlertTier.P2,
                        confidence=min(0.92, 0.72 + (0.12 if vol_ratio >= 1.3 else 0.0)),
                        open_time=b.open_time,
                        price=b.close,
                        description=f"阳线实体完全吞没前阴线，量比 {vol_ratio:.1f}x，多头反攻信号",
                    )
                )
            elif (
                p1.close > p1.open
                and b.close < b.open
                and b.open >= p1.close * 0.998
                and b.close <= p1.open * 1.002
                and body > p1_body * 1.15
                and body / rng >= 0.45
            ):
                signals.append(
                    PatternSignal(
                        symbol=symbol,
                        market=market,
                        interval=interval,
                        pattern_code="BEARISH_ENGULFING",
                        name_cn="看跌吞没",
                        category="CANDLESTICK",
                        direction="BEARISH",
                        tier=AlertTier.P1 if vol_ratio >= 1.2 else AlertTier.P2,
                        confidence=min(0.92, 0.72 + (0.12 if vol_ratio >= 1.3 else 0.0)),
                        open_time=b.open_time,
                        price=b.close,
                        description=f"阴线实体完全吞没前阳线，量比 {vol_ratio:.1f}x，注意短线见顶回撤",
                    )
                )

            # 2. Hammer (底部锤子线) / Shooting Star (高位流星线)
            if is_near_low and body > 0 and lower_shadow >= body * 2.2 and upper_shadow <= body * 0.6 and rng / max(b.close, 1e-6) >= 0.008:
                signals.append(
                    PatternSignal(
                        symbol=symbol,
                        market=market,
                        interval=interval,
                        pattern_code="HAMMER",
                        name_cn="底部锤子线",
                        category="CANDLESTICK",
                        direction="BULLISH",
                        tier=AlertTier.P2,
                        confidence=0.74,
                        open_time=b.open_time,
                        price=b.close,
                        description="阶段低位出现长下影锤子线，下方承接意愿较强",
                    )
                )
            elif is_near_high and body > 0 and upper_shadow >= body * 2.2 and lower_shadow <= body * 0.6 and rng / max(b.close, 1e-6) >= 0.008:
                signals.append(
                    PatternSignal(
                        symbol=symbol,
                        market=market,
                        interval=interval,
                        pattern_code="SHOOTING_STAR",
                        name_cn="高位流星线",
                        category="CANDLESTICK",
                        direction="BEARISH",
                        tier=AlertTier.P2,
                        confidence=0.74,
                        open_time=b.open_time,
                        price=b.close,
                        description="阶段高位收出长上影流星线，上方抛压显著",
                    )
                )

            # 3. Morning Star / Evening Star (3-bar reversal)
            p2_body = abs(p2.close - p2.open)
            p2_rng = max(p2.high - p2.low, 1e-6)
            if (
                p2.close < p2.open
                and p2_body / p2_rng >= 0.45
                and p1_body <= p2_body * 0.4
                and b.close > b.open
                and b.close >= (p2.open + p2.close) / 2.0
            ):
                signals.append(
                    PatternSignal(
                        symbol=symbol,
                        market=market,
                        interval=interval,
                        pattern_code="MORNING_STAR",
                        name_cn="早晨之星",
                        category="CANDLESTICK",
                        direction="BULLISH",
                        tier=AlertTier.P1,
                        confidence=0.82,
                        open_time=b.open_time,
                        price=b.close,
                        description="三根K线构成经典早晨之星底部反转组合",
                    )
                )
            elif (
                p2.close > p2.open
                and p2_body / p2_rng >= 0.45
                and p1_body <= p2_body * 0.4
                and b.close < b.open
                and b.close <= (p2.open + p2.close) / 2.0
            ):
                signals.append(
                    PatternSignal(
                        symbol=symbol,
                        market=market,
                        interval=interval,
                        pattern_code="EVENING_STAR",
                        name_cn="黄昏之星",
                        category="CANDLESTICK",
                        direction="BEARISH",
                        tier=AlertTier.P1,
                        confidence=0.82,
                        open_time=b.open_time,
                        price=b.close,
                        description="三根K线构成经典黄昏之星高位反转组合",
                    )
                )

            # 4. MA5 / MA20 Golden Cross & Death Cross
            if ma5[i] is not None and ma20[i] is not None and ma5[i - 1] is not None and ma20[i - 1] is not None:
                if ma5[i - 1] <= ma20[i - 1] and ma5[i] > ma20[i]:
                    signals.append(
                        PatternSignal(
                            symbol=symbol,
                            market=market,
                            interval=interval,
                            pattern_code="MA_GOLDEN_CROSS",
                            name_cn="均线金叉",
                            category="INDICATOR",
                            direction="BULLISH",
                            tier=AlertTier.P1,
                            confidence=0.78,
                            open_time=b.open_time,
                            price=b.close,
                            description=f"MA5({ma5[i]:.2f}) 上穿 MA20({ma20[i]:.2f}) 形成趋势金叉",
                        )
                    )
                elif ma5[i - 1] >= ma20[i - 1] and ma5[i] < ma20[i]:
                    signals.append(
                        PatternSignal(
                            symbol=symbol,
                            market=market,
                            interval=interval,
                            pattern_code="MA_DEATH_CROSS",
                            name_cn="均线死叉",
                            category="INDICATOR",
                            direction="BEARISH",
                            tier=AlertTier.P1,
                            confidence=0.78,
                            open_time=b.open_time,
                            price=b.close,
                            description=f"MA5({ma5[i]:.2f}) 下穿 MA20({ma20[i]:.2f}) 形成趋势死叉",
                        )
                    )

            # 5. MACD Golden / Death Cross
            if i >= 26:
                if dif[i - 1] <= dea[i - 1] and dif[i] > dea[i]:
                    signals.append(
                        PatternSignal(
                            symbol=symbol,
                            market=market,
                            interval=interval,
                            pattern_code="MACD_GOLDEN_CROSS",
                            name_cn="MACD金叉",
                            category="INDICATOR",
                            direction="BULLISH",
                            tier=AlertTier.P2,
                            confidence=0.75,
                            open_time=b.open_time,
                            price=b.close,
                            description=f"DIF({dif[i]:.3f}) 上穿 DEA({dea[i]:.3f})，动能转多",
                        )
                    )
                elif dif[i - 1] >= dea[i - 1] and dif[i] < dea[i]:
                    signals.append(
                        PatternSignal(
                            symbol=symbol,
                            market=market,
                            interval=interval,
                            pattern_code="MACD_DEATH_CROSS",
                            name_cn="MACD死叉",
                            category="INDICATOR",
                            direction="BEARISH",
                            tier=AlertTier.P2,
                            confidence=0.75,
                            open_time=b.open_time,
                            price=b.close,
                            description=f"DIF({dif[i]:.3f}) 下穿 DEA({dea[i]:.3f})，动能转空",
                        )
                    )

            # 6. Bollinger Squeeze Breakout
            if i >= 22 and boll_u[i] is not None and boll_l[i] is not None and boll_bw[i - 1] is not None:
                if boll_bw[i - 1] < 0.045:
                    if b.close > boll_u[i] and p1.close <= (boll_u[i - 1] or b.close):
                        signals.append(
                            PatternSignal(
                                symbol=symbol,
                                market=market,
                                interval=interval,
                                pattern_code="BOLL_SQUEEZE_UP",
                                name_cn="布林收口上破",
                                category="STRUCTURE",
                                direction="BULLISH",
                                tier=AlertTier.P1,
                                confidence=0.84,
                                open_time=b.open_time,
                                price=b.close,
                                description=f"布林带极度收口后放量突破上轨 {boll_u[i]:.2f}，变盘向上",
                            )
                        )
                    elif b.close < boll_l[i] and p1.close >= (boll_l[i - 1] or b.close):
                        signals.append(
                            PatternSignal(
                                symbol=symbol,
                                market=market,
                                interval=interval,
                                pattern_code="BOLL_SQUEEZE_DOWN",
                                name_cn="布林收口下破",
                                category="STRUCTURE",
                                direction="BEARISH",
                                tier=AlertTier.P1,
                                confidence=0.84,
                                open_time=b.open_time,
                                price=b.close,
                                description=f"布林带极度收口后跌破下轨 {boll_l[i]:.2f}，警惕向下破位",
                            )
                        )

            # 7. Box Consolidation Breakout (20-bar range < 7%)
            if i >= 21:
                box_bars = bars[i - 20 : i]
                box_hi = max(x.high for x in box_bars)
                box_lo = min(x.low for x in box_bars)
                if box_lo > 0 and (box_hi - box_lo) / box_lo <= 0.075:
                    if b.close > box_hi * 1.002 and p1.close <= box_hi:
                        signals.append(
                            PatternSignal(
                                symbol=symbol,
                                market=market,
                                interval=interval,
                                pattern_code="BOX_BREAKOUT",
                                name_cn="箱体平台突破",
                                category="STRUCTURE",
                                direction="BULLISH",
                                tier=AlertTier.P1,
                                confidence=0.86,
                                open_time=b.open_time,
                                price=b.close,
                                description=f"向上突破近20根K线震荡箱体上沿 {box_hi:.2f}（量比 {vol_ratio:.1f}x）",
                            )
                        )
                    elif b.close < box_lo * 0.998 and p1.close >= box_lo:
                        signals.append(
                            PatternSignal(
                                symbol=symbol,
                                market=market,
                                interval=interval,
                                pattern_code="BOX_BREAKDOWN",
                                name_cn="箱体平台破位",
                                category="STRUCTURE",
                                direction="BEARISH",
                                tier=AlertTier.P1,
                                confidence=0.86,
                                open_time=b.open_time,
                                price=b.close,
                                description=f"向下跌破近20根K线震荡箱体下沿 {box_lo:.2f}（量比 {vol_ratio:.1f}x）",
                            )
                        )

        # 8. Double Bottom (W底) / Double Top (M头) structural check on latest bar
        if n >= 24:
            win = bars[-24:]
            latest = win[-1]
            prev = win[-2]
            # Split prior 22 bars into two halves to locate twin pivots
            left = win[:11]
            right = win[11:22]
            l_low = min(left, key=lambda x: x.low)
            r_low = min(right, key=lambda x: x.low)
            mid_start = win.index(l_low)
            mid_end = win.index(r_low)
            if mid_end - mid_start >= 4:
                neckline = max(x.high for x in win[mid_start : mid_end + 1])
                low_diff = abs(l_low.low - r_low.low) / max(l_low.low, 1e-6)
                depth = (neckline - min(l_low.low, r_low.low)) / max(neckline, 1e-6)
                if low_diff <= 0.022 and depth >= 0.025 and latest.close > neckline and prev.close <= neckline:
                    signals.append(
                        PatternSignal(
                            symbol=symbol,
                            market=market,
                            interval=interval,
                            pattern_code="DOUBLE_BOTTOM",
                            name_cn="W底颈线突破",
                            category="STRUCTURE",
                            direction="BULLISH",
                            tier=AlertTier.P1,
                            confidence=0.88,
                            open_time=latest.open_time,
                            price=latest.close,
                            description=f"双底形态（底1={l_low.low:.2f}, 底2={r_low.low:.2f}）放量突破颈线 {neckline:.2f}",
                        )
                    )

            l_high = max(left, key=lambda x: x.high)
            r_high = max(right, key=lambda x: x.high)
            h_start = win.index(l_high)
            h_end = win.index(r_high)
            if h_end - h_start >= 4:
                neck_lo = min(x.low for x in win[h_start : h_end + 1])
                hi_diff = abs(l_high.high - r_high.high) / max(l_high.high, 1e-6)
                height = (max(l_high.high, r_high.high) - neck_lo) / max(neck_lo, 1e-6)
                if hi_diff <= 0.022 and height >= 0.025 and latest.close < neck_lo and prev.close >= neck_lo:
                    signals.append(
                        PatternSignal(
                            symbol=symbol,
                            market=market,
                            interval=interval,
                            pattern_code="DOUBLE_TOP",
                            name_cn="M头颈线跌破",
                            category="STRUCTURE",
                            direction="BEARISH",
                            tier=AlertTier.P1,
                            confidence=0.88,
                            open_time=latest.open_time,
                            price=latest.close,
                            description=f"双顶形态（顶1={l_high.high:.2f}, 顶2={r_high.high:.2f}）跌破颈线 {neck_lo:.2f}",
                        )
                    )

        # Populate key price levels & price action guidance for every signal
        bar_by_time = {b.open_time: b for b in bars}
        for s in signals:
            bar = bar_by_time.get(s.open_time)
            if not bar:
                continue
            if s.direction == "BULLISH":
                if s.key_level is None:
                    s.key_level = round(bar.open if s.category == "CANDLESTICK" else bar.close, 2)
                if s.invalid_level is None:
                    s.invalid_level = round(bar.low * 0.995, 2)
                if not s.target_hint:
                    risk = max(s.price - s.invalid_level, s.price * 0.01)
                    s.target_hint = f"站稳 {s.key_level:.2f} 上方看多，参考第一目标 {s.price + risk * 1.5:.2f}，跌破 {s.invalid_level:.2f} 形态失效"
            elif s.direction == "BEARISH":
                if s.key_level is None:
                    s.key_level = round(bar.open if s.category == "CANDLESTICK" else bar.close, 2)
                if s.invalid_level is None:
                    s.invalid_level = round(bar.high * 1.005, 2)
                if not s.target_hint:
                    risk = max(s.invalid_level - s.price, s.price * 0.01)
                    s.target_hint = f"受压于 {s.key_level:.2f} 下方偏空，参考下看 {max(0.01, s.price - risk * 1.5):.2f}，反抽突破 {s.invalid_level:.2f} 形态失效"

        # Deduplicate signals on the same bar+code, keep newest first
        dedup: dict[tuple[int, str], PatternSignal] = {}
        for s in signals:
            dedup[(s.open_time, s.pattern_code)] = s
        return sorted(dedup.values(), key=lambda x: x.open_time, reverse=True)

    @staticmethod
    def to_alert_event(sig: PatternSignal) -> AlertEvent:
        return AlertEvent(
            symbol=sig.symbol,
            market=sig.market,
            tier=sig.tier,
            rule_type=f"PATTERN_{sig.pattern_code}",
            direction=sig.direction,
            title=f"{sig.symbol} [{sig.interval}] {sig.name_cn}",
            message=sig.description,
            price=sig.price,
            timestamp=time.time(),
            snapshot={
                "interval": sig.interval,
                "pattern_code": sig.pattern_code,
                "category": sig.category,
                "confidence": sig.confidence,
                "bar_time": sig.open_time,
            },
        )

    @staticmethod
    def _sma_series(values: list[float], period: int) -> list[float | None]:
        out: list[float | None] = [None] * len(values)
        acc = 0.0
        for i, v in enumerate(values):
            acc += v
            if i >= period:
                acc -= values[i - period]
            if i >= period - 1:
                out[i] = acc / period
        return out

    @staticmethod
    def _macd_series(values: list[float]) -> tuple[list[float], list[float]]:
        if not values:
            return [], []
        kf, ks, ksig = 2 / 13, 2 / 27, 2 / 10
        ef = values[0]
        es = values[0]
        dea_v = 0.0
        difs: list[float] = []
        deas: list[float] = []
        for i, v in enumerate(values):
            ef = v if i == 0 else v * kf + ef * (1 - kf)
            es = v if i == 0 else v * ks + es * (1 - ks)
            d = ef - es
            dea_v = d if i == 0 else d * ksig + dea_v * (1 - ksig)
            difs.append(d)
            deas.append(dea_v)
        return difs, deas

    @staticmethod
    def _boll_series(
        values: list[float],
        period: int = 20,
        mult: float = 2.0,
    ) -> tuple[list[float | None], list[float | None], list[float | None], list[float | None]]:
        n = len(values)
        up: list[float | None] = [None] * n
        mid: list[float | None] = [None] * n
        lo: list[float | None] = [None] * n
        bw: list[float | None] = [None] * n
        for i in range(period - 1, n):
            win = values[i - period + 1 : i + 1]
            m = sum(win) / period
            std = math.sqrt(sum((x - m) ** 2 for x in win) / period)
            mid[i] = m
            up[i] = m + mult * std
            lo[i] = m - mult * std
            bw[i] = (4.0 * std) / m if m > 0 else 0.0
        return up, mid, lo, bw
