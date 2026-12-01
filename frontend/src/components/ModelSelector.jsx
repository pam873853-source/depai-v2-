import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown, Cpu, RefreshCw, Sparkles, Wrench, Eye } from "lucide-react";
import { useApp } from "../hooks/useApp";

const FAMILY_ORDER = ["claude", "deepseek", "gpt", "gemini", "qwen", "llama", "mistral", "other"];
const FAMILY_LABEL = { claude: "Claude", deepseek: "DeepSeek", gpt: "ChatGPT / GPT", gemini: "Gemini", qwen: "Qwen", llama: "Llama", mistral: "Mistral", other: "Model lainnya" };

export function modelLabel(models, key) {
  if (!key) return "Pilih model";
  const d = models?.depai?.find((m) => m.key === key);
  if (d) return d.name;
  return models?.models?.find((m) => m.id === key)?.name || key;
}

export default function ModelSelector({ value, onChange, compact }) {
  const { models, modelsError, loadModels } = useApp();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [family, setFamily] = useState("claude");
  const ref = useRef(null);
  const panelRef = useRef(null);
  const [pos, setPos] = useState(null);

  useEffect(() => {
    const h = (e) => {
      if (ref.current?.contains(e.target) || panelRef.current?.contains(e.target)) return;
      setOpen(false);
    };
    document.addEventListener("mousedown", h);
    document.addEventListener("touchstart", h, { passive: true });
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("touchstart", h); };
  }, []);

  // Hitung posisi panel terhadap viewport agar tidak pernah terpotong di sisi kiri/kanan/atas/bawah layar.
  const place = useCallback(() => {
    const btn = ref.current;
    if (!btn) return;
    const vv = window.visualViewport;
    const vw = vv ? vv.width : window.innerWidth;
    const vh = vv ? vv.height : window.innerHeight;
    const offX = vv ? vv.offsetLeft : 0;
    const offY = vv ? vv.offsetTop : 0;
    const M = 8, GAP = 6;
    const r = btn.getBoundingClientRect();
    const width = Math.min(380, vw - M * 2);
    let left = vw < 640 ? (vw - width) / 2 : r.left;
    left = Math.max(M, Math.min(left, vw - width - M));
    const above = r.top - offY - GAP - M;
    const below = vh - (r.bottom - offY) - GAP - M;
    const openUp = compact ? above >= 240 || above > below : below < 240 && above > below;
    const maxHeight = Math.max(160, Math.min(560, openUp ? above : below));
    const style = { position: "fixed", left: left + offX, width, maxHeight };
    if (openUp) style.bottom = window.innerHeight - r.top + GAP;
    else style.top = r.bottom + GAP;
    setPos(style);
  }, [compact]);

  useLayoutEffect(() => {
    if (!open) return;
    place();
    const vv = window.visualViewport;
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    vv?.addEventListener("resize", place);
    vv?.addEventListener("scroll", place);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
      vv?.removeEventListener("resize", place);
      vv?.removeEventListener("scroll", place);
    };
  }, [open, place]);

  useEffect(() => {
    if (!open) return;
    const k = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", k);
    return () => document.removeEventListener("keydown", k);
  }, [open]);

  const list = useMemo(() => {
    const all = models?.models || [];
    const f = q ? all.filter((m) => (m.id + m.name).toLowerCase().includes(q.toLowerCase())) : all.filter((m) => m.family === family);
    return f.slice(0, 80);
  }, [models, q, family]);

  const isDepai = value?.startsWith("depai-");
  return (
    <div className="relative" ref={ref}>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-haspopup="listbox" aria-expanded={open}
        className="h-8 inline-flex items-center gap-1.5 rounded-full px-2.5 text-xs font-medium text-mute hover:text-ink hover:bg-panel max-w-[170px] sm:max-w-[240px]">
        {isDepai ? (value === "depai-v2.0" ? <Cpu size={14} className="text-accent shrink-0" /> : <Sparkles size={14} className="text-accent shrink-0" />) : null}
        <span className="truncate">{modelLabel(models, value)}</span>
        <ChevronDown size={14} className="shrink-0" />
      </button>
      {open && pos && createPortal(
        <div ref={panelRef} style={pos} className="z-[100] flex flex-col overflow-hidden card shadow-composer p-2" role="listbox">
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
          {modelsError && <p className="text-xs text-danger px-2 py-1.5">{modelsError}</p>}
          <div className="text-[11px] uppercase tracking-wider text-mute px-2 pt-1 pb-1.5">DEPAI</div>
          {(models?.depai || []).map((m) => (
            <button key={m.key} onClick={() => { onChange(m.key); setOpen(false); }}
              className="w-full flex items-start gap-3 rounded-lg px-2 py-2 text-left hover:bg-panel">
              {m.key === "depai-v2.0" ? <Cpu size={17} className="mt-0.5 text-accent" /> : <Sparkles size={17} className="mt-0.5 text-accent" />}
              <span className="flex-1 min-w-0">
                <span className="block text-sm font-medium">{m.name}</span>
                <span className="block text-xs text-mute leading-snug break-words">{m.tagline}</span>
                <span className={`block text-[11px] truncate ${m.available ? "text-mute" : "text-danger"}`}>
                  {m.available ? `via ${m.base_model_id}` : `Base model tidak tersedia: ${m.base_model_id || "-"}`}
                </span>
              </span>
              {value === m.key && <Check size={16} className="mt-1 text-accent" />}
            </button>
          ))}
          <div className="border-t border-line my-2" />
          <div className="flex items-center gap-2 px-1">
            <input className="input h-8 text-xs" placeholder={`Cari di ${models?.count ?? 0} model OpenRouter…`} value={q} onChange={(e) => setQ(e.target.value)} />
            <button className="icon-btn h-8 w-8" title="Refresh models" aria-label="Refresh models" onClick={() => loadModels(true)}><RefreshCw size={14} /></button>
          </div>
          {!q && (
            <div className="flex gap-1 overflow-x-auto px-1 py-2">
              {FAMILY_ORDER.map((f) => (
                <button key={f} onClick={() => setFamily(f)} className={`shrink-0 h-7 px-2.5 rounded-full text-xs ${family === f ? "bg-ink text-bg" : "text-mute hover:bg-panel"}`}>{FAMILY_LABEL[f]}</button>
              ))}
            </div>
          )}
          <div>
            {!models && !modelsError && <p className="text-xs text-mute px-2 py-2">Memuat model…</p>}
            {models && list.length === 0 && <p className="text-xs text-mute px-2 py-2">Tidak ada model.</p>}
            {list.map((m) => (
              <button key={m.id} onClick={() => { onChange(m.id); setOpen(false); }} className="w-full flex items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-panel">
                <span className="flex-1 min-w-0">
                  <span className="block text-sm truncate">{m.name}</span>
                  <span className="block text-[11px] text-mute truncate">{m.id} · {m.context_length ? `${Math.round(m.context_length / 1000)}K ctx` : ""}{m.is_free ? " · gratis" : ""}</span>
                </span>
                {m.tools && <Wrench size={12} className="text-mute" title="Mendukung tools" />}
                {m.vision && <Eye size={12} className="text-mute" title="Mendukung gambar" />}
                {value === m.id && <Check size={15} className="text-accent" />}
              </button>
            ))}
          </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}
