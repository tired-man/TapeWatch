from __future__ import annotations

from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from backend.core.models import MarketType, TradingSessionState

TZ_SHANGHAI = ZoneInfo("Asia/Shanghai")
TZ_NEW_YORK = ZoneInfo("America/New_York")
TZ_HONG_KONG = ZoneInfo("Asia/Hong_Kong")


class TradingSessionManager:
    """Determines current market trading session state based on UTC timestamp."""

    @classmethod
    def get_session(
        cls,
        market: MarketType,
        now_utc: datetime | None = None,
    ) -> TradingSessionState:
        now = now_utc or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

        if market == MarketType.CRYPTO:
            return TradingSessionState.ALWAYS_ON

        if market == MarketType.FOREX:
            # Forex runs 24/5: Sun 17:00 NY to Fri 17:00 NY
            ny = now.astimezone(TZ_NEW_YORK)
            wd = ny.weekday()  # Mon=0 .. Sun=6
            t = ny.time()
            if wd == 5:  # Saturday
                return TradingSessionState.CLOSED
            if wd == 6 and t < time(17, 0):
                return TradingSessionState.CLOSED
            if wd == 4 and t >= time(17, 0):
                return TradingSessionState.CLOSED
            return TradingSessionState.REGULAR

        if market == MarketType.CN_STOCK:
            cn = now.astimezone(TZ_SHANGHAI)
            if cn.weekday() >= 5:
                return TradingSessionState.CLOSED
            t = cn.time()
            if time(9, 15) <= t < time(9, 30):
                return TradingSessionState.PRE_MARKET
            if time(9, 30) <= t < time(11, 30) or time(13, 0) <= t < time(15, 0):
                return TradingSessionState.REGULAR
            if time(11, 30) <= t < time(13, 0):
                return TradingSessionState.BREAK
            return TradingSessionState.CLOSED

        if market == MarketType.HK_STOCK:
            hk = now.astimezone(TZ_HONG_KONG)
            if hk.weekday() >= 5:
                return TradingSessionState.CLOSED
            t = hk.time()
            if time(9, 0) <= t < time(9, 30):
                return TradingSessionState.PRE_MARKET
            if time(9, 30) <= t < time(12, 0) or time(13, 0) <= t < time(16, 0):
                return TradingSessionState.REGULAR
            if time(12, 0) <= t < time(13, 0):
                return TradingSessionState.BREAK
            if time(16, 0) <= t < time(16, 10):
                return TradingSessionState.POST_MARKET
            return TradingSessionState.CLOSED

        if market == MarketType.US_STOCK:
            ny = now.astimezone(TZ_NEW_YORK)
            if ny.weekday() >= 5:
                return TradingSessionState.CLOSED
            t = ny.time()
            if time(4, 0) <= t < time(9, 30):
                return TradingSessionState.PRE_MARKET
            if time(9, 30) <= t < time(16, 0):
                return TradingSessionState.REGULAR
            if time(16, 0) <= t < time(20, 0):
                return TradingSessionState.POST_MARKET
            return TradingSessionState.CLOSED

        if market == MarketType.FUTURES:
            # China commodity futures: Day 09:00-10:15, 10:30-11:30, 13:30-15:00; Night 21:00-23:00
            cn = now.astimezone(TZ_SHANGHAI)
            if cn.weekday() >= 5:
                return TradingSessionState.CLOSED
            t = cn.time()
            if time(8, 55) <= t < time(9, 0) or time(20, 55) <= t < time(21, 0):
                return TradingSessionState.PRE_MARKET
            if (
                time(9, 0) <= t < time(10, 15)
                or time(10, 30) <= t < time(11, 30)
                or time(13, 30) <= t < time(15, 0)
            ):
                return TradingSessionState.REGULAR
            if time(10, 15) <= t < time(10, 30) or time(11, 30) <= t < time(13, 30):
                return TradingSessionState.BREAK
            if time(21, 0) <= t < time(23, 0):
                return TradingSessionState.POST_MARKET
            return TradingSessionState.CLOSED

        return TradingSessionState.CLOSED

    @classmethod
    def get_all_sessions(cls, now_utc: datetime | None = None) -> dict[str, str]:
        return {m.value: cls.get_session(m, now_utc).value for m in MarketType}
