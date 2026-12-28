from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.adapters.base import BaseMarketAdapter
from backend.adapters.crypto_binance import BinanceCryptoAdapter
from backend.adapters.lhb_service import LHBService
from backend.adapters.multi_market_quote import MultiMarketQuoteAdapter
from backend.adapters.news_feed import FlashNewsAdapter
from backend.adapters.replay_mock import MockMarketSimulator, TapeRecorder
from backend.core.bus import AsyncEventBus
from backend.core.config import settings
from backend.core.models import (
    AlertEvent,
    AlertTier,
    MarketRuleProfile,
    MarketType,
    NotifierConfig,
    PositionItem,
    UnifiedNews,
    UnifiedOrderBook,
    UnifiedTick,
    WatchRule,
)
from backend.core.sessions import TradingSessionManager
from backend.engines.ai_attribution import AIAttributionEngine
from backend.engines.pattern_engine import PatternDetector
from backend.engines.portfolio_risk import PortfolioRiskEngine
from backend.engines.tape_engine import TapeEngine
from backend.engines.technical_engine import TechnicalEngine
from backend.notifiers.alert_hub import AlertHub
from backend.storage.store import TapeWatchStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("tapewatch")


class ConnectionManager:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        if not self._clients:
            return
        payload = json.dumps(message, ensure_ascii=False)
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)


class TapeWatchRuntime:
    def __init__(self) -> None:
        settings.ensure_data_dirs()
        self.bus = AsyncEventBus()
        self.store = TapeWatchStore(settings.tapewatch_db_path, settings.tapewatch_duckdb_path)
        self.ws_manager = ConnectionManager()
        self.recorder = TapeRecorder()

        profiles = self.store.list_watchlist()
        self.profiles_map: dict[str, MarketRuleProfile] = {p.symbol: p for p in profiles}

        # Seed default demo positions if empty so portfolio risk panel is immediately populated
        if not self.store.list_positions():
            self.store.upsert_position(
                PositionItem(
                    id="demo-btc-long",
                    symbol="CRYPTO:BTCUSDT",
                    market=MarketType.CRYPTO,
                    direction="LONG",
                    avg_price=48_200.0,
                    quantity=0.5,
                    leverage=3.0,
                    stop_loss=46_800.0,
                    take_profit=52_000.0,
                    trailing_atr_mult=2.5,
                    notes="趋势突破底仓（示范持仓，可自由删除或新增）",
                )
            )
            self.store.upsert_position(
                PositionItem(
                    id="demo-nvda-long",
                    symbol="US:NVDA",
                    market=MarketType.US_STOCK,
                    direction="LONG",
                    avg_price=140.5,
                    quantity=100,
                    leverage=1.0,
                    stop_loss=135.0,
                    take_profit=155.0,
                    notes="AI算力业绩预期（示范持仓，可自由删除或新增）",
                )
            )

        self.tape_engine = TapeEngine(self.bus, self.profiles_map)
        self.tech_engine = TechnicalEngine(self.bus)
        self.tech_engine.set_rules(self.store.list_rules())
        self.ai_engine = AIAttributionEngine(self.bus, self.profiles_map)
        self.portfolio_engine = PortfolioRiskEngine(self.bus)
        self.portfolio_engine.set_positions(self.store.list_positions())
        self.alert_hub = AlertHub(self.bus, self.store, self.ai_engine, self.tech_engine)

        self.adapters: list[BaseMarketAdapter] = []
        self.live_adapter: MultiMarketQuoteAdapter | None = None
        # Always keep simulator instance available for on-demand scenario demo triggers
        self.simulator: MockMarketSimulator | None = MockMarketSimulator(self.bus, profiles)
        if settings.enable_mock_simulator:
            self.adapters.append(self.simulator)
        if settings.enable_binance_ws:
            binance = BinanceCryptoAdapter(self.bus)
            binance.subscribe([p.symbol for p in profiles if p.market == MarketType.CRYPTO])
            self.adapters.append(binance)
        if settings.enable_multi_market_poll:
            self.live_adapter = MultiMarketQuoteAdapter(
                self.bus,
                poll_interval=2.0,
                on_name_resolved=self._on_name_resolved,
            )
            self.live_adapter.subscribe([p.symbol for p in profiles])
            self.adapters.append(self.live_adapter)
            self.adapters.append(FlashNewsAdapter(self.bus, poll_interval=25.0))

        # Wire event bus subscriptions
        self.bus.subscribe("tick", self._handle_tick)
        self.bus.subscribe("orderbook", self._handle_orderbook)
        self.bus.subscribe("news", self._handle_news)
        self.bus.subscribe("alert_raw", self.alert_hub.on_raw_alert)
        self.bus.subscribe("alert", self._handle_alert)

    def _on_name_resolved(self, symbol: str, real_name: str) -> None:
        prof = self.profiles_map.get(symbol)
        if not prof or not real_name:
            return
        raw_code = symbol.split(":", 1)[-1]
        if prof.name in (symbol, raw_code) and prof.name != real_name:
            prof.name = real_name
            self.store.upsert_watchlist(prof)

    async def _handle_tick(self, topic: str, tick: UnifiedTick) -> None:
        if self.simulator:
            self.simulator._prices[tick.symbol] = tick.price
            if tick.prev_close:
                self.simulator._prev_closes[tick.symbol] = tick.prev_close
        self.recorder.record(topic, tick)
        await self.tape_engine.on_tick(topic, tick)
        tech_snap = await self.tech_engine.on_tick(topic, tick)
        await self.portfolio_engine.on_tick(tick, tech_snap)
        self.store.append_tick(tick)
        await self.ws_manager.broadcast(
            {
                "type": "tick",
                "data": tick.model_dump(),
                "tech": tech_snap.model_dump(),
            }
        )

    async def _handle_orderbook(self, topic: str, book: UnifiedOrderBook) -> None:
        self.recorder.record(topic, book)
        await self.tape_engine.on_orderbook(topic, book)
        await self.ws_manager.broadcast(
            {
                "type": "orderbook",
                "data": {**book.model_dump(), "obi": round(book.obi, 4)},
            }
        )

    async def _handle_news(self, topic: str, news: UnifiedNews) -> None:
        enriched = await self.ai_engine.on_news(topic, news)
        await self.ws_manager.broadcast({"type": "news", "data": enriched.model_dump()})

    async def _handle_alert(self, _topic: str, alert: AlertEvent) -> None:
        await self.ws_manager.broadcast({"type": "alert", "data": alert.model_dump()})

    async def _pattern_scan_loop(self) -> None:
        """Periodically scans all watchlist symbols on 15m and 1d bars and emits alerts for fresh patterns."""
        emitted: set[tuple[str, str, int, str]] = set()
        await asyncio.sleep(5.0)
        while True:
            try:
                if self.live_adapter:
                    for sym, prof in list(self.profiles_map.items()):
                        for iv in ("15m", "1d"):
                            bars = await self.live_adapter.fetch_historical_klines(sym, interval=iv, limit=80)
                            if len(bars) < 10:
                                continue
                            latest_bar_time = bars[-1].open_time
                            prev_bar_time = bars[-2].open_time
                            sigs = PatternDetector.scan(sym, prof.market, iv, bars, lookback=3)
                            for s in sigs:
                                if s.open_time not in (latest_bar_time, prev_bar_time):
                                    continue
                                key = (sym, iv, s.open_time, s.pattern_code)
                                if key in emitted:
                                    continue
                                emitted.add(key)
                                self.bus.publish_nowait("alert_raw", PatternDetector.to_alert_event(s))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Pattern scan loop error: %s", exc)
            await asyncio.sleep(60.0)

    def start(self) -> None:
        self.bus.start()
        for adapter in self.adapters:
            adapter.start()
        self._pattern_task = asyncio.create_task(self._pattern_scan_loop(), name="pattern-scanner")

    async def stop(self) -> None:
        if getattr(self, "_pattern_task", None) and not self._pattern_task.done():
            self._pattern_task.cancel()
            try:
                await self._pattern_task
            except asyncio.CancelledError:
                pass
        for adapter in self.adapters:
            await adapter.stop()
        await self.bus.stop()
        self.recorder.stop()
        self.store.close()


runtime = TapeWatchRuntime()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    runtime.start()
    yield
    await runtime.stop()


app = FastAPI(title="TapeWatch API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ScenarioRequest(BaseModel):
    scenario: str
    symbol: str | None = None


@app.get("/api/health")
async def get_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "timestamp": time.time(),
        "sessions": TradingSessionManager.get_all_sessions(),
        "bus": runtime.bus.stats(),
        "adapters": [a.health() for a in runtime.adapters],
    }


@app.get("/api/adapters/status")
async def get_adapters_status() -> dict[str, Any]:
    return {
        "sessions": TradingSessionManager.get_all_sessions(),
        "adapters": [a.health() for a in runtime.adapters],
    }


@app.get("/api/watchlist")
async def list_watchlist() -> list[dict[str, Any]]:
    items = runtime.store.list_watchlist()
    result = []
    for p in items:
        tick = runtime.tape_engine.latest_ticks.get(p.symbol)
        book = runtime.tape_engine.latest_books.get(p.symbol)
        tech = runtime.tech_engine.snapshots.get(p.symbol)
        result.append(
            {
                "profile": p.model_dump(),
                "session": TradingSessionManager.get_session(p.market).value,
                "tick": tick.model_dump() if tick else None,
                "obi": round(book.obi, 4) if book else 0.0,
                "tech": tech.model_dump() if tech else None,
            }
        )
    return result


@app.post("/api/watchlist")
async def upsert_watchlist(profile: MarketRuleProfile) -> MarketRuleProfile:
    saved = runtime.store.upsert_watchlist(profile)
    runtime.profiles_map[saved.symbol] = saved
    runtime.tape_engine.set_profile(saved)
    if runtime.simulator:
        runtime.simulator.register_profile(saved)
    if runtime.live_adapter:
        runtime.live_adapter.subscribe([saved.symbol])
        await runtime.live_adapter.fetch_now([saved.symbol])
        # Give event bus a moment to process the freshly fetched tick & auto-resolved name
        await asyncio.sleep(0.08)
    return runtime.profiles_map.get(saved.symbol, saved)


@app.delete("/api/watchlist/{symbol:path}")
async def delete_watchlist(symbol: str) -> dict[str, bool]:
    ok = runtime.store.delete_watchlist(symbol)
    runtime.profiles_map.pop(symbol, None)
    if runtime.live_adapter:
        runtime.live_adapter.unsubscribe([symbol])
    return {"deleted": ok}


@app.get("/api/klines/{symbol:path}")
async def get_klines(symbol: str, interval: str = "5m", limit: int = 100) -> list[dict[str, Any]]:
    merged: dict[int, dict[str, Any]] = {}
    if runtime.live_adapter:
        hist = await runtime.live_adapter.fetch_historical_klines(symbol, interval=interval, limit=limit)
        for b in hist:
            merged[b.open_time] = b.model_dump()
    live_bars = runtime.tech_engine.get_klines(symbol, interval=interval, limit=limit)
    for b in live_bars:
        merged[b.open_time] = b.model_dump()
    ordered = [merged[k] for k in sorted(merged.keys())][-limit:]
    return ordered


@app.get("/api/tape/{symbol:path}")
async def get_recent_tape(symbol: str) -> dict[str, Any]:
    ticks = list(runtime.tape_engine.recent_tape.get(symbol, []))
    book = runtime.tape_engine.latest_books.get(symbol)
    return {
        "symbol": symbol,
        "ticks": [t.model_dump() for t in reversed(ticks)],
        "orderbook": {**book.model_dump(), "obi": round(book.obi, 4)} if book else None,
    }


@app.get("/api/alerts/history")
async def list_alerts(limit: int = 80, tier: str | None = None, symbol: str | None = None) -> list[dict[str, Any]]:
    return [a.model_dump() for a in runtime.store.list_alerts(limit=limit, tier=tier, symbol=symbol)]


lhb_service = LHBService()


@app.get("/api/lhb")
async def get_lhb(limit: int = 40, symbol: str | None = None) -> list[dict[str, Any]]:
    return await lhb_service.get_lhb_list(limit=limit, symbol=symbol)


@app.get("/api/lhb/seats")
async def get_lhb_seats(code: str, trade_date: str) -> dict[str, Any]:
    return await lhb_service.get_lhb_seats(code=code, trade_date=trade_date)


@app.get("/api/patterns/scan/all")
async def scan_all_patterns(interval: str = "1d") -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    if not runtime.live_adapter:
        return results
    profiles = list(runtime.profiles_map.values())
    bars_list = await asyncio.gather(
        *(runtime.live_adapter.fetch_historical_klines(p.symbol, interval=interval, limit=100) for p in profiles),
        return_exceptions=True,
    )
    for prof, bars in zip(profiles, bars_list):
        if isinstance(bars, Exception) or not bars:
            continue
        sigs = PatternDetector.scan(prof.symbol, prof.market, interval, bars, lookback=12)
        for s in sigs[:3]:
            results.append({**s.model_dump(), "name": prof.name})
    results.sort(key=lambda x: (x["open_time"], x["confidence"]), reverse=True)
    return results


@app.get("/api/patterns/{symbol:path}")
async def get_symbol_patterns(symbol: str, interval: str = "1d", lookback: int = 40) -> list[dict[str, Any]]:
    prof = runtime.profiles_map.get(symbol)
    market = prof.market if prof else MarketType.CN_STOCK
    bars = []
    if runtime.live_adapter:
        bars = await runtime.live_adapter.fetch_historical_klines(symbol, interval=interval, limit=120)
    if not bars:
        bars = runtime.tech_engine.get_klines(symbol, interval=interval, limit=120)
    sigs = PatternDetector.scan(symbol, market, interval, bars, lookback=lookback)
    return [s.model_dump() for s in sigs]


@app.get("/api/news")
async def list_news(limit: int = 50) -> list[dict[str, Any]]:
    items = list(runtime.ai_engine.news_buffer)[-limit:]
    return [n.model_dump() for n in reversed(items)]


@app.get("/api/portfolio")
async def get_portfolio() -> dict[str, Any]:
    return runtime.portfolio_engine.get_portfolio_summary()


@app.post("/api/portfolio")
async def upsert_position(pos: PositionItem) -> PositionItem:
    saved = runtime.store.upsert_position(pos)
    runtime.portfolio_engine.upsert_position(saved)
    return saved


@app.delete("/api/portfolio/{pos_id}")
async def delete_position(pos_id: str) -> dict[str, bool]:
    ok = runtime.store.delete_position(pos_id)
    runtime.portfolio_engine.remove_position(pos_id)
    return {"deleted": ok}


@app.get("/api/rules")
async def list_rules() -> list[WatchRule]:
    return runtime.store.list_rules()


@app.post("/api/rules")
async def upsert_rule(rule: WatchRule) -> WatchRule:
    saved = runtime.store.upsert_rule(rule)
    runtime.tech_engine.set_rules(runtime.store.list_rules())
    return saved


@app.delete("/api/rules/{rule_id}")
async def delete_rule(rule_id: str) -> dict[str, bool]:
    ok = runtime.store.delete_rule(rule_id)
    runtime.tech_engine.set_rules(runtime.store.list_rules())
    return {"deleted": ok}


@app.get("/api/notifiers")
async def get_notifiers() -> NotifierConfig:
    return runtime.alert_hub.config


@app.post("/api/notifiers")
async def save_notifiers(cfg: NotifierConfig) -> NotifierConfig:
    return runtime.alert_hub.update_config(cfg)


@app.post("/api/notifiers/test")
async def test_notifiers() -> dict[str, Any]:
    sample = AlertEvent(
        symbol="CRYPTO:BTCUSDT",
        market=MarketType.CRYPTO,
        tier=AlertTier.P1,
        rule_type="TEST_PING",
        direction="NEUTRAL",
        title="TapeWatch 通知通道连通性测试",
        message="如果您收到这条消息，说明 TapeWatch 告警推送通道配置成功。",
        price=runtime.tape_engine.latest_ticks.get("CRYPTO:BTCUSDT").price
        if "CRYPTO:BTCUSDT" in runtime.tape_engine.latest_ticks
        else 98_420.0,
    )
    res = await runtime.alert_hub.dispatch_external(sample)
    return {"dispatched": res, "alert": sample.model_dump()}


@app.post("/api/simulator/trigger")
async def trigger_simulator(req: ScenarioRequest) -> dict[str, Any]:
    if not runtime.simulator:
        raise HTTPException(status_code=400, detail="Mock simulator is disabled")
    return await runtime.simulator.trigger_scenario(req.scenario, req.symbol)


@app.websocket("/ws/stream")
async def websocket_stream(ws: WebSocket) -> None:
    await runtime.ws_manager.connect(ws)
    try:
        # Send initial bootstrap snapshot
        await ws.send_text(
            json.dumps(
                {
                    "type": "bootstrap",
                    "sessions": TradingSessionManager.get_all_sessions(),
                    "watchlist": await list_watchlist(),
                    "alerts": [a.model_dump() for a in runtime.store.list_alerts(limit=30)],
                    "news": [n.model_dump() for n in list(runtime.ai_engine.news_buffer)[-20:]],
                    "portfolio": runtime.portfolio_engine.get_portfolio_summary(),
                },
                ensure_ascii=False,
            )
        )
        while True:
            # Keepalive / optional client ping
            _ = await ws.receive_text()
    except WebSocketDisconnect:
        runtime.ws_manager.disconnect(ws)
    except Exception:
        runtime.ws_manager.disconnect(ws)


# Serve built React frontend (for Cloud Run / single-service production mode)
_FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    _assets_dir = _FRONTEND_DIST / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/")
    async def serve_root() -> FileResponse:
        return FileResponse(str(_FRONTEND_DIST / "index.html"))

    @app.get("/overlay")
    async def serve_overlay() -> FileResponse:
        return FileResponse(str(_FRONTEND_DIST / "index.html"))


if __name__ == "__main__":
    import os
    import uvicorn

    port = int(os.environ.get("PORT", "8080"))
    uvicorn.run("backend.main:app", host="0.0.0.0", port=port)


