import { AnimatePresence, motion } from "framer-motion";
import { X } from "lucide-react";
import { useEffect, useState } from "react";

export function Modal({ open, onClose, title, children, wide }) {
  useEffect(() => {
    if (!open) return;
    const h = (e) => e.key === "Escape" && onClose?.();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 grid place-items-center p-4 bg-black/40 backdrop-blur-[2px]"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onMouseDown={onClose}>
          <motion.div role="dialog" aria-modal="true" aria-label={title}
            className={`card w-full ${wide ? "max-w-3xl" : "max-w-md"} max-h-[85vh] overflow-auto shadow-composer`}
            initial={{ scale: 0.97, y: 8 }} animate={{ scale: 1, y: 0 }} exit={{ scale: 0.98, y: 4 }}
            onMouseDown={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-5 pt-4 pb-2">
              <h2 className="font-semibold">{title}</h2>
              <button className="icon-btn" onClick={onClose} aria-label="Tutup"><X size={18} /></button>
            </div>
            <div className="px-5 pb-5">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function ConfirmDialog({ open, title, message, confirmLabel = "Konfirmasi", danger, onConfirm, onClose }) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal open={open} onClose={onClose} title={title}>
      <p className="text-sm text-mute leading-relaxed">{message}</p>
      <div className="flex justify-end gap-2 mt-5">
        <button className="btn-ghost" onClick={onClose}>Batal</button>
        <button className={danger ? "btn bg-danger text-white hover:opacity-90" : "btn-primary"} disabled={busy}
          onClick={async () => { setBusy(true); try { await onConfirm(); } finally { setBusy(false); onClose(); } }}>
          {confirmLabel}
        </button>
      </div>
    </Modal>
  );
}

export function PromptDialog({ open, title, label, initial = "", confirmLabel = "Simpan", onSubmit, onClose }) {
  const [v, setV] = useState(initial);
  useEffect(() => { if (open) setV(initial); }, [open, initial]);
  return (
    <Modal open={open} onClose={onClose} title={title}>
      <form onSubmit={async (e) => { e.preventDefault(); if (v.trim()) { await onSubmit(v.trim()); onClose(); } }}>
        <label className="label">{label}</label>
        <input className="input" autoFocus value={v} onChange={(e) => setV(e.target.value)} />
        <div className="flex justify-end gap-2 mt-5">
          <button type="button" className="btn-ghost" onClick={onClose}>Batal</button>
          <button className="btn-primary" type="submit">{confirmLabel}</button>
        </div>
      </form>
    </Modal>
  );
}
