import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, Bot, ChevronDown, ChevronRight, ExternalLink, File, Folder, GitBranch, GitCommit, Github, Loader2, Lock, Pencil, RefreshCw, Save, Search, Sparkles, Square, Star, X } from "lucide-react";
import CodeEditor from "../components/CodeEditor";
import Markdown from "../components/Markdown";
import { GithubConnectPanel, fetchGithubStatus } from "../components/GithubConnect";
import { Modal } from "../components/Modal";
import { api, seedChat, streamSSE } from "../services/api";
import { useApp } from "../hooks/useApp";

function buildTree(items) {
  const root = { name: "", path: "", children: {}, type: "dir" };
  for (const it of items) {
    const parts = it.path.split("/");
    let node = root;
    parts.forEach((p, i) => {
      const path = parts.slice(0, i + 1).join("/");
      if (!node.children[p]) node.children[p] = { name: p, path, children: {}, type: i === parts.length - 1 ? it.type : "dir", size: it.size };
      node = node.children[p];
    });
  }
  return root;
}
const sorted = (n) => Object.values(n.children).sort((a, b) => (a.type === b.type ? a.name.localeCompare(b.name) : a.type === "dir" ? -1 : 1));

function TreeNode({ node, depth, open, toggle, onPick, activePath }) {
  return sorted(node).map((c) => (
    <div key={c.path}>
      <button onClick={() => (c.type === "dir" ? toggle(c.path) : onPick(c.path))} style={{ paddingLeft: 8 + depth * 12 }}
        className={`w-full flex items-center gap-1.5 h-7 pr-2 text-xs text-left truncate rounded ${activePath === c.path ? "bg-panel text-ink" : "text-mute hover:text-ink hover:bg-panel"}`}>
        {c.type === "dir" ? (open[c.path] ? <ChevronDown size={12} /> : <ChevronRight size={12} />) : <span className="w-3" />}
        {c.type === "dir" ? <Folder size={13} className="text-accent shrink-0" /> : <File size={13} className="shrink-0" />}
        <span className="truncate">{c.name}</span>
      </button>
      {c.type === "dir" && open[c.path] && <TreeNode node={c} depth={depth + 1} open={open} toggle={toggle} onPick={onPick} activePath={activePath} />}
    </div>
  ));
}

function RepoView({ full, onBack }) {
  const { toast, theme } = useApp();
  const nav = useNavigate();
  const dark = theme === "dark" || (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  const [owner, repo] = full.split("/");
  const base = `/api/github/repo/${owner}/${repo}`;
  const [info, setInfo] = useState(null);
  const [ref, setRef] = useState("");
  const [tree, setTree] = useState(null);
  const [open, setOpen] = useState({});
  const [filter, setFilter] = useState("");
  const [file, setFile] = useState(null);
  const [edit, setEdit] = useState(null);
  const [commitMsg, setCommitMsg] = useState("");
  const [committing, setCommitting] = useState(false);
  const [tab, setTab] = useState("overview"); // overview | file | ai
  const [q, setQ] = useState("");
  const [ai, setAi] = useState(null);
  const [picked, setPicked] = useState([]);
  const abort = useRef(null);

  useEffect(() => {
    api.get(base).then((d) => { setInfo(d); setRef(d.default_branch); }).catch((e) => { toast(e.message, "error"); onBack(); });
  }, [full]);
  useEffect(() => {
    if (!ref) return;
    setTree(null);
    api.get(`${base}/tree?ref=${encodeURIComponent(ref)}`).then(setTree).catch((e) => { toast(e.message, "error"); setTree({ items: [] }); });
  }, [ref]);

  const root = useMemo(() => {
    if (!tree) return null;
    const f = filter.trim().toLowerCase();
    const items = f ? tree.items.filter((i) => i.type === "file" && i.path.toLowerCase().includes(f)) : tree.items;
    return buildTree(items);
  }, [tree, filter]);

  const pick = async (path) => {
    setTab("file"); setEdit(null); setFile({ path, loading: true });
    try { setFile(await api.get(`${base}/file?path=${encodeURIComponent(path)}&ref=${encodeURIComponent(ref)}`)); }
    catch (e) { toast(e.message, "error"); setFile(null); }
  };

  const commit = async () => {
    if (!commitMsg.trim()) return toast("Isi pesan commit", "error");
    setCommitting(true);
    try {
      const r = await api.put(`${base}/file`, { path: file.path, content: edit, message: commitMsg.trim(), sha: file.sha, branch: ref });
      setFile((f) => ({ ...f, content: edit, sha: r.sha })); setEdit(null); setCommitMsg("");
      toast(`Commit ${r.commit_sha} berhasil di-push ke ${ref}`, "success");
    } catch (e) { toast(e.message, "error"); } finally { setCommitting(false); }
  };

  const analyze = async (question) => {
    setTab("ai"); setAi({ text: "", note: "Memulai…" });
    const ctrl = new AbortController(); abort.current = ctrl;
    let raw = "";
    await streamSSE(`${base}/analyze`, { question, ref, paths: picked }, (ev) => {
      if (ev.type === "status" || ev.type === "notice") setAi((a) => ({ ...a, note: ev.message }));
      else if (ev.type === "start") setAi((a) => ({ ...a, note: `Model: ${ev.model_name || ev.model_id}` }));
      else if (ev.type === "token") { raw += ev.content; setAi((a) => ({ ...a, text: raw })); }
      else if (ev.type === "result") setAi((a) => ({ ...a, note: `Selesai · ${ev.files_read.length} file dibaca · ${ev.model_id}`, files: ev.files_read }));
      else if (ev.type === "error") { toast(ev.message, "error"); setAi((a) => ({ ...a, note: ev.message })); }
    }, ctrl.signal);
    setAi((a) => (a ? { ...a, done: true } : a));
  };

  const computerMode = () => {
    seedChat(`Clone repository https://github.com/${full} (branch ${ref}), pelajari kodenya, lalu `, "computer");
    nav("/");
  };

  if (!info) return <div className="h-full grid place-items-center"><Loader2 className="animate-spin text-mute" /></div>;
  const totalLang = Object.values(info.languages || {}).reduce((a, b) => a + b, 0) || 1;
  const canWrite = info.permissions?.push;

  return (
    <div className="h-full flex flex-col min-h-0">
      <div className="flex flex-wrap items-center gap-2 px-3 py-2 border-b border-line">
        <button className="icon-btn h-8 w-8" onClick={onBack} aria-label="Kembali"><ArrowLeft size={16} /></button>
        <Github size={16} />
        <a href={info.html_url} target="_blank" rel="noopener noreferrer" className="text-sm font-medium hover:underline truncate">{info.full_name}</a>
        {info.private && <Lock size={13} className="text-mute" />}
        <div className="flex items-center gap-1 text-xs">
          <GitBranch size={13} className="text-mute" />
          <select className="input h-7 w-auto py-0 text-xs" value={ref} onChange={(e) => setRef(e.target.value)}>
            {info.branches.map((b) => <option key={b}>{b}</option>)}
          </select>
        </div>
        <div className="flex-1" />
        <button className="btn-ghost h-8 text-xs" onClick={() => analyze("")}><Sparkles size={14} /> Analisis AI</button>
        <button className="btn-primary h-8 text-xs" onClick={computerMode}><Bot size={14} /> Kembangkan (Computer Mode)</button>
      </div>
      <div className="flex-1 min-h-0 grid md:grid-cols-[260px_minmax(0,1fr)]">
        <aside className="hidden md:flex flex-col min-h-0 border-r border-line">
          <div className="p-2 border-b border-line">
            <div className="relative">
              <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-mute" />
              <input className="input h-8 pl-8 text-xs" placeholder="Cari file…" value={filter} onChange={(e) => setFilter(e.target.value)} />
            </div>
          </div>
          <div className="flex-1 overflow-y-auto p-1">
            {!root ? <div className="py-6 grid place-items-center"><Loader2 size={16} className="animate-spin text-mute" /></div>
              : <TreeNode node={root} depth={0} open={filter ? new Proxy({}, { get: () => true }) : open} toggle={(p) => setOpen((o) => ({ ...o, [p]: !o[p] }))} onPick={pick} activePath={file?.path} />}
            {tree?.truncated && <p className="text-[11px] text-mute p-2">Struktur terlalu besar, sebagian file tidak ditampilkan.</p>}
          </div>
        </aside>
        <main className="flex flex-col min-h-0">
          <div className="flex items-center gap-1 px-2 h-10 border-b border-line text-sm">
            {[["overview", "Ringkasan"], ["file", "File"], ["ai", "AI"]].map(([k, l]) => (
              <button key={k} onClick={() => setTab(k)} className={`h-7 px-3 rounded-md ${tab === k ? "bg-panel text-ink" : "text-mute"}`}>{l}</button>
            ))}
            <select className="md:hidden input h-7 w-auto py-0 text-xs ml-auto max-w-[50%]" value="" onChange={(e) => e.target.value && pick(e.target.value)}>
              <option value="">Pilih file…</option>
              {tree?.items.filter((i) => i.type === "file").slice(0, 2000).map((i) => <option key={i.path}>{i.path}</option>)}
            </select>
          </div>
          <div className="flex-1 min-h-0 overflow-y-auto">
            {tab === "overview" && (
              <div className="p-4 space-y-5 max-w-4xl">
                {info.description && <p className="text-sm">{info.description}</p>}
                <div className="flex flex-wrap gap-4 text-xs text-mute">
                  <span className="flex items-center gap-1"><Star size={13} /> {info.stars}</span>
                  <span>{info.forks} fork</span><span>{info.open_issues} issue terbuka</span>
                  <span>{tree ? `${tree.items.filter((i) => i.type === "file").length} file` : "…"}</span>
                  <span>Akses: {canWrite ? "baca & tulis" : "baca saja"}</span>
                </div>
                {Object.keys(info.languages || {}).length > 0 && (
                  <div>
                    <div className="flex h-2 rounded-full overflow-hidden">
                      {Object.entries(info.languages).map(([l, n], i) => <div key={l} style={{ width: `${(n / totalLang) * 100}%`, background: `hsl(${(i * 67) % 360} 65% 50%)` }} />)}
                    </div>
                    <div className="flex flex-wrap gap-3 mt-2 text-xs">
                      {Object.entries(info.languages).map(([l, n], i) => <span key={l} className="flex items-center gap-1"><span className="h-2 w-2 rounded-full" style={{ background: `hsl(${(i * 67) % 360} 65% 50%)` }} />{l} {((n / totalLang) * 100).toFixed(1)}%</span>)}
                    </div>
                  </div>
                )}
                {info.commits?.length > 0 && (
                  <div>
                    <h3 className="text-sm font-medium mb-2">Commit terbaru</h3>
                    <div className="space-y-1">
                      {info.commits.map((c) => (
                        <a key={c.sha} href={c.url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 text-xs rounded-lg px-2 py-1.5 hover:bg-panel">
                          <GitCommit size={13} className="text-mute shrink-0" /><code className="text-accent">{c.sha}</code>
                          <span className="truncate flex-1">{c.message}</span>
                          <span className="text-mute shrink-0 hidden sm:inline">{c.author} · {c.date ? new Date(c.date).toLocaleDateString("id-ID") : ""}</span>
                        </a>
                      ))}
                    </div>
                  </div>
                )}
                {info.readme && <div className="border border-line rounded-xl p-4"><Markdown text={info.readme} /></div>}
              </div>
            )}
            {tab === "file" && (!file ? <p className="p-4 text-sm text-mute">Pilih file dari struktur repository.</p> : file.loading ? (
              <div className="py-10 grid place-items-center"><Loader2 className="animate-spin text-mute" /></div>
            ) : (
              <div className="flex flex-col h-full min-h-0">
                <div className="flex flex-wrap items-center gap-2 px-3 py-2 border-b border-line text-xs">
                  <code className="truncate">{file.path}</code>
                  <span className="text-mute">{file.size} B</span>
                  <div className="flex-1" />
                  <label className="flex items-center gap-1 text-mute"><input type="checkbox" checked={picked.includes(file.path)}
                    onChange={(e) => setPicked((p) => (e.target.checked ? [...p, file.path].slice(-25) : p.filter((x) => x !== file.path)))} /> Sertakan di analisis AI</label>
                  {file.content != null && !file.binary && edit == null && <button className="btn-ghost h-7 text-xs" onClick={() => { setEdit(file.content); setCommitMsg(`Update ${file.path}`); }}><Pencil size={13} /> Edit</button>}
                  {file.html_url && <a href={file.html_url} target="_blank" rel="noopener noreferrer" className="btn-ghost h-7 text-xs"><ExternalLink size={13} /></a>}
                </div>
                {file.binary || file.too_large ? <p className="p-4 text-sm text-mute">{file.binary ? "File biner tidak bisa ditampilkan." : "File terlalu besar untuk ditampilkan."}</p> : (
                  <div className="flex-1 min-h-0 overflow-auto">
                    <CodeEditor path={file.path} value={edit ?? file.content ?? ""} dark={dark} readOnly={edit == null} onChange={(v) => setEdit(v)} />
                  </div>
                )}
                {edit != null && (
                  <div className="border-t border-line p-2 flex flex-wrap gap-2">
                    <input className="input h-9 flex-1 min-w-[180px]" value={commitMsg} onChange={(e) => setCommitMsg(e.target.value)} placeholder="Pesan commit" />
                    <button className="btn-ghost h-9" onClick={() => setEdit(null)}><X size={14} /> Batal</button>
                    <button className="btn-primary h-9" disabled={committing || !canWrite} title={canWrite ? "" : "Tidak punya akses tulis"} onClick={commit}>
                      {committing ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Commit & Push
                    </button>
                  </div>
                )}
              </div>
            ))}
            {tab === "ai" && (
              <div className="p-4 max-w-4xl space-y-3">
                <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); analyze(q); }}>
                  <input className="input h-9 flex-1 min-w-0" placeholder="Tanya tentang kode repo ini, mis. bagaimana alur autentikasinya?" value={q} onChange={(e) => setQ(e.target.value)} />
                  {ai && !ai.done ? <button type="button" className="btn-ghost h-9" onClick={() => abort.current?.abort()}><Square size={14} /></button>
                    : <button className="btn-primary h-9"><Sparkles size={14} /> Tanya</button>}
                </form>
                {picked.length > 0 && <p className="text-xs text-mute">File disertakan: {picked.join(", ")} <button className="text-accent" onClick={() => setPicked([])}>hapus</button></p>}
                {!ai && <p className="text-sm text-mute">AI membaca struktur, README, file konfigurasi, dan file yang kamu pilih langsung dari GitHub lalu menganalisisnya.</p>}
                {ai?.note && <p className="text-xs text-mute flex items-center gap-1.5">{!ai.done && <Loader2 size={12} className="animate-spin" />}{ai.note}</p>}
                {ai?.text && <Markdown text={ai.text} />}
                {ai?.done && ai.text && (
                  <button className="btn-ghost h-8 text-xs" onClick={() => { seedChat(`Repository https://github.com/${full} (branch ${ref}). Kerjakan saran berikut:\n\n${ai.text.slice(0, 3000)}`, "computer"); nav("/"); }}>
                    <Bot size={13} /> Kerjakan saran ini dengan Computer Mode
                  </button>
                )}
              </div>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}

export default function GithubPage() {
  const { toast } = useApp();
  const [st, setSt] = useState(null);
  const [repos, setRepos] = useState(null);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [sel, setSel] = useState(() => new URLSearchParams(location.search).get("repo"));
  const [manual, setManual] = useState("");
  const [connect, setConnect] = useState(false);

  const refresh = () => fetchGithubStatus().then(setSt);
  useEffect(() => { refresh(); }, []);
  const load = (p = 1, query = q) => {
    if (p === 1) setRepos(null);
    api.get(`/api/github/repos?page=${p}&q=${encodeURIComponent(query)}`)
      .then((d) => { setRepos((r) => (p === 1 ? d.items : [...(r || []), ...d.items])); setMore(d.has_more); setPage(p); })
      .catch((e) => { toast(e.message, "error"); setRepos([]); });
  };
  useEffect(() => { if (st?.connected) load(1, ""); }, [st?.connected]);

  if (sel) return <RepoView full={sel} onBack={() => { setSel(null); history.replaceState(null, "", "/github"); }} />;

  const openManual = (e) => {
    e.preventDefault();
    const m = manual.trim().replace(/\.git$/, "").match(/(?:github\.com\/)?([\w.-]+)\/([\w.-]+)\/?$/);
    if (!m) return toast("Format: owner/repo atau URL GitHub", "error");
    setSel(`${m[1]}/${m[2]}`);
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 py-6 space-y-5">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2"><Github size={22} /> GitHub Integration</h1>
          <p className="text-sm text-mute mt-1">Hubungkan akun GitHub, jelajahi repository, baca & edit file (commit langsung), analisis kode dengan AI, dan kembangkan proyek lewat Computer Mode.</p>
        </div>
        <div className="card p-4">
          {st?.connected ? (
            <div className="flex items-center gap-3">
              {st.avatar_url ? <img src={st.avatar_url} alt="" className="h-9 w-9 rounded-full" /> : <Github size={22} />}
              <div className="flex-1 min-w-0"><p className="text-sm font-medium">Terhubung sebagai @{st.login}</p><p className="text-xs text-mute truncate">{st.scopes ? `scope: ${st.scopes}` : ""}</p></div>
              <button className="btn-ghost h-8 text-xs" onClick={() => setConnect(true)}>Kelola</button>
            </div>
          ) : st ? <GithubConnectPanel onConnected={refresh} /> : <div className="grid place-items-center py-3"><Loader2 size={16} className="animate-spin text-mute" /></div>}
        </div>
        <form onSubmit={openManual} className="flex gap-2">
          <input className="input h-10 flex-1 min-w-0" placeholder="Buka repo publik: owner/repo atau https://github.com/owner/repo" value={manual} onChange={(e) => setManual(e.target.value)} />
          <button className="btn-primary h-10">Buka</button>
        </form>
        {st?.connected && (
          <div className="space-y-3">
            <div className="flex gap-2">
              <form className="relative flex-1" onSubmit={(e) => { e.preventDefault(); load(1, q); }}>
                <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-mute" />
                <input className="input h-9 pl-9" placeholder="Cari repository kamu…" value={q} onChange={(e) => setQ(e.target.value)} />
              </form>
              <button className="icon-btn h-9 w-9" onClick={() => load(1, q)} aria-label="Muat ulang"><RefreshCw size={15} /></button>
            </div>
            {repos === null ? <div className="py-10 grid place-items-center"><Loader2 className="animate-spin text-mute" /></div> : repos.length === 0 ? <p className="text-sm text-mute py-6 text-center">Tidak ada repository.</p> : (
              <div className="grid sm:grid-cols-2 gap-2">
                {repos.map((r) => (
                  <button key={r.full_name} onClick={() => setSel(r.full_name)} className="card p-3 text-left hover:bg-panel">
                    <p className="text-sm font-medium truncate flex items-center gap-1.5">{r.private && <Lock size={12} className="text-mute" />}{r.full_name}</p>
                    <p className="text-xs text-mute line-clamp-2 mt-0.5 min-h-[2rem]">{r.description || "Tanpa deskripsi"}</p>
                    <p className="text-[11px] text-mute mt-1.5 flex gap-3">{r.language && <span>{r.language}</span>}<span className="flex items-center gap-0.5"><Star size={11} />{r.stargazers_count}</span><span>{new Date(r.updated_at).toLocaleDateString("id-ID")}</span></p>
                  </button>
                ))}
              </div>
            )}
            {more && <button className="btn-ghost w-full justify-center" onClick={() => load(page + 1)}>Muat lebih banyak</button>}
          </div>
        )}
      </div>
      <Modal open={connect} onClose={() => { setConnect(false); refresh(); }} title="Akun GitHub">
        <GithubConnectPanel onConnected={refresh} />
      </Modal>
    </div>
  );
}
