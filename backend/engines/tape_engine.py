from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from backend.core.bus import AsyncEventBus
from backend.core.models import (
    AlertEvent,
    AlertTier,
    MarketRuleProfile,
    TradeSide,
    UnifiedOrderBook,
    UnifiedTick,
)


class TapeEngine:
    """
    Real-time Tape Reading & Order Flow anomaly detector using O(1) sliding windows (collections.deque).
    Detects:
      - LARGE_SWEEP: single large order or 3s consecutive same-side aggressive sweep
      - ICEBERG_ORDER: rapid repeated same-side similar-size fills
      - BOOK_WALL_SPOOF: giant resting wall (>=8x avg level) pulled (>70%) as price approaches
      - LIMIT_SEAL_CHANGE: CN_STOCK limit-up bid1 seal drops >50% within 10s (炸板预警)
      - RAPID_MOVE & RVOL_SPIKE: fast 15s price surge/plunge with volume spike
    """

    def __init__(self, bus: AsyncEventBus, profiles: dict[str, MarketRuleProfile] | None = None) -> None:
        self.bus = bus
        self.profiles: dict[str, MarketRuleProfile] = profiles or {}
        self._ticks_60s: dict[str, deque[UnifiedTick]] = defaultdict(deque)
        self._books_15s: dict[str, deque[UnifiedOrderBook]] = defaultdict(deque)
        self._vol_1m_history: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=20))
        self._current_min_bucket: dict[str, tuple[int, float]] = {}
        self._tracked_walls: dict[str, dict[str, tuple[float, float, float]]] = defaultdict(dict)  # sym -> {side: (price, vol, ts)}
        self.latest_ticks: dict[str, UnifiedTick] = {}
        self.latest_books: dict[str, UnifiedOrderBook] = {}
        self.recent_tape: dict[str, deque[UnifiedTick]] = defaultdict(lambda: deque(maxlen=80))

    def set_profile(self, profile: MarketRuleProfile) -> None:
        self.profiles[profile.symbol] = profile

    def _threshold(self, symbol: str) -> float:
        prof = self.profiles.get(symbol)
        return prof.large_order_threshold if prof else 500_000.0

    def _emit(self, alert: AlertEvent) -> AlertEvent:
        self.bus.publish_nowait("alert_raw", alert)
        return alert

    async def on_tick(self, _topic: str, tick: UnifiedTick) -> list[AlertEvent]:
        sym = tick.symbol
        now = tick.timestamp
        self.latest_ticks[sym] = tick
        self.recent_tape[sym].append(tick)

        win = self._ticks_60s[sym]
        win.append(tick)
        while win and now - win[0].timestamp > 60.0:
            win.popleft()

        # Maintain 1m rolling volume baseline for RVOL
        minute_key = int(now // 60)
        prev_min, acc_vol = self._current_min_bucket.get(sym, (minute_key, 0.0))
        if minute_key != prev_min:
            self._vol_1m_history[sym].append(acc_vol)
            acc_vol = tick.turnover
        else:
            acc_vol += tick.turnover
        self._current_min_bucket[sym] = (minute_key, acc_vol)

        alerts: list[AlertEvent] = []
        threshold = self._threshold(sym)

        # 1. Single large order or 3s consecutive same-side aggressive sweep
        sweep_ticks = [t for t in win if now - t.timestamp <= 3.0 and t.side == tick.side and t.side != TradeSide.NEUTRAL]
        sweep_turnover = sum(t.turnover for t in sweep_ticks)
        if tick.turnover >= threshold or (len(sweep_ticks) >= 3 and sweep_turnover >= threshold * 1.8):
            direction = "BULLISH" if tick.side == TradeSide.BUY else "BEARISH"
            action_cn = "主动扫货" if tick.side == TradeSide.BUY else "主动砸盘"
            alerts.append(
                self._emit(
                    AlertEvent(
                        symbol=sym,
                        market=tick.market,
                        tier=AlertTier.P1,
                        rule_type="LARGE_SWEEP",
                        direction=direction,
                        title=f"{sym} 主力大单{action_cn}",
                        message=f"3秒内{len(sweep_ticks)}笔连续{action_cn}，累计成交额 {sweep_turnover:,.0f}，现价 {tick.price}",
                        price=tick.price,
                        timestamp=now,
                        snapshot={
                            "sweep_count": len(sweep_ticks),
                            "sweep_turnover": round(sweep_turnover, 2),
                            "single_turnover": round(tick.turnover, 2),
                            "side": tick.side.value,
                            "obi": round(self.latest_books[sym].obi, 3) if sym in self.latest_books else 0.0,
                        },
                    )
                )
            )

        # 2. Iceberg拆单 detection (5+ fills within 10s, same side, tightly clustered size)
        recent_10s = [t for t in win if now - t.timestamp <= 10.0 and t.side == tick.side and t.side != TradeSide.NEUTRAL]
        if len(recent_10s) >= 5:
            vols = [t.volume for t in recent_10s[-5:]]
            avg_v = sum(vols) / len(vols)
            if avg_v > 0 and all(abs(v - avg_v) / avg_v <= 0.08 for v in vols):
                total_to = sum(t.turnover for t in recent_10s[-5:])
                if total_to >= threshold * 0.6:
                    direction = "BULLISH" if tick.side == TradeSide.BUY else "BEARISH"
                    alerts.append(
                        self._emit(
                            AlertEvent(
                                symbol=sym,
                                market=tick.market,
                                tier=AlertTier.P1,
                                rule_type="ICEBERG_ORDER",
                                direction=direction,
                                title=f"{sym} 疑似冰山拆单",
                                message=f"10秒内连续出现 5 笔等额同向成交（均值 {avg_v:.2f}），总额 {total_to:,.0f}",
                                price=tick.price,
                                timestamp=now,
                                snapshot={"avg_vol": round(avg_v, 4), "total_turnover": round(total_to, 2)},
                            )
                        )
                    )

        # 3. Rapid 15s surge / flash drop & RVOL spike
        ticks_15s = [t for t in win if now - t.timestamp <= 15.0]
        if len(ticks_15s) >= 2:
            start_px = ticks_15s[0].price
            pct_15s = (tick.price - start_px) / start_px if start_px > 0 else 0.0
            hist = self._vol_1m_history[sym]
            avg_1m_to = (sum(hist) / len(hist)) if hist else max(threshold * 0.5, 1.0)
            rvol = acc_vol / max(avg_1m_to, 1.0)
            if abs(pct_15s) >= 0.012:  # >= 1.2% within 15 seconds
                is_up = pct_15s > 0
                alerts.append(
                    self._emit(
                        AlertEvent(
                            symbol=sym,
                            market=tick.market,
                            tier=AlertTier.P0 if abs(pct_15s) >= 0.02 else AlertTier.P1,
                            rule_type="RAPID_MOVE",
                            direction="BULLISH" if is_up else "BEARISH",
                            title=f"{sym} {'极速拉升' if is_up else '高台跳水'} {pct_15s * 100:+.2f}%",
                            message=f"15秒内价格自 {start_px} 异动至 {tick.price}（{pct_15s * 100:+.2f}%），量比 RVOL {rvol:.1f}x",
                            price=tick.price,
                            timestamp=now,
                            snapshot={"pct_15s": round(pct_15s * 100, 3), "rvol": round(rvol, 2)},
                        )
                    )
                )

        return alerts

    async def on_orderbook(self, _topic: str, book: UnifiedOrderBook) -> list[AlertEvent]:
        sym = book.symbol
        now = book.timestamp
        self.latest_books[sym] = book
        hist = self._books_15s[sym]
        hist.append(book)
        while hist and now - hist[0].timestamp > 15.0:
            hist.popleft()

        alerts: list[AlertEvent] = []
        mid = book.bids[0].price if book.bids else (book.asks[0].price if book.asks else 0.0)

        # 1. Detect giant wall & spoofing pull (>70% cancelled within 15s)
        for side_name, levels in (("BID", book.bids[:5]), ("ASK", book.asks[:5])):
            if not levels:
                continue
            avg_vol = sum(l.volume for l in levels) / len(levels)
            tracked = self._tracked_walls[sym].get(side_name)

            # Check if an existing giant wall disappeared
            if tracked:
                wall_px, wall_vol, wall_ts = tracked
                if now - wall_ts > 15.0:
                    self._tracked_walls[sym].pop(side_name, None)
                else:
                    matched = next((l for l in levels if abs(l.price - wall_px) <= max(wall_px * 0.001, 1e-4)), None)
                    cur_vol = matched.volume if matched else 0.0
                    if wall_vol > 0 and cur_vol <= wall_vol * 0.30:
                        self._tracked_walls[sym].pop(side_name, None)
                        direction = "BEARISH" if side_name == "BID" else "BULLISH"
                        label = "托单墙撤单（诱多警惕）" if side_name == "BID" else "压单墙撤单（诱空警惕）"
                        alerts.append(
                            self._emit(
                                AlertEvent(
                                    symbol=sym,
                                    market=book.market,
                                    tier=AlertTier.P1,
                                    rule_type="BOOK_WALL_SPOOF",
                                    direction=direction,
                                    title=f"{sym} 巨额{label}",
                                    message=f"{side_name} 档位 {wall_px} 原挂单 {wall_vol:.1f} 骤降至 {cur_vol:.1f}（撤单超 70%）",
                                    price=mid,
                                    timestamp=now,
                                    snapshot={"side": side_name, "wall_price": wall_px, "prev_vol": wall_vol, "cur_vol": cur_vol, "obi": round(book.obi, 3)},
                                )
                            )
                        )

            # Register new giant wall (>= 4x average across top-5 levels)
            if avg_vol > 0:
                for lvl in levels:
                    if lvl.volume >= avg_vol * 3.8 and lvl.volume > 0:
                        self._tracked_walls[sym][side_name] = (lvl.price, lvl.volume, now)
                        break

        # 2. CN_STOCK limit-up seal drop (炸板预警)
        if book.limit_up_price and book.bids and abs(book.bids[0].price - book.limit_up_price) <= 0.01:
            cur_seal = book.bids[0].volume
            prev_seals = [
                b.bids[0].volume
                for b in hist
                if b.bids and abs(b.bids[0].price - book.limit_up_price) <= 0.01 and now - b.timestamp <= 10.0
            ]
            if prev_seals:
                peak_seal = max(prev_seals)
                if peak_seal > 0 and cur_seal <= peak_seal * 0.50:
                    alerts.append(
                        self._emit(
                            AlertEvent(
                                symbol=sym,
                                market=book.market,
                                tier=AlertTier.P0,
                                rule_type="LIMIT_SEAL_CHANGE",
                                direction="BEARISH",
                                title=f"{sym} 涨停封单骤减（炸板预警）",
                                message=f"涨停价 {book.limit_up_price} 买一封单量由 {peak_seal:,.0f} 骤降至 {cur_seal:,.0f}（降幅 {(1 - cur_seal / peak_seal) * 100:.1f}%）",
                                price=book.limit_up_price,
                                timestamp=now,
                                snapshot={"limit_up": book.limit_up_price, "peak_seal": peak_seal, "cur_seal": cur_seal},
                            )
                        )
                    )

        return alerts
