import { useEffect, useRef } from "react";
import { CheckCircle2, CircleAlert, ExternalLink, FileCode2, GitBranch, Loader2, MessageSquare, Monitor, Terminal } from "lucide-react";

/** Toggle [CHAT MODE] [COMPUTER MODE] di atas input chat. */
export function ModeToggle({ value, onChange, disabled }) {
  const opts = [["chat", "CHAT MODE", MessageSquare], ["computer", "COMPUTER MODE", Monitor]];
  return (
    <div className="flex justify-center mb-2">
      <div role="tablist" aria-label="Mode" className="inline-flex rounded-full border border-line bg-elev p-0.5 shadow-sm">
        {opts.map(([k, label, Icon]) => (
          <button key={k} role="tab" aria-selected={value === k} disabled={disabled} onClick={() => onChange(k)}
            className={`inline-flex items-center gap-1.5 h-7 px-3 rounded-full text-[11px] font-semibold tracking-wider transition-colors disabled:opacity-50 ${
              value === k ? (k === "computer" ? "bg-ink text-bg" : "bg-accent-soft text-accent") : "text-mute hover:text-ink"}`}>
            <Icon size={12} />{label}
          </button>
        ))}
      </div>
    </div>
  );
}

function lineClass(l) {
  if (l.startsWith("[ERROR]")) return "text-red-400";
  if (l.startsWith("[TOOL]")) return "text-sky-300";
  if (l.startsWith("[OK]")) return "text-emerald-300";
  if (l.startsWith("[DONE]")) return "text-emerald-400 font-semibold";
  if (l.startsWith("[STEP")) return "text-zinc-500";
  if (l.startsWith("[AI]")) return "text-amber-200";
  return "text-zinc-300";
}

/** Panel terminal: menampilkan log agent secara realtime. */
export function TerminalPanel({ logs, running }) {
  const ref = useRef(null);
  useEffect(() => { const el = ref.current; if (el) el.scrollTop = el.scrollHeight; }, [logs.length]);
  return (
    <div className="rounded-xl overflow-hidden border border-zinc-800 bg-[#0b0d0c] text-[12px] leading-relaxed">
      <div className="flex items-center gap-2 px-3 h-8 border-b border-zinc-800 text-zinc-400">
        <Terminal size={13} /><span className="font-mono">depai-agent</span>
        {running && <span className="ml-auto inline-flex items-center gap-1 text-emerald-400"><Loader2 size={12} className="animate-spin" /> berjalan</span>}
      </div>
      <div ref={ref} className="max-h-[340px] overflow-y-auto overscroll-contain px-3 py-2 font-mono whitespace-pre-wrap break-words" aria-live="polite">
        {logs.length === 0 && <div className="text-zinc-500">Menunggu agent…</div>}
        {logs.map((l, i) => <div key={i} className={lineClass(l)}>{l}</div>)}
        {running && <span className="inline-block w-2 h-3.5 bg-zinc-400 animate-pulse align-middle" />}
      </div>
    </div>
  );
}

/** Satu run agent: prompt, terminal, daftar files_changed, ringkasan, tombol GitHub. */
export function AgentRun({ run }) {
  const running = run.status === "running";
  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <div className="max-w-[88%] rounded-2xl bg-panel px-4 py-2.5 text-[15px] whitespace-pre-wrap break-words">{run.prompt}</div>
      </div>
      <div className="flex items-center gap-2 text-xs text-mute">
        <Monitor size={14} className="text-accent" />
        <span className="font-medium text-ink whitespace-nowrap shrink-0">DEPAI Computer</span>
        {run.repo_url && <span className="inline-flex items-center gap-1 min-w-0 flex-1"><GitBranch size={12} /><span className="truncate">{run.repo_url.replace("https://github.com/", "")}</span></span>}
        <span className="ml-auto shrink-0 whitespace-nowrap">
          {running ? <span className="inline-flex items-center gap-1"><Loader2 size={12} className="animate-spin" /> mengerjakan…</span>
            : run.status === "error" ? <span className="inline-flex items-center gap-1 text-danger"><CircleAlert size={12} /> gagal</span>
              : <span className="inline-flex items-center gap-1 text-accent"><CheckCircle2 size={12} /> selesai</span>}
        </span>
      </div>
      <TerminalPanel logs={run.logs} running={running} />
      {run.files_changed?.length > 0 && (
        <div className="card p-3">
          <p className="text-[11px] uppercase tracking-wider text-mute mb-1.5">Files changed ({run.files_changed.length})</p>
          <ul className="space-y-1">
            {run.files_changed.map((f) => (
              <li key={f} className="flex items-center gap-2 text-sm min-w-0"><FileCode2 size={14} className="text-accent shrink-0" /><span className="font-mono text-xs truncate">{f}</span></li>
            ))}
          </ul>
        </div>
      )}
      {run.summary && <div className="text-[15px] leading-relaxed whitespace-pre-wrap">{run.summary}</div>}
      {run.error && <p className="text-sm text-danger">{run.error}</p>}
      {!running && run.commit_url && (
        <a href={run.commit_url} target="_blank" rel="noopener noreferrer" className="btn-primary inline-flex h-9 text-sm">
          <ExternalLink size={14} /> Lihat di GitHub
        </a>
      )}
    </div>
  );
}
