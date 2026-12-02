import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, Download, Eye, File, FolderOpen, Globe, Loader2, MessageCircle, Play, Rocket, Save, Send, Server, Smartphone, Sparkles, Square, Terminal, Trash2, Wand2 } from "lucide-react";
import CodeEditor from "../components/CodeEditor";
import Markdown from "../components/Markdown";
import { ConfirmDialog } from "../components/Modal";
import { api, streamSSE } from "../services/api";
import { useApp } from "../hooks/useApp";
import { buildDocument } from "./PlaygroundPage";

const KINDS = {
  website: { icon: Globe, desc: "Landing page, company profile, portofolio, toko online statis.",
    ideas: ["Landing page kedai kopi dengan menu, galeri, testimoni, dan tombol pesan via WhatsApp", "Portofolio fotografer dengan galeri lightbox dan form kontak", "Company profile agensi digital dengan mode gelap"] },
  telegram: { icon: Send, desc: "Bot Telegram dengan perintah, menu tombol, dan balasan AI.",
    ideas: ["Bot Telegram asisten AI yang menjawab pertanyaan memakai OpenRouter, dengan /start, /help, /reset", "Bot pengingat jadwal: /ingat 10m minum obat, /daftar, /hapus", "Bot toko: katalog produk dengan inline keyboard dan keranjang"] },
  whatsapp: { icon: MessageCircle, desc: "Bot WhatsApp auto-reply, menu, dan asisten AI.",
    ideas: ["Bot WhatsApp auto-reply toko dengan menu angka (1. katalog, 2. jam buka, 3. admin)", "Bot WhatsApp asisten AI yang membalas pesan memakai OpenRouter dan mengingat konteks per nomor", "Bot WhatsApp grup: sambutan member baru, !info, !tagall khusus admin"] },
  api: { icon: Server, desc: "REST API backend dengan validasi, database, dan dokumentasi.",
    ideas: ["REST API to-do dengan CRUD, SQLite, dan pencarian", "API pemendek URL dengan statistik klik", "API autentikasi register/login dengan hash password dan token JWT"] },
  app: { icon: Smartphone, desc: "Aplikasi web / PWA, full-stack, atau dashboard data.",
    ideas: ["Aplikasi catatan keuangan harian dengan grafik dan ekspor CSV", "Aplikasi kasir sederhana: produk, transaksi, struk", "Dashboard analisis CSV dengan grafik (Streamlit)"] },
};

const isText = (f) => !f.is_binary && f.size_bytes < 400000;

function BuildView({ pid, onBack, initialEvents }) {
  const { toast, theme } = useApp();
  const nav = useNavigate();
  const dark = theme === "dark" || (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  const [proj, setProj] = useState(null);
  const [files, setFiles] = useState([]);
  const [contents, setContents] = useState({});
  const [active, setActive] = useState(null);
  const [dirty, setDirty] = useState({});
  const [view, setView] = useState("code");
  const [run, setRun] = useState(null);
  const [out, setOut] = useState("");
  const [cmd, setCmd] = useState("");
  const [busy, setBusy] = useState("");
  const [procs, setProcs] = useState([]);
  const [instr, setInstr] = useState("");
  const [ai, setAi] = useState(initialEvents || null);
  const [confirm, setConfirm] = useState(null);
  const abort = useRef(null);

  const load = async (keepActive) => {
    const d = await api.get(`/api/projects/${pid}`);
    setProj(d.project);
    setFiles(d.files);
    const texts = d.files.filter(isText).slice(0, 80);
    const pairs = await Promise.all(texts.map((f) => api.get(`/api/projects/${pid}/file?path=${encodeURIComponent(f.path)}`).then((r) => [f.path, r.content]).catch(() => [f.path, null])));
    setContents(Object.fromEntries(pairs));
    setDirty({});
    if (!keepActive || !d.files.some((f) => f.path === keepActive)) {
      const pref = ["README.md", "index.html", "bot.py", "index.js", "server.js", "main.py", "app.py"];
      setActive(pref.find((p) => d.files.some((f) => f.path === p)) || d.files[0]?.path || null);
    }
    return d;
  };
  useEffect(() => { load().catch((e) => { toast(e.message, "error"); onBack(); }); }, [pid]);
  useEffect(() => {
    const t = setInterval(() => api.get(`/api/projects/${pid}/processes`).then((d) => setProcs(d.items)).catch(() => {}), 3000);
    return () => clearInterval(t);
  }, [pid]);
  useEffect(() => { if (ai?.run) setRun(ai.run); }, [ai?.run]);

  const kind = proj?.studio_kind;
  const htmlEntry = ["index.html", "public/index.html"].find((p) => contents[p] != null);
  const previewDoc = useMemo(() => {
    if (!htmlEntry) return null;
    const dir = htmlEntry.includes("/") ? htmlEntry.slice(0, htmlEntry.lastIndexOf("/") + 1) : "";
    const local = Object.fromEntries(Object.entries(contents).filter(([k, v]) => v != null && k.startsWith(dir)).map(([k, v]) => [k.slice(dir.length), v]));
    return buildDocument(local);
  }, [contents, htmlEntry]);

  const term = async (command, opts = {}) => {
    if (!command.trim()) return;
    setBusy(opts.background ? "start" : "cmd"); setView("terminal");
    setOut((o) => o + `\n$ ${command}\n`);
    try {
      const r = await api.post(`/api/projects/${pid}/terminal`, { command, background: !!opts.background, confirmed: !!opts.confirmed, timeout: opts.timeout });
      if (r.requires_confirmation) { setConfirm({ command, opts, reason: r.reason }); return; }
      if (r.background) setOut((o) => o + `[berjalan di background, pid ${r.pid}]\n${r.log_tail || ""}\n`);
      else setOut((o) => o + (r.stdout || "") + (r.stderr ? `\n${r.stderr}` : "") + `\n[exit ${r.exit_code}${r.timed_out ? " · timeout" : ""} · ${r.duration_ms} ms]\n`);
      if (!opts.background) load(active);
    } catch (e) { setOut((o) => o + `Error: ${e.message}\n`); }
    finally { setBusy(""); }
  };

  const save = async () => {
    const paths = Object.keys(dirty);
    try {
      for (const p of paths) await api.put(`/api/projects/${pid}/file`, { path: p, content: contents[p] });
      setDirty({}); toast(`${paths.length} file disimpan`, "success");
    } catch (e) { toast(e.message, "error"); }
  };

  const makeEnv = async () => {
    const ex = contents[".env.example"];
    if (ex == null) return toast("Tidak ada .env.example", "error");
    if (contents[".env"] != null) { setActive(".env"); setView("code"); return; }
    await api.put(`/api/projects/${pid}/file`, { path: ".env", content: ex });
    await load(".env"); setActive(".env"); setView("code");
    toast("File .env dibuat. Isi token/API key kamu lalu simpan.", "success");
  };

  const iterate = async (e) => {
    e?.preventDefault();
    if (!instr.trim() || busy) return;
    setBusy("ai"); setAi({ text: "", note: "Menghubungi AI…", live: [] });
    const ctrl = new AbortController(); abort.current = ctrl;
    let raw = "";
    await streamSSE("/api/studio/build", { project_id: pid, instruction: instr }, (ev) => handleEvent(ev, () => raw, (v) => { raw = v; }), ctrl.signal);
    setBusy("");
  };

  const handleEvent = (ev, getRaw, setRaw) => {
    if (ev.type === "status" || ev.type === "notice") setAi((a) => ({ ...a, note: ev.message }));
    else if (ev.type === "start") setAi((a) => ({ ...a, note: `Model: ${ev.model_name || ev.model_id}` }));
    else if (ev.type === "token") {
      const raw = getRaw() + ev.content; setRaw(raw);
      setAi((a) => ({ ...a, live: [...raw.matchAll(/<file path="([^"]+)"/g)].map((m) => m[1]), text: raw.replace(/<file path="[^"]+">[\s\S]*?(<\/file>|$)/g, "").replace(/<run[^>]*\/?>|<delete[^>]*\/?>/g, "") }));
    } else if (ev.type === "built") {
      setAi({ text: ev.summary, note: `Selesai · ${ev.files.length} file · ${ev.model_id}`, files: ev.files, run: ev.run });
      setInstr(""); load(active); toast(`AI memperbarui ${ev.files.length} file`, "success");
    } else if (ev.type === "error") { toast(ev.message, "error"); setAi((a) => ({ ...a, note: ev.message })); }
  };

  const download = async () => {
    try { const r = await api.post(`/api/projects/${pid}/export`); window.location.href = api.url(r.url); } catch (e) { toast(e.message, "error"); }
  };

  if (!proj) return <div className="h-full grid place-items-center"><Loader2 className="animate-spin text-mute" /></div>;
  const running = procs.filter((p) => p.running);
  const Icon = KINDS[kind]?.icon || Rocket;

  return (
    <div className="h-full flex flex-col min-h-0">
      <div className="flex flex-wrap items-center gap-2 px-3 py-2 border-b border-line">
        <button className="icon-btn h-8 w-8" onClick={onBack} aria-label="Kembali"><ArrowLeft size={16} /></button>
        <Icon size={16} className="text-accent" />
        <span className="text-sm font-medium truncate max-w-[50vw]">{proj.name}</span>
        <div className="flex-1" />
        {Object.keys(dirty).length > 0 && <button className="btn-primary h-8 text-xs" onClick={save}><Save size={14} /> Simpan ({Object.keys(dirty).length})</button>}
        <button className="btn-ghost h-8 text-xs" onClick={download}><Download size={14} /><span className="hidden sm:inline">ZIP</span></button>
        <button className="btn-ghost h-8 text-xs" onClick={() => nav(`/projects/${pid}`)}><FolderOpen size={14} /><span className="hidden sm:inline">Workspace</span></button>
      </div>
      <div className="flex-1 min-h-0 grid lg:grid-cols-[220px_minmax(0,1fr)_340px]">
        <aside className="hidden lg:flex flex-col min-h-0 border-r border-line">
          <p className="px-3 pt-3 pb-1 text-[11px] uppercase tracking-wider text-mute">File ({files.length})</p>
          <div className="flex-1 overflow-y-auto px-1 pb-2">
            {files.map((f) => (
              <button key={f.path} onClick={() => { setActive(f.path); setView("code"); }}
                className={`w-full flex items-center gap-1.5 h-7 px-2 rounded text-xs text-left truncate ${active === f.path && view === "code" ? "bg-panel text-ink" : "text-mute hover:text-ink hover:bg-panel"}`}>
                <File size={12} className="shrink-0" /><span className="truncate">{f.path}</span>{dirty[f.path] && <span className="h-1.5 w-1.5 rounded-full bg-accent ml-auto" />}
              </button>
            ))}
          </div>
        </aside>
        <main className="flex flex-col min-h-[50vh] lg:min-h-0 border-r border-line">
          <div className="flex items-center gap-1 px-2 h-10 border-b border-line text-sm">
            <select className="lg:hidden input h-7 w-auto py-0 text-xs max-w-[40%]" value={active || ""} onChange={(e) => { setActive(e.target.value); setView("code"); }}>
              {files.map((f) => <option key={f.path}>{f.path}</option>)}
            </select>
            {[["code", "Kode"], ...(previewDoc ? [["preview", "Preview"]] : []), ["terminal", "Terminal"]].map(([k, l]) => (
              <button key={k} onClick={() => setView(k)} className={`h-7 px-3 rounded-md ${view === k ? "bg-panel text-ink" : "text-mute"}`}>{l}</button>
            ))}
          </div>
          <div className="flex-1 min-h-0 overflow-auto">
            {view === "code" && (active && contents[active] != null
              ? <CodeEditor path={active} value={contents[active]} dark={dark} onChange={(v) => { setContents((c) => ({ ...c, [active]: v })); setDirty((d) => ({ ...d, [active]: true })); }} />
              : <p className="p-4 text-sm text-mute">{active ? "File biner / terlalu besar." : "Belum ada file."}</p>)}
            {view === "preview" && previewDoc && <iframe title="Preview" srcDoc={previewDoc} sandbox="allow-scripts allow-modals allow-forms allow-popups" className="w-full h-full bg-white border-0" />}
            {view === "terminal" && (
              <div className="flex flex-col h-full">
                <pre className="flex-1 overflow-auto bg-[#0b1020] text-[#d1e3ff] text-[11px] font-mono p-3 whitespace-pre-wrap break-words">{out.trim() || "Terminal sandbox proyek ini. Jalankan install lalu start."}
                  {running.map((p) => `\n\n── proses ${p.pid}: ${p.command}\n${p.log_tail || ""}`).join("")}</pre>
                <form className="flex gap-2 p-2 border-t border-line" onSubmit={(e) => { e.preventDefault(); term(cmd); setCmd(""); }}>
                  <input className="input h-9 flex-1 min-w-0 font-mono text-xs" placeholder="perintah, mis. ls -la" value={cmd} onChange={(e) => setCmd(e.target.value)} />
                  <button className="btn-ghost h-9" disabled={!!busy}><Terminal size={14} /></button>
                </form>
              </div>
            )}
          </div>
        </main>
        <section className="flex flex-col min-h-0">
          <div className="p-3 border-b border-line space-y-2">
            <p className="text-xs font-medium flex items-center gap-1.5"><Play size={13} /> Jalankan proyek</p>
            {contents[".env.example"] != null && (
              <button className="btn-ghost h-8 w-full justify-start text-xs" onClick={makeEnv}><File size={13} /> {contents[".env"] != null ? "Edit .env (token & API key)" : "Buat .env dari .env.example"}</button>
            )}
            {run?.install && <button className="btn-ghost h-8 w-full justify-start text-xs font-mono" disabled={!!busy} onClick={() => term(run.install, { timeout: 300 })}>{busy === "cmd" ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />} {run.install}</button>}
            {run?.start && <button className="btn-primary h-8 w-full justify-start text-xs font-mono" disabled={!!busy} onClick={() => term(run.start, { background: true })}><Play size={13} /> {run.start}</button>}
            {!run && <p className="text-[11px] text-mute">Perintah install & start ada di README.md. Gunakan tab Terminal.</p>}
            {running.length > 0 && (
              <button className="btn-ghost h-8 w-full justify-start text-xs text-red-500" onClick={async () => { await api.post(`/api/projects/${pid}/processes/stop`); toast("Proses dihentikan", "success"); }}>
                <Square size={13} /> Hentikan {running.length} proses berjalan
              </button>
            )}
          </div>
          <div className="flex-1 min-h-0 overflow-y-auto p-3 text-sm">
            <p className="text-xs font-medium flex items-center gap-1.5 mb-2"><Wand2 size={13} className="text-accent" /> Asisten AI</p>
            {ai?.note && <p className="text-xs text-mute mb-2 flex items-center gap-1.5">{busy === "ai" && <Loader2 size={12} className="animate-spin" />}{ai.note}</p>}
            {ai?.live?.length > 0 && busy === "ai" && <div className="text-[11px] text-mute mb-2 space-y-0.5">{ai.live.map((p) => <div key={p}>menulis {p}…</div>)}</div>}
            {ai?.files && <div className="text-[11px] mb-2 space-y-0.5">{ai.files.map((f) => <div key={f.path} className={f.action === "delete" ? "text-red-500" : f.action === "create" ? "text-accent" : "text-mute"}>{f.action === "create" ? "+" : f.action === "delete" ? "−" : "~"} {f.path}</div>)}</div>}
            {ai?.text && <Markdown text={ai.text} />}
            {!ai && <p className="text-xs text-mute">Minta perubahan, fitur baru, atau perbaikan error. AI membaca semua file proyek lalu menulis ulang file yang perlu diubah.</p>}
          </div>
          <form className="p-3 border-t border-line space-y-2" onSubmit={iterate}>
            <textarea className="input min-h-[72px] resize-y py-2 text-sm" placeholder="Contoh: tambahkan perintah /cuaca dan simpan data ke SQLite" value={instr} onChange={(e) => setInstr(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) iterate(e); }} />
            {out.includes("Error") || out.includes("Traceback") ? (
              <button type="button" className="text-xs text-accent" onClick={() => setInstr(`Perbaiki error berikut:\n${out.slice(-1500)}`)}>Isi dengan error terminal terakhir</button>
            ) : null}
            {busy === "ai" ? <button type="button" className="btn-ghost w-full justify-center" onClick={() => abort.current?.abort()}><Square size={14} /> Hentikan</button>
              : <button className="btn-primary w-full justify-center" disabled={!instr.trim()}><Sparkles size={15} /> Kembangkan dengan AI</button>}
          </form>
        </section>
      </div>
      <ConfirmDialog open={!!confirm} title="Konfirmasi perintah" message={`${confirm?.reason || "Perintah ini butuh persetujuan"}: ${confirm?.command}`} confirmLabel="Jalankan"
        onClose={() => setConfirm(null)} onConfirm={() => term(confirm.command, { ...confirm.opts, confirmed: true })} />
    </div>
  );
}

export default function DepaiStudioPage() {
  const { toast } = useApp();
  const [stacks, setStacks] = useState(null);
  const [kind, setKind] = useState("website");
  const [stack, setStack] = useState("");
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [builds, setBuilds] = useState(null);
  const [pid, setPid] = useState(() => new URLSearchParams(location.search).get("p"));
  const [building, setBuilding] = useState(null);
  const [del, setDel] = useState(null);
  const abort = useRef(null);

  const loadBuilds = () => api.get("/api/studio/builds").then((d) => setBuilds(d.items)).catch(() => setBuilds([]));
  useEffect(() => { api.get("/api/studio/stacks").then((d) => setStacks(d.kinds)).catch((e) => toast(e.message, "error")); loadBuilds(); }, []);
  const kinds = stacks || [];
  const cur = kinds.find((k) => k.kind === kind);
  useEffect(() => { if (cur && !cur.stacks.some((s) => s.id === stack)) setStack(cur.stacks[0].id); }, [kind, stacks]);

  const open = (id) => { setPid(id); history.replaceState(null, "", id ? `/depai-studio?p=${id}` : "/depai-studio"); };

  const build = async () => {
    if (!desc.trim() || building) return;
    const ctrl = new AbortController(); abort.current = ctrl;
    let raw = "";
    setBuilding({ note: "Menyiapkan proyek…", live: [], text: "" });
    let projectId = null, done = null;
    await streamSSE("/api/studio/build", { kind, stack, name, description: desc }, (ev) => {
      if (ev.type === "project") { projectId = ev.project_id; setBuilding((b) => ({ ...b, note: "Proyek dibuat, AI mulai menulis kode…" })); }
      else if (ev.type === "start") setBuilding((b) => ({ ...b, note: `AI menulis kode · ${ev.model_name || ev.model_id}` }));
      else if (ev.type === "notice") setBuilding((b) => ({ ...b, note: ev.message }));
      else if (ev.type === "token") { raw += ev.content; setBuilding((b) => ({ ...b, live: [...raw.matchAll(/<file path="([^"]+)"/g)].map((m) => m[1]) })); }
      else if (ev.type === "built") done = ev;
      else if (ev.type === "error") { toast(ev.message, "error"); setBuilding((b) => ({ ...b, note: ev.message, error: true })); }
    }, ctrl.signal);
    if (done) {
      setBuilding(null); setDesc(""); setName(""); loadBuilds();
      window.__studioInitial = { text: done.summary, note: `Selesai · ${done.files.length} file · ${done.model_id}`, files: done.files, run: done.run };
      open(done.project_id);
      toast("Proyek berhasil dibuat", "success");
    } else {
      if (projectId) loadBuilds();
      setBuilding((b) => (b?.error ? b : null));
    }
  };

  if (pid) {
    const init = window.__studioInitial; window.__studioInitial = null;
    return <BuildView key={pid} pid={pid} initialEvents={init} onBack={() => { open(null); loadBuilds(); }} />;
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl mx-auto px-4 py-6 space-y-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2"><Rocket size={22} className="text-accent" /> DEPAI Studio</h1>
          <p className="text-sm text-mute mt-1">Buat website, bot Telegram, bot WhatsApp, REST API, dan aplikasi dengan AI. Hasilnya proyek nyata yang bisa diedit, dijalankan di terminal sandbox, di-download ZIP, dan terus dikembangkan.</p>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
          {kinds.map((k) => {
            const Icon = KINDS[k.kind]?.icon || Rocket;
            return (
              <button key={k.kind} onClick={() => setKind(k.kind)}
                className={`card p-3 text-left transition-colors ${kind === k.kind ? "border-accent ring-2 ring-accent/20" : "hover:bg-panel"}`}>
                <Icon size={20} className={kind === k.kind ? "text-accent" : "text-mute"} />
                <p className="text-sm font-medium mt-2">{k.label}</p>
                <p className="text-[11px] text-mute mt-0.5 leading-snug">{KINDS[k.kind]?.desc}</p>
              </button>
            );
          })}
          {!stacks && <div className="col-span-full py-6 grid place-items-center"><Loader2 className="animate-spin text-mute" /></div>}
        </div>

        {cur && (
          <div className="card p-4 space-y-3">
            <div>
              <label className="label">Teknologi</label>
              <div className="flex flex-wrap gap-1.5">
                {cur.stacks.map((s) => (
                  <button key={s.id} onClick={() => setStack(s.id)} className={`h-8 px-3 rounded-full text-xs border ${stack === s.id ? "bg-ink text-bg border-ink" : "border-line text-mute hover:bg-panel"}`}>{s.label}</button>
                ))}
              </div>
            </div>
            <div>
              <label className="label">Nama proyek (opsional)</label>
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={`${cur.label} saya`} />
            </div>
            <div>
              <label className="label">Apa yang ingin dibuat?</label>
              <textarea className="input min-h-[110px] py-2 resize-y" value={desc} onChange={(e) => setDesc(e.target.value)}
                placeholder="Jelaskan fitur, tampilan, perintah bot, endpoint, atau alur aplikasi sedetail mungkin…" />
              <div className="flex flex-wrap gap-1.5 mt-2">
                {KINDS[kind]?.ideas.map((t) => <button key={t} onClick={() => setDesc(t)} className="text-[11px] text-left rounded-lg border border-line px-2.5 py-1.5 hover:bg-panel text-mute">{t}</button>)}
              </div>
            </div>
            {building ? (
              <div className="rounded-lg border border-line p-3 space-y-1.5">
                <p className="text-sm flex items-center gap-2">{!building.error && <Loader2 size={14} className="animate-spin text-accent" />}{building.note}</p>
                {building.live.map((p) => <p key={p} className="text-[11px] text-mute font-mono">menulis {p}…</p>)}
                {!building.error ? <button className="btn-ghost h-8 text-xs" onClick={() => abort.current?.abort()}><Square size={13} /> Batalkan</button>
                  : <button className="btn-ghost h-8 text-xs" onClick={() => setBuilding(null)}>Tutup</button>}
              </div>
            ) : (
              <button className="btn-primary w-full justify-center h-10" disabled={!desc.trim()} onClick={build}><Sparkles size={16} /> Bangun {cur.label} dengan AI</button>
            )}
          </div>
        )}

        <div>
          <h2 className="text-sm font-medium mb-2">Proyek DEPAI Studio</h2>
          {builds === null ? <Loader2 className="animate-spin text-mute" /> : builds.length === 0 ? <p className="text-sm text-mute">Belum ada proyek. Buat yang pertama di atas.</p> : (
            <div className="grid sm:grid-cols-2 gap-2">
              {builds.map((b) => {
                const Icon = KINDS[b.studio_kind]?.icon || Rocket;
                return (
                  <div key={b.id} className="card p-3 flex items-start gap-3">
                    <Icon size={18} className="text-accent mt-0.5 shrink-0" />
                    <button className="flex-1 min-w-0 text-left" onClick={() => open(b.id)}>
                      <p className="text-sm font-medium truncate">{b.name}</p>
                      <p className="text-[11px] text-mute">{kinds.find((k) => k.kind === b.studio_kind)?.label || b.studio_kind} · {b.file_count} file · {new Date(b.updated_at).toLocaleString("id-ID", { dateStyle: "short", timeStyle: "short" })}</p>
                    </button>
                    <button className="icon-btn h-7 w-7" onClick={() => open(b.id)} aria-label="Buka"><Eye size={14} /></button>
                    <button className="icon-btn h-7 w-7" onClick={() => setDel(b)} aria-label="Hapus"><Trash2 size={14} /></button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
      <ConfirmDialog open={!!del} danger title="Hapus proyek" message={`Hapus "${del?.name}" beserta semua filenya?`} confirmLabel="Hapus" onClose={() => setDel(null)}
        onConfirm={async () => { try { await api.del(`/api/projects/${del.id}`); loadBuilds(); } catch (e) { toast(e.message, "error"); } }} />
    </div>
  );
}
