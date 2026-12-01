import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Download, Eye, FileArchive, FileText, FolderInput, Image, Loader2, Trash2, Upload } from "lucide-react";
import { api, formatBytes } from "../services/api";
import { useApp } from "../hooks/useApp";
import { ConfirmDialog, Modal } from "../components/Modal";

const CATS = ["", "document", "code", "image", "archive", "data", "other"];
const icon = (c) => (c === "image" ? Image : c === "archive" ? FileArchive : FileText);

export default function FilesPage() {
  const { toast } = useApp();
  const nav = useNavigate();
  const [items, setItems] = useState(null);
  const [cat, setCat] = useState("");
  const [preview, setPreview] = useState(null);
  const [del, setDel] = useState(null);
  const [busy, setBusy] = useState(false);
  const input = useRef(null);

  const load = () => api.get(`/api/files${cat ? `?category=${cat}` : ""}`).then((d) => setItems(d.items)).catch((e) => { toast(e.message, "error"); setItems([]); });
  useEffect(() => { load(); }, [cat]);

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 py-6">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
          <div><h1 className="text-2xl font-semibold tracking-tight">Files</h1>
            <p className="text-sm text-mute mt-1">Semua file yang kamu upload. Disimpan di server, divalidasi tipe & ukuran.</p></div>
          <input ref={input} type="file" multiple hidden onChange={async (e) => {
            const fs = e.target.files; e.target.value = ""; setBusy(true);
            try { const r = await api.upload("/api/files", fs); r.errors?.forEach((x) => toast(`${x.name}: ${x.message}`, "error")); if (r.files.length) toast(`${r.files.length} file diunggah`, "success"); load(); }
            catch (err) { toast(err.message, "error"); } finally { setBusy(false); }
          }} />
          <button className="btn-primary" disabled={busy} onClick={() => input.current?.click()}>{busy ? <Loader2 size={16} className="animate-spin" /> : <Upload size={16} />} Upload</button>
        </div>
        <div className="flex gap-1 overflow-x-auto mb-4">
          {CATS.map((c) => <button key={c} onClick={() => setCat(c)} className={`shrink-0 h-8 px-3 rounded-full text-xs ${cat === c ? "bg-ink text-bg" : "text-mute hover:bg-panel"}`}>{c || "Semua"}</button>)}
        </div>
        {items === null ? <div className="py-16 grid place-items-center text-mute"><Loader2 className="animate-spin" /></div>
          : items.length === 0 ? <div className="card p-10 text-center text-sm text-mute">Belum ada file.</div>
          : (
            <div className="card divide-y divide-line">
              {items.map((f) => {
                const I = icon(f.category);
                return (
                  <div key={f.id} className="flex items-center gap-3 px-3 py-2.5">
                    <I size={17} className="text-mute shrink-0" />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm truncate">{f.original_name}</p>
                      <p className="text-xs text-mute">{formatBytes(f.size_bytes)} · {f.category} · {new Date(f.created_at).toLocaleString("id-ID")}{f.status === "rejected" ? " · ditolak" : ""}</p>
                    </div>
                    <button className="icon-btn" aria-label="Preview" title="Preview" onClick={async () => { try { setPreview(await api.get(`/api/files/${f.id}`)); } catch (e) { toast(e.message, "error"); } }}><Eye size={15} /></button>
                    {f.category === "archive" && <button className="icon-btn" title="Jadikan project" aria-label="Jadikan project" onClick={async () => {
                      try { const r = await api.post(`/api/files/${f.id}/import`, {}); toast("Project dibuat", "success"); nav(`/projects/${r.project_id}`); } catch (e) { toast(e.message, "error"); }
                    }}><FolderInput size={15} /></button>}
                    <a className="icon-btn" aria-label="Download" href={api.url(`/api/files/${f.id}/download`)}><Download size={15} /></a>
                    <button className="icon-btn" aria-label="Hapus" onClick={() => setDel(f)}><Trash2 size={15} /></button>
                  </div>
                );
              })}
            </div>
          )}
      </div>
      <Modal open={!!preview} onClose={() => setPreview(null)} title={preview?.file?.original_name} wide>
        {preview?.file?.category === "image" ? <img src={api.url(`/api/files/${preview.file.id}/download?inline=true`)} alt={preview.file.original_name} className="max-h-[60vh] mx-auto rounded-lg" />
          : preview?.preview ? <pre className="text-xs font-mono bg-panel rounded-lg p-3 overflow-auto max-h-[60vh] whitespace-pre-wrap">{preview.preview}</pre>
          : <p className="text-sm text-mute">Preview tidak tersedia untuk file ini.</p>}
        {preview?.file?.analysis && Object.keys(preview.file.analysis).length > 0 && (
          <details className="mt-3"><summary className="text-xs text-mute cursor-pointer">Hasil analisis</summary>
            <pre className="text-[11px] font-mono bg-panel rounded-lg p-3 mt-2 overflow-auto max-h-60">{JSON.stringify(preview.file.analysis, null, 2)}</pre></details>
        )}
      </Modal>
      <ConfirmDialog open={!!del} danger title="Hapus file?" confirmLabel="Hapus" message={`${del?.original_name} akan dihapus dari server.`}
        onClose={() => setDel(null)} onConfirm={async () => { await api.del(`/api/files/${del.id}`); toast("File dihapus"); load(); }} />
    </div>
  );
}
