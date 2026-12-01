import { AnimatePresence, motion } from "framer-motion";
import { useApp } from "../hooks/useApp";

export default function Toasts() {
  const { toasts } = useApp();
  return (
    <div className="fixed z-[60] bottom-4 left-1/2 -translate-x-1/2 flex flex-col gap-2 w-[min(92vw,420px)] pointer-events-none" aria-live="polite">
      <AnimatePresence>
        {toasts.map((t) => (
          <motion.div key={t.id} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 8 }}
            className={`pointer-events-auto rounded-xl px-4 py-3 text-sm shadow-composer border ${
              t.kind === "error" ? "bg-elev border-danger/40 text-danger" : t.kind === "success" ? "bg-elev border-accent/40" : "bg-elev border-line"}`}>
            {t.message}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}
