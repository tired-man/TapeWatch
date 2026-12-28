export type MarketType = "CRYPTO" | "CN_STOCK" | "US_STOCK" | "HK_STOCK" | "FUTURES" | "FOREX";
export type AlertTier = "P0" | "P1" | "P2";
export type ColorScheme = "CN" | "GLOBAL"; // CN: Red-up/Green-down; GLOBAL: Green-up/Red-down

export interface MarketRuleProfile {
  symbol: string;
  name: string;
  market: MarketType;
  currency: string;
  tick_size: number;
  price_limit_pct?: number | null;
  contract_multiplier: number;
  large_order_threshold: number;
  sector: string;
  aliases: string[];
}

export interface UnifiedTick {
  symbol: string;
  market: MarketType;
  price: number;
  volume: number;
  turnover: number;
  side: "BUY" | "SELL" | "NEUTRAL";
  timestamp: number;
  prev_close?: number | null;
  open_interest?: number | null;
  oi_delta?: number | null;
  funding_rate?: number | null;
}

export interface OrderBookLevel {
  price: number;
  volume: number;
  order_count?: number | null;
}

export interface UnifiedOrderBook {
  symbol: string;
  market: MarketType;
  bids: OrderBookLevel[];
  asks: OrderBookLevel[];
  timestamp: number;
  obi: number;
  limit_up_price?: number | null;
  limit_down_price?: number | null;
}

export interface TechnicalSnapshot {
  symbol: string;
  market: MarketType;
  timestamp: number;
  price: number;
  vwap?: number | null;
  vwap_upper?: number | null;
  vwap_lower?: number | null;
  ema9?: number | null;
  ema21?: number | null;
  rsi14?: number | null;
  macd?: number | null;
  atr14?: number | null;
  rvol: number;
  bollinger_squeeze: boolean;
}

export interface UnifiedKline {
  symbol: string;
  interval: string;
  open_time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  turnover: number;
  vwap?: number | null;
}

export interface AIAttributionResult {
  driver_category: string;
  attribution_summary: string;
  confluence_level: string;
  sentiment_score: number;
  fakeout_probability: number;
  supporting: string[];
  risks: string[];
  model_used: string;
}

export interface AlertEvent {
  id: string;
  symbol: string;
  market: MarketType;
  tier: AlertTier;
  rule_type: string;
  direction: "BULLISH" | "BEARISH" | "NEUTRAL";
  title: string;
  message: string;
  price: number;
  timestamp: number;
  snapshot: Record<string, unknown>;
  ai_attribution?: AIAttributionResult | null;
  merged_count: number;
}

export interface UnifiedNews {
  id: string;
  source: string;
  title: string;
  content: string;
  timestamp: number;
  symbols: string[];
  tags: string[];
  sentiment_score?: number | null;
  ai_summary?: string | null;
  impact_horizon?: string | null;
}

export interface WatchlistEntry {
  profile: MarketRuleProfile;
  session: string;
  tick: UnifiedTick | null;
  obi: number;
  tech: TechnicalSnapshot | null;
}

export interface PositionItem {
  id: string;
  symbol: string;
  market: MarketType;
  direction: "LONG" | "SHORT";
  avg_price: number;
  quantity: number;
  leverage: number;
  stop_loss?: number | null;
  take_profit?: number | null;
  trailing_atr_mult?: number | null;
  notes: string;
}

export interface PositionStatus {
  position: PositionItem;
  current_price: number;
  unrealized_pnl: number;
  unrealized_pnl_pct: number;
  distance_to_stop_pct?: number | null;
  risk_status: string;
}

export interface PortfolioSummary {
  timestamp: number;
  total_unrealized_pnl: number;
  positions_count: number;
  breach_count: number;
  items: PositionStatus[];
}

export interface WatchRule {
  id: string;
  symbol: string;
  market: MarketType;
  rule_type: "PRICE_ABOVE" | "PRICE_BELOW" | "LARGE_ORDER" | "RVOL_SPIKE" | "NEWS_KEYWORD";
  threshold?: number | null;
  keyword?: string | null;
  tier: AlertTier;
  enabled: boolean;
  note: string;
}

export interface NotifierConfig {
  telegram_enabled: boolean;
  telegram_bot_token: string;
  telegram_chat_id: string;
  feishu_enabled: boolean;
  feishu_webhook_url: string;
  dingtalk_enabled: boolean;
  dingtalk_webhook_url: string;
  bark_enabled: boolean;
  bark_url: string;
  min_tier: AlertTier;
}

