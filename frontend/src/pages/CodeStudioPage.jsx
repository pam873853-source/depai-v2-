import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bug, Check, Code2, Copy, FileCode, Gauge, Languages, Loader2, MessageSquare, Play, Repeat, Shield, Sparkles, Square, TestTube2, Upload, Wand2, ClipboardCheck } from "lucide-react";
import CodeEditor from "../components/CodeEditor";
import Markdown, { copyText } from "../components/Markdown";
import DiffView from "../components/DiffView";
import { api, seedChat, streamSSE } from "../services/api";
import { useApp } from "../hooks/useApp";

const LANGS = [
  ["python", "Python", "py"], ["javascript", "JavaScript", "js"], ["typescript", "TypeScript", "ts"], ["jsx", "React JSX", "jsx"],
  ["html", "HTML", "html"], ["css", "CSS", "css"], ["php", "PHP", "php"], ["sql", "SQL", "sql"], ["java", "Java", "java"],
  ["go", "Go", "go"], ["rust", "Rust", "rs"], ["cpp", "C++", "cpp"], ["csharp", "C#", "cs"], ["kotlin", "Kotlin", "kt"],
  ["dart", "Dart", "dart"], ["bash", "Bash", "sh"], ["json", "JSON", "json"],
];
const EXT = Object.fromEntries(LANGS.map(([k, , e]) => [e, k]));
const RUNNABLE = ["python", "javascript"];
const ACTIONS = [
  ["explain", "Jelaskan", MessageSquare], ["fix", "Perbaiki bug", Bug], ["refactor", "Refactor", Repeat], ["optimize", "Optimasi", Gauge],
  ["comment", "Beri komentar", FileCode], ["test", "Buat unit test", TestTube2], ["review", "Code review", ClipboardCheck],
  ["security", "Audit keamanan", Shield], ["convert", "Konversi", Languages],
];
const SAMPLE = `def rata_rata(angka):
    total = 0
    for a in angka:
        total += a
    return total / len(angka)

print(rata_rata([4, 8, 15, 16, 23, 42]))
print(rata_rata([]))
`;

export default function CodeStudioPage() {
  const { toast, theme } = useApp();
  const nav = useNavigate();
  const dark = theme === "dark" || (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  const [code, setCode] = useState(() => localStorage.getItem("depai-studio-code") ?? SAMPLE);
  const [lang, setLang] = useState(() => localStorage.getItem("depai-studio-lang") || "python");
  const [target, setTarget] = useState("javascript");
  const [instr, setInstr] = useState("");
  const [busy, setBusy] = useState("");
  const [out, setOut] = useState(null); // {text, result, model}
  const [view, setView] = useState("ai");
  const [run, setRun] = useState(null);
  const [stdin, setStdin] = useState("");
  const [copied, setCopied] = useState(false);
  const abort = useRef(null);
  const fileIn = useRef(null);

  const ext = LANGS.find((l) => l[0] === lang)?.[2] || "txt";
  const update = (v) => { setCode(v); localStorage.setItem("depai-studio-code", v); };
  const pickLang = (v) => { setLang(v); localStorage.setItem("depai-studio-lang", v); };

  const doAction = async (action, instruction = instr) => {
    if (busy) return;
    setBusy(action); setView("ai");
    setOut({ text: "", result: null, note: "Menghubungi AI…" });
    const ctrl = new AbortController(); abort.current = ctrl;
    let raw = "";
    await streamSSE("/api/studio/code", { action, code, language: lang, target_language: action === "convert" ? target : "", instruction }, (ev) => {
      if (ev.type === "start") setOut((o) => ({ ...o, note: `Model: ${ev.model_name || ev.model_id}` }));
      else if (ev.type === "token") { raw += ev.content; setOut((o) => ({ ...o, text: raw.replace(/<result[^>]*>[\s\S]*?(<\/result>|$)/, "\n`[menulis kode hasil…]`\n") })); }
      else if (ev.type === "notice") setOut((o) => ({ ...o, note: ev.message }));
      else if (ev.type === "result") setOut({ text: ev.explanation, result: ev, note: `Selesai · ${ev.model_id}` });
      else if (ev.type === "error") { toast(ev.message, "error"); setOut((o) => ({ ...o, note: ev.message })); }
    }, ctrl.signal);
    setBusy("");
  };

  const runCode = async (src = code, l = lang) => {
    setBusy("run"); setView("run");
    try { setRun(await api.post("/api/studio/run", { language: l, code: src, stdin })); }
    catch (e) { toast(e.message, "error"); setRun(null); }
    finally { setBusy(""); }
  };

  const apply = () => {
    const r = out?.result; if (!r?.code) return;
    update(r.code);
    const l = LANGS.find((x) => x[0] === r.language || x[2] === r.language);
    if (l) pickLang(l[0]);
    toast("Kode hasil AI diterapkan ke editor", "success");
  };

  return (
    <div className="h-full flex flex-col min-h-0">
      <div className="flex flex-wrap items-center gap-2 px-3 py-2 border-b border-line">
        <Code2 size={17} className="text-accent" />
        <span className="text-sm font-medium">AI Code Studio</span>
        <select className="input h-8 w-auto py-0 text-sm" value={lang} onChange={(e) => pickLang(e.target.value)} aria-label="Bahasa">
          {LANGS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <div className="flex-1" />
        <input ref={fileIn} type="file" hidden onChange={async (e) => {
          const f = e.target.files?.[0]; e.target.value = ""; if (!f) return;
          if (f.size > 400000) return toast("File terlalu besar (maks 400 KB)", "error");
          update(await f.text()); const l = EXT[f.name.split(".").pop().toLowerCase()]; if (l) pickLang(l);
        }} />
        <button className="btn-ghost h-8" onClick={() => fileIn.current?.click()}><Upload size={15} /><span className="hidden sm:inline">Buka file</span></button>
        <button className="btn-primary h-8" disabled={!RUNNABLE.includes(lang) || !!busy} title={RUNNABLE.includes(lang) ? "Jalankan" : "Run tersedia untuk Python & JavaScript"} onClick={() => runCode()}>
          {busy === "run" ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />} Jalankan
        </button>
      </div>

      <div className="flex-1 min-h-0 grid lg:grid-cols-2">
        <section className="flex flex-col min-h-[45vh] lg:min-h-0 border-r border-line">
          <div className="flex-1 min-h-0 overflow-auto">
            <CodeEditor path={`main.${ext}`} value={code} dark={dark} onChange={update} />
          </div>
          <div className="border-t border-line p-2 space-y-2">
            <div className="flex flex-wrap gap-1.5">
              {ACTIONS.map(([k, l, Icon]) => (
                <button key={k} disabled={!!busy} onClick={() => doAction(k)}
                  className={`h-8 px-2.5 rounded-lg border border-line text-xs flex items-center gap-1.5 hover:bg-panel disabled:opacity-50 ${busy === k ? "bg-panel" : ""}`}>
                  {busy === k ? <Loader2 size={13} className="animate-spin" /> : <Icon size={13} />} {l}
                </button>
              ))}
              <select className="input h-8 w-auto py-0 text-xs" value={target} onChange={(e) => setTarget(e.target.value)} aria-label="Bahasa tujuan konversi">
                {LANGS.filter(([k]) => k !== lang).map(([k, l]) => <option key={k} value={k}>ke {l}</option>)}
              </select>
            </div>
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (instr.trim()) doAction("custom"); }}>
              <input className="input h-9 flex-1 min-w-0" placeholder="Instruksi bebas: mis. tambahkan validasi input & logging" value={instr} onChange={(e) => setInstr(e.target.value)} />
              {busy && busy !== "run" ? <button type="button" className="btn-ghost h-9" onClick={() => abort.current?.abort()}><Square size={14} /></button>
                : <button className="btn-primary h-9" disabled={!instr.trim()}><Wand2 size={14} /><span className="hidden sm:inline">Kerjakan</span></button>}
            </form>
          </div>
        </section>

        <section className="flex flex-col min-h-[45vh] lg:min-h-0">
          <div className="flex items-center gap-1 px-2 h-10 border-b border-line text-sm">
            {[["ai", "Hasil AI"], ["diff", "Diff"], ["run", "Output"]].map(([k, l]) => (
              <button key={k} onClick={() => setView(k)} className={`h-7 px-3 rounded-md ${view === k ? "bg-panel text-ink" : "text-mute"}`}>{l}</button>
            ))}
            <div className="flex-1" />
            {out?.result?.code && <>
              <button className="btn-ghost h-7 text-xs" onClick={async () => { await copyText(out.result.code); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>{copied ? <Check size={13} /> : <Copy size={13} />} Salin</button>
              <button className="btn-primary h-7 text-xs" onClick={apply}><Check size={13} /> Terapkan</button>
            </>}
          </div>
          <div className="flex-1 min-h-0 overflow-y-auto p-3 text-sm">
            {view === "ai" && (!out ? (
              <div className="text-mute text-sm space-y-2">
                <p className="flex items-center gap-2"><Sparkles size={15} className="text-accent" /> Pilih aksi di bawah editor.</p>
                <p className="text-xs">AI akan menjelaskan, memperbaiki, merefactor, mengoptimasi, menulis test, me-review, mengaudit keamanan, atau mengonversi kode kamu. Hasil kode bisa langsung diterapkan ke editor dan dijalankan.</p>
              </div>
            ) : (
              <>
                {out.note && <p className="text-xs text-mute mb-2 flex items-center gap-1.5">{busy && busy !== "run" && <Loader2 size={12} className="animate-spin" />}{out.note}</p>}
                {out.text && <Markdown text={out.text} />}
                {out.result?.code && (
                  <div className="mt-3">
                    <p className="text-xs text-mute mb-1">Kode hasil ({out.result.language || lang})</p>
                    <div className="rounded-lg border border-line overflow-hidden max-h-[50vh] overflow-y-auto">
                      <CodeEditor path={`hasil.${LANGS.find((x) => x[0] === out.result.language)?.[2] || ext}`} value={out.result.code} dark={dark} readOnly />
                    </div>
                    {RUNNABLE.includes(out.result.language) && out.result.language !== lang && (
                      <button className="btn-ghost h-8 mt-2 text-xs" onClick={() => runCode(out.result.code, out.result.language)}><Play size={13} /> Jalankan hasil</button>
                    )}
                  </div>
                )}
              </>
            ))}
            {view === "diff" && (out?.result?.diff ? <DiffView diff={out.result.diff} /> : <p className="text-mute text-sm">Belum ada perubahan kode untuk dibandingkan. Jalankan aksi Perbaiki / Refactor / Optimasi.</p>)}
            {view === "run" && (
              <div className="space-y-3">
                <div>
                  <label className="label">Input (stdin, opsional)</label>
                  <textarea className="input min-h-[60px] font-mono text-xs py-2" value={stdin} onChange={(e) => setStdin(e.target.value)} />
                </div>
                {busy === "run" && <p className="text-mute flex items-center gap-2"><Loader2 size={14} className="animate-spin" /> Menjalankan di sandbox…</p>}
                {run && (
                  <div className="space-y-2">
                    <p className="text-xs text-mute">
                      Exit code <b className={run.exit_code === 0 ? "text-accent" : "text-red-500"}>{run.exit_code}</b> · {run.duration_ms} ms
                      {run.timed_out && <span className="text-red-500"> · timeout</span>}{run.truncated && " · output dipotong"}
                    </p>
                    <pre className="rounded-lg border border-line bg-bg p-3 text-xs font-mono whitespace-pre-wrap break-words">{run.stdout || "(tidak ada stdout)"}</pre>
                    {run.stderr && <pre className="rounded-lg border border-red-500/40 bg-red-500/5 p-3 text-xs font-mono whitespace-pre-wrap break-words text-red-500">{run.stderr}</pre>}
                    {run.exit_code !== 0 && run.stderr && (
                      <button className="btn-ghost h-8 text-xs" disabled={!!busy} onClick={() => doAction("fix", `Perbaiki error ini:\n${run.stderr.slice(-1500)}`)}><Bug size={13} /> Perbaiki error dengan AI</button>
                    )}
                  </div>
                )}
                {!run && busy !== "run" && <p className="text-mute text-sm">Klik Jalankan untuk mengeksekusi kode Python / JavaScript secara nyata di sandbox server (timeout 30 detik).</p>}
              </div>
            )}
          </div>
          <div className="border-t border-line p-2 flex justify-end">
            <button className="btn-ghost h-8 text-xs" onClick={() => { seedChat(`Bantu saya dengan kode ${lang} berikut:\n\n\`\`\`${lang}\n${code}\n\`\`\``); nav("/"); }}>
              <MessageSquare size={13} /> Lanjutkan di chat
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
