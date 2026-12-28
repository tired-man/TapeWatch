import { useEffect, useState } from "react";
import { Bell, Compass, Flame, Plus, Send, Settings2, ShieldAlert, Sliders, Sparkles, Trash2 } from "lucide-react";
import { getUpDownColors, useTapeStore } from "../store/useTapeStore";
import type { AlertTier, NotifierConfig } from "../types";
import { LhbPanel } from "./LhbPanel";
import { PatternRadarPanel } from "./PatternRadarPanel";

export function WorkspaceTabs() {
  const {
    colorScheme,
    selectedSymbol,
    watchlist,
    alerts,
    portfolio,
    rules,
    notifierConfig,
    quickPositionSymbol,
    setSelectedSymbol,
    openAddPositionFor,
    addPosition,
    deletePosition,
    addRule,
    deleteRule,
    saveNotifiers,
    testNotifiers,
  } = useTapeStore();

  const colors = getUpDownColors(colorScheme);
  const [tab, setTab] = useState<"ALERTS" | "PATTERNS" | "LHB" | "PORTFOLIO" | "RULES" | "NOTIFIERS">("ALERTS");
  const [tierFilter, setTierFilter] = useState<"ALL" | "P0" | "P1" | "P2">("ALL");

  // Add Position form state
  const [showPosForm, setShowPosForm] = useState(false);
  const [posSymbol, setPosSymbol] = useState(selectedSymbol);
  const [posDir, setPosDir] = useState<"LONG" | "SHORT">("LONG");
  const [posAvg, setPosAvg] = useState("");
  const [posQty, setPosQty] = useState("100");
  const [posLev, setPosLev] = useState("1");
  const [posStop, setPosStop] = useState("");

  // Sync posSymbol when user clicks quick 建仓 button on watchlist
  useEffect(() => {
    if (quickPositionSymbol) {
      setTab("PORTFOLIO");
      setShowPosForm(true);
      setPosSymbol(quickPositionSymbol);
      const px = watchlist[quickPositionSymbol]?.tick?.price;
      if (px && px > 0) setPosAvg(px.toFixed(2));
      openAddPositionFor(null);
    }
  }, [quickPositionSymbol, watchlist, openAddPositionFor]);

  // Keep posSymbol defaulted to selectedSymbol when form is closed
  useEffect(() => {
    if (!showPosForm && selectedSymbol) {
      setPosSymbol(selectedSymbol);
    }
  }, [selectedSymbol, showPosForm]);

  // Add Rule form state
  const [ruleType, setRuleType] = useState<"PRICE_ABOVE" | "PRICE_BELOW">("PRICE_ABOVE");
  const [ruleThreshold, setRuleThreshold] = useState("");
  const [ruleTier, setRuleTier] = useState<AlertTier>("P1");
  const [ruleNote, setRuleNote] = useState("");

  // Notifier form state
  const [cfg, setCfg] = useState<NotifierConfig>({
    telegram_enabled: false,
    telegram_bot_token: "",
    telegram_chat_id: "",
    feishu_enabled: false,
    feishu_webhook_url: "",
    dingtalk_enabled: false,
    dingtalk_webhook_url: "",
    bark_enabled: false,
    bark_url: "",
    min_tier: "P1",
  });
  const [notifyMsg, setNotifyMsg] = useState("");

  useEffect(() => {
    if (notifierConfig) setCfg(notifierConfig);
  }, [notifierConfig]);

  const selectedEntry = watchlist[selectedSymbol];
  const posEntry = watchlist[posSymbol] || selectedEntry;
  const filteredAlerts = alerts.filter((a) => tierFilter === "ALL" || a.tier === tierFilter);

  const handleCreatePosition = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!posEntry) return;
    const avg = Number(posAvg || posEntry.tick?.price || 0);
    const qty = Number(posQty || 0);
    if (avg <= 0 || qty <= 0) return;
    const ok = await addPosition({
      symbol: posEntry.profile.symbol,
      market: posEntry.profile.market,
      direction: posDir,
      avg_price: avg,
      quantity: qty,
      leverage: Math.max(1, Number(posLev || 1)),
      stop_loss: posStop ? Number(posStop) : null,
      take_profit: null,
      trailing_atr_mult: null,
      notes: "",
    });
    if (ok) {
      setPosAvg("");
      setPosStop("");
      setShowPosForm(false);
    }
  };

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedEntry || !ruleThreshold) return;
    const ok = await addRule({
      symbol: selectedEntry.profile.symbol,
      market: selectedEntry.profile.market,
      rule_type: ruleType,
      threshold: Number(ruleThreshold),
      keyword: null,
      tier: ruleTier,
      enabled: true,
      note: ruleNote.trim(),
    });
    if (ok) {
      setRuleThreshold("");
      setRuleNote("");
    }
  };

  const handleSaveNotifiers = async (e: React.FormEvent) => {
    e.preventDefault();
    const ok = await saveNotifiers(cfg);
    setNotifyMsg(ok ? "✅ 推送配置已保存" : "❌ 保存失败");
  };

  const handleTestNotifiers = async () => {
    setNotifyMsg("正在发送测试推送...");
    const res = await testNotifiers();
    if (res) {
      const keys = Object.keys((res.dispatched as Record<string, unknown>) || {});
      setNotifyMsg(keys.length ? `✅ 已发送测试至: ${keys.join(", ")}` : "⚠️ 请先勾选并填写至少一个推送渠道后再测试");
    } else {
      setNotifyMsg("❌ 测试推送请求失败");
    }
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col bg-slate-900/70 border border-slate-800/80 rounded-lg overflow-hidden">
      {/* Tab Header */}
      <div className="flex items-center justify-between px-3 py-1.5 border-b border-slate-800/80 text-xs">
        <div className="flex items-center gap-1.5 overflow-x-auto">
          <button
            onClick={() => setTab("ALERTS")}
            className={`flex items-center gap-1 px-2 py-1 rounded whitespace-nowrap transition ${
              tab === "ALERTS" ? "bg-sky-500/20 text-sky-300 font-medium" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Bell className="w-3.5 h-3.5" /> 异动归因 ({alerts.length})
          </button>
          <button
            onClick={() => setTab("PATTERNS")}
            className={`flex items-center gap-1 px-2 py-1 rounded whitespace-nowrap transition ${
              tab === "PATTERNS" ? "bg-emerald-500/20 text-emerald-300 font-medium" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Compass className="w-3.5 h-3.5" /> 图形信号
          </button>
          <button
            onClick={() => setTab("LHB")}
            className={`flex items-center gap-1 px-2 py-1 rounded whitespace-nowrap transition ${
              tab === "LHB" ? "bg-amber-500/20 text-amber-300 font-medium" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Flame className="w-3.5 h-3.5" /> 龙虎榜
          </button>
          <button
            onClick={() => setTab("PORTFOLIO")}
            className={`flex items-center gap-1 px-2 py-1 rounded whitespace-nowrap transition ${
              tab === "PORTFOLIO" ? "bg-sky-500/20 text-sky-300 font-medium" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <ShieldAlert className="w-3.5 h-3.5" /> 持仓风控 ({portfolio?.items.length ?? 0})
          </button>
          <button
            onClick={() => setTab("RULES")}
            className={`flex items-center gap-1 px-2 py-1 rounded whitespace-nowrap transition ${
              tab === "RULES" ? "bg-sky-500/20 text-sky-300 font-medium" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Sliders className="w-3.5 h-3.5" /> 价位规则 ({rules.length})
          </button>
          <button
            onClick={() => setTab("NOTIFIERS")}
            className={`flex items-center gap-1 px-2 py-1 rounded whitespace-nowrap transition ${
              tab === "NOTIFIERS" ? "bg-sky-500/20 text-sky-300 font-medium" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            <Settings2 className="w-3.5 h-3.5" /> 推送渠道
          </button>
        </div>

        {tab === "ALERTS" && (
          <div className="flex items-center gap-1 shrink-0">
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

        {tab === "PORTFOLIO" && (
          <button
            onClick={() => setShowPosForm((v) => !v)}
            className="flex items-center gap-0.5 px-2 py-0.5 rounded bg-sky-500/20 hover:bg-sky-500/30 text-sky-300 border border-sky-500/40 text-[11px]"
          >
            <Plus className="w-3 h-3" /> 添加持仓
          </button>
        )}
      </div>

      {/* Tab Body */}
      <div className="flex-1 overflow-y-auto p-2 space-y-2 text-xs">
        {tab === "PATTERNS" && <PatternRadarPanel />}
        {tab === "LHB" && <LhbPanel />}
        {tab === "ALERTS" && (
          filteredAlerts.length === 0 ? (
            <div className="text-center text-slate-500 py-8">
              暂无异动信号，点击右上角「大单扫货 / 挂单撤单 / 炸板预警」或添加价位规则即可体验告警与 AI 归因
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
                <div className="flex items-center justify-between">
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
                <p className="text-slate-300 mt-1">{a.message}</p>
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
        )}

        {tab === "PORTFOLIO" && (
          <div className="space-y-2">
            {showPosForm && (
              <form
                onSubmit={handleCreatePosition}
                className="p-2.5 rounded-lg bg-slate-950 border border-sky-500/40 space-y-2"
              >
                <div className="flex items-center justify-between gap-2 text-[11px]">
                  <span className="text-sky-300 font-medium shrink-0">选择建仓标的：</span>
                  <select
                    value={posSymbol}
                    onChange={(e) => {
                      const sym = e.target.value;
                      setPosSymbol(sym);
                      const px = watchlist[sym]?.tick?.price;
                      if (px && px > 0) setPosAvg(px.toFixed(2));
                    }}
                    className="flex-1 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100 font-mono text-[11px]"
                  >
                    {Object.values(watchlist).map((w) => (
                      <option key={w.profile.symbol} value={w.profile.symbol}>
                        {w.profile.name} ({w.profile.symbol}) {w.tick?.price ? `现价 ${w.tick.price.toFixed(2)}` : ""}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-5 gap-1.5">
                  <select
                    value={posDir}
                    onChange={(e) => setPosDir(e.target.value as "LONG" | "SHORT")}
                    className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200 text-[11px]"
                  >
                    <option value="LONG">做多 LONG</option>
                    <option value="SHORT">做空 SHORT</option>
                  </select>
                  <input
                    type="number"
                    step="any"
                    value={posAvg}
                    onChange={(e) => setPosAvg(e.target.value)}
                    placeholder={`成本价(${posEntry?.tick?.price ?? ""})`}
                    className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100 font-mono text-[11px]"
                    required
                  />
                  <input
                    type="number"
                    step="any"
                    value={posQty}
                    onChange={(e) => setPosQty(e.target.value)}
                    placeholder="持仓数量"
                    className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100 font-mono text-[11px]"
                    required
                  />
                  <input
                    type="number"
                    step="any"
                    value={posStop}
                    onChange={(e) => setPosStop(e.target.value)}
                    placeholder="止损价(可选)"
                    className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100 font-mono text-[11px]"
                  />
                  <div className="flex gap-1">
                    <input
                      type="number"
                      step="any"
                      value={posLev}
                      onChange={(e) => setPosLev(e.target.value)}
                      placeholder="杠杆"
                      className="w-12 px-1.5 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100 font-mono text-[11px]"
                    />
                    <button
                      type="submit"
                      className="flex-1 px-2 py-1 rounded bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-[11px]"
                    >
                      保存
                    </button>
                  </div>
                </div>
              </form>
            )}

            {(portfolio?.items || []).map((item) => {
              const p = item.position;
              const livePrice = watchlist[p.symbol]?.tick?.price ?? item.current_price;
              const diff = p.direction === "LONG" ? livePrice - p.avg_price : p.avg_price - livePrice;
              const livePnl = diff * p.quantity;
              const cost = Math.max((p.avg_price * p.quantity) / Math.max(p.leverage, 1), 1e-6);
              const livePnlPct = (livePnl / cost) * 100;
              const distStop =
                p.stop_loss != null && livePrice > 0
                  ? ((p.direction === "LONG" ? livePrice - p.stop_loss : p.stop_loss - livePrice) / livePrice) * 100
                  : null;
              const status =
                distStop != null && distStop <= 0
                  ? "DISCIPLINE_BREACH"
                  : distStop != null && distStop <= 1.5
                    ? "STOP_APPROACHING"
                    : "SAFE";

              return (
                <div
                  key={p.id}
                  onClick={() => setSelectedSymbol(p.symbol)}
                  className="group p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 flex items-center justify-between cursor-pointer hover:border-slate-700"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-slate-100 font-mono">{p.symbol}</span>
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] ${
                          p.direction === "LONG" ? `${colors.upBg} ${colors.upText}` : `${colors.downBg} ${colors.downText}`
                        }`}
                      >
                        {p.direction} {p.leverage}x
                      </span>
                      <span
                        className={`px-1.5 py-0.5 rounded text-[10px] ${
                          status === "DISCIPLINE_BREACH"
                            ? "bg-rose-500 text-white"
                            : status === "STOP_APPROACHING"
                              ? "bg-amber-500/20 text-amber-300"
                              : "bg-emerald-500/15 text-emerald-400"
                        }`}
                      >
                        {status}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-400 font-mono mt-1">
                      成本 {p.avg_price} · 数量 {p.quantity} · 止损 {p.stop_loss ?? "--"}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="text-right font-mono">
                      <div className={`font-semibold ${livePnl >= 0 ? colors.upText : colors.downText}`}>
                        {livePnl >= 0 ? "+" : ""}
                        {livePnl.toFixed(2)} ({livePnlPct >= 0 ? "+" : ""}
                        {livePnlPct.toFixed(2)}%)
                      </div>
                      <div className="text-[11px] text-slate-400">
                        现价 {livePrice.toFixed(2)}
                        {distStop != null ? ` · 距止损 ${distStop.toFixed(2)}%` : ""}
                      </div>
                    </div>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        deletePosition(p.id);
                      }}
                      className="opacity-0 group-hover:opacity-100 p-1 rounded hover:bg-rose-500/20 text-slate-500 hover:text-rose-400 transition"
                      title="删除持仓"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {tab === "RULES" && (
          <div className="space-y-2">
            <form
              onSubmit={handleCreateRule}
              className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 grid grid-cols-12 gap-1.5 items-center"
            >
              <span className="col-span-3 font-mono text-sky-300 truncate" title={selectedSymbol}>
                {selectedSymbol}
              </span>
              <select
                value={ruleType}
                onChange={(e) => setRuleType(e.target.value as "PRICE_ABOVE" | "PRICE_BELOW")}
                className="col-span-3 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200 text-[11px]"
              >
                <option value="PRICE_ABOVE">向上突破 ≥</option>
                <option value="PRICE_BELOW">向下跌破 ≤</option>
              </select>
              <input
                type="number"
                step="any"
                value={ruleThreshold}
                onChange={(e) => setRuleThreshold(e.target.value)}
                placeholder="目标价位"
                className="col-span-2 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100 font-mono text-[11px]"
                required
              />
              <select
                value={ruleTier}
                onChange={(e) => setRuleTier(e.target.value as AlertTier)}
                className="col-span-2 px-1.5 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200 text-[11px]"
              >
                <option value="P0">P0 紧急</option>
                <option value="P1">P1 重要</option>
                <option value="P2">P2 观察</option>
              </select>
              <button
                type="submit"
                className="col-span-2 px-2 py-1 rounded bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-[11px]"
              >
                + 规则
              </button>
              <input
                type="text"
                value={ruleNote}
                onChange={(e) => setRuleNote(e.target.value)}
                placeholder="规则备注（可选，如：前高阻力位突破确认）"
                className="col-span-12 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200 text-[11px]"
              />
            </form>

            {rules.length === 0 ? (
              <div className="text-center text-slate-500 py-6">
                暂无自定义价位规则，可在上方为当前标的设置关键支撑/阻力位实时突破提醒
              </div>
            ) : (
              rules.map((r) => (
                <div
                  key={r.id}
                  onClick={() => setSelectedSymbol(r.symbol)}
                  className="p-2 rounded bg-slate-950/70 border border-slate-800 flex items-center justify-between cursor-pointer hover:border-slate-700"
                >
                  <div className="flex items-center gap-2">
                    <span className="px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-300 font-mono text-[10px]">
                      {r.tier}
                    </span>
                    <span className="font-mono text-slate-100">{r.symbol}</span>
                    <span className="text-slate-300">
                      {r.rule_type === "PRICE_ABOVE" ? "向上突破 ≥" : "向下跌破 ≤"}{" "}
                      <b className="font-mono text-amber-300">{r.threshold}</b>
                    </span>
                    {r.note && <span className="text-slate-400">({r.note})</span>}
                  </div>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      deleteRule(r.id);
                    }}
                    className="p-1 rounded hover:bg-rose-500/20 text-slate-500 hover:text-rose-400"
                    title="删除规则"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        )}

        {tab === "NOTIFIERS" && (
          <form onSubmit={handleSaveNotifiers} className="space-y-2 p-1">
            <div className="grid grid-cols-2 gap-2">
              <div className="p-2 rounded bg-slate-950 border border-slate-800 space-y-1.5">
                <label className="flex items-center gap-2 font-medium text-slate-200">
                  <input
                    type="checkbox"
                    checked={cfg.telegram_enabled}
                    onChange={(e) => setCfg({ ...cfg, telegram_enabled: e.target.checked })}
                  />
                  Telegram Bot 推送
                </label>
                <input
                  type="text"
                  value={cfg.telegram_bot_token}
                  onChange={(e) => setCfg({ ...cfg, telegram_bot_token: e.target.value })}
                  placeholder="Bot Token"
                  className="w-full px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] font-mono"
                />
                <input
                  type="text"
                  value={cfg.telegram_chat_id}
                  onChange={(e) => setCfg({ ...cfg, telegram_chat_id: e.target.value })}
                  placeholder="Chat ID"
                  className="w-full px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] font-mono"
                />
              </div>

              <div className="p-2 rounded bg-slate-950 border border-slate-800 space-y-1.5">
                <label className="flex items-center gap-2 font-medium text-slate-200">
                  <input
                    type="checkbox"
                    checked={cfg.feishu_enabled}
                    onChange={(e) => setCfg({ ...cfg, feishu_enabled: e.target.checked })}
                  />
                  飞书群机器人 Webhook
                </label>
                <input
                  type="text"
                  value={cfg.feishu_webhook_url}
                  onChange={(e) => setCfg({ ...cfg, feishu_webhook_url: e.target.value })}
                  placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/..."
                  className="w-full px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] font-mono"
                />
                <label className="flex items-center gap-2 font-medium text-slate-200 pt-1">
                  <input
                    type="checkbox"
                    checked={cfg.bark_enabled}
                    onChange={(e) => setCfg({ ...cfg, bark_enabled: e.target.checked })}
                  />
                  Bark (iOS 强提醒)
                </label>
                <input
                  type="text"
                  value={cfg.bark_url}
                  onChange={(e) => setCfg({ ...cfg, bark_url: e.target.value })}
                  placeholder="https://api.day.app/YOUR_KEY/"
                  className="w-full px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] font-mono"
                />
              </div>
            </div>

            <div className="flex items-center justify-between pt-1">
              <div className="flex items-center gap-2">
                <span className="text-slate-400">最低推送级别:</span>
                <select
                  value={cfg.min_tier}
                  onChange={(e) => setCfg({ ...cfg, min_tier: e.target.value as AlertTier })}
                  className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px]"
                >
                  <option value="P0">仅 P0 紧急</option>
                  <option value="P1">P0 + P1 重要</option>
                  <option value="P2">全部 (P0/P1/P2)</option>
                </select>
                {notifyMsg && <span className="text-[11px] text-sky-300">{notifyMsg}</span>}
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleTestNotifiers}
                  className="flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[11px]"
                >
                  <Send className="w-3 h-3" /> 发送测试
                </button>
                <button
                  type="submit"
                  className="px-3 py-1 rounded bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-[11px]"
                >
                  保存配置
                </button>
              </div>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
