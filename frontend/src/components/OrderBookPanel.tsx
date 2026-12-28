import { getUpDownColors, useTapeStore } from "../store/useTapeStore";

interface Props {
  symbol: string;
}

export function OrderBookPanel({ symbol }: Props) {
  const book = useTapeStore((s) => s.orderbooks[symbol]);
  const colorScheme = useTapeStore((s) => s.colorScheme);
  const colors = getUpDownColors(colorScheme);

  const asks = (book?.asks || []).slice(0, 6).reverse();
  const bids = (book?.bids || []).slice(0, 6);
  const allVols = [...asks, ...bids].map((l) => l.volume);
  const maxVol = Math.max(...allVols, 1);
  const avgVol = allVols.length ? allVols.reduce((a, b) => a + b, 0) / allVols.length : 1;
  const obi = book?.obi ?? 0;
  const bidPct = Math.round(((obi + 1) / 2) * 100);

  return (
    <div className="flex flex-col bg-slate-900/70 border border-slate-800/80 rounded-lg overflow-hidden">
      <div className="flex items-center justify-between px-3 py-1.5 border-b border-slate-800/80 text-xs">
        <span className="font-semibold text-slate-200">盘口深度 OrderBook</span>
        <span className={`font-mono text-[11px] ${obi >= 0 ? colors.upText : colors.downText}`}>
          OBI {(obi * 100).toFixed(1)}%
        </span>
      </div>

      {/* OBI imbalance progress bar */}
      <div className="px-3 pt-1.5 pb-1">
        <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden flex">
          <div className={`${colors.upBar} transition-all duration-200`} style={{ width: `${bidPct}%` }} />
          <div className={`${colors.downBar} transition-all duration-200`} style={{ width: `${100 - bidPct}%` }} />
        </div>
      </div>

      <div className="px-2 pb-2 text-[11px] font-mono space-y-0.5">
        <div className="grid grid-cols-3 text-slate-500 px-1 pb-0.5">
          <span>价位</span>
          <span className="text-right">挂单量</span>
          <span className="text-right">档位</span>
        </div>

        {/* Asks */}
        {asks.map((lvl, idx) => {
          const isWall = lvl.volume >= avgVol * 3.5;
          const pct = Math.min(100, (lvl.volume / maxVol) * 100);
          return (
            <div key={`a-${idx}`} className="relative grid grid-cols-3 px-1 py-0.5 rounded overflow-hidden">
              <div
                className={`absolute inset-y-0 right-0 ${colors.downBg} opacity-75`}
                style={{ width: `${pct}%` }}
              />
              <span className={`relative ${colors.downText}`}>{lvl.price.toFixed(2)}</span>
              <span className={`relative text-right ${isWall ? "text-amber-300 font-bold" : "text-slate-200"}`}>
                {lvl.volume.toFixed(1)} {isWall ? "🧱" : ""}
              </span>
              <span className="relative text-right text-slate-500">卖{asks.length - idx}</span>
            </div>
          );
        })}

        <div className="border-t border-slate-800 my-1" />

        {/* Bids */}
        {bids.map((lvl, idx) => {
          const isWall = lvl.volume >= avgVol * 3.5;
          const pct = Math.min(100, (lvl.volume / maxVol) * 100);
          return (
            <div key={`b-${idx}`} className="relative grid grid-cols-3 px-1 py-0.5 rounded overflow-hidden">
              <div
                className={`absolute inset-y-0 right-0 ${colors.upBg} opacity-75`}
                style={{ width: `${pct}%` }}
              />
              <span className={`relative ${colors.upText}`}>{lvl.price.toFixed(2)}</span>
              <span className={`relative text-right ${isWall ? "text-amber-300 font-bold" : "text-slate-200"}`}>
                {lvl.volume.toFixed(1)} {isWall ? "🧱" : ""}
              </span>
              <span className="relative text-right text-slate-500">买{idx + 1}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
