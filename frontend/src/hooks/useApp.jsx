import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../services/api";

const AppCtx = createContext(null);

function readTheme() {
  try { return localStorage.getItem("depai-theme") || "system"; } catch { return "system"; }
}

export function AppProvider({ children }) {
  const [user, setUser] = useState(undefined); // undefined = loading
  const [theme, setThemeState] = useState(readTheme);
  const [toasts, setToasts] = useState([]);
  const [convVersion, setConvVersion] = useState(0);
  const [models, setModels] = useState(null);
  const [modelsError, setModelsError] = useState(null);
  const tid = useRef(0);

  const toast = useCallback((message, kind = "info") => {
    const id = ++tid.current;
    setToasts((t) => [...t, { id, message, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4200);
  }, []);

  useEffect(() => {
    api.get("/api/auth/me").then((d) => setUser(d.user)).catch(() => setUser(null));
  }, []);

  useEffect(() => {
    const apply = () => {
      const dark = theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
      document.documentElement.classList.toggle("dark", dark);
    };
    apply();
    const mq = matchMedia("(prefers-color-scheme: dark)");
    mq.addEventListener?.("change", apply);
    return () => mq.removeEventListener?.("change", apply);
  }, [theme]);

  const setTheme = useCallback((t) => {
    setThemeState(t);
    try { localStorage.setItem("depai-theme", t); } catch { /* storage diblokir */ }
    if (user) api.patch("/api/settings", { theme: t }).catch(() => {});
  }, [user]);

  const loadModels = useCallback(async (refresh = false) => {
    try {
      setModelsError(null);
      const d = await api.get(`/api/models${refresh ? "?refresh=true" : ""}`);
      setModels(d);
      return d;
    } catch (e) {
      setModelsError(e.message);
      return null;
    }
  }, []);

  useEffect(() => { if (user) loadModels(); }, [user, loadModels]);

  const value = useMemo(() => ({
    user, setUser, theme, setTheme, toast, toasts,
    convVersion, refreshConversations: () => setConvVersion((v) => v + 1),
    models, modelsError, loadModels,
  }), [user, theme, setTheme, toast, toasts, convVersion, models, modelsError, loadModels]);

  return <AppCtx.Provider value={value}>{children}</AppCtx.Provider>;
}

export const useApp = () => useContext(AppCtx);
