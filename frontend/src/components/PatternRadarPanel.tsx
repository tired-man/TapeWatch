import { useEffect, useState } from "react";
import { RefreshCw, TrendingDown, TrendingUp } from "lucide-react";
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
  description: string;
}

const CATEGORY_LABEL: Record<string, string> = {
  CANDLESTICK: "K线形态",
  STRUCTURE: "结构突破",
  INDICATOR: "指标共振",
};

export function PatternRadarPanel() {
  const { colorScheme, setSelectedSymbol } = useTapeStore();
  const colors = getUpDownColors(colorScheme);

  const [interval, setIntervalStr] = useState<"15m" | "1h" | "1d" | "1w">("1d");
  const [items, setItems] = useState<PatternSignalItem[]>([]);
  const [loading, setLoading] = useState(false);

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
      <div className="flex items-center justify-between">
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
        <button
          onClick={scan}
          className="flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200"
        >
          <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} /> 重新扫描
        </button>
      </div>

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
                className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 hover:border-slate-700 cursor-pointer transition space-y-1"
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
                    <span className="text-slate-300">{item.price.toFixed(2)}</span>
                    <span className="text-sky-400 text-[10px]">置信 {Math.round(item.confidence * 100)}%</span>
                    <span className="text-slate-500 text-[10px]">{timeLabel}</span>
                  </div>
                </div>
                <div className="text-[11px] text-slate-300">{item.description}</div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
