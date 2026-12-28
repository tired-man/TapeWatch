from __future__ import annotations

import math
from collections import defaultdict, deque
from typing import Literal

from backend.core.bus import AsyncEventBus
from backend.core.models import (
    AlertEvent,
    AlertTier,
    TechnicalSnapshot,
    UnifiedKline,
    UnifiedTick,
    WatchRule,
)

INTERVAL_SECONDS: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
}


class TechnicalEngine:
    """
    Streaming multi-timeframe Kline aggregator and incremental technical indicator engine:
      - Intraday VWAP + 1-sigma bands
      - EMA(9, 21, 60)
      - RSI(14), MACD(12, 26, 9), ATR(14), Bollinger Squeeze
      - Custom WatchRule price level checks (PRICE_ABOVE / PRICE_BELOW)
    """

    def __init__(self, bus: AsyncEventBus) -> None:
        self.bus = bus
        self._klines: dict[str, dict[str, deque[UnifiedKline]]] = defaultdict(
            lambda: {iv: deque(maxlen=240) for iv in INTERVAL_SECONDS}
        )
        # VWAP accumulators per symbol
        self._vwap_pv: dict[str, float] = defaultdict(float)
        self._vwap_v: dict[str, float] = defaultdict(float)
        self._vwap_p2v: dict[str, float] = defaultdict(float)
        # Latest indicator snapshot per symbol
        self.snapshots: dict[str, TechnicalSnapshot] = {}
        self.rules: list[WatchRule] = []
        self._triggered_levels: set[str] = set()

    def set_rules(self, rules: list[WatchRule]) -> None:
        self.rules = rules

    def get_klines(self, symbol: str, interval: str = "1m", limit: int = 120) -> list[UnifiedKline]:
        dq = self._klines.get(symbol, {}).get(interval)
        if not dq:
            return []
        return list(dq)[-limit:]

    async def on_tick(self, _topic: str, tick: UnifiedTick) -> TechnicalSnapshot:
        sym = tick.symbol
        ts_sec = int(tick.timestamp)

        # Update intraday VWAP
        vol = max(tick.volume, 1e-6)
        self._vwap_pv[sym] += tick.price * vol
        self._vwap_v[sym] += vol
        self._vwap_p2v[sym] += (tick.price ** 2) * vol
        vwap = self._vwap_pv[sym] / self._vwap_v[sym]
        variance = max((self._vwap_p2v[sym] / self._vwap_v[sym]) - (vwap ** 2), 0.0)
        std = math.sqrt(variance)

        # Aggregate into 1m / 5m / 15m / 1h Klines
        for iv, secs in INTERVAL_SECONDS.items():
            bucket = (ts_sec // secs) * secs
            dq = self._klines[sym][iv]
            if dq and dq[-1].open_time == bucket:
                bar = dq[-1]
                bar.high = max(bar.high, tick.price)
                bar.low = min(bar.low, tick.price)
                bar.close = tick.price
                bar.volume += tick.volume
                bar.turnover += tick.turnover
                bar.vwap = round(vwap, 4)
            else:
                if dq:
                    dq[-1].is_closed = True
                dq.append(
                    UnifiedKline(
                        symbol=sym,
                        market=tick.market,
                        interval=iv,  # type: ignore[arg-type]
                        open_time=bucket,
                        open=tick.price,
                        high=tick.price,
                        low=tick.price,
                        close=tick.price,
                        volume=tick.volume,
                        turnover=tick.turnover,
                        vwap=round(vwap, 4),
                    )
                )

        # Compute indicators on 1m bars
        bars = list(self._klines[sym]["1m"])
        closes = [b.close for b in bars]
        ema9 = self._ema(closes, 9)
        ema21 = self._ema(closes, 21)
        ema60 = self._ema(closes, 60)
        rsi14 = self._rsi(closes, 14)
        macd_val, macd_sig, macd_hist = self._macd(closes)
        atr14 = self._atr(bars, 14)
        bb_squeeze = self._bollinger_squeeze(closes)

        avg_vol = sum(b.volume for b in bars[:-1][-20:]) / max(len(bars[:-1][-20:]), 1) if len(bars) > 1 else bars[-1].volume
        rvol = bars[-1].volume / max(avg_vol, 1e-6) if bars else 1.0

        snap = TechnicalSnapshot(
            symbol=sym,
            market=tick.market,
            timestamp=tick.timestamp,
            price=tick.price,
            vwap=round(vwap, 4),
            vwap_upper=round(vwap + std, 4),
            vwap_lower=round(vwap - std, 4),
            ema9=round(ema9, 4) if ema9 is not None else None,
            ema21=round(ema21, 4) if ema21 is not None else None,
            ema60=round(ema60, 4) if ema60 is not None else None,
            rsi14=round(rsi14, 2) if rsi14 is not None else None,
            macd=round(macd_val, 4) if macd_val is not None else None,
            macd_signal=round(macd_sig, 4) if macd_sig is not None else None,
            macd_hist=round(macd_hist, 4) if macd_hist is not None else None,
            atr14=round(atr14, 4) if atr14 is not None else None,
            rvol=round(rvol, 2),
            bollinger_squeeze=bb_squeeze,
        )
        self.snapshots[sym] = snap

        # Evaluate user-defined price WatchRules
        for rule in self.rules:
            if not rule.enabled or rule.symbol != sym or rule.threshold is None:
                continue
            if rule.rule_type == "PRICE_ABOVE" and tick.price >= rule.threshold:
                if rule.id not in self._triggered_levels:
                    self._triggered_levels.add(rule.id)
                    self.bus.publish_nowait(
                        "alert_raw",
                        AlertEvent(
                            symbol=sym,
                            market=tick.market,
                            tier=rule.tier,
                            rule_type="PRICE_ABOVE",
                            direction="BULLISH",
                            title=f"{sym} 向上突破关键位 {rule.threshold}",
                            message=f"现价 {tick.price} 突破设定阻力位 {rule.threshold}（{rule.note or '自定义价位告警'}）",
                            price=tick.price,
                            timestamp=tick.timestamp,
                            snapshot={"threshold": rule.threshold, "vwap": snap.vwap, "rsi14": snap.rsi14},
                        ),
                    )
            elif rule.rule_type == "PRICE_BELOW" and tick.price <= rule.threshold:
                if rule.id not in self._triggered_levels:
                    self._triggered_levels.add(rule.id)
                    self.bus.publish_nowait(
                        "alert_raw",
                        AlertEvent(
                            symbol=sym,
                            market=tick.market,
                            tier=rule.tier,
                            rule_type="PRICE_BELOW",
                            direction="BEARISH",
                            title=f"{sym} 跌破关键支撑位 {rule.threshold}",
                            message=f"现价 {tick.price} 跌破设定支撑位 {rule.threshold}（{rule.note or '自定义价位告警'}）",
                            price=tick.price,
                            timestamp=tick.timestamp,
                            snapshot={"threshold": rule.threshold, "vwap": snap.vwap, "rsi14": snap.rsi14},
                        ),
                    )
        return snap

    @staticmethod
    def _ema(values: list[float], period: int) -> float | None:
        if not values:
            return None
        k = 2.0 / (period + 1)
        ema = values[0]
        for v in values[1:]:
            ema = v * k + ema * (1.0 - k)
        return ema

    @staticmethod
    def _rsi(values: list[float], period: int = 14) -> float | None:
        if len(values) < period + 1:
            return None
        gains = 0.0
        losses = 0.0
        for i in range(-period, 0):
            diff = values[i] - values[i - 1]
            if diff >= 0:
                gains += diff
            else:
                losses -= diff
        if losses == 0:
            return 100.0
        rs = (gains / period) / (losses / period)
        return 100.0 - (100.0 / (1.0 + rs))

    @classmethod
    def _macd(cls, values: list[float]) -> tuple[float | None, float | None, float | None]:
        if len(values) < 26:
            return None, None, None
        ema12 = cls._ema(values, 12)
        ema26 = cls._ema(values, 26)
        if ema12 is None or ema26 is None:
            return None, None, None
        macd = ema12 - ema26
        # Approximate signal using recent MACD series
        series = []
        for idx in range(max(26, len(values) - 18), len(values) + 1):
            e12 = cls._ema(values[:idx], 12)
            e26 = cls._ema(values[:idx], 26)
            if e12 is not None and e26 is not None:
                series.append(e12 - e26)
        sig = cls._ema(series, 9) if series else macd
        return macd, sig, (macd - sig) if sig is not None else 0.0

    @staticmethod
    def _atr(bars: list[UnifiedKline], period: int = 14) -> float | None:
        if len(bars) < 2:
            return None
        trs = []
        for i in range(max(1, len(bars) - period), len(bars)):
            cur, prev = bars[i], bars[i - 1]
            tr = max(cur.high - cur.low, abs(cur.high - prev.close), abs(cur.low - prev.close))
            trs.append(tr)
        return sum(trs) / len(trs) if trs else None

    @staticmethod
    def _bollinger_squeeze(values: list[float], period: int = 20) -> bool:
        if len(values) < period:
            return False
        window = values[-period:]
        mean = sum(window) / period
        if mean <= 0:
            return False
        std = math.sqrt(sum((v - mean) ** 2 for v in window) / period)
        bandwidth = (4.0 * std) / mean
        return bandwidth < 0.006
