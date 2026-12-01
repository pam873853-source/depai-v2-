import { useEffect, useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowLeft, Moon, PanelLeftOpen, Sun, MonitorSmartphone } from "lucide-react";
import Sidebar from "../components/Sidebar";
import { useApp } from "../hooks/useApp";
import { useMaintenance } from "../hooks/useMaintenance";

export default function AppLayout() {
  const isDesktop = () => window.matchMedia("(min-width: 1024px)").matches;
  const [open, setOpen] = useState(isDesktop);
  const [chatKey, setChatKey] = useState(0);
  const { theme, setTheme, toast } = useApp();
  const mt = useMaintenance();
  const loc = useLocation();
  const nav = useNavigate();
  // tombol "Kembali" di semua menu (kecuali halaman chat & workspace yang sudah punya tombol sendiri)
  const showBack = !(loc.pathname === "/" || loc.pathname.startsWith("/c/") || /^\/projects\/[^/]+/.test(loc.pathname));
  const goBack = () => (window.history.state?.idx > 0 ? nav(-1) : nav("/"));

  useEffect(() => { if (!isDesktop()) setOpen(false); }, [loc.pathname]);
  useEffect(() => { // suara AI gagal → otomatis pakai suara perangkat
    let shown = false;
    const h = (e) => { if (!shown) { shown = true; toast(`Suara AI natural belum tersedia (${e.detail}). Sementara memakai suara perangkat.`, "error"); } };
    window.addEventListener("depai:tts-fallback", h);
    return () => window.removeEventListener("depai:tts-fallback", h);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { // hasil OAuth GitHub (/?github=connected|error)
    const g = new URLSearchParams(loc.search).get("github");
    if (!g) return;
    toast(g === "connected" ? "Akun GitHub terhubung. DEPAI Computer kini bisa update project kamu." : "Gagal menghubungkan akun GitHub. Coba lagi atau pakai token.", g === "connected" ? "success" : "error");
    nav(loc.pathname, { replace: true });
  }, [loc.search]);
  const nextTheme = { light: "dark", dark: "system", system: "light" }[theme];
  const ThemeIcon = theme === "dark" ? Moon : theme === "light" ? Sun : MonitorSmartphone;

  return (
    <div className="h-full flex overflow-hidden">
      {/* desktop */}
      <div className={`hidden lg:block shrink-0 transition-[width] duration-300 overflow-hidden ${open ? "w-[272px]" : "w-0"}`}>
        <Sidebar onClose={() => setOpen(false)} onNewChat={() => setChatKey((k) => k + 1)} />
      </div>
      {/* mobile drawer */}
      <AnimatePresence>
        {open && (
          <motion.div className="lg:hidden fixed inset-0 z-40 flex" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            <motion.div initial={{ x: -280 }} animate={{ x: 0 }} exit={{ x: -280 }} transition={{ type: "tween", duration: 0.22 }}>
              <Sidebar onClose={() => setOpen(false)} onNewChat={() => setChatKey((k) => k + 1)} />
            </motion.div>
            <div className="flex-1 bg-black/40" onClick={() => setOpen(false)} />
          </motion.div>
        )}
      </AnimatePresence>
      <main className="flex-1 min-w-0 flex flex-col relative">
        <header className="h-12 shrink-0 flex items-center justify-between px-2 sm:px-3">
          <div className="flex items-center gap-1">
            {!open && <button className="icon-btn" onClick={() => setOpen(true)} aria-label="Buka sidebar"><PanelLeftOpen size={18} /></button>}
            {showBack && (
              <button className="h-8 px-2.5 rounded-lg flex items-center gap-1.5 text-sm text-mute hover:text-ink hover:bg-panel transition-colors"
                onClick={goBack} aria-label="Kembali"><ArrowLeft size={17} /> Kembali</button>
            )}
            <div id="header-slot" className="flex items-center" />
          </div>
          <button className="icon-btn" onClick={() => setTheme(nextTheme)} aria-label={`Tema: ${theme}`} title={`Tema: ${theme}`}><ThemeIcon size={17} /></button>
        </header>
        {mt.enabled && mt.admin && (
          <button onClick={() => nav("/admin/maintenance")}
            className="shrink-0 mx-2 sm:mx-3 mb-1 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-700 dark:text-amber-300 flex items-center gap-2 text-left">
            <span className="h-2 w-2 shrink-0 rounded-full bg-amber-500 animate-pulse" />
            <span className="flex-1 min-w-0">Mode maintenance AKTIF — hanya kamu (owner) yang bisa mengakses DEPAI V2.</span>
            <span className="font-medium shrink-0">Atur</span>
          </button>
        )}
        <div className="flex-1 min-h-0">
          <Outlet context={{ chatKey }} />
        </div>
      </main>
    </div>
  );
}
