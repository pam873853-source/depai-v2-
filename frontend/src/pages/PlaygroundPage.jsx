import { useEffect, useMemo, useRef, useState } from "react";
import { Download, ExternalLink, FilePlus, FolderOpen, Loader2, Monitor, Play, Plus, RotateCcw, Save, Smartphone, Sparkles, Square, Trash2, Wand2, X } from "lucide-react";
import CodeEditor from "../components/CodeEditor";
import Markdown from "../components/Markdown";
import { Modal, ConfirmDialog, PromptDialog } from "../components/Modal";
import { api, streamSSE } from "../services/api";
import { useApp } from "../hooks/useApp";

const STARTER = {
  "index.html": `<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Playground DEPAI</title>
  <link rel="stylesheet" href="style.css" />
</head>
<body>
  <main class="wrap">
    <h1>Halo dari AI Playground</h1>
    <p>Edit kode di kiri atau minta AI membuat website untukmu.</p>
    <button id="btn">Klik saya</button>
    <p id="out"></p>
  </main>
  <script src="script.js"></script>
</body>
</html>
`,
  "style.css": `*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:#0f172a;color:#e2e8f0;min-height:100vh;display:grid;place-items:center}
.wrap{text-align:center;padding:2rem}h1{font-size:clamp(1.6rem,5vw,2.6rem);margin:0 0 .5rem}
button{margin-top:1rem;padding:.7rem 1.4rem;border:0;border-radius:.6rem;background:#22c55e;color:#04130a;font-weight:600;cursor:pointer}
`,
  "script.js": `let n = 0;
document.getElementById("btn").addEventListener("click", () => {
  n++;
  document.getElementById("out").textContent = "Diklik " + n + " kali";
  console.log("klik", n);
});
`,
};

const IDEAS = [
  "Buat landing page startup kopi modern dengan hero, fitur, harga, dan footer",
  "Buat aplikasi to-do list dengan localStorage dan filter",
  "Buat kalkulator yang rapi dan responsif",
  "Buat portofolio developer dengan mode gelap/terang",
];

// Skrip yang disuntik ke preview untuk menangkap console & error (dikirim ke parent lewat postMessage)
const CAPTURE = `<script>(function(){var s=function(t,a){try{parent.postMessage({__depai:1,type:t,text:Array.prototype.map.call(a,function(x){try{return typeof x==='object'?JSON.stringify(x):String(x)}catch(e){return String(x)}}).join(' ')},'*')}catch(e){}};
['log','info','warn','error'].forEach(function(k){var o=console[k];console[k]=function(){s(k,arguments);o&&o.apply(console,arguments)}});
window.addEventListener('error',function(e){s('error',[e.message+(e.lineno?' (baris '+e.lineno+')':'')])});
window.addEventListener('unhandledrejection',function(e){s('error',['Promise: '+(e.reason&&e.reason.message||e.reason)])});})();<\/script>`;

/** Gabungkan file menjadi satu dokumen HTML: CSS/JS lokal di-inline agar preview & download berdiri sendiri. */
export function buildDocument(files, withCapture = true) {
  let html = files["index.html"] || "<!DOCTYPE html><html><head></head><body></body></html>";
  html = html.replace(/<link[^>]*href=["']([^"']+\.css)["'][^>]*>/gi, (m, href) =>
    files[href.replace(/^\.\//, "")] != null ? `<style>\n${files[href.replace(/^\.\//, "")]}\n</style>` : m);
  html = html.replace(/<script([^>]*)src=["']([^"']+\.js)["']([^>]*)><\/script>/gi, (m, a, src, b) => {
    const k = src.replace(/^\.\//, "");
    return files[k] != null ? `<script${a}${b}>\n${files[k].replace(/<\/script/gi, "<\\/script")}\n</script>` : m;
  });
  if (withCapture) html = /<head[^>]*>/i.test(html) ? html.replace(/<head[^>]*>/i, (h) => h + CAPTURE) : CAPTURE + html;
  return html;
}

export default function PlaygroundPage() {
  const { toast, theme } = useApp();
  const dark = theme === "dark" || (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  const [files, setFiles] = useState(() => {
    try { return JSON.parse(localStorage.getItem("depai-playground-draft")) || STARTER; } catch { return STARTER; }
  });
  const [active, setActive] = useState("index.html");
  const [docId, setDocId] = useState(() => localStorage.getItem("depai-playground-id") || null);
  const [title, setTitle] = useState(() => localStorage.getItem("depai-playground-title") || "Playground baru");
  const [srcdoc, setSrcdoc] = useState(() => buildDocument(files));
  const [auto, setAuto] = useState(true);
  const [logs, setLogs] = useState([]);
  const [device, setDevice] = useState("desktop");
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [aiText, setAiText] = useState("");
  const [aiNote, setAiNote] = useState("");
  const [history, setHistory] = useState([]);
  const [list, setList] = useState(null);
  const [newFile, setNewFile] = useState(false);
  const [delFile, setDelFile] = useState(null);
  const [tab, setTab] = useState("code"); // mobile: code | preview | ai
  const abort = useRef(null);
  const iframe = useRef(null);

  useEffect(() => { localStorage.setItem("depai-playground-draft", JSON.stringify(files)); }, [files]);
  useEffect(() => {
    if (!auto) return;
    const t = setTimeout(() => { setLogs([]); setSrcdoc(buildDocument(files)); }, 500);
    return () => clearTimeout(t);
  }, [files, auto]);
  useEffect(() => {
    const on = (e) => {
      if (e.source !== iframe.current?.contentWindow || !e.data?.__depai) return;
      setLogs((l) => [...l.slice(-199), { type: e.data.type, text: e.data.text }]);
    };
    window.addEventListener("message", on);
    return () => window.removeEventListener("message", on);
  }, []);

  const names = useMemo(() => Object.keys(files), [files]);
  const errors = logs.filter((l) => l.type === "error").map((l) => l.text);
  const run = () => { setLogs([]); setSrcdoc(buildDocument(files) + `<!-- ${Date.now()} -->`); };

  const askAI = async (instruction) => {
    const text = (instruction ?? prompt).trim();
    if (!text || busy) return;
    setBusy(true); setAiText(""); setAiNote("Menghubungi AI…"); setTab((t) => (t === "code" ? "ai" : t));
    const ctrl = new AbortController(); abort.current = ctrl;
    let raw = "";
    await streamSSE("/api/studio/playground", { instruction: text, files, console_errors: errors.slice(-10) }, (ev) => {
      if (ev.type === "start") setAiNote(`Model: ${ev.model_name || ev.model_id}`);
      else if (ev.type === "token") { raw += ev.content; setAiText(raw.replace(/<file path="[^"]+">[\s\S]*?(<\/file>|$)/g, (m) => `\n\`[menulis ${m.match(/path="([^"]+)"/)[1]}…]\`\n`)); }
      else if (ev.type === "notice") setAiNote(ev.message);
      else if (ev.type === "files") {
        setHistory((h) => [...h.slice(-19), files]);
        setFiles(ev.merged);
        const changed = Object.keys(ev.files);
        if (changed.length && !ev.merged[active]) setActive(changed[0]);
        setAiText(ev.summary || "Selesai.");
        setAiNote(`Diperbarui: ${changed.join(", ")} · ${ev.model_id}`);
        setPrompt("");
        toast(`AI memperbarui ${changed.length} file`, "success");
      } else if (ev.type === "error") { setAiNote(""); toast(ev.message, "error"); }
    }, ctrl.signal);
    setBusy(false);
  };

  const save = async () => {
    try {
      const r = docId ? await api.put(`/api/playgrounds/${docId}`, { title, files }) : await api.post("/api/playgrounds", { title, files });
      setDocId(r.id); localStorage.setItem("depai-playground-id", r.id); localStorage.setItem("depai-playground-title", title);
      toast("Playground disimpan", "success");
    } catch (e) { toast(e.message, "error"); }
  };
  const openList = () => { setList([]); api.get("/api/playgrounds").then((d) => setList(d.items)).catch((e) => { toast(e.message, "error"); setList(null); }); };
  const load = async (id) => {
    try {
      const d = await api.get(`/api/playgrounds/${id}`);
      setFiles(d.files); setTitle(d.title); setDocId(d.id); setActive(Object.keys(d.files)[0] || "index.html");
      localStorage.setItem("depai-playground-id", d.id); localStorage.setItem("depai-playground-title", d.title);
      setList(null); setHistory([]);
    } catch (e) { toast(e.message, "error"); }
  };
  const fresh = () => {
    setFiles(STARTER); setDocId(null); setTitle("Playground baru"); setActive("index.html"); setHistory([]); setAiText("");
    localStorage.removeItem("depai-playground-id"); localStorage.removeItem("depai-playground-title");
  };
  const download = () => {
    const blob = new Blob([buildDocument(files, false)], { type: "text/html" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob);
    a.download = (title || "playground").replace(/[^\w-]+/g, "-").toLowerCase() + ".html"; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  const openTab = () => {
    const w = window.open(); if (!w) return toast("Popup diblokir browser", "error");
    w.document.open(); w.document.write(buildDocument(files, false)); w.document.close();
  };

  const pane = (k) => (tab === k ? "flex" : "hidden") + " lg:flex";

  return (
    <div className="h-full flex flex-col min-h-0">
      <div className="flex flex-wrap items-center gap-2 px-3 py-2 border-b border-line">
        <Sparkles size={17} className="text-accent" />
        <input className="bg-transparent text-sm font-medium outline-none min-w-0 w-40 sm:w-56" value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Judul playground" />
        <div className="flex-1" />
        <button className="btn-ghost h-8" onClick={fresh} title="Baru"><Plus size={15} /><span className="hidden sm:inline">Baru</span></button>
        <button className="btn-ghost h-8" onClick={openList} title="Buka"><FolderOpen size={15} /><span className="hidden sm:inline">Buka</span></button>
        <button className="btn-ghost h-8" onClick={save} title="Simpan"><Save size={15} /><span className="hidden sm:inline">Simpan</span></button>
        <button className="btn-ghost h-8" onClick={download} title="Download HTML"><Download size={15} /><span className="hidden sm:inline">Download</span></button>
        <button className="btn-ghost h-8" onClick={openTab} title="Buka di tab baru"><ExternalLink size={15} /></button>
      </div>
      <div className="lg:hidden flex border-b border-line text-sm">
        {[["code", "Kode"], ["preview", "Preview"], ["ai", "AI"]].map(([k, l]) => (
          <button key={k} onClick={() => setTab(k)} className={`flex-1 h-9 ${tab === k ? "text-ink border-b-2 border-accent" : "text-mute"}`}>{l}</button>
        ))}
      </div>

      <div className="flex-1 min-h-0 grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_320px]">
        {/* Editor */}
        <section className={`${pane("code")} flex-col min-h-0 border-r border-line`}>
          <div className="flex items-center gap-1 px-2 h-10 border-b border-line overflow-x-auto">
            {names.map((n) => (
              <div key={n} className={`group shrink-0 flex items-center rounded-md text-xs ${active === n ? "bg-panel text-ink" : "text-mute hover:text-ink"}`}>
                <button className="h-7 pl-2.5 pr-1.5" onClick={() => setActive(n)}>{n}</button>
                {n !== "index.html" && <button className="pr-1.5 opacity-60 hover:opacity-100" aria-label={`Hapus ${n}`} onClick={() => setDelFile(n)}><X size={12} /></button>}
              </div>
            ))}
            <button className="icon-btn h-7 w-7 shrink-0" onClick={() => setNewFile(true)} aria-label="File baru"><FilePlus size={14} /></button>
          </div>
          <div className="flex-1 min-h-0 overflow-auto">
            <CodeEditor path={active} value={files[active] ?? ""} dark={dark} onChange={(v) => setFiles((f) => ({ ...f, [active]: v }))} />
          </div>
        </section>

        {/* Preview + console */}
        <section className={`${pane("preview")} flex-col min-h-0 border-r border-line`}>
          <div className="flex items-center gap-1 px-2 h-10 border-b border-line">
            <button className="btn-primary h-7 px-2.5 text-xs" onClick={run}><Play size={13} /> Jalankan</button>
            <label className="flex items-center gap-1.5 text-xs text-mute ml-2"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Auto</label>
            <div className="flex-1" />
            <button className={`icon-btn h-7 w-7 ${device === "desktop" ? "text-ink" : ""}`} onClick={() => setDevice("desktop")} aria-label="Desktop"><Monitor size={14} /></button>
            <button className={`icon-btn h-7 w-7 ${device === "mobile" ? "text-ink" : ""}`} onClick={() => setDevice("mobile")} aria-label="Mobile"><Smartphone size={14} /></button>
          </div>
          <div className="flex-1 min-h-0 bg-panel grid place-items-center overflow-auto">
            <iframe ref={iframe} title="Preview" srcDoc={srcdoc} sandbox="allow-scripts allow-modals allow-forms allow-popups"
              className={`bg-white border-0 ${device === "mobile" ? "w-[375px] h-[667px] max-h-full rounded-xl shadow" : "w-full h-full"}`} />
          </div>
          <div className="h-36 border-t border-line flex flex-col min-h-0">
            <div className="flex items-center justify-between px-2 h-8 text-xs text-mute border-b border-line">
              <span>Console {errors.length > 0 && <span className="text-red-500">· {errors.length} error</span>}</span>
              <div className="flex gap-2">
                {errors.length > 0 && <button className="text-accent hover:underline" disabled={busy} onClick={() => askAI("Perbaiki semua error di console preview.")}><Wand2 size={12} className="inline" /> Perbaiki dengan AI</button>}
                <button className="hover:text-ink" onClick={() => setLogs([])}>Bersihkan</button>
              </div>
            </div>
            <div className="flex-1 overflow-auto font-mono text-[11px] px-2 py-1 space-y-0.5">
              {logs.length === 0 && <p className="text-mute">Belum ada output console.</p>}
              {logs.map((l, i) => <div key={i} className={l.type === "error" ? "text-red-500" : l.type === "warn" ? "text-amber-500" : "text-ink"}>{l.text}</div>)}
            </div>
          </div>
        </section>

        {/* AI */}
        <section className={`${pane("ai")} flex-col min-h-0`}>
          <div className="px-3 h-10 flex items-center justify-between border-b border-line text-sm font-medium">
            <span className="flex items-center gap-1.5"><Wand2 size={15} className="text-accent" /> Asisten AI</span>
            {history.length > 0 && <button className="text-xs text-mute hover:text-ink flex items-center gap-1" onClick={() => { setFiles(history[history.length - 1]); setHistory((h) => h.slice(0, -1)); }}><RotateCcw size={12} /> Undo AI</button>}
          </div>
          <div className="flex-1 min-h-0 overflow-y-auto p-3 text-sm">
            {!aiText && !busy && (
              <div className="space-y-2">
                <p className="text-mute text-xs">AI akan membuat atau mengubah file di editor secara langsung. Contoh:</p>
                {IDEAS.map((t) => <button key={t} onClick={() => setPrompt(t)} className="block w-full text-left text-xs rounded-lg border border-line px-3 py-2 hover:bg-panel">{t}</button>)}
              </div>
            )}
            {aiNote && <p className="text-xs text-mute mb-2 flex items-center gap-1.5">{busy && <Loader2 size={12} className="animate-spin" />}{aiNote}</p>}
            {aiText && <Markdown text={aiText} />}
          </div>
          <form className="p-3 border-t border-line space-y-2" onSubmit={(e) => { e.preventDefault(); askAI(); }}>
            <textarea className="input min-h-[84px] resize-y py-2" placeholder="Contoh: tambahkan navbar dan section testimoni…" value={prompt}
              onChange={(e) => setPrompt(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); askAI(); } }} />
            {busy ? <button type="button" className="btn-ghost w-full justify-center" onClick={() => abort.current?.abort()}><Square size={14} /> Hentikan</button>
              : <button className="btn-primary w-full justify-center" disabled={!prompt.trim()}><Sparkles size={15} /> Buat / Perbaiki dengan AI</button>}
          </form>
        </section>
      </div>

      <Modal open={list !== null} onClose={() => setList(null)} title="Playground tersimpan">
        {list?.length === 0 ? <p className="text-sm text-mute py-4">Belum ada playground tersimpan.</p> : (
          <div className="space-y-1 max-h-[60vh] overflow-y-auto">
            {list?.map((p) => (
              <div key={p.id} className="flex items-center gap-2 rounded-lg hover:bg-panel px-2">
                <button className="flex-1 text-left py-2 min-w-0" onClick={() => load(p.id)}>
                  <p className="text-sm truncate">{p.title}</p>
                  <p className="text-xs text-mute">{new Date(p.updated_at).toLocaleString("id-ID")}</p>
                </button>
                <button className="icon-btn h-8 w-8" aria-label="Hapus" onClick={async () => {
                  try { await api.del(`/api/playgrounds/${p.id}`); setList((l) => l.filter((x) => x.id !== p.id)); if (p.id === docId) setDocId(null); } catch (e) { toast(e.message, "error"); }
                }}><Trash2 size={14} /></button>
              </div>
            ))}
          </div>
        )}
      </Modal>
      <PromptDialog open={newFile} title="File baru" label="Nama file (mis. about.html, app.js)" onClose={() => setNewFile(false)}
        onSubmit={(n) => {
          const name = n.trim().replace(/^\/+/, "");
          if (!/^[\w.-]+(\/[\w.-]+)*$/.test(name)) return toast("Nama file tidak valid", "error");
          if (files[name] != null) return toast("File sudah ada", "error");
          setFiles((f) => ({ ...f, [name]: "" })); setActive(name); setNewFile(false);
        }} />
      <ConfirmDialog open={!!delFile} danger title="Hapus file" message={`Hapus ${delFile}?`} confirmLabel="Hapus" onClose={() => setDelFile(null)}
        onConfirm={() => { setFiles((f) => { const c = { ...f }; delete c[delFile]; return c; }); if (active === delFile) setActive("index.html"); setDelFile(null); }} />
    </div>
  );
}
