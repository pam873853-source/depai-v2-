import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Cpu, Eye, Loader2, MessageSquare, RefreshCw, RotateCcw, Sparkles, Star, Wrench } from "lucide-react";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";

const FAM = [["", "Semua"], ["claude", "Claude"], ["deepseek", "DeepSeek"], ["gpt", "ChatGPT / GPT"], ["gemini", "Gemini"], ["qwen", "Qwen"], ["llama", "Llama"], ["mistral", "Mistral"], ["other", "Lainnya"]];
const price = (p) => (p == null ? "-" : Number(p) === 0 ? "gratis" : `$${(Number(p) * 1e6).toFixed(2)}/1M`);

export default function ModelsPage() {
  const { models, modelsError, loadModels, toast } = useApp();
  const nav = useNavigate();
  const [fam, setFam] = useState("");
  const [q, setQ] = useState("");
  const [onlyTools, setOnlyTools] = useState(false);
  const [onlyFree, setOnlyFree] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [baseEdit, setBaseEdit] = useState({});

  const list = useMemo(() => (models?.models || []).filter((m) =>
    (!fam || m.family === fam) && (!q || (m.id + m.name).toLowerCase().includes(q.toLowerCase())) && (!onlyTools || m.tools) && (!onlyFree || m.is_free)), [models, fam, q, onlyTools, onlyFree]);
  const favs = new Set(models?.favorites || []);
  const startChat = (key) => { window.__depaiNextModel = key; nav("/"); window.dispatchEvent(new CustomEvent("depai:model", { detail: key })); };

  const setBase = async (key) => {
    const v = (baseEdit[key] || "").trim();
    if (!v) return;
    try { await api.put(`/api/models/preferences/${key}`, { base_model_id: v }); toast("Base model diperbarui", "success"); setBaseEdit((b) => ({ ...b, [key]: "" })); loadModels(); }
    catch (e) { toast(e.message, "error"); }
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl mx-auto px-4 py-6">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
          <div><h1 className="text-2xl font-semibold tracking-tight">Explore Models</h1>
            <p className="text-sm text-mute mt-1">Daftar model diambil langsung dari OpenRouter ({models?.count ?? "…"} model). Ketersediaan & harga mengikuti akun OpenRouter kamu.</p></div>
          <button className="btn-outline" disabled={refreshing} onClick={async () => { setRefreshing(true); await loadModels(true); setRefreshing(false); toast("Daftar model diperbarui"); }}>
            {refreshing ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />} Refresh Models</button>
        </div>
        {modelsError && <div className="card p-4 mb-4 text-sm text-danger">{modelsError}</div>}

        <div className="grid md:grid-cols-2 gap-3 mb-8">
          {(models?.depai || []).map((d) => (
            <div key={d.key} className="card p-5">
              <div className="flex items-center gap-2">
                {d.key === "depai-v2.0" ? <Cpu size={18} className="text-accent" /> : <Sparkles size={18} className="text-accent" />}
                <h2 className="font-semibold">{d.name}</h2>
                <span className={`ml-auto chip h-6 ${d.available ? "text-accent border-accent/40" : "text-danger border-danger/40"}`}>{d.available ? "tersedia" : "base model tidak tersedia"}</span>
              </div>
              <p className="text-sm text-mute mt-1">{d.tagline}</p>
              <div className="flex flex-wrap gap-1.5 mt-3">{d.capabilities.map((c) => <span key={c} className="chip h-6">{c}</span>)}</div>
              <div className="text-xs text-mute mt-3 space-y-0.5">
                <p>Base model: <span className="font-mono text-ink">{d.base_model_id || "-"}</span> ({d.base_model_source === "user" ? "dipilih kamu" : "otomatis"})</p>
                <p>Temperature {d.temperature} · max output {d.max_output_tokens} token · maks {d.agent_max_steps} langkah agent</p>
              </div>
              <div className="flex gap-2 mt-3">
                <input className="input h-9 text-xs font-mono" list="or-models" placeholder="Ganti base model (id OpenRouter)" value={baseEdit[d.key] || ""} onChange={(e) => setBaseEdit((b) => ({ ...b, [d.key]: e.target.value }))} />
                <button className="btn-outline h-9 text-xs" onClick={() => setBase(d.key)}>Set</button>
                {d.base_model_source === "user" && <button className="icon-btn" title="Kembali ke otomatis" aria-label="Reset base model" onClick={async () => { await api.del(`/api/models/preferences/${d.key}`); loadModels(); }}><RotateCcw size={15} /></button>}
              </div>
              <button className="btn-primary mt-3 w-full" onClick={() => startChat(d.key)}><MessageSquare size={15} /> Chat dengan {d.name}</button>
            </div>
          ))}
        </div>
        <datalist id="or-models">{(models?.models || []).filter((m) => m.tools).map((m) => <option key={m.id} value={m.id} />)}</datalist>

        <div className="flex flex-wrap items-center gap-2 mb-3">
          <input className="input h-9 max-w-xs" placeholder="Cari model…" value={q} onChange={(e) => setQ(e.target.value)} />
          <label className="flex items-center gap-1.5 text-xs text-mute"><input type="checkbox" checked={onlyTools} onChange={(e) => setOnlyTools(e.target.checked)} /> Mendukung tools</label>
          <label className="flex items-center gap-1.5 text-xs text-mute"><input type="checkbox" checked={onlyFree} onChange={(e) => setOnlyFree(e.target.checked)} /> Gratis</label>
        </div>
        <div className="flex gap-1 overflow-x-auto mb-3">
          {FAM.map(([k, l]) => <button key={k} onClick={() => setFam(k)} className={`shrink-0 h-8 px-3 rounded-full text-xs ${fam === k ? "bg-ink text-bg" : "text-mute hover:bg-panel"}`}>{l}</button>)}
        </div>
        {!models && !modelsError ? <div className="py-16 grid place-items-center text-mute"><Loader2 className="animate-spin" /></div> : (
          <div className="card divide-y divide-line">
            {list.slice(0, 300).map((m) => (
              <div key={m.id} className="flex items-center gap-3 px-3 py-2.5">
                <button aria-label="Favorit" className="icon-btn h-7 w-7" onClick={async () => { await api.put(`/api/models/preferences/${encodeURIComponent(m.id)}`, { is_favorite: !favs.has(m.id) }); loadModels(); }}>
                  <Star size={14} className={favs.has(m.id) ? "fill-accent text-accent" : ""} /></button>
                <div className="min-w-0 flex-1">
                  <p className="text-sm truncate">{m.name}</p>
                  <p className="text-[11px] text-mute truncate font-mono">{m.id}</p>
                </div>
                <div className="hidden sm:flex items-center gap-2 text-[11px] text-mute shrink-0">
                  {m.tools && <Wrench size={12} title="tools" />}{m.vision && <Eye size={12} title="vision" />}
                  <span>{m.context_length ? `${Math.round(m.context_length / 1000)}K` : ""}</span>
                  <span className="w-28 text-right">{price(m.pricing?.prompt)} in</span>
                </div>
                <button className="btn-ghost h-8 text-xs shrink-0" onClick={() => startChat(m.id)}>Chat</button>
              </div>
            ))}
            {list.length === 0 && <p className="text-sm text-mute p-4">Tidak ada model yang cocok.</p>}
            {list.length > 300 && <p className="text-xs text-mute p-3">Menampilkan 300 dari {list.length}. Persempit pencarian.</p>}
          </div>
        )}
      </div>
    </div>
  );
}
