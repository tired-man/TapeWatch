import { useEffect, useState } from "react";
import { EyeOff, MousePointerClick, Volume2, VolumeX, X } from "lucide-react";
import { getUpDownColors, useTapeStore } from "../store/useTapeStore";

declare global {
  interface Window {
    __TAURI_INTERNALS__?: {
      invoke: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
    };
  }
}

export function OverlayBar() {
  const { watchlist, colorScheme, soundEnabled, toggleSound, latestPulseAlert, clearPulseAlert } = useTapeStore();
  const [opacity, setOpacity] = useState(0.88);
  const [clickThrough, setClickThrough] = useState(false);
  const [hidden, setHidden] = useState(false);
  const colors = getUpDownColors(colorScheme);

  // Boss key fallback in web preview (Alt+Space)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && e.code === "Space") {
        e.preventDefault();
        setHidden((h) => !h);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  // Auto-dismiss pulse alert drawer after 8 seconds
  useEffect(() => {
    if (!latestPulseAlert) return;
    const t = window.setTimeout(() => clearPulseAlert(), 8000);
    return () => window.clearTimeout(t);
  }, [latestPulseAlert, clearPulseAlert]);

  const toggleClickThrough = async () => {
    const next = !clickThrough;
    setClickThrough(next);
    try {
      await window.__TAURI_INTERNALS__?.invoke("set_overlay_click_through", { enabled: next });
    } catch {
      // Running in plain browser
    }
  };

  if (hidden) {
    return (
      <div className="h-screen w-screen flex items-center justify-center bg-transparent">
        <button
          onClick={() => setHidden(false)}
          className="px-3 py-1 rounded-full bg-slate-900/70 text-slate-400 text-xs border border-slate-700"
        >
          按 Alt+Space 恢复 TapeWatch 悬浮条
        </button>
      </div>
    );
  }

  const topItems = Object.values(watchlist).slice(0, 4);

  return (
    <div className="min-h-screen w-full bg-transparent p-2 flex flex-col gap-1.5 select-none">
      {/* Compact translucent pill bar */}
      <div
        data-tauri-drag-region
        style={{ opacity }}
        className={`flex items-center justify-between gap-3 px-3 py-1.5 rounded-full bg-slate-950/90 backdrop-blur-md border text-xs shadow-2xl ${
          latestPulseAlert?.tier === "P0"
            ? "border-rose-500 animate-p0-alert"
            : latestPulseAlert?.tier === "P1"
              ? "border-sky-400"
              : "border-slate-700/80"
        }`}
      >
        <div className="flex items-center gap-3 overflow-x-auto" data-tauri-drag-region>
          <span className="font-bold text-sky-400 tracking-tight text-[11px] shrink-0">TW</span>
          {topItems.map((entry) => {
            const px = entry.tick?.price ?? 0;
            const prev = entry.tick?.prev_close ?? px;
            const pct = prev > 0 ? ((px - prev) / prev) * 100 : 0;
            return (
              <div key={entry.profile.symbol} className="flex items-center gap-1.5 font-mono shrink-0">
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    entry.obi >= 0.25 ? colors.upBar : entry.obi <= -0.25 ? colors.downBar : "bg-slate-500"
                  }`}
                />
                <span className="text-slate-300 text-[11px]">{entry.profile.symbol.split(":")[1]}</span>
                <span className={`font-semibold ${pct >= 0 ? colors.upText : colors.downText}`}>
                  {px > 0 ? px.toFixed(2) : "--"}
                </span>
                <span className={`text-[10px] ${pct >= 0 ? colors.upText : colors.downText}`}>
                  {pct >= 0 ? "+" : ""}
                  {pct.toFixed(2)}%
                </span>
              </div>
            );
          })}
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <input
            type="range"
            min={0.35}
            max={1}
            step={0.05}
            value={opacity}
            onChange={(e) => setOpacity(Number(e.target.value))}
            className="w-12 accent-sky-400 cursor-pointer"
            title="调整悬浮窗透明度"
          />
          <button
            onClick={toggleClickThrough}
            className={`p-1 rounded-full transition ${
              clickThrough ? "bg-amber-500/25 text-amber-300" : "text-slate-400 hover:text-slate-200"
            }`}
            title="开启/关闭鼠标穿透模式"
          >
            <MousePointerClick className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={toggleSound}
            className={`p-1 rounded-full transition ${
              soundEnabled ? "text-sky-300" : "text-slate-400 hover:text-slate-200"
            }`}
            title="静音切换"
          >
            {soundEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
          </button>
          <button
            onClick={() => setHidden(true)}
            className="p-1 rounded-full text-slate-400 hover:text-slate-200"
            title="老板键隐藏 (Alt+Space)"
          >
            <EyeOff className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* P0/P1 Alert Pulse Drawer */}
      {latestPulseAlert && (
        <div
          style={{ opacity }}
          className={`px-3 py-2 rounded-xl bg-slate-950/95 backdrop-blur-md border text-xs flex items-start justify-between gap-2 shadow-xl ${
            latestPulseAlert.tier === "P0" ? "border-rose-500/80" : "border-sky-500/60"
          }`}
        >
          <div className="space-y-0.5">
            <div className="flex items-center gap-1.5">
              <span
                className={`px-1.5 py-0.2 rounded font-mono text-[10px] font-bold ${
                  latestPulseAlert.tier === "P0" ? "bg-rose-500 text-white" : "bg-sky-500/20 text-sky-300"
                }`}
              >
                {latestPulseAlert.tier}
              </span>
              <span className="font-semibold text-slate-100">{latestPulseAlert.title}</span>
            </div>
            {latestPulseAlert.ai_attribution && (
              <div className="text-[11px] text-sky-300">{latestPulseAlert.ai_attribution.attribution_summary}</div>
            )}
          </div>
          <button onClick={clearPulseAlert} className="text-slate-400 hover:text-slate-200">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </div>
  );
}
