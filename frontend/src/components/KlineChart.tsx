import { useEffect, useRef, useState } from "react";
import {
  ColorType,
  createChart,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type SeriesMarker,
  type Time,
} from "lightweight-charts";
import { getUpDownColors, useTapeStore } from "../store/useTapeStore";
import type { UnifiedKline } from "../types";
import { calcBOLL, calcKDJ, calcMACD, calcRSI, calcSMA } from "../utils/indicators";

type IntervalKey = "1m" | "5m" | "15m" | "1h" | "1d" | "1w" | "1M" | "1Y";
type SubIndicator = "VOL" | "MACD" | "RSI" | "KDJ";

const INTERVALS: { key: IntervalKey; label: string }[] = [
  { key: "1m", label: "1分" },
  { key: "5m", label: "5分" },
  { key: "15m", label: "15分" },
  { key: "1h", label: "1时" },
  { key: "1d", label: "日K" },
  { key: "1w", label: "周K" },
  { key: "1M", label: "月K" },
  { key: "1Y", label: "年K" },
];

interface Props {
  symbol: string;
}

export function KlineChart({ symbol }: Props) {
  const mainContainerRef = useRef<HTMLDivElement | null>(null);
  const subContainerRef = useRef<HTMLDivElement | null>(null);
  const mainChartRef = useRef<IChartApi | null>(null);
  const subChartRef = useRef<IChartApi | null>(null);

  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const vwapRef = useRef<ISeriesApi<"Line"> | null>(null);
  const ma5Ref = useRef<ISeriesApi<"Line"> | null>(null);
  const ma10Ref = useRef<ISeriesApi<"Line"> | null>(null);
  const ma20Ref = useRef<ISeriesApi<"Line"> | null>(null);
  const ma60Ref = useRef<ISeriesApi<"Line"> | null>(null);
  const bollUpRef = useRef<ISeriesApi<"Line"> | null>(null);
  const bollMidRef = useRef<ISeriesApi<"Line"> | null>(null);
  const bollLowRef = useRef<ISeriesApi<"Line"> | null>(null);

  const subHistRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const subLine1Ref = useRef<ISeriesApi<"Line"> | null>(null);
  const subLine2Ref = useRef<ISeriesApi<"Line"> | null>(null);
  const subLine3Ref = useRef<ISeriesApi<"Line"> | null>(null);

  const [interval, setIntervalStr] = useState<IntervalKey>("1d");
  const [showMA, setShowMA] = useState(true);
  const [showBOLL, setShowBOLL] = useState(false);
  const [showVWAP, setShowVWAP] = useState(false);
  const [showPatterns, setShowPatterns] = useState(true);
  const [subInd, setSubInd] = useState<SubIndicator>("MACD");
  const [bars, setBars] = useState<UnifiedKline[]>([]);
  const [patterns, setPatterns] = useState<
    { open_time: number; name_cn: string; direction: "BULLISH" | "BEARISH" | "NEUTRAL"; tier: string }[]
  >([]);

  const colorScheme = useTapeStore((s) => s.colorScheme);
  const entry = useTapeStore((s) => s.watchlist[symbol]);
  const alerts = useTapeStore((s) => s.alerts);
  const colors = getUpDownColors(colorScheme);

  // Initialize main + sub charts
  useEffect(() => {
    if (!mainContainerRef.current || !subContainerRef.current) return;

    const baseOpts = {
      layout: {
        background: { type: ColorType.Solid, color: "#0b1120" },
        textColor: "#94a3b8",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "rgba(51, 65, 85, 0.22)" },
        horzLines: { color: "rgba(51, 65, 85, 0.22)" },
      },
      rightPriceScale: {
        borderColor: "rgba(51, 65, 85, 0.5)",
      },
      crosshair: { mode: 0 },
    };

    const mainChart = createChart(mainContainerRef.current, {
      ...baseOpts,
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
        borderColor: "rgba(51, 65, 85, 0.5)",
        visible: false,
      },
    });

    const subChart = createChart(subContainerRef.current, {
      ...baseOpts,
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
        borderColor: "rgba(51, 65, 85, 0.5)",
      },
    });

    // Main series
    candleRef.current = mainChart.addCandlestickSeries({
      upColor: colors.upHex,
      downColor: colors.downHex,
      borderUpColor: colors.upHex,
      borderDownColor: colors.downHex,
      wickUpColor: colors.upHex,
      wickDownColor: colors.downHex,
    });

    const lineOpt = (color: string, style = LineStyle.Solid) => ({
      color,
      lineWidth: 1 as const,
      lineStyle: style,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    vwapRef.current = mainChart.addLineSeries({ ...lineOpt("#38bdf8"), lineWidth: 2 });
    ma5Ref.current = mainChart.addLineSeries(lineOpt("#facc15"));
    ma10Ref.current = mainChart.addLineSeries(lineOpt("#c084fc"));
    ma20Ref.current = mainChart.addLineSeries(lineOpt("#38bdf8"));
    ma60Ref.current = mainChart.addLineSeries(lineOpt("#fb923c"));
    bollUpRef.current = mainChart.addLineSeries(lineOpt("#f472b6", LineStyle.Dashed));
    bollMidRef.current = mainChart.addLineSeries(lineOpt("#94a3b8", LineStyle.Dotted));
    bollLowRef.current = mainChart.addLineSeries(lineOpt("#2dd4bf", LineStyle.Dashed));

    // Sub-chart series
    subHistRef.current = subChart.addHistogramSeries({
      priceLineVisible: false,
      lastValueVisible: false,
    });
    subLine1Ref.current = subChart.addLineSeries(lineOpt("#facc15"));
    subLine2Ref.current = subChart.addLineSeries(lineOpt("#38bdf8"));
    subLine3Ref.current = subChart.addLineSeries(lineOpt("#c084fc"));

    // Sync logical range between main & sub charts
    let syncing = false;
    mainChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (syncing || !range) return;
      syncing = true;
      subChart.timeScale().setVisibleLogicalRange(range);
      syncing = false;
    });
    subChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (syncing || !range) return;
      syncing = true;
      mainChart.timeScale().setVisibleLogicalRange(range);
      syncing = false;
    });

    mainChartRef.current = mainChart;
    subChartRef.current = subChart;

    const ro = new ResizeObserver(() => {
      if (mainContainerRef.current) {
        mainChart.applyOptions({
          width: mainContainerRef.current.clientWidth,
          height: mainContainerRef.current.clientHeight,
        });
      }
      if (subContainerRef.current) {
        subChart.applyOptions({
          width: subContainerRef.current.clientWidth,
          height: subContainerRef.current.clientHeight,
        });
      }
    });
    ro.observe(mainContainerRef.current);
    ro.observe(subContainerRef.current);

    return () => {
      ro.disconnect();
      mainChart.remove();
      subChart.remove();
      mainChartRef.current = null;
      subChartRef.current = null;
    };
  }, [colors.upHex, colors.downHex]);

  // Fetch klines + technical patterns when symbol or interval changes
  useEffect(() => {
    let active = true;
    let fitted = false;
    const load = async () => {
      try {
        const [resK, resP] = await Promise.all([
          fetch(`/api/klines/${encodeURIComponent(symbol)}?interval=${interval}&limit=120`),
          fetch(`/api/patterns/${encodeURIComponent(symbol)}?interval=${interval}&lookback=50`),
        ]);
        if (!active) return;
        if (resK.ok) {
          const data: UnifiedKline[] = await resK.json();
          if (active) {
            setBars(data);
            if (!fitted && data.length > 0) {
              setTimeout(() => {
                mainChartRef.current?.timeScale().fitContent();
                subChartRef.current?.timeScale().fitContent();
              }, 30);
              fitted = true;
            }
          }
        }
        if (resP.ok) {
          const pData = await resP.json();
          if (active) setPatterns(pData);
        }
      } catch {
        // Ignore fetch errors
      }
    };
    load();
    const pollMs = ["1d", "1w", "1M", "1Y"].includes(interval) ? 15000 : 4000;
    const timer = window.setInterval(load, pollMs);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [symbol, interval]);

  // Render candles + main overlays + sub-chart indicator whenever bars or toggles change
  useEffect(() => {
    if (!candleRef.current) return;
    candleRef.current.setData(
      bars.map((b) => ({
        time: b.open_time as Time,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      }))
    );

    vwapRef.current?.setData(
      showVWAP
        ? bars.filter((b) => b.vwap != null).map((b) => ({ time: b.open_time as Time, value: b.vwap as number }))
        : []
    );

    if (showMA) {
      ma5Ref.current?.setData(calcSMA(bars, 5));
      ma10Ref.current?.setData(calcSMA(bars, 10));
      ma20Ref.current?.setData(calcSMA(bars, 20));
      ma60Ref.current?.setData(calcSMA(bars, 60));
    } else {
      ma5Ref.current?.setData([]);
      ma10Ref.current?.setData([]);
      ma20Ref.current?.setData([]);
      ma60Ref.current?.setData([]);
    }

    if (showBOLL) {
      const boll = calcBOLL(bars, 20, 2);
      bollUpRef.current?.setData(boll.upper);
      bollMidRef.current?.setData(boll.mid);
      bollLowRef.current?.setData(boll.lower);
    } else {
      bollUpRef.current?.setData([]);
      bollMidRef.current?.setData([]);
      bollLowRef.current?.setData([]);
    }

    // Sub-chart rendering
    if (subInd === "VOL") {
      subHistRef.current?.setData(
        bars.map((b) => ({
          time: b.open_time as Time,
          value: b.volume,
          color: b.close >= b.open ? `${colors.upHex}aa` : `${colors.downHex}aa`,
        }))
      );
      subLine1Ref.current?.setData([]);
      subLine2Ref.current?.setData([]);
      subLine3Ref.current?.setData([]);
    } else if (subInd === "MACD") {
      const m = calcMACD(bars, colors.upHex, colors.downHex);
      subHistRef.current?.setData(m.hist);
      subLine1Ref.current?.setData(m.dif);
      subLine2Ref.current?.setData(m.dea);
      subLine3Ref.current?.setData([]);
    } else if (subInd === "RSI") {
      subHistRef.current?.setData([]);
      subLine1Ref.current?.setData(calcRSI(bars, 6));
      subLine2Ref.current?.setData(calcRSI(bars, 12));
      subLine3Ref.current?.setData(calcRSI(bars, 24));
    } else if (subInd === "KDJ") {
      const kdj = calcKDJ(bars, 9);
      subHistRef.current?.setData([]);
      subLine1Ref.current?.setData(kdj.kLine);
      subLine2Ref.current?.setData(kdj.dLine);
      subLine3Ref.current?.setData(kdj.jLine);
    }
  }, [bars, showMA, showBOLL, showVWAP, subInd, colors.upHex, colors.downHex]);

  // Overlay technical pattern markers + intraday alert markers
  useEffect(() => {
    if (!candleRef.current) return;
    const markers: SeriesMarker<Time>[] = [];
    const barTimes = new Set(bars.map((b) => b.open_time));

    if (showPatterns) {
      for (const p of patterns.slice(0, 14)) {
        if (!barTimes.has(p.open_time)) continue;
        const isBull = p.direction === "BULLISH";
        markers.push({
          time: p.open_time as Time,
          position: isBull ? "belowBar" : "aboveBar",
          color: isBull ? colors.upHex : colors.downHex,
          shape: isBull ? "arrowUp" : "arrowDown",
          text: p.name_cn,
        });
      }
    }

    if (!["1d", "1w", "1M", "1Y"].includes(interval)) {
      const symAlerts = alerts.filter((a) => a.symbol === symbol).slice(0, 8);
      const bucketSec = interval === "1m" ? 60 : interval === "5m" ? 300 : interval === "15m" ? 900 : 3600;
      for (const a of symAlerts) {
        const t = Math.floor(a.timestamp / bucketSec) * bucketSec;
        if (!barTimes.has(t)) continue;
        markers.push({
          time: t as Time,
          position: a.direction === "BEARISH" ? "aboveBar" : "belowBar",
          color: a.tier === "P0" ? "#f43f5e" : "#38bdf8",
          shape: a.direction === "BEARISH" ? "arrowDown" : "arrowUp",
          text: `${a.tier} ${a.rule_type}`,
        });
      }
    }

    markers.sort((a, b) => Number(a.time) - Number(b.time));
    candleRef.current.setMarkers(markers);
  }, [alerts, patterns, bars, showPatterns, symbol, interval, colors.upHex, colors.downHex]);

  // Latest indicator legend values
  const lastMa5 = calcSMA(bars, 5).at(-1)?.value;
  const lastMa10 = calcSMA(bars, 10).at(-1)?.value;
  const lastMa20 = calcSMA(bars, 20).at(-1)?.value;
  const lastMa60 = calcSMA(bars, 60).at(-1)?.value;

  return (
    <div className="flex h-full flex-col bg-[#0b1120] border border-slate-800/80 rounded-lg overflow-hidden">
      {/* Row 1: Symbol + Timeframes */}
      <div className="flex items-center justify-between px-3 py-1.5 border-b border-slate-800/80 bg-slate-900/60 text-xs gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className="font-semibold text-slate-100 truncate">{entry?.profile.name || symbol}</span>
          <span className="text-slate-400 font-mono text-[11px]">{symbol}</span>
        </div>
        <div className="flex items-center gap-0.5 overflow-x-auto">
          {INTERVALS.map((iv) => (
            <button
              key={iv.key}
              onClick={() => setIntervalStr(iv.key)}
              className={`px-1.5 py-0.5 rounded text-[11px] font-mono whitespace-nowrap transition ${
                interval === iv.key
                  ? "bg-sky-500/25 text-sky-300 border border-sky-500/40 font-semibold"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {iv.label}
            </button>
          ))}
        </div>
      </div>

      {/* Row 2: Main Overlays + Sub-Indicator Toggles + MA Legend */}
      <div className="flex items-center justify-between px-3 py-1 border-b border-slate-800/60 bg-slate-950/60 text-[11px] gap-2">
        <div className="flex items-center gap-2 font-mono overflow-x-auto">
          <button
            onClick={() => setShowMA((v) => !v)}
            className={`px-1.5 py-0.5 rounded border ${
              showMA ? "bg-amber-500/15 border-amber-500/40 text-amber-300" : "border-slate-800 text-slate-500"
            }`}
          >
            MA
          </button>
          <button
            onClick={() => setShowBOLL((v) => !v)}
            className={`px-1.5 py-0.5 rounded border ${
              showBOLL ? "bg-pink-500/15 border-pink-500/40 text-pink-300" : "border-slate-800 text-slate-500"
            }`}
          >
            BOLL
          </button>
          <button
            onClick={() => setShowVWAP((v) => !v)}
            className={`px-1.5 py-0.5 rounded border ${
              showVWAP ? "bg-sky-500/15 border-sky-500/40 text-sky-300" : "border-slate-800 text-slate-500"
            }`}
          >
            VWAP
          </button>
          <button
            onClick={() => setShowPatterns((v) => !v)}
            className={`px-1.5 py-0.5 rounded border whitespace-nowrap ${
              showPatterns ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300" : "border-slate-800 text-slate-500"
            }`}
          >
            形态标注{patterns.length > 0 ? `(${patterns.length})` : ""}
          </button>

          {showMA && (
            <div className="hidden xl:flex items-center gap-2 text-[10px] pl-1">
              {lastMa5 != null && <span className="text-yellow-400">MA5:{lastMa5.toFixed(2)}</span>}
              {lastMa10 != null && <span className="text-purple-400">MA10:{lastMa10.toFixed(2)}</span>}
              {lastMa20 != null && <span className="text-sky-400">MA20:{lastMa20.toFixed(2)}</span>}
              {lastMa60 != null && <span className="text-orange-400">MA60:{lastMa60.toFixed(2)}</span>}
            </div>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0 font-mono">
          <span className="text-slate-500 text-[10px]">副图:</span>
          {(["VOL", "MACD", "RSI", "KDJ"] as SubIndicator[]).map((ind) => (
            <button
              key={ind}
              onClick={() => setSubInd(ind)}
              className={`px-1.5 py-0.5 rounded text-[10px] transition ${
                subInd === ind
                  ? "bg-slate-700 text-sky-300 font-semibold"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {ind}
            </button>
          ))}
        </div>
      </div>

      {/* Main Candlestick + Overlays */}
      <div ref={mainContainerRef} className="flex-[7] min-h-[155px]" />

      {/* Synchronized Sub-Chart (VOL / MACD / RSI / KDJ) */}
      <div className="flex-[3] min-h-[75px] border-t border-slate-800/70 relative">
        <div className="absolute top-0.5 left-2 z-10 text-[10px] font-mono text-slate-400 pointer-events-none flex items-center gap-2">
          {subInd === "VOL" && <span>VOL 成交量 · 放量突破确认资金真伪，缩量回踩看承接</span>}
          {subInd === "MACD" && (
            <span>
              MACD(12,26,9) <span className="text-yellow-400">DIF</span> <span className="text-sky-400">DEA</span> · 金叉动能转多，死叉转空，柱长看力度
            </span>
          )}
          {subInd === "RSI" && (
            <span>
              <span className="text-yellow-400">RSI6</span> <span className="text-sky-400">RSI12</span>{" "}
              <span className="text-purple-400">RSI24</span> · &gt;80超买警惕回撤，&lt;20超卖关注反弹
            </span>
          )}
          {subInd === "KDJ" && (
            <span>
              KDJ(9,3,3) <span className="text-yellow-400">K</span> <span className="text-sky-400">D</span>{" "}
              <span className="text-purple-400">J</span> · 低位金叉抄底，高位死叉止盈，J&gt;100极度超买
            </span>
          )}
        </div>
        <div ref={subContainerRef} className="w-full h-full" />
      </div>
    </div>
  );
}
