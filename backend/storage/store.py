from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

try:
    import sqlite3  # type: ignore
except ImportError:
    sqlite3 = None  # type: ignore

from backend.core.models import (
    AlertEvent,
    MarketRuleProfile,
    MarketType,
    NotifierConfig,
    PositionItem,
    UnifiedKline,
    UnifiedTick,
    WatchRule,
)

from backend.storage.firestore_kv import FirestoreKVClient, create_firestore_kv_from_env

logger = logging.getLogger(__name__)

DEFAULT_WATCHLIST: list[MarketRuleProfile] = [
    MarketRuleProfile(
        symbol="CRYPTO:BTCUSDT",
        name="Bitcoin / USDT",
        market=MarketType.CRYPTO,
        currency="USDT",
        tick_size=0.1,
        large_order_threshold=250_000.0,
        sector="Crypto主流",
        aliases=["BTC", "比特币", "Bitcoin", "BTC ETF"],
    ),
    MarketRuleProfile(
        symbol="CRYPTO:ETHUSDT",
        name="Ethereum / USDT",
        market=MarketType.CRYPTO,
        currency="USDT",
        tick_size=0.01,
        large_order_threshold=150_000.0,
        sector="Crypto主流",
        aliases=["ETH", "以太坊", "Ethereum"],
    ),
    MarketRuleProfile(
        symbol="CN:600519",
        name="贵州茅台",
        market=MarketType.CN_STOCK,
        currency="CNY",
        tick_size=0.01,
        price_limit_pct=0.10,
        large_order_threshold=2_000_000.0,
        sector="白酒消费",
        aliases=["茅台", "600519", "白酒"],
    ),
    MarketRuleProfile(
        symbol="CN:300750",
        name="宁德时代",
        market=MarketType.CN_STOCK,
        currency="CNY",
        tick_size=0.01,
        price_limit_pct=0.20,
        large_order_threshold=2_500_000.0,
        sector="新能源锂电",
        aliases=["宁王", "宁德", "300750", "固态电池"],
    ),
    MarketRuleProfile(
        symbol="US:NVDA",
        name="NVIDIA Corp",
        market=MarketType.US_STOCK,
        currency="USD",
        tick_size=0.01,
        large_order_threshold=500_000.0,
        sector="AI算力半导体",
        aliases=["英伟达", "NVDA", "GPU", "算力", "Blackwell"],
    ),
    MarketRuleProfile(
        symbol="HK:00700",
        name="腾讯控股",
        market=MarketType.HK_STOCK,
        currency="HKD",
        tick_size=0.2,
        large_order_threshold=1_500_000.0,
        sector="港股互联网",
        aliases=["腾讯", "00700", "Tencent", "微信"],
    ),
    MarketRuleProfile(
        symbol="FUT:SHFE.rb2605",
        name="螺纹钢主连",
        market=MarketType.FUTURES,
        currency="CNY",
        tick_size=1.0,
        price_limit_pct=0.07,
        contract_multiplier=10.0,
        large_order_threshold=800_000.0,
        sector="黑色系商品",
        aliases=["螺纹钢", "黑色系", "钢铁"],
    ),
]


class TapeWatchStore:
    """SQLite + DuckDB storage with automatic pure-Python memory/JSON fallback for slim Cloud Run runtimes."""

    def __init__(self, sqlite_path: str = "data/tapewatch.db", duckdb_path: str = "data/tapewatch_ticks.duckdb") -> None:
        self.sqlite_path = sqlite_path
        self.duckdb_path = duckdb_path
        self._conn = None
        self._duck = None
        self._fs: FirestoreKVClient | None = create_firestore_kv_from_env()

        # Pure-Python fallback collections (backed by Firestore when FIRESTORE_PROJECT_ID is set)
        self._mem_watchlist: dict[str, MarketRuleProfile] = {}
        self._mem_positions: dict[str, PositionItem] = {}
        self._mem_rules: dict[str, WatchRule] = {}
        self._mem_alerts: list[AlertEvent] = []
        self._mem_notifier: NotifierConfig = NotifierConfig()

        if self._fs is not None:
            logger.info("Using Firestore persistence (%s/%s)", self._fs.project_id, self._fs.database_id)
            self._load_from_firestore()
        else:
            try:
                Path(sqlite_path).parent.mkdir(parents=True, exist_ok=True)
                if sqlite3 is not None:
                    self._conn = sqlite3.connect(sqlite_path, check_same_thread=False)
                    self._conn.row_factory = sqlite3.Row
                    self._init_sqlite()
                else:
                    logger.info("sqlite3 module unavailable; using in-memory store")
                    self._seed_defaults()
            except Exception as exc:
                logger.warning("SQLite init failed (%s); falling back to in-memory store", exc)
                self._conn = None
                self._seed_defaults()

        try:
            import duckdb  # type: ignore

            Path(duckdb_path).parent.mkdir(parents=True, exist_ok=True)
            self._duck = duckdb.connect(duckdb_path)
            self._init_duckdb()
        except Exception:
            self._duck = None

    def _load_from_firestore(self) -> None:
        if not self._fs:
            return
        wl = self._fs.get_json("watchlist")
        if isinstance(wl, list) and len(wl) > 0:
            for item in wl:
                p = MarketRuleProfile.model_validate(item)
                self._mem_watchlist[p.symbol] = p
        else:
            self._seed_defaults()
            self._sync_fs("watchlist")

        pos = self._fs.get_json("positions")
        if isinstance(pos, list):
            for item in pos:
                p = PositionItem.model_validate(item)
                self._mem_positions[p.id] = p

        rules = self._fs.get_json("rules")
        if isinstance(rules, list):
            for item in rules:
                r = WatchRule.model_validate(item)
                self._mem_rules[r.id] = r

        ncfg = self._fs.get_json("notifier_config")
        if isinstance(ncfg, dict):
            self._mem_notifier = NotifierConfig.model_validate(ncfg)

    def _sync_fs(self, key: str) -> None:
        if not self._fs:
            return
        if key == "watchlist":
            self._fs.set_json("watchlist", [p.model_dump() for p in self._mem_watchlist.values()])
        elif key == "positions":
            self._fs.set_json("positions", [p.model_dump() for p in self._mem_positions.values()])
        elif key == "rules":
            self._fs.set_json("rules", [r.model_dump() for r in self._mem_rules.values()])
        elif key == "notifier_config":
            self._fs.set_json("notifier_config", self._mem_notifier.model_dump())

    def _seed_defaults(self) -> None:
        if not self.list_watchlist():
            for item in DEFAULT_WATCHLIST:
                self.upsert_watchlist(item)

    def _init_sqlite(self) -> None:
        assert self._conn is not None
        cur = self._conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS watchlist (
                symbol TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS positions (
                id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rules (
                id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS alerts (
                id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                tier TEXT NOT NULL,
                timestamp REAL NOT NULL,
                payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(timestamp DESC);
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        self._conn.commit()
        self._seed_defaults()

    def _init_duckdb(self) -> None:
        if not self._duck:
            return
        self._duck.execute(
            """
            CREATE TABLE IF NOT EXISTS ticks (
                symbol VARCHAR,
                market VARCHAR,
                price DOUBLE,
                volume DOUBLE,
                turnover DOUBLE,
                side VARCHAR,
                timestamp DOUBLE
            );
            CREATE TABLE IF NOT EXISTS klines (
                symbol VARCHAR,
                interval VARCHAR,
                open_time BIGINT,
                open DOUBLE,
                high DOUBLE,
                low DOUBLE,
                close DOUBLE,
                volume DOUBLE,
                turnover DOUBLE
            );
            """
        )

    # --- Watchlist ---
    def list_watchlist(self) -> list[MarketRuleProfile]:
        if self._conn is None:
            return sorted(self._mem_watchlist.values(), key=lambda x: x.symbol)
        rows = self._conn.execute("SELECT payload FROM watchlist ORDER BY symbol").fetchall()
        return [MarketRuleProfile.model_validate_json(r["payload"]) for r in rows]

    def get_profile(self, symbol: str) -> MarketRuleProfile | None:
        if self._conn is None:
            return self._mem_watchlist.get(symbol)
        row = self._conn.execute("SELECT payload FROM watchlist WHERE symbol = ?", (symbol,)).fetchone()
        return MarketRuleProfile.model_validate_json(row["payload"]) if row else None

    def upsert_watchlist(self, profile: MarketRuleProfile) -> MarketRuleProfile:
        if self._conn is None:
            self._mem_watchlist[profile.symbol] = profile
            self._sync_fs("watchlist")
            return profile
        self._conn.execute(
            "INSERT OR REPLACE INTO watchlist (symbol, payload) VALUES (?, ?)",
            (profile.symbol, profile.model_dump_json()),
        )
        self._conn.commit()
        return profile

    def delete_watchlist(self, symbol: str) -> bool:
        if self._conn is None:
            ok = self._mem_watchlist.pop(symbol, None) is not None
            if ok:
                self._sync_fs("watchlist")
            return ok
        cur = self._conn.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol,))
        self._conn.commit()
        return cur.rowcount > 0

    # --- Positions ---
    def list_positions(self) -> list[PositionItem]:
        if self._conn is None:
            return sorted(self._mem_positions.values(), key=lambda x: x.symbol)
        rows = self._conn.execute("SELECT payload FROM positions ORDER BY symbol").fetchall()
        return [PositionItem.model_validate_json(r["payload"]) for r in rows]

    def upsert_position(self, pos: PositionItem) -> PositionItem:
        if self._conn is None:
            self._mem_positions[pos.id] = pos
            self._sync_fs("positions")
            return pos
        self._conn.execute(
            "INSERT OR REPLACE INTO positions (id, symbol, payload) VALUES (?, ?, ?)",
            (pos.id, pos.symbol, pos.model_dump_json()),
        )
        self._conn.commit()
        return pos

    def delete_position(self, pos_id: str) -> bool:
        if self._conn is None:
            ok = self._mem_positions.pop(pos_id, None) is not None
            if ok:
                self._sync_fs("positions")
            return ok
        cur = self._conn.execute("DELETE FROM positions WHERE id = ?", (pos_id,))
        self._conn.commit()
        return cur.rowcount > 0

    # --- Rules ---
    def list_rules(self) -> list[WatchRule]:
        if self._conn is None:
            return sorted(self._mem_rules.values(), key=lambda x: x.symbol)
        rows = self._conn.execute("SELECT payload FROM rules ORDER BY symbol").fetchall()
        return [WatchRule.model_validate_json(r["payload"]) for r in rows]

    def upsert_rule(self, rule: WatchRule) -> WatchRule:
        if self._conn is None:
            self._mem_rules[rule.id] = rule
            self._sync_fs("rules")
            return rule
        self._conn.execute(
            "INSERT OR REPLACE INTO rules (id, symbol, payload) VALUES (?, ?, ?)",
            (rule.id, rule.symbol, rule.model_dump_json()),
        )
        self._conn.commit()
        return rule

    def delete_rule(self, rule_id: str) -> bool:
        if self._conn is None:
            ok = self._mem_rules.pop(rule_id, None) is not None
            if ok:
                self._sync_fs("rules")
            return ok
        cur = self._conn.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
        self._conn.commit()
        return cur.rowcount > 0

    # --- Alerts ---
    def save_alert(self, alert: AlertEvent) -> None:
        if self._conn is None:
            self._mem_alerts.insert(0, alert)
            del self._mem_alerts[300:]
            return
        self._conn.execute(
            "INSERT OR REPLACE INTO alerts (id, symbol, tier, timestamp, payload) VALUES (?, ?, ?, ?, ?)",
            (alert.id, alert.symbol, alert.tier.value, alert.timestamp, alert.model_dump_json()),
        )
        self._conn.commit()

    def list_alerts(self, limit: int = 100, tier: str | None = None, symbol: str | None = None) -> list[AlertEvent]:
        if self._conn is None:
            res = self._mem_alerts
            if tier:
                res = [a for a in res if a.tier.value == tier]
            if symbol:
                res = [a for a in res if a.symbol == symbol]
            return res[:limit]
        clauses: list[str] = []
        params: list[Any] = []
        if tier:
            clauses.append("tier = ?")
            params.append(tier)
        if symbol:
            clauses.append("symbol = ?")
            params.append(symbol)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = self._conn.execute(
            f"SELECT payload FROM alerts {where} ORDER BY timestamp DESC LIMIT ?",
            params,
        ).fetchall()
        return [AlertEvent.model_validate_json(r["payload"]) for r in rows]

    # --- Notifier Config ---
    def get_notifier_config(self) -> NotifierConfig:
        if self._conn is None:
            return self._mem_notifier
        row = self._conn.execute("SELECT value FROM settings WHERE key = 'notifier_config'").fetchone()
        if not row:
            return NotifierConfig()
        return NotifierConfig.model_validate_json(row["value"])

    def save_notifier_config(self, cfg: NotifierConfig) -> NotifierConfig:
        if self._conn is None:
            self._mem_notifier = cfg
            self._sync_fs("notifier_config")
            return cfg
        self._conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES ('notifier_config', ?)",
            (cfg.model_dump_json(),),
        )
        self._conn.commit()
        return cfg

    # --- DuckDB Time-series ---
    def append_tick(self, tick: UnifiedTick) -> None:
        if not self._duck:
            return
        try:
            self._duck.execute(
                "INSERT INTO ticks VALUES (?, ?, ?, ?, ?, ?, ?)",
                [tick.symbol, tick.market.value, tick.price, tick.volume, tick.turnover, tick.side.value, tick.timestamp],
            )
        except Exception:
            pass

    def append_kline(self, kline: UnifiedKline) -> None:
        if not self._duck:
            return
        try:
            self._duck.execute(
                "INSERT INTO klines VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    kline.symbol,
                    kline.interval,
                    kline.open_time,
                    kline.open,
                    kline.high,
                    kline.low,
                    kline.close,
                    kline.volume,
                    kline.turnover,
                ],
            )
        except Exception:
            pass

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
        if self._duck is not None:
            self._duck.close()
