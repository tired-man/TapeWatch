import { useEffect, useState } from "react";
import { Building2, ChevronDown, ChevronRight, RefreshCw } from "lucide-react";
import { getUpDownColors, useTapeStore } from "../store/useTapeStore";

interface LhbRow {
  symbol: string;
  code: string;
  name: string;
  trade_date: string;
  close_price: number;
  change_rate: number;
  explanation: string;
  net_amt: number;
  buy_amt: number;
  sell_amt: number;
  turnover_rate: number;
}

interface SeatItem {
  dept: string;
  buy: number;
  sell: number;
  net: number;
  is_institution: boolean;
}

interface SeatDetail {
  buy_seats: SeatItem[];
  sell_seats: SeatItem[];
}

function fmtAmt(v: number) {
  const abs = Math.abs(v);
  if (abs >= 1e8) return `${(v / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${(v / 1e4).toFixed(0)}万`;
  return v.toFixed(0);
}

export function LhbPanel() {
  const { colorScheme, selectedSymbol, watchlist, setSelectedSymbol, addWatchlistItem } = useTapeStore();
  const colors = getUpDownColors(colorScheme);

  const [scope, setScope] = useState<"ALL" | "CURRENT">("ALL");
  const [rows, setRows] = useState<LhbRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const [seatsMap, setSeatsMap] = useState<Record<string, SeatDetail>>({});

  const loadList = async () => {
    setLoading(true);
    try {
      const qs =
        scope === "CURRENT" && selectedSymbol.startsWith("CN:")
          ? `?symbol=${encodeURIComponent(selectedSymbol)}&limit=20`
          : "?limit=35";
      const res = await fetch(`/api/lhb${qs}`);
      if (res.ok) {
        setRows(await res.json());
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadList();
  }, [scope, selectedSymbol]);

  const toggleExpand = async (row: LhbRow) => {
    const key = `${row.code}_${row.trade_date}`;
    if (expandedKey === key) {
      setExpandedKey(null);
      return;
    }
    setExpandedKey(key);
    if (!seatsMap[key]) {
      const res = await fetch(`/api/lhb/seats?code=${encodeURIComponent(row.code)}&trade_date=${encodeURIComponent(row.trade_date)}`);
      if (res.ok) {
        const data: SeatDetail = await res.json();
        setSeatsMap((prev) => ({ ...prev, [key]: data }));
      }
    }
  };

  const watchStock = async (row: LhbRow, e: React.MouseEvent) => {
    e.stopPropagation();
    if (watchlist[row.symbol]) {
      setSelectedSymbol(row.symbol);
    } else {
      await addWatchlistItem({
        symbol: row.symbol,
        name: row.name,
        market: "CN_STOCK",
        currency: "CNY",
        tick_size: 0.01,
        price_limit_pct: row.code.startsWith("30") || row.code.startsWith("68") ? 0.2 : 0.1,
        large_order_threshold: 2_000_000,
      });
    }
  };

  return (
    <div className="space-y-2 text-xs">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5">
          <button
            onClick={() => setScope("ALL")}
            className={`px-2 py-0.5 rounded text-[11px] ${
              scope === "ALL" ? "bg-amber-500/20 text-amber-300 border border-amber-500/40" : "text-slate-400 hover:text-slate-200"
            }`}
          >
            全市场最新龙虎榜
          </button>
          <button
            onClick={() => setScope("CURRENT")}
            disabled={!selectedSymbol.startsWith("CN:")}
            className={`px-2 py-0.5 rounded text-[11px] disabled:opacity-40 ${
              scope === "CURRENT" ? "bg-amber-500/20 text-amber-300 border border-amber-500/40" : "text-slate-400 hover:text-slate-200"
            }`}
            title="查看当前选中 A 股的历史上榜记录"
          >
            当前个股记录
          </button>
        </div>
        <button
          onClick={loadList}
          className="flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200"
        >
          <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} /> 刷新
        </button>
      </div>

      {loading && rows.length === 0 ? (
        <div className="text-center text-slate-500 py-6">正在拉取最新 A 股龙虎榜数据...</div>
      ) : rows.length === 0 ? (
        <div className="text-center text-slate-500 py-6">暂无龙虎榜上榜记录</div>
      ) : (
        <div className="space-y-1.5">
          {rows.map((row) => {
            const key = `${row.code}_${row.trade_date}`;
            const isOpen = expandedKey === key;
            const detail = seatsMap[key];
            return (
              <div key={key} className="rounded-lg bg-slate-950/70 border border-slate-800 overflow-hidden">
                <div
                  onClick={() => toggleExpand(row)}
                  className="px-2.5 py-2 flex items-center justify-between gap-2 cursor-pointer hover:bg-slate-800/40"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    {isOpen ? <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" /> : <ChevronRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />}
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="font-semibold text-slate-100">{row.name}</span>
                        <span className="font-mono text-[10px] text-slate-400">{row.code}</span>
                        <span className="font-mono text-[10px] text-slate-500">{row.trade_date}</span>
                        <span className="text-[10px] px-1 rounded bg-slate-800 text-slate-400">
                          换手 {row.turnover_rate}%
                        </span>
                      </div>
                      <div className="text-[10px] text-slate-400 truncate mt-0.5" title={row.explanation}>
                        {row.explanation}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0 font-mono">
                    <div className="text-right">
                      <div className={`text-xs font-semibold ${row.change_rate >= 0 ? colors.upText : colors.downText}`}>
                        {row.close_price.toFixed(2)} ({row.change_rate >= 0 ? "+" : ""}
                        {row.change_rate.toFixed(2)}%)
                      </div>
                      <div className={`text-[10px] ${row.net_amt >= 0 ? colors.upText : colors.downText}`}>
                        净买 {row.net_amt >= 0 ? "+" : ""}
                        {fmtAmt(row.net_amt)}
                      </div>
                    </div>
                    <button
                      onClick={(e) => watchStock(row, e)}
                      className="px-1.5 py-0.5 rounded bg-sky-500/20 hover:bg-sky-500/30 text-sky-300 border border-sky-500/30 text-[10px]"
                      title="加入自选并查看K线"
                    >
                      看盘
                    </button>
                  </div>
                </div>

                {isOpen && (
                  <div className="px-3 py-2 border-t border-slate-800/80 bg-slate-900/50">
                    {!detail ? (
                      <div className="text-center text-slate-500 py-2 text-[11px]">正在加载买五/卖五席位明细...</div>
                    ) : (
                      <div className="grid grid-cols-2 gap-3 text-[11px]">
                        <div className="space-y-1">
                          <div className={`font-semibold ${colors.upText} pb-0.5 border-b border-slate-800`}>
                            买入前五席位 (总买 {fmtAmt(row.buy_amt)})
                          </div>
                          {detail.buy_seats.map((s, i) => (
                            <div key={i} className="flex items-center justify-between gap-2">
                              <span className="truncate text-slate-200 flex items-center gap-1" title={s.dept}>
                                {s.is_institution && <Building2 className="w-3 h-3 text-amber-400 shrink-0" />}
                                {s.dept}
                              </span>
                              <span className={`font-mono shrink-0 ${colors.upText}`}>{fmtAmt(s.buy)}</span>
                            </div>
                          ))}
                        </div>
                        <div className="space-y-1">
                          <div className={`font-semibold ${colors.downText} pb-0.5 border-b border-slate-800`}>
                            卖出前五席位 (总卖 {fmtAmt(row.sell_amt)})
                          </div>
                          {detail.sell_seats.map((s, i) => (
                            <div key={i} className="flex items-center justify-between gap-2">
                              <span className="truncate text-slate-200 flex items-center gap-1" title={s.dept}>
                                {s.is_institution && <Building2 className="w-3 h-3 text-amber-400 shrink-0" />}
                                {s.dept}
                              </span>
                              <span className={`font-mono shrink-0 ${colors.downText}`}>{fmtAmt(s.sell)}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
