import { useEffect, useMemo, useState } from "react";
import { Brain, Check, Loader2, Pencil, Pin, PinOff, Plus, Trash2, X } from "lucide-react";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";
import { ConfirmDialog } from "../components/Modal";

const KINDS = { preference: "Preferensi", fact: "Fakta", project: "Proyek", instruction: "Instruksi" };
const SOURCES = { auto: "dipelajari otomatis", manual: "ditambah manual", explicit: "dari chat \"ingat …\"" };

export default function MemoryPage() {
  const { toast } = useApp();
  const [data, setData] = useState(null);
  const [projects, setProjects] = useState([]);
  const [filter, setFilter] = useState("all");
  const [form, setForm] = useState({ content: "", kind: "", project_id: "" });
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  const [clear, setClear] = useState(false);

  const load = () => api.get("/api/memory").then(setData).catch((e) => { toast(e.message, "error"); setData({ enabled: true, items: [] }); });
  useEffect(() => { load(); api.get("/api/projects").then((d) => setProjects(d.items || [])).catch(() => {}); }, []);
  const pname = useMemo(() => Object.fromEntries(projects.map((p) => [p.id, p.name])), [projects]);
  const items = (data?.items || []).filter((m) => filter === "all" || (filter === "global" ? !m.project_id : filter === m.kind || filter === m.project_id));

  const add = async (e) => {
    e.preventDefault();
    if (!form.content.trim()) return;
    setBusy(true);
    try {
      await api.post("/api/memory", { content: form.content, kind: form.kind || null, project_id: form.project_id || null });
      setForm({ content: "", kind: "", project_id: "" }); toast("Memori disimpan"); load();
    } catch (err) { toast(err.message, "error"); } finally { setBusy(false); }
  };
  const patch = async (id, body) => { try { await api.patch(`/api/memory/${id}`, body); load(); } catch (e) { toast(e.message, "error"); } };
  const remove = async (id) => { try { await api.del(`/api/memory/${id}`); load(); } catch (e) { toast(e.message, "error"); } };
  const toggle = async () => {
    try { const r = await api.put("/api/memory/settings", { enabled: !data.enabled }); setData((d) => ({ ...d, enabled: r.enabled })); toast(r.enabled ? "DEPAI Memory aktif" : "DEPAI Memory dimatikan"); }
    catch (e) { toast(e.message, "error"); }
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-3xl mx-auto p-4 sm:p-6 space-y-5">
        <div className="flex flex-wrap items-start gap-3">
          <Brain size={22} className="text-accent mt-0.5" />
          <div className="flex-1 min-w-[220px]">
            <h1 className="text-xl font-semibold">DEPAI Memory</h1>
            <p className="text-sm text-mute mt-0.5">DEPAI mengingat preferensi dan konteks proyekmu di semua chat. Ketik di chat <span className="font-mono text-ink">ingat bahwa …</span> untuk menyimpan, atau <span className="font-mono text-ink">lupakan …</span> untuk menghapus — tanpa memakai kredit.</p>
          </div>
          {data && (
            <button onClick={toggle} className={`chip h-8 ${data.enabled ? "text-accent border-accent/40" : ""}`} aria-pressed={data.enabled}>
              <span className={`h-2 w-2 rounded-full ${data.enabled ? "bg-accent" : "bg-mute"}`} /> {data.enabled ? "Aktif" : "Nonaktif"}
            </button>
          )}
        </div>

        <form onSubmit={add} className="card p-4 space-y-3">
          <textarea className="input min-h-[70px] py-2" maxLength={500} placeholder="Contoh: Aku developer Laravel, suka jawaban singkat dengan contoh kode."
            value={form.content} onChange={(e) => setForm((f) => ({ ...f, content: e.target.value }))} aria-label="Isi memori baru" />
          <div className="flex flex-wrap gap-2">
            <select className="input h-9 w-40 text-sm" value={form.kind} onChange={(e) => setForm((f) => ({ ...f, kind: e.target.value }))} aria-label="Jenis memori">
              <option value="">Jenis: otomatis</option>
              {Object.entries(KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <select className="input h-9 w-48 text-sm" value={form.project_id} onChange={(e) => setForm((f) => ({ ...f, project_id: e.target.value }))} aria-label="Berlaku untuk">
              <option value="">Berlaku di semua chat</option>
              {projects.map((p) => <option key={p.id} value={p.id}>Hanya project: {p.name}</option>)}
            </select>
            <button className="btn-primary ml-auto" disabled={busy || !form.content.trim()}>{busy ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />} Simpan</button>
          </div>
        </form>

        <div className="flex flex-wrap items-center gap-1.5">
          {[["all", "Semua"], ["global", "Global"], ...Object.entries(KINDS)].map(([k, v]) => (
            <button key={k} onClick={() => setFilter(k)} className={`chip h-7 ${filter === k ? "bg-panel text-ink" : ""}`}>{v}</button>
          ))}
          {data?.items?.length > 0 && <button className="ml-auto text-xs text-danger hover:underline" onClick={() => setClear(true)}>Hapus semua</button>}
        </div>

        {!data ? <div className="grid place-items-center py-10"><Loader2 className="animate-spin text-mute" /></div> : items.length === 0 ? (
          <p className="text-sm text-mute text-center py-10">Belum ada memori. Ceritakan preferensi atau proyekmu di chat — DEPAI akan mengingatnya.</p>
        ) : (
          <ul className="space-y-2">
            {items.map((m) => (
              <li key={m.id} className="card p-3">
                {edit?.id === m.id ? (
                  <div className="space-y-2">
                    <textarea className="input min-h-[60px] py-2 text-sm" maxLength={500} value={edit.content} onChange={(e) => setEdit((x) => ({ ...x, content: e.target.value }))} aria-label="Ubah memori" />
                    <div className="flex justify-end gap-2">
                      <button className="btn-outline h-8 text-xs" onClick={() => setEdit(null)}><X size={12} /> Batal</button>
                      <button className="btn-primary h-8 text-xs" onClick={async () => { await patch(m.id, { content: edit.content }); setEdit(null); }}><Check size={12} /> Simpan</button>
                    </div>
                  </div>
                ) : (
                  <div className="flex items-start gap-2">
                    <div className="flex-1 min-w-0">
                      <p className="text-sm">{m.pinned && <Pin size={12} className="inline mr-1 text-accent" />}{m.content}</p>
                      <p className="text-[11px] text-mute mt-1">
                        {KINDS[m.kind] || m.kind} · {m.project_id ? `project ${pname[m.project_id] || "lain"}` : "global"} · {SOURCES[m.source] || m.source}
                        {m.use_count > 0 ? ` · dipakai ${m.use_count}×` : ""}
                      </p>
                    </div>
                    <button className="icon-btn h-7 w-7" aria-label={m.pinned ? "Lepas pin" : "Pin"} title={m.pinned ? "Lepas pin" : "Pin (selalu diingat)"} onClick={() => patch(m.id, { pinned: !m.pinned })}>
                      {m.pinned ? <PinOff size={13} /> : <Pin size={13} />}</button>
                    <button className="icon-btn h-7 w-7" aria-label="Ubah" onClick={() => setEdit({ id: m.id, content: m.content })}><Pencil size={13} /></button>
                    <button className="icon-btn h-7 w-7 hover:text-danger" aria-label="Hapus" onClick={() => remove(m.id)}><Trash2 size={13} /></button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      <ConfirmDialog open={clear} danger title="Hapus semua memori?" message="DEPAI akan melupakan semua preferensi dan konteks yang sudah diingat. Tindakan ini tidak bisa dibatalkan."
        confirmLabel="Hapus semua" onClose={() => setClear(false)} onConfirm={async () => { await api.del("/api/memory"); setClear(false); load(); }} />
    </div>
  );
}
