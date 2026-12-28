import { useEffect, useState } from "react";
import { BookOpen, RefreshCw, TrendingDown, TrendingUp } from "lucide-react";
import { getUpDownColors, useTapeStore } from "../store/useTapeStore";

export interface PatternSignalItem {
  symbol: string;
  name?: string;
  market: string;
  interval: string;
  pattern_code: string;
  name_cn: string;
  category: "CANDLESTICK" | "STRUCTURE" | "INDICATOR";
  direction: "BULLISH" | "BEARISH" | "NEUTRAL";
  tier: "P0" | "P1" | "P2";
  confidence: number;
  open_time: number;
  price: number;
  key_level?: number | null;
  invalid_level?: number | null;
  target_hint?: string;
  description: string;
}

const CATEGORY_LABEL: Record<string, string> = {
  CANDLESTICK: "K线形态",
  STRUCTURE: "结构突破",
  INDICATOR: "指标共振",
};

const PATTERN_MEANING: Record<string, string> = {
  BULLISH_ENGULFING: "后一根阳线实体完全包住前一根阴线，说明买盘强势吞没抛压，是典型的短线由空转多反攻信号。",
  BEARISH_ENGULFING: "后一根阴线实体完全包住前一根阳线，说明高位抛压瞬间压倒买盘，警惕阶段见顶与快速回撤。",
  HAMMER: "下跌后收出长下影小实体，表明盘中虽一度深跌但下方资金强力承接拉回，常出现在底部止跌区。",
  SHOOTING_STAR: "上涨后收出长上影小实体，表明冲高后遭遇集中获利了结，上方阻力沉重，警惕短线见顶。",
  MORNING_STAR: "由「大阴线 + 止跌星线 + 反攻大阳线」组成的三K线底部反转结构，代表空头衰竭、多头重新主导。",
  EVENING_STAR: "由「大阳线 + 滞涨星线 + 破位大阴线」组成的三K线顶部反转结构，常见于主升浪末端的转折拐点。",
  MA_GOLDEN_CROSS: "短期均线 MA5 自下而上穿越中期均线 MA20，表明短期平均持仓成本高于中期，趋势进入多头偏强区间。",
  MA_DEATH_CROSS: "短期均线 MA5 自上而下击穿中期均线 MA20，表明短线资金转弱、上方形成套牢压制，趋势偏空。",
  MACD_GOLDEN_CROSS: "快线 DIF 上穿慢线 DEA 且柱状图由负转正，反映上涨动能正在加速积聚。",
  MACD_DEATH_CROSS: "快线 DIF 下穿慢线 DEA 且柱状图由正转负，反映多头动能衰减、空头力量占优。",
  BOLL_SQUEEZE_UP: "布林带极度收窄代表多空波动压缩到极致，价格放量突破上轨往往意味着单边上涨行情启动。",
  BOLL_SQUEEZE_DOWN: "布林带收口蓄势后跌破下轨，通常意味着向下变盘加速，需严格防守止损。",
  BOX_BREAKOUT: "长期横盘震荡箱体筹码充分换手后向上突破箱体上沿，说明主力资金愿意给出更高溢价打开上升空间。",
  BOX_BREAKDOWN: "横盘震荡区间下沿被有效跌破，箱体内筹码转为套牢盘，容易引发止损盘踩踏。",
  DOUBLE_BOTTOM: "价格两次探底均获得支撑形成 W 底结构，突破中间颈线位后理论上具备等幅上涨空间。",
  DOUBLE_TOP: "价格两次冲高遇阻回落形成 M 头结构，跌破中间颈线位后确认双顶成立，警惕中级回调。",
};

const INDICATOR_HANDBOOK = [
  { name: "MA (5/10/20/60)", desc: "移动平均线。MA5/10看短线节奏，MA20为波段生命线，MA60为中期牛熊分界；多头排列（短在上、长在下）看强。" },
  { name: "BOLL (20,2)", desc: "布林带由上/中/下三轨组成。中轨为MA20，收口预示大变盘，开口后沿上轨运行为强势单边，跌破下轨为超卖或加速下跌。" },
  { name: "VWAP", desc: "成交量加权平均价（机构日内真实持仓成本线）。现价站稳VWAP上方说明当日买盘占优，反之说明筹码普遍被套。" },
  { name: "MACD (12,26,9)", desc: "趋势动能指标。DIF上穿DEA为金叉（零轴上方金叉最强），红绿柱拉长代表动能增强，顶底背离可提前预警拐点。" },
  { name: "RSI (6/12/24)", desc: "相对强弱指标（0~100）。高于80属超买区警惕回调，低于20属超卖区关注反弹，50上方为多头强势区。" },
  { name: "KDJ (9,3,3)", desc: "短线敏感随机指标。K/D在20以下金叉偏抄底，80以上死叉偏止盈；J线>100为极端超买，<0为极端超卖。" },
];

export function PatternRadarPanel() {
  const { colorScheme, selectedSymbol, watchlist, setSelectedSymbol } = useTapeStore();
  const colors = getUpDownColors(colorScheme);

  const [interval, setIntervalStr] = useState<"15m" | "1h" | "1d" | "1w">("1d");
  // "ALL" = all watchlist, "CURRENT" = follow selectedSymbol, or explicit symbol string
  const [targetMode, setTargetMode] = useState<string>("ALL");
  const [items, setItems] = useState<PatternSignalItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [showGuide, setShowGuide] = useState(false);

  const effectiveSymbol = targetMode === "CURRENT" ? selectedSymbol : targetMode === "ALL" ? null : targetMode;

  const scan = async () => {
    setLoading(true);
    try {
      if (effectiveSymbol) {
        const res = await fetch(
          `/api/patterns/${encodeURIComponent(effectiveSymbol)}?interval=${interval}&lookback=80`
        );
        if (res.ok) {
          const data: PatternSignalItem[] = await res.json();
          const name = watchlist[effectiveSymbol]?.profile.name || effectiveSymbol;
          setItems(data.map((d) => ({ ...d, name })));
        }
      } else {
        const res = await fetch(`/api/patterns/scan/all?interval=${interval}`);
        if (res.ok) {
          setItems(await res.json());
        }
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    scan();
  }, [interval, targetMode, targetMode === "CURRENT" ? selectedSymbol : ""]);

  const wlEntries = Object.values(watchlist);

  return (
    <div className="space-y-2 text-xs">
      {/* Controls Row */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {/* Target Symbol Filter */}
          <select
            value={targetMode}
            onChange={(e) => {
              const val = e.target.value;
              setTargetMode(val);
              if (val !== "ALL" && val !== "CURRENT") {
                setSelectedSymbol(val);
              }
            }}
            className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-100 text-[11px]"
            title="选择扫描全部自选或指定某只股票"
          >
            <option value="ALL">🌐 全部自选扫描</option>
            <option value="CURRENT">🎯 只看当前股 ({watchlist[selectedSymbol]?.profile.name || selectedSymbol})</option>
            {wlEntries.map((e) => (
              <option key={e.profile.symbol} value={e.profile.symbol}>
                指定: {e.profile.name} ({e.profile.symbol})
              </option>
            ))}
          </select>

          <div className="flex items-center gap-0.5">
            {(
              [
                { k: "15m", l: "15分" },
                { k: "1h", l: "1时" },
                { k: "1d", l: "日K" },
                { k: "1w", l: "周K" },
              ] as const
            ).map((iv) => (
              <button
                key={iv.k}
                onClick={() => setIntervalStr(iv.k)}
                className={`px-1.5 py-0.5 rounded text-[11px] font-mono ${
                  interval === iv.k
                    ? "bg-sky-500/20 text-sky-300 border border-sky-500/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {iv.l}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowGuide((v) => !v)}
            className={`flex items-center gap-1 px-2 py-0.5 rounded text-[11px] border transition ${
              showGuide
                ? "bg-amber-500/20 border-amber-500/40 text-amber-300"
                : "bg-slate-800/80 border-slate-700 text-slate-300 hover:text-slate-100"
            }`}
          >
            <BookOpen className="w-3 h-3" /> 图形与指标说明
          </button>
          <button
            onClick={scan}
            className="flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} /> 刷新
          </button>
        </div>
      </div>

      {/* Expandable Handbook (Indicators + Patterns) */}
      {showGuide && (
        <div className="p-2.5 rounded-lg bg-slate-950 border border-amber-500/30 space-y-2 text-[11px]">
          <div className="font-semibold text-amber-300 flex items-center justify-between">
            <span>📖 技术指标与图形含义速查手册</span>
            <span className="text-[10px] font-normal text-slate-400">客观量化信号，请结合成交量与止损纪律使用</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5">
            {INDICATOR_HANDBOOK.map((ind) => (
              <div key={ind.name} className="p-1.5 rounded bg-slate-900/70 border border-slate-800/80">
                <div className="font-semibold text-sky-300 font-mono">{ind.name}</div>
                <div className="text-slate-300 leading-snug mt-0.5">{ind.desc}</div>
              </div>
            ))}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5 pt-1 border-t border-slate-800">
            {Object.entries(PATTERN_MEANING).slice(0, 8).map(([code, meaning]) => (
              <div key={code} className="p-1.5 rounded bg-slate-900/50 border border-slate-800/60">
                <div className="font-semibold text-amber-200">{code}</div>
                <div className="text-slate-400 leading-snug mt-0.5">{meaning}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="text-center text-slate-500 py-6">正在扫描技术图形...</div>
      ) : items.length === 0 ? (
        <div className="text-center text-slate-500 py-6">
          {effectiveSymbol ? `${effectiveSymbol} 在当前周期近期暂无触发图形，可切换周期（如 15分 / 1时 / 日K）查看` : "当前周期暂无近期触发的技术图形信号"}
        </div>
      ) : (
        <div className="space-y-1.5">
          {items.map((item, idx) => {
            const isBull = item.direction === "BULLISH";
            const dt = new Date(item.open_time * 1000);
            const timeLabel =
              interval === "1d" || interval === "1w"
                ? dt.toLocaleDateString("zh-CN")
                : dt.toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
            const meaning = PATTERN_MEANING[item.pattern_code];

            return (
              <div
                key={`${item.symbol}-${item.pattern_code}-${item.open_time}-${idx}`}
                onClick={() => setSelectedSymbol(item.symbol)}
                className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 hover:border-slate-700 cursor-pointer transition space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span
                      className={`flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                        isBull ? `${colors.upBg} ${colors.upText}` : `${colors.downBg} ${colors.downText}`
                      }`}
                    >
                      {isBull ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
                      {item.name_cn}
                    </span>
                    <span className="font-semibold text-slate-100 truncate">{item.name || item.symbol}</span>
                    <span className="font-mono text-[10px] text-slate-400">{item.symbol}</span>
                    <span className="text-[10px] px-1 rounded bg-slate-800 text-slate-400">
                      {CATEGORY_LABEL[item.category] || item.category}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 shrink-0 font-mono text-[11px]">
                    <span className="text-sky-400 text-[10px]">置信 {Math.round(item.confidence * 100)}%</span>
                    <span className="text-slate-500 text-[10px]">{timeLabel}</span>
                  </div>
                </div>

                <div className="text-[11px] text-slate-200">{item.description}</div>

                {meaning && (
                  <div className="text-[11px] text-slate-400 bg-slate-900/70 px-2 py-1 rounded border-l-2 border-sky-500/60">
                    <span className="text-sky-300 font-medium">图形含义：</span>
                    {meaning}
                  </div>
                )}

                {/* Key Price Levels Bar */}
                <div className="flex flex-wrap items-center gap-2 pt-0.5 text-[10px] font-mono">
                  <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-200">
                    触发价: {item.price.toFixed(2)}
                  </span>
                  {item.key_level != null && (
                    <span className="px-1.5 py-0.5 rounded bg-sky-500/10 border border-sky-500/30 text-sky-300">
                      关键位: {item.key_level.toFixed(2)}
                    </span>
                  )}
                  {item.invalid_level != null && (
                    <span className="px-1.5 py-0.5 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300">
                      失效防守位: {item.invalid_level.toFixed(2)}
                    </span>
                  )}
                </div>
                {item.target_hint && (
                  <div className="text-[10px] text-amber-300/90">💡 价位参考：{item.target_hint}</div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
