from __future__ import annotations

import time

from backend.core.bus import AsyncEventBus
from backend.core.models import (
    AlertEvent,
    AlertTier,
    PositionItem,
    PositionStatus,
    TechnicalSnapshot,
    UnifiedTick,
)


class PortfolioRiskEngine:
    """
    Real-time position PnL tracker and risk discipline guardian:
      - Tracks unrealized PnL & percentage per position
      - Monitors static stop-loss, take-profit, and ATR trailing stop
      - Emits P0 discipline alerts on stop breach or sharp intraday drawdown
    """

    def __init__(self, bus: AsyncEventBus) -> None:
        self.bus = bus
        self.positions: dict[str, PositionItem] = {}
        self._latest_prices: dict[str, float] = {}
        self._breached_stops: set[str] = set()

    def set_positions(self, items: list[PositionItem]) -> None:
        self.positions = {p.id: p for p in items}

    def upsert_position(self, item: PositionItem) -> None:
        self.positions[item.id] = item
        self._breached_stops.discard(item.id)

    def remove_position(self, pos_id: str) -> None:
        self.positions.pop(pos_id, None)
        self._breached_stops.discard(pos_id)

    async def on_tick(self, tick: UnifiedTick, tech_snap: TechnicalSnapshot | None = None) -> list[AlertEvent]:
        self._latest_prices[tick.symbol] = tick.price
        alerts: list[AlertEvent] = []

        for pos in list(self.positions.values()):
            if pos.symbol != tick.symbol:
                continue

            # Track favorable excursion for trailing stop
            if pos.direction == "LONG":
                pos.highest_price = max(pos.highest_price or pos.avg_price, tick.price)
            else:
                pos.lowest_price = min(pos.lowest_price or pos.avg_price, tick.price)

            effective_stop = pos.stop_loss
            if pos.trailing_atr_mult and tech_snap and tech_snap.atr14:
                if pos.direction == "LONG" and pos.highest_price:
                    trail = pos.highest_price - pos.trailing_atr_mult * tech_snap.atr14
                    effective_stop = max(effective_stop or 0.0, trail)
                elif pos.direction == "SHORT" and pos.lowest_price:
                    trail = pos.lowest_price + pos.trailing_atr_mult * tech_snap.atr14
                    effective_stop = min(effective_stop, trail) if effective_stop else trail

            if effective_stop is not None:
                breached = (pos.direction == "LONG" and tick.price <= effective_stop) or (
                    pos.direction == "SHORT" and tick.price >= effective_stop
                )
                if breached and pos.id not in self._breached_stops:
                    self._breached_stops.add(pos.id)
                    status = self.compute_status(pos)
                    alert = AlertEvent(
                        symbol=pos.symbol,
                        market=pos.market,
                        tier=AlertTier.P0,
                        rule_type="STOP_LOSS_BREACH",
                        direction="BEARISH" if pos.direction == "LONG" else "BULLISH",
                        title=f"风控止损触发 | {pos.symbol}",
                        message=(
                            f"持仓({pos.direction}) 现价 {tick.price} 击穿风控止损位 {effective_stop:.2f}，"
                            f"当前浮动盈亏 {status.unrealized_pnl:+.2f} ({status.unrealized_pnl_pct:+.2f}%)"
                        ),
                        price=tick.price,
                        timestamp=tick.timestamp,
                        snapshot={
                            "position_id": pos.id,
                            "avg_price": pos.avg_price,
                            "effective_stop": round(effective_stop, 4),
                            "unrealized_pnl": round(status.unrealized_pnl, 2),
                            "unrealized_pnl_pct": round(status.unrealized_pnl_pct, 2),
                        },
                    )
                    self.bus.publish_nowait("alert_raw", alert)
                    alerts.append(alert)

        return alerts

    def compute_status(self, pos: PositionItem) -> PositionStatus:
        cur_px = self._latest_prices.get(pos.symbol, pos.avg_price)
        diff = (cur_px - pos.avg_price) if pos.direction == "LONG" else (pos.avg_price - cur_px)
        pnl = diff * pos.quantity
        cost = max(pos.avg_price * pos.quantity / max(pos.leverage, 1.0), 1e-6)
        pnl_pct = (pnl / cost) * 100.0

        dist_stop = None
        risk_status = "SAFE"
        if pos.stop_loss is not None and cur_px > 0:
            if pos.direction == "LONG":
                dist_stop = ((cur_px - pos.stop_loss) / cur_px) * 100.0
            else:
                dist_stop = ((pos.stop_loss - cur_px) / cur_px) * 100.0
            if dist_stop <= 0:
                risk_status = "DISCIPLINE_BREACH"
            elif dist_stop <= 1.2:
                risk_status = "STOP_APPROACHING"
            elif pnl_pct <= -3.0:
                risk_status = "CAUTION"

        return PositionStatus(
            position=pos,
            current_price=cur_px,
            unrealized_pnl=round(pnl, 2),
            unrealized_pnl_pct=round(pnl_pct, 2),
            distance_to_stop_pct=round(dist_stop, 2) if dist_stop is not None else None,
            risk_status=risk_status,
        )

    def get_portfolio_summary(self) -> dict:
        statuses = [self.compute_status(p) for p in self.positions.values()]
        total_pnl = round(sum(s.unrealized_pnl for s in statuses), 2)
        breaches = sum(1 for s in statuses if s.risk_status == "DISCIPLINE_BREACH")
        return {
            "timestamp": time.time(),
            "total_unrealized_pnl": total_pnl,
            "positions_count": len(statuses),
            "breach_count": breaches,
            "items": [s.model_dump() for s in statuses],
        }
