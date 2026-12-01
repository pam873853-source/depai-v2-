import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { FileArchive, FolderKanban, Loader2, Plus, Trash2 } from "lucide-react";
import { api } from "../services/api";
import { useApp } from "../hooks/useApp";
import { ConfirmDialog, Modal } from "../components/Modal";

export default function ProjectsPage() {
  const { toast } = useApp();
  const nav = useNavigate();
  const [items, setItems] = useState(null);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ name: "", description: "", review_mode: "auto" });
  const [busy, setBusy] = useState(false);
  const [del, setDel] = useState(null);
  const zipInput = useRef(null);

  const load = () => api.get("/api/projects").then((d) => setItems(d.items)).catch((e) => { toast(e.message, "error"); setItems([]); });
  useEffect(() => { load(); }, []);

  const importZip = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      const up = await api.upload("/api/files", [file]);
      if (!up.files.length) throw new Error(up.errors?.[0]?.message || "Upload gagal");
      const r = await api.post(`/api/files/${up.files[0].id}/import`, { name: file.name.replace(/\.(zip|rar|7z)$/i, "") });
      toast(`Project diimpor: ${r.report?.extracted_files ?? 0} file diekstrak`, "success");
      nav(`/projects/${r.project_id}`);
    } catch (e) { toast(e.message, "error"); }
    finally { setBusy(false); }
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 py-6">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Projects</h1>
            <p className="text-sm text-mute mt-1">Workspace nyata di server: file manager, editor, terminal sandbox, diff, dan export ZIP.</p>
          </div>
          <div className="flex gap-2">
            <input ref={zipInput} type="file" accept=".zip,.rar,.7z" hidden onChange={(e) => { importZip(e.target.files[0]); e.target.value = ""; }} />
            <button className="btn-outline" disabled={busy} onClick={() => zipInput.current?.click()}>{busy ? <Loader2 size={16} className="animate-spin" /> : <FileArchive size={16} />} Upload ZIP</button>
            <button className="btn-primary" onClick={() => setCreating(true)}><Plus size={16} /> Project baru</button>
          </div>
        </div>
        {items === null ? <div className="py-16 grid place-items-center text-mute"><Loader2 className="animate-spin" /></div>
          : items.length === 0 ? (
            <div className="card p-10 text-center">
              <FolderKanban className="mx-auto text-mute" />
              <p className="mt-3 font-medium">Belum ada project</p>
              <p className="text-sm text-mute mt-1">Buat project kosong atau upload file ZIP/RAR/7z untuk dianalisis dan diedit.</p>
            </div>
          ) : (
            <div className="grid sm:grid-cols-2 gap-3">
              {items.map((p) => (
                <div key={p.id} className="card p-4 hover:border-ink/20 transition-colors group relative">
                  <Link to={`/projects/${p.id}`} className="block">
                    <div className="flex items-center gap-2"><FolderKanban size={17} className="text-accent" /><span className="font-medium truncate">{p.name}</span></div>
                    {p.description && <p className="text-sm text-mute mt-1 line-clamp-2">{p.description}</p>}
                    <div className="flex flex-wrap gap-1.5 mt-3">
                      <span className="chip h-6">{p.file_count ?? 0} file</span>
                      <span className="chip h-6">{p.source}</span>
                      <span className="chip h-6">review: {p.review_mode}</span>
                      {Number(p.pending_changes) > 0 && <span className="chip h-6 text-warn border-warn/40">{p.pending_changes} menunggu review</span>}
                    </div>
                  </Link>
                  <button className="icon-btn absolute top-3 right-3 opacity-100 sm:opacity-0 group-hover:opacity-100" aria-label="Hapus project" onClick={() => setDel(p)}><Trash2 size={15} /></button>
                </div>
              ))}
            </div>
          )}
      </div>
      <Modal open={creating} onClose={() => setCreating(false)} title="Project baru">
        <form className="space-y-3" onSubmit={async (e) => {
          e.preventDefault();
          try { const r = await api.post("/api/projects", form); setCreating(false); nav(`/projects/${r.project.id}`); } catch (e2) { toast(e2.message, "error"); }
        }}>
          <div><label className="label">Nama</label><input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} autoFocus /></div>
          <div><label className="label">Deskripsi</label><textarea className="input min-h-[70px]" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
          <div><label className="label">Mode review perubahan AI</label>
            <select className="input" value={form.review_mode} onChange={(e) => setForm({ ...form, review_mode: e.target.value })}>
              <option value="auto">Auto — perubahan AI langsung diterapkan (bisa di-undo)</option>
              <option value="manual">Manual — tampilkan diff, terapkan setelah disetujui</option>
            </select></div>
          <div className="flex justify-end gap-2 pt-2"><button type="button" className="btn-ghost" onClick={() => setCreating(false)}>Batal</button><button className="btn-primary">Buat</button></div>
        </form>
      </Modal>
      <ConfirmDialog open={!!del} danger title="Hapus project?" confirmLabel="Hapus permanen"
        message={`Project "${del?.name}" beserta original, working copy, log, dan export akan dihapus dari server.`}
        onClose={() => setDel(null)} onConfirm={async () => { await api.del(`/api/projects/${del.id}`); toast("Project dihapus"); load(); }} />
    </div>
  );
}
