import { useEffect, useRef, useState } from "react";
import {
  ColorType,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type SeriesMarker,
  type Time,
} from "lightweight-charts";
import { getUpDownColors, useTapeStore } from "../store/useTapeStore";
import type { UnifiedKline } from "../types";

interface Props {
  symbol: string;
}

export function KlineChart({ symbol }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const vwapRef = useRef<ISeriesApi<"Line"> | null>(null);

  const [interval, setIntervalStr] = useState<"1m" | "5m" | "15m" | "1h">("5m");
  const colorScheme = useTapeStore((s) => s.colorScheme);
  const entry = useTapeStore((s) => s.watchlist[symbol]);
  const alerts = useTapeStore((s) => s.alerts);
  const colors = getUpDownColors(colorScheme);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: "#0b1120" },
        textColor: "#94a3b8",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "rgba(51, 65, 85, 0.25)" },
        horzLines: { color: "rgba(51, 65, 85, 0.25)" },
      },
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
        borderColor: "rgba(51, 65, 85, 0.5)",
      },
      rightPriceScale: {
        borderColor: "rgba(51, 65, 85, 0.5)",
      },
      crosshair: { mode: 0 },
    });

    const candle = chart.addCandlestickSeries({
      upColor: colors.upHex,
      downColor: colors.downHex,
      borderUpColor: colors.upHex,
      borderDownColor: colors.downHex,
      wickUpColor: colors.upHex,
      wickDownColor: colors.downHex,
    });

    const vwap = chart.addLineSeries({
      color: "#38bdf8",
      lineWidth: 2,
      priceLineVisible: false,
      title: "VWAP",
    });

    chartRef.current = chart;
    candleRef.current = candle;
    vwapRef.current = vwap;

    const ro = new ResizeObserver(() => {
      if (containerRef.current) {
        chart.applyOptions({
          width: containerRef.current.clientWidth,
          height: containerRef.current.clientHeight,
        });
      }
    });
    ro.observe(containerRef.current);

    return () => {
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
      candleRef.current = null;
      vwapRef.current = null;
    };
  }, [colors.upHex, colors.downHex]);

  // Fetch klines when symbol or interval changes
  useEffect(() => {
    let active = true;
    let fitted = false;
    const load = async () => {
      try {
        const res = await fetch(`/api/klines/${encodeURIComponent(symbol)}?interval=${interval}&limit=100`);
        if (!res.ok || !active) return;
        const bars: UnifiedKline[] = await res.json();
        if (!candleRef.current || !vwapRef.current) return;

        candleRef.current.setData(
          bars.map((b) => ({
            time: b.open_time as Time,
            open: b.open,
            high: b.high,
            low: b.low,
            close: b.close,
          }))
        );
        vwapRef.current.setData(
          bars
            .filter((b) => b.vwap != null)
            .map((b) => ({
              time: b.open_time as Time,
              value: b.vwap as number,
            }))
        );
        if (!fitted && bars.length > 0) {
          chartRef.current?.timeScale().fitContent();
          fitted = true;
        }
      } catch {
        // Ignore fetch errors
      }
    };
    load();
    const timer = window.setInterval(load, 4000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [symbol, interval]);

  // Overlay signal markers for current symbol
  useEffect(() => {
    if (!candleRef.current) return;
    const symAlerts = alerts.filter((a) => a.symbol === symbol).slice(0, 12);
    const bucketSec = interval === "1m" ? 60 : interval === "5m" ? 300 : interval === "15m" ? 900 : 3600;
    const markers: SeriesMarker<Time>[] = symAlerts
      .map((a) => ({
        time: (Math.floor(a.timestamp / bucketSec) * bucketSec) as Time,
        position: (a.direction === "BEARISH" ? "aboveBar" : "belowBar") as "aboveBar" | "belowBar",
        color: a.tier === "P0" ? "#f43f5e" : "#38bdf8",
        shape: (a.direction === "BEARISH" ? "arrowDown" : "arrowUp") as "arrowDown" | "arrowUp",
        text: `${a.tier} ${a.rule_type}`,
      }))
      .sort((a, b) => Number(a.time) - Number(b.time));
    candleRef.current.setMarkers(markers);
  }, [alerts, symbol, interval]);

  const tech = entry?.tech;
  return (
    <div className="flex h-full flex-col bg-[#0b1120] border border-slate-800/80 rounded-lg overflow-hidden">
      <div className="flex items-center justify-between px-3 py-1.5 border-b border-slate-800/80 bg-slate-900/60 text-xs">
        <div className="flex items-center gap-3">
          <span className="font-semibold text-slate-100">{entry?.profile.name || symbol}</span>
          <span className="text-slate-400 font-mono">{symbol}</span>
          {tech?.vwap && <span className="text-sky-400 font-mono">VWAP {tech.vwap}</span>}
          {tech?.rsi14 != null && <span className="text-amber-300 font-mono">RSI14 {tech.rsi14}</span>}
          {tech?.rvol != null && <span className="text-violet-300 font-mono">RVOL {tech.rvol}x</span>}
        </div>
        <div className="flex items-center gap-1">
          {(["1m", "5m", "15m", "1h"] as const).map((iv) => (
            <button
              key={iv}
              onClick={() => setIntervalStr(iv)}
              className={`px-2 py-0.5 rounded text-[11px] font-mono transition ${
                interval === iv ? "bg-sky-500/20 text-sky-300 border border-sky-500/40" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {iv}
            </button>
          ))}
        </div>
      </div>
      <div ref={containerRef} className="flex-1 min-h-[220px]" />
    </div>
  );
}
