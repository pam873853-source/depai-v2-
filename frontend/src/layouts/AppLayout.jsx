import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { Moon, PanelLeftOpen, Sun, MonitorSmartphone } from "lucide-react";
import Sidebar from "../components/Sidebar";
import { useApp } from "../hooks/useApp";

export default function AppLayout() {
  const isDesktop = () => window.matchMedia("(min-width: 1024px)").matches;
  const [open, setOpen] = useState(isDesktop);
  const [chatKey, setChatKey] = useState(0);
  const { theme, setTheme } = useApp();
  const loc = useLocation();

  useEffect(() => { if (!isDesktop()) setOpen(false); }, [loc.pathname]);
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
            <div id="header-slot" className="flex items-center" />
          </div>
          <button className="icon-btn" onClick={() => setTheme(nextTheme)} aria-label={`Tema: ${theme}`} title={`Tema: ${theme}`}><ThemeIcon size={17} /></button>
        </header>
        <div className="flex-1 min-h-0">
          <Outlet context={{ chatKey }} />
        </div>
      </main>
    </div>
  );
}
