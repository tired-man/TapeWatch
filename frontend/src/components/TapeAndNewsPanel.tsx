import { useState } from "react";
import { Newspaper, Zap } from "lucide-react";
import { getUpDownColors, useTapeStore } from "../store/useTapeStore";
import type { UnifiedTick } from "../types";

const EMPTY_TICKS: UnifiedTick[] = [];

interface Props {
  symbol: string;
}

export function TapeAndNewsPanel({ symbol }: Props) {
  const [tab, setTab] = useState<"TAPE" | "NEWS">("TAPE");
  const ticks = useTapeStore((s) => s.tapes[symbol]) ?? EMPTY_TICKS;
  const profile = useTapeStore((s) => s.watchlist[symbol]?.profile);
  const news = useTapeStore((s) => s.news);
  const colorScheme = useTapeStore((s) => s.colorScheme);
  const colors = getUpDownColors(colorScheme);

  const largeThreshold = profile?.large_order_threshold ?? 500_000;

  return (
    <div className="flex flex-col flex-1 min-h-0 bg-slate-900/70 border border-slate-800/80 rounded-lg overflow-hidden">
      <div className="flex items-center border-b border-slate-800/80 text-xs">
        <button
          onClick={() => setTab("TAPE")}
          className={`flex-1 flex items-center justify-center gap-1.5 py-2 font-medium transition ${
            tab === "TAPE" ? "bg-slate-800/80 text-sky-300 border-b-2 border-sky-400" : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <Zap className="w-3.5 h-3.5" /> 逐笔成交 Tape
        </button>
        <button
          onClick={() => setTab("NEWS")}
          className={`flex-1 flex items-center justify-center gap-1.5 py-2 font-medium transition ${
            tab === "NEWS" ? "bg-slate-800/80 text-sky-300 border-b-2 border-sky-400" : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <Newspaper className="w-3.5 h-3.5" /> 7x24 快讯 ({news.length})
        </button>
      </div>

      {tab === "TAPE" ? (
        <div className="flex-1 overflow-y-auto px-2 py-1 text-[11px] font-mono space-y-0.5">
          <div className="grid grid-cols-4 text-slate-500 px-1 pb-1 sticky top-0 bg-slate-900/95">
            <span>时间</span>
            <span className="text-right">成交价</span>
            <span className="text-right">量</span>
            <span className="text-right">成交额</span>
          </div>
          {ticks.map((t, idx) => {
            const isLarge = t.turnover >= largeThreshold;
            const isBuy = t.side === "BUY";
            const ts = new Date(t.timestamp * 1000).toLocaleTimeString("zh-CN", { hour12: false });
            return (
              <div
                key={`${t.timestamp}-${idx}`}
                className={`grid grid-cols-4 px-1 py-0.5 rounded ${
                  isLarge ? (isBuy ? `${colors.upBg} border border-amber-400/50 font-semibold` : `${colors.downBg} border border-amber-400/50 font-semibold`) : ""
                }`}
              >
                <span className="text-slate-400">{ts}</span>
                <span className={`text-right ${isBuy ? colors.upText : colors.downText}`}>
                  {isLarge ? "⚡" : ""}
                  {t.price.toFixed(2)}
                </span>
                <span className="text-right text-slate-200">{t.volume.toFixed(2)}</span>
                <span className="text-right text-slate-300">
                  {t.turnover >= 10000 ? `${(t.turnover / 10000).toFixed(1)}w` : t.turnover.toFixed(0)}
                </span>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto p-2 space-y-2 text-xs">
          {news.length === 0 ? (
            <div className="text-center text-slate-500 py-8">等待 7x24 财经快讯（可点击顶栏「突发快讯」演示）</div>
          ) : (
            news.map((n) => (
              <div key={n.id} className="p-2 rounded bg-slate-950/70 border border-slate-800/80 space-y-1">
                <div className="flex items-center justify-between text-[10px] text-slate-400">
                  <span className="font-semibold text-sky-400">{n.source}</span>
                  <span>{new Date(n.timestamp * 1000).toLocaleTimeString("zh-CN", { hour12: false })}</span>
                </div>
                <div className="text-slate-100 leading-snug">{n.title}</div>
                <div className="flex flex-wrap items-center gap-1 pt-0.5">
                  {n.sentiment_score != null && (
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-mono ${
                        n.sentiment_score > 0
                          ? `${colors.upBg} ${colors.upText}`
                          : n.sentiment_score < 0
                            ? `${colors.downBg} ${colors.downText}`
                            : "bg-slate-800 text-slate-400"
                      }`}
                    >
                      情绪 {n.sentiment_score > 0 ? `+${n.sentiment_score}` : n.sentiment_score}
                    </span>
                  )}
                  {n.symbols.map((s) => (
                    <span key={s} className="px-1.5 py-0.5 rounded bg-sky-500/15 text-sky-300 text-[10px] font-mono">
                      {s}
                    </span>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
