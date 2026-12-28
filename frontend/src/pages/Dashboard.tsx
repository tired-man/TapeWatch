import { useState } from "react";
import {
  Activity,
  Bell,
  ExternalLink,
  Flame,
  Plus,
  ShieldAlert,
  Sparkles,
  Trash2,
  Volume2,
  VolumeX,
  Wifi,
  WifiOff,
} from "lucide-react";
import { KlineChart } from "../components/KlineChart";
import { OrderBookPanel } from "../components/OrderBookPanel";
import { TapeAndNewsPanel } from "../components/TapeAndNewsPanel";
import { getUpDownColors, useTapeStore } from "../store/useTapeStore";

const MARKET_TABS = [
  { key: "ALL", label: "全部" },
  { key: "CN_STOCK", label: "A股" },
  { key: "US_STOCK", label: "美股" },
  { key: "HK_STOCK", label: "港股" },
  { key: "CRYPTO", label: "Crypto" },
  { key: "FUTURES", label: "期货" },
];

export function Dashboard() {
  const {
    connected,
    colorScheme,
    soundEnabled,
    selectedSymbol,
    marketFilter,
    watchlist,
    alerts,
    portfolio,
    setSelectedSymbol,
    setMarketFilter,
    toggleColorScheme,
    toggleSound,
    triggerScenario,
    addWatchlistItem,
    removeWatchlistItem,
  } = useTapeStore();

  const [bottomTab, setBottomTab] = useState<"ALERTS" | "PORTFOLIO">("ALERTS");
  const [tierFilter, setTierFilter] = useState<"ALL" | "P0" | "P1" | "P2">("ALL");
  const [showAddForm, setShowAddForm] = useState(false);
  const [newMarket, setNewMarket] = useState<"CN_STOCK" | "US_STOCK" | "HK_STOCK" | "CRYPTO" | "FUTURES">("CN_STOCK");
  const [newCode, setNewCode] = useState("");
  const [newName, setNewName] = useState("");
  const [adding, setAdding] = useState(false);
  const colors = getUpDownColors(colorScheme);

  const MARKET_DEFAULTS = {
    CN_STOCK: { prefix: "CN:", currency: "CNY", tick: 0.01, limit: 0.1, threshold: 2_000_000, placeholder: "如 601318" },
    US_STOCK: { prefix: "US:", currency: "USD", tick: 0.01, limit: null, threshold: 500_000, placeholder: "如 AAPL" },
    HK_STOCK: { prefix: "HK:", currency: "HKD", tick: 0.1, limit: null, threshold: 1_500_000, placeholder: "如 09988" },
    CRYPTO: { prefix: "CRYPTO:", currency: "USDT", tick: 0.01, limit: null, threshold: 200_000, placeholder: "如 SOLUSDT" },
    FUTURES: { prefix: "FUT:", currency: "CNY", tick: 1.0, limit: 0.07, threshold: 800_000, placeholder: "如 SHFE.au2606" },
  } as const;

  const handleAddWatchlist = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = newCode.trim().toUpperCase();
    if (!raw || adding) return;
    const meta = MARKET_DEFAULTS[newMarket];
    const symbol = raw.includes(":") ? raw : `${meta.prefix}${raw}`;
    setAdding(true);
    try {
      const ok = await addWatchlistItem({
        symbol,
        name: newName.trim() || raw,
        market: newMarket,
        currency: meta.currency,
        tick_size: meta.tick,
        price_limit_pct: meta.limit,
        large_order_threshold: meta.threshold,
      });
      if (ok) {
        setNewCode("");
        setNewName("");
        setShowAddForm(false);
      }
    } finally {
      setAdding(false);
    }
  };

  const entries = Object.values(watchlist).filter(
    (e) => marketFilter === "ALL" || e.profile.market === marketFilter
  );

  const filteredAlerts = alerts.filter((a) => tierFilter === "ALL" || a.tier === tierFilter);

  return (
    <div className="h-screen w-screen flex flex-col bg-slate-950 text-slate-100 overflow-hidden">
      {/* Top Command Bar */}
      <header className="h-12 shrink-0 px-4 border-b border-slate-800/90 bg-slate-900/90 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 font-bold tracking-tight text-sm text-sky-400">
            <Activity className="w-4 h-4" />
            <span>TapeWatch</span>
            <span className="text-[10px] font-normal px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/30">
              全市场智能盯盘
            </span>
          </div>

          <span
            className={`flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full ${
              connected ? "bg-emerald-500/15 text-emerald-400" : "bg-rose-500/15 text-rose-400"
            }`}
          >
            {connected ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
            {connected ? "实时流已连接" : "重连中..."}
          </span>

          {portfolio && (
            <div className="hidden xl:flex items-center gap-2 text-xs pl-2 border-l border-slate-800">
              <span className="text-slate-400">持仓浮盈:</span>
              <span
                className={`font-mono font-semibold ${
                  portfolio.total_unrealized_pnl >= 0 ? colors.upText : colors.downText
                }`}
              >
                {portfolio.total_unrealized_pnl >= 0 ? "+" : ""}
                {portfolio.total_unrealized_pnl.toLocaleString()}
              </span>
              {portfolio.breach_count > 0 && (
                <span className="px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 text-[10px] animate-pulse">
                  风控触发 {portfolio.breach_count}
                </span>
              )}
            </div>
          )}
        </div>

        {/* Scenario Simulator Controls + Quick Settings */}
        <div className="flex items-center gap-1.5 text-xs">
          <span className="hidden lg:inline text-[11px] text-slate-400 mr-1">剧本演示:</span>
          <button
            onClick={() => triggerScenario("LARGE_SWEEP", selectedSymbol)}
            className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 border border-slate-700 transition"
            title="在当前标的注入主力连续大单扫货"
          >
            ⚡大单扫货
          </button>
          <button
            onClick={() => triggerScenario("BOOK_WALL_SPOOF", selectedSymbol)}
            className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-violet-300 border border-slate-700 transition"
          >
            🧱挂单撤单
          </button>
          <button
            onClick={() => triggerScenario("LIMIT_SEAL_CHANGE", "CN:300750")}
            className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-rose-300 border border-slate-700 transition"
          >
            🚨炸板预警
          </button>
          <button
            onClick={() => triggerScenario("FLASH_NEWS")}
            className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-sky-300 border border-slate-700 transition"
          >
            📰突发快讯
          </button>

          <div className="h-4 w-px bg-slate-800 mx-1" />

          <button
            onClick={toggleColorScheme}
            className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
            title="切换红涨绿跌 / 绿涨红跌"
          >
            {colorScheme === "CN" ? "🔴红涨绿跌" : "🟢绿涨红跌"}
          </button>

          <button
            onClick={toggleSound}
            className={`p-1.5 rounded border transition ${
              soundEnabled
                ? "bg-sky-500/20 border-sky-500/40 text-sky-300"
                : "bg-slate-800 border-slate-700 text-slate-400"
            }`}
            title="开启/关闭 P0/P1 语音播报"
          >
            {soundEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
          </button>

          <a
            href="/overlay"
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-1 px-2 py-1 rounded bg-sky-500/20 hover:bg-sky-500/30 text-sky-300 border border-sky-500/40"
            title="打开极简置顶悬浮窗视图"
          >
            悬浮窗 <ExternalLink className="w-3 h-3" />
          </a>
        </div>
      </header>

      {/* Main 3-Column Trading Grid */}
      <main className="flex-1 min-h-0 grid grid-cols-12 gap-2 p-2">
        {/* Left: Multi-Market Watchlist */}
        <section className="col-span-3 flex flex-col min-h-0 bg-slate-900/70 border border-slate-800/80 rounded-lg overflow-hidden">
          <div className="flex items-center justify-between gap-1 p-1.5 border-b border-slate-800/80">
            <div className="flex items-center gap-1 overflow-x-auto">
              {MARKET_TABS.map((t) => (
                <button
                  key={t.key}
                  onClick={() => setMarketFilter(t.key)}
                  className={`px-2 py-1 rounded text-[11px] whitespace-nowrap transition ${
                    marketFilter === t.key
                      ? "bg-sky-500/20 text-sky-300 font-medium"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>
            <button
              onClick={() => setShowAddForm((v) => !v)}
              className={`shrink-0 flex items-center gap-0.5 px-2 py-1 rounded text-[11px] border transition ${
                showAddForm
                  ? "bg-sky-500/25 border-sky-400 text-sky-200"
                  : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-sky-300"
              }`}
              title="添加自选标的"
            >
              <Plus className="w-3 h-3" /> 自选
            </button>
          </div>

          {showAddForm && (
            <form
              onSubmit={handleAddWatchlist}
              className="p-2.5 border-b border-slate-800 bg-slate-950/80 space-y-2 text-xs"
            >
              <div className="grid grid-cols-2 gap-1.5">
                <select
                  value={newMarket}
                  onChange={(e) => setNewMarket(e.target.value as typeof newMarket)}
                  className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200 text-[11px]"
                >
                  <option value="CN_STOCK">A股 (CN)</option>
                  <option value="US_STOCK">美股 (US)</option>
                  <option value="HK_STOCK">港股 (HK)</option>
                  <option value="CRYPTO">加密货币</option>
                  <option value="FUTURES">期货</option>
                </select>
                <input
                  type="text"
                  value={newCode}
                  onChange={(e) => setNewCode(e.target.value)}
                  placeholder={MARKET_DEFAULTS[newMarket].placeholder}
                  className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 font-mono text-[11px]"
                  required
                />
              </div>
              <div className="flex items-center gap-1.5">
                <input
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="简称（可选，如 中国平安）"
                  className="flex-1 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 text-[11px]"
                />
                <button
                  type="submit"
                  disabled={adding}
                  className="px-2.5 py-1 rounded bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-[11px] disabled:opacity-50"
                >
                  {adding ? "添加中" : "添加"}
                </button>
              </div>
            </form>
          )}

          <div className="flex-1 overflow-y-auto divide-y divide-slate-800/60">
            {entries.map((entry) => {
              const { profile, tick, obi, tech, session } = entry;
              const price = tick?.price ?? 0;
              const prevClose = tick?.prev_close ?? price;
              const pct = prevClose > 0 ? ((price - prevClose) / prevClose) * 100 : 0;
              const isSelected = selectedSymbol === profile.symbol;

              return (
                <div
                  key={profile.symbol}
                  onClick={() => setSelectedSymbol(profile.symbol)}
                  className={`group w-full text-left px-3 py-2.5 flex items-center justify-between cursor-pointer transition ${
                    isSelected ? "bg-sky-500/15 border-l-2 border-sky-400" : "hover:bg-slate-800/50"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold text-xs text-slate-100 truncate">{profile.name}</span>
                      <span className="text-[10px] px-1 rounded bg-slate-800 text-slate-400">{session}</span>
                    </div>
                    <div className="flex items-center gap-2 text-[10px] text-slate-400 font-mono mt-0.5">
                      <span>{profile.symbol}</span>
                      {tech && tech.rvol >= 2.0 && (
                        <span className="text-amber-300 flex items-center gap-0.5">
                          <Flame className="w-2.5 h-2.5" />
                          {tech.rvol}x
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <div className="text-right font-mono">
                      <div className={`text-xs font-semibold ${pct >= 0 ? colors.upText : colors.downText}`}>
                        {price > 0 ? price.toFixed(2) : "--"}
                      </div>
                      <div className="flex items-center justify-end gap-1.5 mt-0.5">
                        <span
                          className={`text-[10px] px-1 rounded ${
                            pct >= 0 ? `${colors.upBg} ${colors.upText}` : `${colors.downBg} ${colors.downText}`
                          }`}
                        >
                          {pct >= 0 ? "+" : ""}
                          {pct.toFixed(2)}%
                        </span>
                        <span
                          className={`w-2 h-2 rounded-full ${obi >= 0.25 ? colors.upBar : obi <= -0.25 ? colors.downBar : "bg-slate-600"}`}
                          title={`盘口 OBI: ${(obi * 100).toFixed(0)}%`}
                        />
                      </div>
                    </div>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        removeWatchlistItem(profile.symbol);
                      }}
                      className="opacity-0 group-hover:opacity-100 p-1 rounded hover:bg-rose-500/20 text-slate-500 hover:text-rose-400 transition"
                      title="移除自选"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Center: K-Line Chart + Alerts/Portfolio Workspace */}
        <section className="col-span-6 flex flex-col min-h-0 gap-2">
          <div className="h-[54%] min-h-[240px]">
            <KlineChart symbol={selectedSymbol} />
          </div>

          <div className="flex-1 min-h-0 flex flex-col bg-slate-900/70 border border-slate-800/80 rounded-lg overflow-hidden">
            <div className="flex items-center justify-between px-3 py-1.5 border-b border-slate-800/80 text-xs">
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setBottomTab("ALERTS")}
                  className={`flex items-center gap-1 px-2 py-1 rounded transition ${
                    bottomTab === "ALERTS" ? "bg-sky-500/20 text-sky-300 font-medium" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Bell className="w-3.5 h-3.5" /> 异动告警与 AI 归因 ({alerts.length})
                </button>
                <button
                  onClick={() => setBottomTab("PORTFOLIO")}
                  className={`flex items-center gap-1 px-2 py-1 rounded transition ${
                    bottomTab === "PORTFOLIO" ? "bg-sky-500/20 text-sky-300 font-medium" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <ShieldAlert className="w-3.5 h-3.5" /> 持仓风控 ({portfolio?.positions_count ?? 0})
                </button>
              </div>

              {bottomTab === "ALERTS" && (
                <div className="flex items-center gap-1">
                  {(["ALL", "P0", "P1", "P2"] as const).map((t) => (
                    <button
                      key={t}
                      onClick={() => setTierFilter(t)}
                      className={`px-1.5 py-0.5 rounded text-[10px] font-mono ${
                        tierFilter === t ? "bg-slate-700 text-slate-100" : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {t}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="flex-1 overflow-y-auto p-2 space-y-2">
              {bottomTab === "ALERTS" ? (
                filteredAlerts.length === 0 ? (
                  <div className="text-center text-slate-500 text-xs py-10">
                    暂无异动信号，点击右上角「大单扫货 / 挂单撤单 / 炸板预警」可立即测试全链路告警与 AI 归因
                  </div>
                ) : (
                  filteredAlerts.map((a) => (
                    <div
                      key={a.id}
                      onClick={() => setSelectedSymbol(a.symbol)}
                      className={`p-2.5 rounded-lg border cursor-pointer transition ${
                        a.tier === "P0"
                          ? "bg-rose-950/30 border-rose-500/60"
                          : "bg-slate-950/60 border-slate-800 hover:border-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between text-xs">
                        <div className="flex items-center gap-2">
                          <span
                            className={`px-1.5 py-0.5 rounded font-mono text-[10px] font-bold ${
                              a.tier === "P0"
                                ? "bg-rose-500 text-white"
                                : a.tier === "P1"
                                  ? "bg-amber-500/20 text-amber-300 border border-amber-500/40"
                                  : "bg-slate-800 text-slate-300"
                            }`}
                          >
                            {a.tier}
                          </span>
                          <span className="font-semibold text-slate-100">{a.title}</span>
                          <span className="text-[10px] text-slate-400 font-mono">{a.rule_type}</span>
                        </div>
                        <span className="text-[11px] font-mono text-slate-400">
                          {new Date(a.timestamp * 1000).toLocaleTimeString("zh-CN", { hour12: false })}
                        </span>
                      </div>
                      <p className="text-xs text-slate-300 mt-1">{a.message}</p>

                      {a.ai_attribution && (
                        <div className="mt-2 p-2 rounded bg-sky-950/30 border border-sky-500/25 text-[11px] space-y-1">
                          <div className="flex items-center justify-between">
                            <span className="flex items-center gap-1 text-sky-300 font-medium">
                              <Sparkles className="w-3 h-3" /> AI 归因 ({a.ai_attribution.driver_category})
                            </span>
                            <span className="text-[10px] text-slate-400 font-mono">
                              假突破风险 {Math.round(a.ai_attribution.fakeout_probability * 100)}%
                            </span>
                          </div>
                          <div className="text-slate-200">{a.ai_attribution.attribution_summary}</div>
                          {a.ai_attribution.risks[0] && (
                            <div className="text-amber-300/90">⚠ {a.ai_attribution.risks[0]}</div>
                          )}
                        </div>
                      )}
                    </div>
                  ))
                )
              ) : (
                <div className="space-y-2">
                  {(portfolio?.items || []).map((item) => (
                    <div
                      key={item.position.id}
                      onClick={() => setSelectedSymbol(item.position.symbol)}
                      className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 flex items-center justify-between text-xs cursor-pointer hover:border-slate-700"
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-slate-100 font-mono">{item.position.symbol}</span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] ${
                              item.position.direction === "LONG" ? colors.upBg + " " + colors.upText : colors.downBg + " " + colors.downText
                            }`}
                          >
                            {item.position.direction} {item.position.leverage}x
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] ${
                              item.risk_status === "DISCIPLINE_BREACH"
                                ? "bg-rose-500 text-white"
                                : item.risk_status === "STOP_APPROACHING"
                                  ? "bg-amber-500/20 text-amber-300"
                                  : "bg-emerald-500/15 text-emerald-400"
                            }`}
                          >
                            {item.risk_status}
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-400 font-mono mt-1">
                          成本 {item.position.avg_price} · 数量 {item.position.quantity} · 止损{" "}
                          {item.position.stop_loss ?? "--"}
                        </div>
                      </div>
                      <div className="text-right font-mono">
                        <div className={`font-semibold ${item.unrealized_pnl >= 0 ? colors.upText : colors.downText}`}>
                          {item.unrealized_pnl >= 0 ? "+" : ""}
                          {item.unrealized_pnl.toFixed(2)} ({item.unrealized_pnl_pct >= 0 ? "+" : ""}
                          {item.unrealized_pnl_pct.toFixed(2)}%)
                        </div>
                        <div className="text-[11px] text-slate-400">
                          现价 {item.current_price.toFixed(2)}
                          {item.distance_to_stop_pct != null ? ` · 距止损 ${item.distance_to_stop_pct.toFixed(2)}%` : ""}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </section>

        {/* Right: OrderBook + Time & Sales / News */}
        <section className="col-span-3 flex flex-col min-h-0 gap-2">
          <OrderBookPanel symbol={selectedSymbol} />
          <TapeAndNewsPanel symbol={selectedSymbol} />
        </section>
      </main>
    </div>
  );
}
