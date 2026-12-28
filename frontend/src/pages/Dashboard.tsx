import { useState } from "react";
import {
  Activity,
  ExternalLink,
  Flame,
  Plus,
  Trash2,
  Volume2,
  VolumeX,
  Wifi,
  WifiOff,
} from "lucide-react";
import { KlineChart } from "../components/KlineChart";
import { OrderBookPanel } from "../components/OrderBookPanel";
import { TapeAndNewsPanel } from "../components/TapeAndNewsPanel";
import { WorkspaceTabs } from "../components/WorkspaceTabs";
import { getUpDownColors, useTapeStore } from "../store/useTapeStore";

const MARKET_TABS = [
  { key: "ALL", label: "全部" },
  { key: "CN_STOCK", label: "A股" },
  { key: "US_STOCK", label: "美股" },
  { key: "HK_STOCK", label: "港股" },
  { key: "CRYPTO", label: "Crypto" },
  { key: "FUTURES", label: "期货" },
];

const MARKET_DEFAULTS = {
  CN_STOCK: { prefix: "CN:", currency: "CNY", tick: 0.01, limit: 0.1, threshold: 2_000_000, placeholder: "如 601318" },
  US_STOCK: { prefix: "US:", currency: "USD", tick: 0.01, limit: null, threshold: 500_000, placeholder: "如 AAPL" },
  HK_STOCK: { prefix: "HK:", currency: "HKD", tick: 0.1, limit: null, threshold: 1_500_000, placeholder: "如 09988" },
  CRYPTO: { prefix: "CRYPTO:", currency: "USDT", tick: 0.01, limit: null, threshold: 200_000, placeholder: "如 SOLUSDT" },
  FUTURES: { prefix: "FUT:", currency: "CNY", tick: 1.0, limit: 0.07, threshold: 800_000, placeholder: "如 SHFE.au2606" },
} as const;

export function Dashboard() {
  const {
    connected,
    colorScheme,
    soundEnabled,
    selectedSymbol,
    marketFilter,
    watchlist,
    portfolio,
    setSelectedSymbol,
    openAddPositionFor,
    setMarketFilter,
    toggleColorScheme,
    toggleSound,
    triggerScenario,
    addWatchlistItem,
    removeWatchlistItem,
  } = useTapeStore();

  const [showAddForm, setShowAddForm] = useState(false);
  const [newMarket, setNewMarket] = useState<keyof typeof MARKET_DEFAULTS>("CN_STOCK");
  const [newCode, setNewCode] = useState("");
  const [newName, setNewName] = useState("");
  const [adding, setAdding] = useState(false);
  const [addHint, setAddHint] = useState("");
  const colors = getUpDownColors(colorScheme);

  const handleAddWatchlist = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = newCode.trim().toUpperCase();
    if (!raw || adding) return;
    const meta = MARKET_DEFAULTS[newMarket];
    const symbol = raw.includes(":") ? raw : `${meta.prefix}${raw}`;
    setAdding(true);
    setAddHint("");
    try {
      const { ok, hasQuote } = await addWatchlistItem({
        symbol,
        name: newName.trim() || raw,
        market: newMarket,
        currency: meta.currency,
        tick_size: meta.tick,
        price_limit_pct: meta.limit,
        large_order_threshold: meta.threshold,
      });
      if (!ok) {
        setAddHint("添加失败，请重试");
      } else if (!hasQuote) {
        setAddHint(`已加入 ${symbol}，但暂未查到实时行情，请核对代码或市场`);
        setNewCode("");
        setNewName("");
      } else {
        setNewCode("");
        setNewName("");
        setShowAddForm(false);
      }
    } finally {
      setAdding(false);
    }
  };

  // Compute live total PnL dynamically from real-time ticks
  const liveTotalPnl = (portfolio?.items || []).reduce((acc, item) => {
    const p = item.position;
    const livePrice = watchlist[p.symbol]?.tick?.price ?? item.current_price;
    const diff = p.direction === "LONG" ? livePrice - p.avg_price : p.avg_price - livePrice;
    return acc + diff * p.quantity;
  }, 0);

  const entries = Object.values(watchlist).filter(
    (e) => marketFilter === "ALL" || e.profile.market === marketFilter
  );

  return (
    <div className="h-screen w-screen flex flex-col bg-slate-950 text-slate-100 overflow-hidden">
      {/* Top Command Bar */}
      <header className="h-12 shrink-0 px-4 border-b border-slate-800/90 bg-slate-900/90 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 font-bold tracking-tight text-sm text-sky-400">
            <Activity className="w-4 h-4" />
            <span>TapeWatch</span>
            <span className="text-[10px] font-normal px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/30">
              全市场实时盯盘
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

          {portfolio && portfolio.items.length > 0 && (
            <div className="hidden xl:flex items-center gap-2 text-xs pl-2 border-l border-slate-800">
              <span className="text-slate-400">实时浮盈:</span>
              <span
                className={`font-mono font-semibold ${
                  liveTotalPnl >= 0 ? colors.upText : colors.downText
                }`}
              >
                {liveTotalPnl >= 0 ? "+" : ""}
                {liveTotalPnl.toFixed(2)}
              </span>
            </div>
          )}
        </div>

        {/* Scenario Simulator Controls + Quick Settings */}
        <div className="flex items-center gap-1.5 text-xs">
          <span className="hidden lg:inline text-[11px] text-slate-400 mr-1">异动演练:</span>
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
              onClick={() => {
                setShowAddForm((v) => !v);
                setAddHint("");
              }}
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
                  onChange={(e) => setNewMarket(e.target.value as keyof typeof MARKET_DEFAULTS)}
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
                  placeholder="简称（留空将自动识别）"
                  className="flex-1 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 text-[11px]"
                />
                <button
                  type="submit"
                  disabled={adding}
                  className="px-2.5 py-1 rounded bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-[11px] disabled:opacity-50"
                >
                  {adding ? "拉取中" : "添加"}
                </button>
              </div>
              {addHint && <div className="text-[11px] text-amber-300">{addHint}</div>}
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
                        openAddPositionFor(profile.symbol);
                      }}
                      className="opacity-0 group-hover:opacity-100 px-1.5 py-0.5 rounded bg-sky-500/20 hover:bg-sky-500/35 text-sky-300 text-[10px] transition"
                      title="将该股加入持仓风控"
                    >
                      建仓
                    </button>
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

        {/* Center: K-Line Chart + Alerts / Portfolio / Rules / Notifiers */}
        <section className="col-span-6 flex flex-col min-h-0 gap-2">
          <div className="h-[52%] min-h-[240px]">
            <KlineChart symbol={selectedSymbol} />
          </div>
          <WorkspaceTabs />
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
