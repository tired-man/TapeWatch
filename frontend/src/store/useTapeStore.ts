import { create } from "zustand";
import type {
  AlertEvent,
  ColorScheme,
  PortfolioSummary,
  TechnicalSnapshot,
  UnifiedNews,
  UnifiedOrderBook,
  UnifiedTick,
  WatchlistEntry,
} from "../types";

interface TapeState {
  connected: boolean;
  colorScheme: ColorScheme;
  soundEnabled: boolean;
  selectedSymbol: string;
  marketFilter: string;
  sessions: Record<string, string>;
  watchlist: Record<string, WatchlistEntry>;
  orderbooks: Record<string, UnifiedOrderBook>;
  tapes: Record<string, UnifiedTick[]>;
  alerts: AlertEvent[];
  news: UnifiedNews[];
  portfolio: PortfolioSummary | null;
  latestPulseAlert: AlertEvent | null;

  setSelectedSymbol: (symbol: string) => void;
  setMarketFilter: (filter: string) => void;
  toggleColorScheme: () => void;
  toggleSound: () => void;
  connectWS: () => void;
  refreshWatchlist: () => Promise<void>;
  addWatchlistItem: (profile: {
    symbol: string;
    name: string;
    market: string;
    currency: string;
    tick_size: number;
    price_limit_pct?: number | null;
    large_order_threshold: number;
    sector?: string;
  }) => Promise<boolean>;
  removeWatchlistItem: (symbol: string) => Promise<void>;
  refreshPortfolio: () => Promise<void>;
  triggerScenario: (scenario: string, symbol?: string) => Promise<void>;
  clearPulseAlert: () => void;
}

let wsInstance: WebSocket | null = null;
let reconnectTimer: number | null = null;
let pendingTicks: Record<string, { tick: UnifiedTick; tech?: TechnicalSnapshot }> = {};
let rafScheduled = false;

function speakAlert(alert: AlertEvent) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  try {
    const utter = new SpeechSynthesisUtterance(`${alert.tier} 预警，${alert.title}`);
    utter.lang = "zh-CN";
    utter.rate = 1.12;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utter);
  } catch {
    // Ignore speech errors
  }
}

export const useTapeStore = create<TapeState>((set, get) => ({
  connected: false,
  colorScheme: "CN",
  soundEnabled: false,
  selectedSymbol: "CRYPTO:BTCUSDT",
  marketFilter: "ALL",
  sessions: {},
  watchlist: {},
  orderbooks: {},
  tapes: {},
  alerts: [],
  news: [],
  portfolio: null,
  latestPulseAlert: null,

  setSelectedSymbol: (symbol) => set({ selectedSymbol: symbol }),
  setMarketFilter: (filter) => set({ marketFilter: filter }),
  toggleColorScheme: () => set((s) => ({ colorScheme: s.colorScheme === "CN" ? "GLOBAL" : "CN" })),
  toggleSound: () => set((s) => ({ soundEnabled: !s.soundEnabled })),
  clearPulseAlert: () => set({ latestPulseAlert: null }),

  refreshWatchlist: async () => {
    try {
      const res = await fetch("/api/watchlist");
      if (res.ok) {
        const list: WatchlistEntry[] = await res.json();
        const wlMap: Record<string, WatchlistEntry> = {};
        for (const entry of list) {
          wlMap[entry.profile.symbol] = entry;
        }
        set({ watchlist: wlMap });
      }
    } catch {
      // Ignore network error
    }
  },

  addWatchlistItem: async (profile) => {
    const res = await fetch("/api/watchlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(profile),
    });
    if (!res.ok) return false;
    await get().refreshWatchlist();
    set({ selectedSymbol: profile.symbol });
    return true;
  },

  removeWatchlistItem: async (symbol) => {
    await fetch(`/api/watchlist/${encodeURIComponent(symbol)}`, { method: "DELETE" });
    set((state) => {
      const next = { ...state.watchlist };
      delete next[symbol];
      const nextSelected =
        state.selectedSymbol === symbol ? Object.keys(next)[0] || "" : state.selectedSymbol;
      return { watchlist: next, selectedSymbol: nextSelected };
    });
  },

  refreshPortfolio: async () => {
    try {
      const res = await fetch("/api/portfolio");
      if (res.ok) {
        const data: PortfolioSummary = await res.json();
        set({ portfolio: data });
      }
    } catch {
      // Ignore network error
    }
  },

  triggerScenario: async (scenario: string, symbol?: string) => {
    await fetch("/api/simulator/trigger", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scenario, symbol }),
    });
  },

  connectWS: () => {
    if (wsInstance && (wsInstance.readyState === WebSocket.OPEN || wsInstance.readyState === WebSocket.CONNECTING)) {
      return;
    }
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const host = window.location.host;
    const url = `${proto}://${host}/ws/stream`;
    const ws = new WebSocket(url);
    wsInstance = ws;

    ws.onopen = () => {
      set({ connected: true });
      if (reconnectTimer) {
        window.clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
    };

    ws.onclose = () => {
      set({ connected: false });
      wsInstance = null;
      reconnectTimer = window.setTimeout(() => get().connectWS(), 2000);
    };

    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg.type === "bootstrap") {
          const wlMap: Record<string, WatchlistEntry> = {};
          for (const entry of msg.watchlist || []) {
            wlMap[entry.profile.symbol] = entry;
          }
          set({
            sessions: msg.sessions || {},
            watchlist: wlMap,
            alerts: msg.alerts || [],
            news: msg.news || [],
            portfolio: msg.portfolio || null,
          });
        } else if (msg.type === "tick") {
          const tick: UnifiedTick = msg.data;
          const tech: TechnicalSnapshot | undefined = msg.tech;
          pendingTicks[tick.symbol] = { tick, tech };

          if (!rafScheduled) {
            rafScheduled = true;
            requestAnimationFrame(() => {
              const batch = pendingTicks;
              pendingTicks = {};
              rafScheduled = false;
              set((state) => {
                const nextWl = { ...state.watchlist };
                const nextTapes = { ...state.tapes };
                for (const [sym, { tick: t, tech: tc }] of Object.entries(batch)) {
                  const prev = nextWl[sym];
                  if (prev) {
                    nextWl[sym] = { ...prev, tick: t, tech: tc || prev.tech };
                  }
                  const arr = nextTapes[sym] ? [t, ...nextTapes[sym]].slice(0, 60) : [t];
                  nextTapes[sym] = arr;
                }
                return { watchlist: nextWl, tapes: nextTapes };
              });
            });
          }
        } else if (msg.type === "orderbook") {
          const book: UnifiedOrderBook = msg.data;
          set((state) => {
            const prevWl = state.watchlist[book.symbol];
            return {
              orderbooks: { ...state.orderbooks, [book.symbol]: book },
              watchlist: prevWl
                ? { ...state.watchlist, [book.symbol]: { ...prevWl, obi: book.obi } }
                : state.watchlist,
            };
          });
        } else if (msg.type === "alert") {
          const alert: AlertEvent = msg.data;
          if (get().soundEnabled && (alert.tier === "P0" || alert.tier === "P1")) {
            speakAlert(alert);
          }
          set((state) => ({
            alerts: [alert, ...state.alerts].slice(0, 120),
            latestPulseAlert: alert.tier === "P0" || alert.tier === "P1" ? alert : state.latestPulseAlert,
          }));
          get().refreshPortfolio();
        } else if (msg.type === "news") {
          const item: UnifiedNews = msg.data;
          set((state) => ({ news: [item, ...state.news].slice(0, 80) }));
        }
      } catch {
        // Ignore malformed frame
      }
    };
  },
}));

export function getUpDownColors(scheme: ColorScheme) {
  if (scheme === "CN") {
    return {
      upText: "text-rose-400",
      downText: "text-emerald-400",
      upBg: "bg-rose-500/15",
      downBg: "bg-emerald-500/15",
      upBar: "bg-rose-500",
      downBar: "bg-emerald-500",
      upHex: "#fb7185",
      downHex: "#34d399",
    };
  }
  return {
    upText: "text-emerald-400",
    downText: "text-rose-400",
    upBg: "bg-emerald-500/15",
    downBg: "bg-rose-500/15",
    upBar: "bg-emerald-500",
    downBar: "bg-rose-500",
    upHex: "#34d399",
    downHex: "#fb7185",
  };
}
