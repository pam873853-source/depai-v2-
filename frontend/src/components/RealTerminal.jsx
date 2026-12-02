import { useCallback, useEffect, useRef, useState } from "react";
import { Terminal as XTerm } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { Bot, Eraser, Loader2, Play, RotateCcw, Sparkles, Square, Wand2, X } from "lucide-react";
import { api, openEventStream } from "../services/api";
import { useApp } from "../hooks/useApp";
import { ConfirmDialog } from "./Modal";

const THEME = {
  background: "#0d0f0e", foreground: "#e6e8e6", cursor: "#5fc39b", selectionBackground: "#2c3a33",
  black: "#1b1e1c", red: "#eb6464", green: "#5fc39b", yellow: "#e5c07b", blue: "#61afef", magenta: "#c678dd", cyan: "#56b6c2", white: "#e6e8e6",
  brightBlack: "#5c6370", brightRed: "#ff7b7b", brightGreen: "#7ee0b5", brightYellow: "#f0d58a", brightBlue: "#82c0ff", brightMagenta: "#d79bf0", brightCyan: "#7fd3dc", brightWhite: "#ffffff",
};

/**
 * Terminal DEPAI real-time: shell bash sungguhan di server (PTY) — output mengalir langsung, ketikan diteruskan apa adanya.
 * Asisten AI membaca output NYATA terminal untuk membuat perintah atau menjelaskan error.
 */
export default function RealTerminal({ projectId = null, onRan, className = "" }) {
  const { toast } = useApp();
  const box = useRef(null);
  const term = useRef(null);
  const fit = useRef(null);
  const sid = useRef(null);
  const closeStream = useRef(null);
  const queue = useRef(Promise.resolve());
  const pending = useRef("");
  const flushTimer = useRef(null);
  const [status, setStatus] = useState("connecting"); // connecting | live | ended | error
  const [project, setProject] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [aiText, setAiText] = useState("");
  const [aiBusy, setAiBusy] = useState("");
  const [suggest, setSuggest] = useState(null);

  const post = useCallback((path, body) => {
    // urutan input harus terjaga → antrean promise
    const p = queue.current.then(() => api.post(path, body));
    queue.current = p.catch(() => {});
    return p;
  }, []);

  const handlePolicy = useCallback((r) => {
    if (!r || r.ok) return;
    if (r.action === "approve") setConfirm({ command: r.command, reason: r.reason });
    else if (r.action === "block") term.current?.write(`\r\n\x1b[31m✖ Diblokir: ${r.reason}\x1b[0m\r\n`);
    else if (r.reason) term.current?.write(`\r\n\x1b[33m${r.reason}\x1b[0m\r\n`);
  }, []);

  const flush = useCallback(() => {
    flushTimer.current = null;
    const data = pending.current;
    pending.current = "";
    if (!data || !sid.current) return;
    post(`/api/terminal/sessions/${sid.current}/input`, { data }).then((r) => {
      handlePolicy(r);
      if (/\r/.test(data)) onRan?.();
    }).catch((e) => {
      if (e.status === 404) setStatus("ended");
      else toast(e.message, "error");
    });
  }, [post, handlePolicy, onRan, toast]);

  const connect = useCallback(async () => {
    closeStream.current?.();
    setStatus("connecting");
    const t = term.current;
    try {
      const dims = fit.current?.proposeDimensions() || { rows: 30, cols: 100 };
      const r = await api.post("/api/terminal/sessions", { project_id: projectId, rows: dims.rows || 30, cols: dims.cols || 100 });
      sid.current = r.session.id;
      setProject(r.project);
      t.reset();
      closeStream.current = openEventStream(`/api/terminal/sessions/${r.session.id}/stream`, (ev) => {
        if (ev.type === "ready") setStatus("live");
        else if (ev.type === "out") t.write(ev.data);
        else if (ev.type === "notice") t.write(`\r\n\x1b[33m${ev.message}\x1b[0m\r\n`);
        else if (ev.type === "exit") {
          setStatus("ended");
          t.write(`\r\n\x1b[90m[sesi selesai${ev.code != null ? `, kode ${ev.code}` : ""}] klik "Sesi baru" untuk membuka shell lagi.\x1b[0m\r\n`);
        } else if (ev.type === "error") { setStatus("error"); t.write(`\r\n\x1b[31m${ev.message}\x1b[0m\r\n`); }
        else if (ev.type === "closed") setStatus((s) => (s === "live" ? "error" : s));
      });
      t.focus();
    } catch (e) {
      setStatus("error");
      t.write(`\x1b[31mGagal membuka terminal: ${e.message}\x1b[0m\r\n`);
    }
  }, [projectId]);

  useEffect(() => {
    const t = new XTerm({ fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace", fontSize: 13, cursorBlink: true,
      theme: THEME, scrollback: 5000, allowProposedApi: false, convertEol: false });
    const f = new FitAddon();
    t.loadAddon(f);
    t.open(box.current);
    term.current = t; fit.current = f;
    try { f.fit(); } catch { /* elemen belum terlihat */ }
    const sub = t.onData((d) => {
      pending.current += d;
      // kirim cepat: Enter/Ctrl langsung, ketikan biasa digabung 12 ms
      if (/[\r\x03\x04\x1a]/.test(d)) { clearTimeout(flushTimer.current); flush(); }
      else if (!flushTimer.current) flushTimer.current = setTimeout(flush, 12);
    });
    let rt = null;
    const ro = new ResizeObserver(() => {
      try { f.fit(); } catch { return; }
      clearTimeout(rt);
      rt = setTimeout(() => { if (sid.current) api.post(`/api/terminal/sessions/${sid.current}/resize`, { rows: t.rows, cols: t.cols }).catch(() => {}); }, 150);
    });
    ro.observe(box.current);
    connect();
    return () => {
      sub.dispose(); ro.disconnect(); closeStream.current?.();
      if (sid.current) api.del(`/api/terminal/sessions/${sid.current}`).catch(() => {});
      t.dispose();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const runCommand = async (command, confirmed = false) => {
    if (!sid.current) return;
    try {
      const r = await post(`/api/terminal/sessions/${sid.current}/run`, { command, confirmed });
      handlePolicy(r);
      if (r.ok) { onRan?.(); term.current?.focus(); }
    } catch (e) { toast(e.message, "error"); }
  };

  const askAi = async (mode) => {
    if (mode === "command" && !aiText.trim()) return;
    setAiBusy(mode);
    try {
      const r = await api.post("/api/terminal/ai", { session_id: sid.current, project_id: projectId, prompt: mode === "command" ? aiText : aiText.trim(), mode });
      setSuggest(r);
    } catch (e) { toast(e.message, "error"); }
    finally { setAiBusy(""); }
  };

  const dot = { live: "bg-accent", connecting: "bg-warn animate-pulse", ended: "bg-mute", error: "bg-danger" }[status];
  const label = { live: "terhubung · real-time", connecting: "menghubungkan…", ended: "sesi selesai", error: "terputus" }[status];

  return (
    <div className={`h-full min-h-0 flex flex-col gap-2 ${className}`}>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="flex items-center gap-1.5 text-mute"><span className={`h-2 w-2 rounded-full ${dot}`} />{label}</span>
        {project && <span className="chip h-6 font-mono truncate max-w-[220px]">{project.name}</span>}
        <span className="ml-auto flex items-center gap-1.5">
          <button className="btn-outline h-8 text-xs" title="Kirim Ctrl+C" disabled={status !== "live"}
            onClick={() => sid.current && post(`/api/terminal/sessions/${sid.current}/interrupt`, {})}><Square size={12} /> Ctrl+C</button>
          <button className="btn-outline h-8 text-xs" onClick={() => { term.current?.clear(); term.current?.focus(); }}><Eraser size={12} /> Bersihkan</button>
          <button className="btn-outline h-8 text-xs" onClick={() => { if (sid.current) api.del(`/api/terminal/sessions/${sid.current}`).catch(() => {}); connect(); }}>
            <RotateCcw size={12} /> Sesi baru</button>
        </span>
      </div>

      <div className="relative flex-1 min-h-[260px] rounded-lg overflow-hidden bg-[#0d0f0e] p-2" onClick={() => term.current?.focus()}>
        <div ref={box} className="h-full w-full" />
      </div>

      <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); askAi("command"); }}>
        <div className="relative flex-1 min-w-[200px]">
          <Bot size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-accent" />
          <input className="input pl-9 text-[13px]" value={aiText} onChange={(e) => setAiText(e.target.value)}
            placeholder="Minta AI: &quot;install express lalu jalankan server&quot;, &quot;cari file terbesar&quot;…" aria-label="Permintaan ke AI terminal" />
        </div>
        <button className="btn-primary" disabled={!!aiBusy || !aiText.trim() || status !== "live"}>
          {aiBusy === "command" ? <Loader2 size={14} className="animate-spin" /> : <Wand2 size={14} />} Buat perintah</button>
        <button type="button" className="btn-outline" disabled={!!aiBusy || status !== "live"} onClick={() => askAi("explain")}>
          {aiBusy === "explain" ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />} Jelaskan output</button>
      </form>

      {suggest && (
        <div className="card p-3 text-sm">
          <div className="flex items-start gap-2">
            <Bot size={15} className="text-accent mt-0.5 shrink-0" />
            <div className="flex-1 min-w-0 space-y-2">
              {suggest.explanation && <p className="text-mute whitespace-pre-wrap">{suggest.explanation}</p>}
              {suggest.command && (
                <div className="flex flex-wrap items-center gap-2">
                  <input className="input font-mono text-[12.5px] flex-1 min-w-[200px]" value={suggest.command}
                    onChange={(e) => setSuggest((s) => ({ ...s, command: e.target.value }))} aria-label="Perintah saran AI" />
                  <button className="btn-primary h-9" disabled={status !== "live"} onClick={() => { runCommand(suggest.command); setSuggest(null); setAiText(""); }}>
                    <Play size={13} /> Jalankan</button>
                </div>
              )}
              {suggest.policy?.action === "approve" && <p className="text-xs text-warn">Perlu konfirmasi: {suggest.policy.reason}</p>}
              {suggest.policy?.action === "block" && <p className="text-xs text-danger">Diblokir: {suggest.policy.reason}</p>}
            </div>
            <button className="icon-btn h-7 w-7" aria-label="Tutup saran" onClick={() => setSuggest(null)}><X size={14} /></button>
          </div>
        </div>
      )}

      <ConfirmDialog open={!!confirm} title="Konfirmasi perintah" confirmLabel="Jalankan"
        message={`${confirm?.reason}\n\nPerintah: ${confirm?.command}`} onClose={() => { setConfirm(null); term.current?.focus(); }}
        onConfirm={() => runCommand(confirm.command, true)} />
    </div>
  );
}
