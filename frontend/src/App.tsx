import { useEffect } from "react";
import { Dashboard } from "./pages/Dashboard";
import { OverlayBar } from "./pages/OverlayBar";
import { useTapeStore } from "./store/useTapeStore";

export function App() {
  const connectWS = useTapeStore((s) => s.connectWS);
  const isOverlay = typeof window !== "undefined" && window.location.pathname.startsWith("/overlay");

  useEffect(() => {
    connectWS();
  }, [connectWS]);

  return isOverlay ? <OverlayBar /> : <Dashboard />;
}
