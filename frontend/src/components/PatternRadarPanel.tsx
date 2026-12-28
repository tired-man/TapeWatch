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

const PATTERN_HANDBOOK = [
  { name: "W底颈线突破 / M头跌破", dir: "多/空", rule: "两个相近低点(或高点)构成双底/双顶，放量突破中间颈线确认；失效位为颈线回踩失守或前低/前高。" },
  { name: "箱体平台突破 / 破位", dir: "多/空", rule: "近20根K线振幅收敛在7.5%以内横盘蓄势，实体突破箱体上/下沿；以箱体边界作为关键支撑/阻力参考。" },
  { name: "布林收口上破 / 下破", dir: "多/空", rule: "布林带(20,2)带宽收窄后收盘价突破上轨或跌破下轨，标志波动率扩张变盘启动。" },
  { name: "看涨吞没 / 看跌吞没", dir: "多/空", rule: "后一根K线实体完全包覆前一根反向实体，配合成交量放大说明多空力量瞬间逆转，以吞没K线极值作为防守位。" },
  { name: "早晨之星 / 黄昏之星", dir: "多/空", rule: "三根K线反转组合（长阴+小星线+长阳，或反之），常出现在波段末端，收盘站回第一根中点以上确认。" },
  { name: "底部锤子线 / 高位流星线", dir: "多/空", rule: "阶段低位长下影（≥实体2.2倍）表明下方承接强；阶段高位长上影表明上方抛压重。" },
  { name: "均线金叉 / 死叉 (MA5/20)", dir: "多/空", rule: "短期均线MA5上穿/下穿中期均线MA20，反映中期趋势方向切换，交叉价位为重要多空分水岭。" },
  { name: "MACD金叉 / 死叉", dir: "多/空", rule: "DIF上穿/下穿DEA且红绿柱翻向，用于辅助确认趋势动能强弱。" },
];

export function PatternRadarPanel() {
  const { colorScheme, setSelectedSymbol } = useTapeStore();
  const colors = getUpDownColors(colorScheme);

  const [interval, setIntervalStr] = useState<"15m" | "1h" | "1d" | "1w">("1d");
  const [items, setItems] = useState<PatternSignalItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [showGuide, setShowGuide] = useState(false);

  const scan = async () => {
    setLoading(true);
    try {
      const res = await fetch(`/api/patterns/scan/all?interval=${interval}`);
      if (res.ok) {
        setItems(await res.json());
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    scan();
  }, [interval]);

  return (
    <div className="space-y-2 text-xs">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          <span className="text-slate-400 text-[11px] mr-1">扫描周期:</span>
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
              className={`px-2 py-0.5 rounded text-[11px] font-mono ${
                interval === iv.k
                  ? "bg-sky-500/20 text-sky-300 border border-sky-500/40"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {iv.l}
            </button>
          ))}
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
            <BookOpen className="w-3 h-3" /> 图形与价位说明
          </button>
          <button
            onClick={scan}
            className="flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} /> 刷新
          </button>
        </div>
      </div>

      {showGuide && (
        <div className="p-2.5 rounded-lg bg-slate-950 border border-amber-500/30 space-y-1.5 text-[11px]">
          <div className="font-semibold text-amber-300 flex items-center justify-between">
            <span>📖 技术图形判断逻辑与关键价位说明</span>
            <span className="text-[10px] font-normal text-slate-400">仅供参考，请结合成交量与止损纪律使用</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5">
            {PATTERN_HANDBOOK.map((g) => (
              <div key={g.name} className="p-1.5 rounded bg-slate-900/70 border border-slate-800/80">
                <div className="font-semibold text-slate-100">{g.name}</div>
                <div className="text-slate-400 leading-snug mt-0.5">{g.rule}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {loading && items.length === 0 ? (
        <div className="text-center text-slate-500 py-6">正在扫描全自选技术图形...</div>
      ) : items.length === 0 ? (
        <div className="text-center text-slate-500 py-6">当前周期暂无近期触发的技术图形信号，可切换周期重试</div>
      ) : (
        <div className="space-y-1.5">
          {items.map((item, idx) => {
            const isBull = item.direction === "BULLISH";
            const dt = new Date(item.open_time * 1000);
            const timeLabel =
              interval === "1d" || interval === "1w"
                ? dt.toLocaleDateString("zh-CN")
                : dt.toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });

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

                <div className="text-[11px] text-slate-300">{item.description}</div>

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
                  <div className="text-[10px] text-slate-400">💡 价位参考：{item.target_hint}</div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
