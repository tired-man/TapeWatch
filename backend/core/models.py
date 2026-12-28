from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class MarketType(str, Enum):
    CRYPTO = "CRYPTO"
    CN_STOCK = "CN_STOCK"
    US_STOCK = "US_STOCK"
    HK_STOCK = "HK_STOCK"
    FUTURES = "FUTURES"
    FOREX = "FOREX"


class TradingSessionState(str, Enum):
    PRE_MARKET = "PRE_MARKET"
    REGULAR = "REGULAR"
    BREAK = "BREAK"
    POST_MARKET = "POST_MARKET"
    CLOSED = "CLOSED"
    ALWAYS_ON = "ALWAYS_ON"


class TradeSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    NEUTRAL = "NEUTRAL"


class AlertTier(str, Enum):
    P0 = "P0"  # Critical: stop-loss breach, limit-up unseal, flash crash, major breaking news
    P1 = "P1"  # Important: key level breakout, large sweep, spoofing wall, high-impact news
    P2 = "P2"  # Info: RSI extremes, orderbook imbalance, routine watch signals


class MarketRuleProfile(BaseModel):
    symbol: str
    name: str
    market: MarketType
    currency: str = "USD"
    tick_size: float = 0.01
    price_limit_pct: float | None = None  # e.g., 0.10 / 0.20 for CN_STOCK
    contract_multiplier: float = 1.0
    large_order_threshold: float = 500_000.0  # In quote currency
    sector: str = ""
    aliases: list[str] = Field(default_factory=list)


class UnifiedTick(BaseModel):
    symbol: str
    market: MarketType
    price: float
    volume: float
    turnover: float
    side: TradeSide = TradeSide.NEUTRAL
    timestamp: float = Field(default_factory=time.time)
    prev_close: float | None = None
    open_interest: float | None = None
    oi_delta: float | None = None
    funding_rate: float | None = None
    is_simulated: bool = False


class OrderBookLevel(BaseModel):
    price: float
    volume: float
    order_count: int | None = None


class UnifiedOrderBook(BaseModel):
    symbol: str
    market: MarketType
    bids: list[OrderBookLevel] = Field(default_factory=list)
    asks: list[OrderBookLevel] = Field(default_factory=list)
    timestamp: float = Field(default_factory=time.time)
    limit_up_price: float | None = None
    limit_down_price: float | None = None

    @property
    def obi(self) -> float:
        """Top-5 Order Book Imbalance: (BidVol - AskVol) / (BidVol + AskVol)."""
        bid_vol = sum(lvl.volume for lvl in self.bids[:5])
        ask_vol = sum(lvl.volume for lvl in self.asks[:5])
        denom = bid_vol + ask_vol
        return (bid_vol - ask_vol) / denom if denom > 0 else 0.0


class UnifiedKline(BaseModel):
    symbol: str
    market: MarketType
    interval: Literal["1m", "5m", "15m", "1h", "1d", "1w", "1M", "1Y"] = "1m"
    open_time: int  # Unix seconds aligned to interval
    open: float
    high: float
    low: float
    close: float
    volume: float
    turnover: float
    vwap: float | None = None
    is_closed: bool = False


class TechnicalSnapshot(BaseModel):
    symbol: str
    market: MarketType
    timestamp: float = Field(default_factory=time.time)
    price: float
    vwap: float | None = None
    vwap_upper: float | None = None
    vwap_lower: float | None = None
    ema9: float | None = None
    ema21: float | None = None
    ema60: float | None = None
    rsi14: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None
    atr14: float | None = None
    rvol: float = 1.0
    bollinger_squeeze: bool = False


class UnifiedNews(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    source: str
    title: str
    content: str = ""
    url: str = ""
    timestamp: float = Field(default_factory=time.time)
    symbols: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    sentiment_score: int | None = None  # -5 to +5
    ai_summary: str | None = None
    impact_horizon: str | None = None


class AIAttributionResult(BaseModel):
    driver_category: str = "PURE_ORDERFLOW"
    attribution_summary: str
    confluence_level: str = "MODERATE"
    sentiment_score: int = 0
    fakeout_probability: float = 0.3
    supporting: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    model_used: str = "rule-fallback"


class AlertEvent(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    symbol: str
    market: MarketType
    tier: AlertTier
    rule_type: str  # LARGE_SWEEP, ICEBERG_ORDER, BOOK_WALL_SPOOF, LIMIT_SEAL_CHANGE, RAPID_MOVE, etc.
    direction: Literal["BULLISH", "BEARISH", "NEUTRAL"] = "NEUTRAL"
    title: str
    message: str
    price: float
    timestamp: float = Field(default_factory=time.time)
    snapshot: dict[str, Any] = Field(default_factory=dict)
    ai_attribution: AIAttributionResult | None = None
    merged_count: int = 1


class PositionItem(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    symbol: str
    market: MarketType
    direction: Literal["LONG", "SHORT"] = "LONG"
    avg_price: float
    quantity: float
    leverage: float = 1.0
    stop_loss: float | None = None
    take_profit: float | None = None
    trailing_atr_mult: float | None = None
    highest_price: float | None = None
    lowest_price: float | None = None
    notes: str = ""


class PositionStatus(BaseModel):
    position: PositionItem
    current_price: float
    unrealized_pnl: float
    unrealized_pnl_pct: float
    distance_to_stop_pct: float | None = None
    risk_status: str = "SAFE"


class WatchRule(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    symbol: str
    market: MarketType
    rule_type: Literal["PRICE_ABOVE", "PRICE_BELOW", "LARGE_ORDER", "RVOL_SPIKE", "NEWS_KEYWORD"]
    threshold: float | None = None
    keyword: str | None = None
    tier: AlertTier = AlertTier.P1
    enabled: bool = True
    note: str = ""


class NotifierConfig(BaseModel):
    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    feishu_enabled: bool = False
    feishu_webhook_url: str = ""
    dingtalk_enabled: bool = False
    dingtalk_webhook_url: str = ""
    bark_enabled: bool = False
    bark_url: str = ""
    min_tier: AlertTier = AlertTier.P1
