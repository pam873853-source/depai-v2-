// Status maintenance real-time: dipantau dari server setiap 5 detik, saat tab aktif kembali,
// saat online lagi, dan langsung saat ada request yang ditolak server karena maintenance.
import { useEffect, useSyncExternalStore } from "react";

const POLL_MS = 5000;
let state = { loaded: false, enabled: false, admin: false, message: "", started_at: null, updated_at: null };
const subs = new Set();
const set = (patch) => { state = { ...state, ...patch }; subs.forEach((f) => f()); };

export async function refreshMaintenance() {
  try {
    const res = await fetch("/api/maintenance", { credentials: "include", cache: "no-store" });
    if (!res.ok) return state;
    const d = await res.json();
    set({ loaded: true, enabled: !!d.enabled, admin: !!d.admin, message: d.message || "", started_at: d.started_at, updated_at: d.updated_at });
  } catch { /* offline: pertahankan status terakhir */ }
  return state;
}

let timer = null;
function start() {
  if (timer) return;
  refreshMaintenance();
  timer = setInterval(() => { if (document.visibilityState === "visible") refreshMaintenance(); }, POLL_MS);
  const now = () => refreshMaintenance();
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && now());
  window.addEventListener("focus", now);
  window.addEventListener("online", now);
  window.addEventListener("depai:admin", now);
  window.addEventListener("depai:maintenance", (e) => { set({ loaded: true, enabled: true, admin: false, ...(e.detail || {}) }); now(); });
}

export function useMaintenance() {
  useEffect(start, []);
  return useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => state);
}
