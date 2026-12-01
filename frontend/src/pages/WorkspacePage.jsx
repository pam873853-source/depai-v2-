import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Check, ChevronDown, ChevronRight, Download, File, FilePlus, Folder, FolderPlus, GitCompare, History, Loader2,
  MessageSquare, Pencil, Play, RotateCcw, Save, Square, Terminal as TermIcon, Trash2, Upload, X } from "lucide-react";
import { api, formatBytes } from "../services/api";
import { useApp } from "../hooks/useApp";
import CodeEditor from "../components/CodeEditor";
import DiffView from "../components/DiffView";
import { ConfirmDialog, Modal, PromptDialog } from "../components/Modal";

function buildTree(files) {
  const root = { name: "", path: "", dirs: {}, files: [] };
  for (const f of files) {
    const parts = f.path.split("/");
    let node = root;
    parts.slice(0, -1).forEach((p, i) => {
      node.dirs[p] ||= { name: p, path: parts.slice(0, i + 1).join("/"), dirs: {}, files: [] };
      node = node.dirs[p];
    });
    node.files.push({ ...f, name: parts[parts.length - 1] });
  }
  return root;
}

function TreeNode({ node, depth, open, toggle, active, onOpen, onMenu }) {
  const dirs = Object.values(node.dirs).sort((a, b) => a.name.localeCompare(b.name));
  const files = [...node.files].sort((a, b) => a.name.localeCompare(b.name));
  return (
    <>
      {dirs.map((d) => (
        <div key={d.path}>
          <div className="group flex items-center rounded-md hover:bg-panel pr-1" style={{ paddingLeft: depth * 12 + 4 }}>
            <button className="flex-1 min-w-0 flex items-center gap-1.5 h-7 text-[13px] text-left" onClick={() => toggle(d.path)}>
              {open.has(d.path) ? <ChevronDown size={13} className="text-mute shrink-0" /> : <ChevronRight size={13} className="text-mute shrink-0" />}
              <Folder size={14} className="text-accent shrink-0" /><span className="truncate">{d.name}</span>
            </button>
            <button className="icon-btn h-6 w-6 opacity-100 sm:opacity-0 group-hover:opacity-100" aria-label={`Opsi ${d.name}`} onClick={() => onMenu(d, true)}><Pencil size={12} /></button>
          </div>
          {open.has(d.path) && <TreeNode node={d} depth={depth + 1} open={open} toggle={toggle} active={active} onOpen={onOpen} onMenu={onMenu} />}
        </div>
      ))}
      {files.map((f) => (
        <div key={f.path} className={`group flex items-center rounded-md pr-1 ${active === f.path ? "bg-panel" : "hover:bg-panel"}`} style={{ paddingLeft: depth * 12 + 22 }}>
          <button className="flex-1 min-w-0 flex items-center gap-1.5 h-7 text-[13px] text-left" onClick={() => onOpen(f.path)}>
            <File size={13} className="text-mute shrink-0" /><span className={`truncate ${f.is_modified ? "text-accent" : ""}`}>{f.name}</span>
            {f.is_modified && <span className="text-[10px] text-accent">M</span>}{!f.in_original && f.is_modified === false ? null : null}
          </button>
          <button className="icon-btn h-6 w-6 opacity-100 sm:opacity-0 group-hover:opacity-100" aria-label={`Opsi ${f.name}`} onClick={() => onMenu(f, false)}><Pencil size={12} /></button>
        </div>
      ))}
    </>
  );
}

function Terminal({ pid, onRan }) {
  const { toast } = useApp();
  const [cmd, setCmd] = useState("");
  const [cwd, setCwd] = useState("");
  const [bg, setBg] = useState(false);
  const [log, setLog] = useState([]);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const [procs, setProcs] = useState([]);
  const hist = useRef([]); const hIdx = useRef(-1);
  const out = useRef(null);
  const loadProcs = useCallback(() => api.get(`/api/projects/${pid}/processes`).then((d) => setProcs(d.items)).catch(() => {}), [pid]);
  useEffect(() => { loadProcs(); }, [loadProcs]);
  useEffect(() => { if (out.current) out.current.scrollTop = out.current.scrollHeight; }, [log]);

  const run = async (command, confirmed = false) => {
    setBusy(true);
    try {
      const r = await api.post(`/api/projects/${pid}/terminal`, { command, cwd, confirmed, background: bg });
      if (r.requires_confirmation) { setConfirm({ command, reason: r.reason }); return; }
      if (r.background) setLog((l) => [...l, { command, text: `[background] PID ${r.pid} dimulai\n${r.log_tail || ""}`, code: 0 }]);
      else setLog((l) => [...l, { command, text: (r.stdout || "") + (r.stderr ? `\n${r.stderr}` : ""), code: r.exit_code, ms: r.duration_ms, timeout: r.timed_out }]);
      loadProcs(); onRan?.();
    } catch (e) { setLog((l) => [...l, { command, text: e.message, code: -1, blocked: true }]); }
    finally { setBusy(false); }
  };

  return (
    <div className="h-full flex flex-col">
      <div ref={out} className="flex-1 overflow-auto bg-[#0d0f0e] text-[#e6e8e6] font-mono text-[12px] p-3 rounded-lg">
        {log.length === 0 && <p className="text-[#8a8f8c]">Terminal sandbox project. Perintah berjalan di working copy dengan batas waktu & resource. Perintah berisiko perlu konfirmasi; perintah berbahaya diblokir.</p>}
        {log.map((l, i) => (
          <div key={i} className="mb-3">
            <div><span className="text-[#5fc39b]">$</span> {l.command}</div>
            <pre className={`whitespace-pre-wrap ${l.blocked ? "text-[#eb6464]" : ""}`}>{l.text}</pre>
            {!l.blocked && <div className="text-[#8a8f8c]">exit {l.code}{l.ms != null ? ` · ${l.ms} ms` : ""}{l.timeout ? " · TIMEOUT" : ""}</div>}
          </div>
        ))}
        {busy && <div className="text-[#8a8f8c]">menjalankan…</div>}
      </div>
      <form className="mt-2 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (cmd.trim() && !busy) { hist.current.unshift(cmd); hIdx.current = -1; run(cmd.trim()); setCmd(""); } }}>
        <input className="input font-mono text-[13px] flex-1 min-w-[180px]" placeholder="npm install, python main.py, ls -la…" value={cmd} onChange={(e) => setCmd(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "ArrowUp" && hist.current.length) { e.preventDefault(); hIdx.current = Math.min(hIdx.current + 1, hist.current.length - 1); setCmd(hist.current[hIdx.current]); }
            if (e.key === "ArrowDown") { e.preventDefault(); hIdx.current = Math.max(hIdx.current - 1, -1); setCmd(hIdx.current < 0 ? "" : hist.current[hIdx.current]); }
          }} aria-label="Perintah terminal" />
        <input className="input font-mono text-[13px] w-28" placeholder="cwd" value={cwd} onChange={(e) => setCwd(e.target.value)} aria-label="Direktori kerja" />
        <label className="flex items-center gap-1.5 text-xs text-mute"><input type="checkbox" checked={bg} onChange={(e) => setBg(e.target.checked)} /> background</label>
        <button className="btn-primary" disabled={busy || !cmd.trim()}><Play size={14} /> Run</button>
      </form>
      {procs.length > 0 && (
        <div className="mt-2 text-xs space-y-1">
          {procs.map((p) => (
            <div key={p.pid} className="flex items-center gap-2 card px-2 py-1.5">
              <span className={`h-2 w-2 rounded-full ${p.running ? "bg-accent" : "bg-mute"}`} />
              <span className="font-mono truncate flex-1">{p.command}</span><span className="text-mute">PID {p.pid}</span>
              {p.running && <button className="btn-outline h-7 text-xs" onClick={async () => { await api.post(`/api/projects/${pid}/processes/stop?pid_num=${p.pid}`); loadProcs(); toast("Proses dihentikan"); }}><Square size={11} /> Stop</button>}
            </div>
          ))}
        </div>
      )}
      <ConfirmDialog open={!!confirm} title="Konfirmasi perintah" confirmLabel="Jalankan"
        message={`${confirm?.reason}\n\nPerintah: ${confirm?.command}`} onClose={() => setConfirm(null)} onConfirm={() => run(confirm.command, true)} />
    </div>
  );
}

export default function WorkspacePage() {
  const { id: pid } = useParams();
  const nav = useNavigate();
  const { toast, theme } = useApp();
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(new Set());
  const [active, setActive] = useState(null);
  const [file, setFile] = useState(null); // {path, content, saved, binary}
  const [tab, setTab] = useState(() => (window.matchMedia("(min-width: 1024px)").matches ? "editor" : "files"));
  const [changes, setChanges] = useState([]);
  const [diff, setDiff] = useState(null);
  const [chats, setChats] = useState([]);
  const [menu, setMenu] = useState(null);
  const [prompt, setPrompt] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const upInput = useRef(null);
  const dark = theme === "dark" || (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);

  const load = useCallback(() => api.get(`/api/projects/${pid}`).then(setData).catch((e) => { toast(e.message, "error"); nav("/projects"); }), [pid]);
  const loadChanges = useCallback(() => api.get(`/api/projects/${pid}/changes`).then((d) => setChanges(d.items)).catch(() => {}), [pid]);
  useEffect(() => { load(); loadChanges(); api.get(`/api/conversations?project_id=${pid}`).then((d) => setChats(d.items)).catch(() => {}); }, [pid]);

  const tree = useMemo(() => buildTree(data?.files || []), [data]);
  const dirty = file && !file.binary && file.content !== file.saved;
  const pending = changes.filter((c) => c.status === "pending").length;

  const openFile = async (path) => {
    if (dirty && !window.__depaiDiscard) { setConfirm({ title: "Buang perubahan?", message: `Perubahan pada ${file.path} belum disimpan.`, action: () => { window.__depaiDiscard = true; openFile(path).finally(() => { window.__depaiDiscard = false; }); } }); return; }
    setActive(path); setTab("editor");
    const meta = data.files.find((f) => f.path === path);
    if (meta?.is_binary) { setFile({ path, binary: true, size: meta.size_bytes }); return; }
    try { const r = await api.get(`/api/projects/${pid}/file?path=${encodeURIComponent(path)}`); setFile({ path, content: r.content, saved: r.content }); }
    catch (e) { setFile({ path, binary: true, error: e.message }); }
  };
  const save = useCallback(async () => {
    if (!dirty) return;
    setSaving(true);
    try {
      const r = await api.put(`/api/projects/${pid}/file`, { path: file.path, content: file.content });
      setFile((f) => ({ ...f, saved: f.content }));
      toast(r.changed ? "Tersimpan di server" : "Tidak ada perubahan", "success");
      load(); loadChanges();
    } catch (e) { toast(e.message, "error"); } finally { setSaving(false); }
  }, [dirty, file, pid]);
  useEffect(() => {
    const h = (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); save(); } };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, [save]);

  const showDiff = async (path) => {
    try { const r = await api.get(`/api/projects/${pid}/diff?path=${encodeURIComponent(path)}`); setDiff({ title: `Diff vs original: ${path}`, diff: r.diff }); }
    catch (e) { toast(e.message, "error"); }
  };
  const changeAction = async (c, action) => {
    try { await api.post(`/api/projects/${pid}/changes/${c.id}/${action}`); toast({ apply: "Perubahan diterapkan", reject: "Perubahan ditolak", revert: "Perubahan di-undo" }[action], "success"); loadChanges(); load(); if (active === c.path) openFile(c.path); }
    catch (e) { toast(e.message, "error"); }
  };
  const exportZip = async () => {
    setExporting(true);
    try { const r = await api.post(`/api/projects/${pid}/export`); toast(`ZIP dibuat (${r.files} file)`, "success"); window.location.href = api.url(r.url); load(); }
    catch (e) { toast(e.message, "error"); } finally { setExporting(false); }
  };

  if (!data) return <div className="h-full grid place-items-center text-mute"><Loader2 className="animate-spin" /></div>;
  const p = data.project;

  const TABS = [
    { k: "files", label: "Files", mobileOnly: true },
    { k: "editor", label: "Editor" },
    { k: "changes", label: `Change Log${pending ? ` (${pending})` : ""}` },
    { k: "terminal", label: "Terminal" },
    { k: "chat", label: "AI Chat" },
    { k: "exports", label: "Exports" },
  ];

  const fileTree = (
    <div className="h-full flex flex-col">
      <div className="flex items-center justify-between px-2 h-9 text-xs text-mute">
        <span className="uppercase tracking-wider">Working Copy · {data.files.length}</span>
        <div className="flex">
          <button className="icon-btn h-7 w-7" title="File baru" aria-label="File baru" onClick={() => setPrompt({ title: "File baru", label: "Path (mis. src/app.js)", initial: "", submit: async (v) => { await api.put(`/api/projects/${pid}/file`, { path: v, content: "" }); await load(); openFile(v); } })}><FilePlus size={14} /></button>
          <button className="icon-btn h-7 w-7" title="Folder baru" aria-label="Folder baru" onClick={() => setPrompt({ title: "Folder baru", label: "Path folder", initial: "", submit: async (v) => { await api.post(`/api/projects/${pid}/folder`, { path: v }); toast("Folder dibuat (tampil setelah berisi file)"); load(); } })}><FolderPlus size={14} /></button>
          <button className="icon-btn h-7 w-7" title="Upload file" aria-label="Upload file" onClick={() => upInput.current?.click()}><Upload size={14} /></button>
        </div>
      </div>
      <div className="flex-1 overflow-auto px-1 pb-2">
        {data.files.length === 0 && <p className="text-xs text-mute px-2 py-3">Project kosong. Buat file, upload, atau minta AI membuatkan.</p>}
        <TreeNode node={tree} depth={0} open={open} active={active}
          toggle={(path) => setOpen((s) => { const n = new Set(s); n.has(path) ? n.delete(path) : n.add(path); return n; })}
          onOpen={openFile} onMenu={(n, isDir) => setMenu({ ...n, isDir })} />
      </div>
    </div>
  );

  return (
    <div className="h-full flex flex-col">
      <div className="shrink-0 flex flex-wrap items-center gap-2 px-3 sm:px-4 pb-2 border-b border-line">
        <Link to="/projects" className="icon-btn" aria-label="Kembali"><ArrowLeft size={17} /></Link>
        <div className="min-w-0 flex-1 basis-[calc(100%-3rem)] sm:basis-0">
          <h1 className="font-semibold truncate">{p.name}</h1>
          <p className="text-xs text-mute truncate">{data.has_original ? "Original Project tersimpan · " : ""}{p.file_count} file · {formatBytes(p.total_bytes)}</p>
        </div>
        <select className="input h-8 w-auto text-xs" value={p.review_mode} aria-label="Mode review"
          onChange={async (e) => { await api.patch(`/api/projects/${pid}`, { review_mode: e.target.value }); load(); toast(`Mode review: ${e.target.value}`); }}>
          <option value="auto">Review: auto</option><option value="manual">Review: manual (diff dulu)</option>
        </select>
        {data.has_original && <button className="btn-outline h-8 text-xs" onClick={() => setConfirm({ title: "Reset ke original?", danger: true, message: "Working copy akan dikembalikan persis seperti Original Project. Semua perubahan ditandai reverted.", action: async () => { await api.post(`/api/projects/${pid}/reset`); toast("Direset ke original"); load(); loadChanges(); setFile(null); setActive(null); } })}><RotateCcw size={13} /> Reset</button>}
        <button className="btn-primary h-8 text-xs" disabled={exporting} onClick={exportZip}>{exporting ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />} Export ZIP</button>
        <input ref={upInput} type="file" multiple hidden onChange={async (e) => {
          const fs = e.target.files; e.target.value = "";
          try { const r = await api.upload(`/api/projects/${pid}/upload?dir=${encodeURIComponent(active?.includes("/") ? active.split("/").slice(0, -1).join("/") : "")}`, fs); toast(`${r.results?.length ?? fs.length} file diunggah`, "success"); load(); loadChanges(); }
          catch (err) { toast(err.message, "error"); }
        }} />
      </div>
      <div className="shrink-0 flex gap-1 px-3 sm:px-4 py-1.5 overflow-x-auto border-b border-line">
        {TABS.map((t) => (
          <button key={t.k} onClick={() => setTab(t.k)} className={`${t.mobileOnly ? "lg:hidden" : ""} shrink-0 h-8 px-3 rounded-full text-xs font-medium ${tab === t.k ? "bg-ink text-bg" : "text-mute hover:bg-panel"}`}>{t.label}</button>
        ))}
      </div>
      <div className="flex-1 min-h-0 flex">
        <div className="hidden lg:block w-64 shrink-0 border-r border-line">{fileTree}</div>
        <div className="flex-1 min-w-0 p-2 sm:p-3">
          {tab === "files" && <div className="lg:hidden h-full">{fileTree}</div>}
          {tab === "editor" && (
            !file ? <div className="h-full grid place-items-center text-sm text-mute text-center px-6">Pilih file di panel Files untuk membuka editor.</div> : (
              <div className="h-full flex flex-col">
                <div className="flex items-center gap-2 mb-2">
                  <span className="font-mono text-xs truncate flex-1">{file.path}{dirty && <span className="text-warn"> ● belum disimpan</span>}</span>
                  {data.has_original && <button className="btn-ghost h-8 text-xs" onClick={() => showDiff(file.path)}><GitCompare size={13} /> Diff</button>}
                  <a className="btn-ghost h-8 text-xs" href={api.url(`/api/projects/${pid}/raw?path=${encodeURIComponent(file.path)}`)}><Download size={13} /></a>
                  {!file.binary && <button className="btn-primary h-8 text-xs" disabled={!dirty || saving} onClick={save}>{saving ? <Loader2 size={13} className="animate-spin" /> : <Save size={13} />} Simpan</button>}
                </div>
                <div className="flex-1 min-h-0 rounded-lg border border-line overflow-hidden">
                  {file.binary ? <div className="h-full grid place-items-center text-sm text-mute text-center p-6">{file.error || `File biner (${formatBytes(file.size)}) — tidak dapat diedit sebagai teks. Gunakan tombol download.`}</div>
                    : <CodeEditor path={file.path} value={file.content} dark={dark} onChange={(v) => setFile((f) => ({ ...f, content: v }))} />}
                </div>
              </div>
            )
          )}
          {tab === "changes" && (
            <div className="h-full overflow-auto space-y-2">
              {changes.length === 0 && <p className="text-sm text-mute p-4 text-center">Belum ada perubahan. Semua edit (manual maupun AI) tercatat di sini dan bisa di-undo.</p>}
              {changes.map((c) => (
                <div key={c.id} className="card p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <History size={14} className="text-mute" />
                    <span className="font-mono text-xs truncate flex-1 min-w-[120px]">{c.path}</span>
                    <span className="chip h-6">{c.change_type}</span>
                    <span className="chip h-6">{c.author}</span>
                    <span className={`chip h-6 ${c.status === "pending" ? "text-warn border-warn/40" : c.status === "applied" ? "text-accent border-accent/40" : ""}`}>{c.status}</span>
                  </div>
                  {c.summary && <p className="text-xs text-mute mt-1.5">{c.summary}</p>}
                  <p className="text-[11px] text-mute mt-1">{new Date(c.created_at).toLocaleString("id-ID")}</p>
                  <div className="flex flex-wrap gap-2 mt-2">
                    <button className="btn-ghost h-7 text-xs" onClick={() => setDiff({ title: `${c.change_type}: ${c.path}`, diff: c.diff })}><GitCompare size={12} /> Lihat diff</button>
                    {c.status === "pending" && <><button className="btn-primary h-7 text-xs" onClick={() => changeAction(c, "apply")}><Check size={12} /> Terapkan</button>
                      <button className="btn-outline h-7 text-xs" onClick={() => changeAction(c, "reject")}><X size={12} /> Tolak</button></>}
                    {c.status === "applied" && <button className="btn-outline h-7 text-xs" onClick={() => changeAction(c, "revert")}><RotateCcw size={12} /> Undo</button>}
                  </div>
                </div>
              ))}
            </div>
          )}
          {tab === "terminal" && <Terminal pid={pid} onRan={load} />}
          {tab === "chat" && (
            <div className="h-full overflow-auto">
              <div className="card p-4 mb-3">
                <p className="text-sm">Chat AI yang terhubung ke project ini memakai Computer Mode: DEPAI bisa membaca, mengedit, menjalankan perintah di workspace, dan membuat ZIP final — setiap aksi tercatat dan perubahan masuk Change Log.</p>
                <button className="btn-primary mt-3" onClick={() => nav(`/?project=${pid}`)}><MessageSquare size={15} /> Chat baru untuk project ini</button>
              </div>
              {chats.map((c) => <Link key={c.id} to={`/c/${c.id}`} className="block card px-3 py-2.5 mb-2 text-sm hover:bg-panel truncate">{c.title}</Link>)}
            </div>
          )}
          {tab === "exports" && (
            <div className="h-full overflow-auto space-y-2">
              {data.exports.length === 0 && <p className="text-sm text-mute p-4 text-center">Belum ada Final Project ZIP. Klik Export ZIP.</p>}
              {data.exports.map((e) => (
                <a key={e.name} href={api.url(e.url)} className="card flex items-center gap-3 px-3 py-2.5 hover:bg-panel">
                  <Download size={15} className="text-accent" /><span className="font-mono text-xs truncate flex-1">{e.name}</span><span className="text-xs text-mute">{formatBytes(e.size)}</span>
                </a>
              ))}
            </div>
          )}
        </div>
      </div>

      <Modal open={!!menu} onClose={() => setMenu(null)} title={menu?.path}>
        <div className="space-y-1">
          <button className="w-full flex items-center gap-2 px-3 h-9 rounded-lg hover:bg-panel text-sm" onClick={() => { const m = menu; setMenu(null); setPrompt({ title: "Ganti nama / pindahkan", label: "Path baru", initial: m.path, submit: async (v) => { await api.post(`/api/projects/${pid}/rename`, { path: m.path, new_path: v }); toast("Berhasil dipindahkan"); load(); loadChanges(); if (active === m.path) { setActive(null); setFile(null); } } }); }}><Pencil size={14} /> Ganti nama</button>
          {!menu?.isDir && data.has_original && <button className="w-full flex items-center gap-2 px-3 h-9 rounded-lg hover:bg-panel text-sm" onClick={() => { const m = menu; setMenu(null); showDiff(m.path); }}><GitCompare size={14} /> Diff vs original</button>}
          <button className="w-full flex items-center gap-2 px-3 h-9 rounded-lg hover:bg-panel text-sm text-danger" onClick={() => { const m = menu; setMenu(null); setConfirm({ title: "Hapus?", danger: true, message: `${m.isDir ? "Folder" : "File"} ${m.path} akan dihapus dari working copy (tercatat di Change Log${m.isDir ? "" : " dan bisa di-undo"}).`, action: async () => { await api.post(`/api/projects/${pid}/delete`, { path: m.path }); toast("Dihapus"); load(); loadChanges(); if (active === m.path) { setActive(null); setFile(null); } } }); }}><Trash2 size={14} /> Hapus</button>
        </div>
      </Modal>
      <Modal open={!!diff} onClose={() => setDiff(null)} title={diff?.title} wide><DiffView diff={diff?.diff} /></Modal>
      <PromptDialog open={!!prompt} title={prompt?.title} label={prompt?.label} initial={prompt?.initial} onClose={() => setPrompt(null)}
        onSubmit={async (v) => { try { await prompt.submit(v); } catch (e) { toast(e.message, "error"); } }} />
      <ConfirmDialog open={!!confirm} title={confirm?.title} message={confirm?.message} danger={confirm?.danger} confirmLabel="Lanjutkan"
        onClose={() => setConfirm(null)} onConfirm={async () => { try { await confirm.action(); } catch (e) { toast(e.message, "error"); } }} />
    </div>
  );
}
