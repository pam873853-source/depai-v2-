import { useEffect, useState } from "react";
import { AlertTriangle, Check, ChevronDown, ChevronRight, CircleSlash, Copy, Download, ExternalLink, FileText, Globe, Loader2,
  Pencil, RefreshCw, RotateCcw, ShieldAlert, Square, Terminal, Volume2, Wrench, X } from "lucide-react";
import Markdown, { copyText } from "./Markdown";
import { Logo } from "./Logo";
import { api, formatBytes } from "../services/api";
import { speak, speakingId, stopSpeaking, ttsSupported } from "../services/tts";

const STATUS = {
  running: { icon: <Loader2 size={13} className="animate-spin text-accent" />, label: "berjalan" },
  success: { icon: <Check size={13} className="text-accent" />, label: "berhasil" },
  error: { icon: <X size={13} className="text-danger" />, label: "gagal" },
  blocked: { icon: <CircleSlash size={13} className="text-danger" />, label: "diblokir" },
  awaiting_approval: { icon: <ShieldAlert size={13} className="text-warn" />, label: "menunggu persetujuan" },
  rejected: { icon: <X size={13} className="text-mute" />, label: "ditolak" },
};

function ToolEvent({ ev }) {
  const [open, setOpen] = useState(false);
  const s = STATUS[ev.status] || STATUS.success;
  const Icon = ev.name?.includes("search") || ev.name === "webpage_reader" ? Globe : ev.name?.includes("terminal") || ev.name?.includes("executor") ? Terminal : Wrench;
  const argSummary = ev.args ? (ev.args.command || ev.args.query || ev.args.path || ev.args.url || "") : "";
  return (
    <div className="rounded-lg border border-line bg-panel/60">
      <button className="w-full flex items-center gap-2 px-3 h-9 text-xs text-left" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
        <Icon size={13} className="text-mute shrink-0" />
        <span className="font-medium shrink-0">{ev.label || ev.name}</span>
        {argSummary && <span className="font-mono text-mute truncate">{String(argSummary).slice(0, 90)}</span>}
        <span className="ml-auto flex items-center gap-1 shrink-0 text-mute">{s.icon}<span className="hidden sm:inline">{s.label}</span>
          {ev.duration_ms != null && <span className="hidden sm:inline">· {(ev.duration_ms / 1000).toFixed(1)}s</span>}</span>
      </button>
      {open && (
        <div className="px-3 pb-3 space-y-2">
          {ev.args && <pre className="text-[11px] font-mono bg-bg border border-line rounded-md p-2 overflow-x-auto max-h-40">{JSON.stringify(ev.args, null, 2)}</pre>}
          {ev.output && <pre className="text-[11px] font-mono bg-bg border border-line rounded-md p-2 overflow-x-auto max-h-72 whitespace-pre-wrap">{ev.output}</pre>}
          {ev.approval_reason && <p className="text-xs text-warn">Alasan persetujuan: {ev.approval_reason}</p>}
        </div>
      )}
    </div>
  );
}

function Approval({ ap, onResolved }) {
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(ap.resolved || null);
  const act = async (approve) => {
    setBusy(true);
    try {
      const r = await api.post(`/api/tools/executions/${ap.execution_id}/${approve ? "approve" : "reject"}`);
      const res = approve ? { status: r.status, output: r.output } : { status: "rejected" };
      setDone(res); onResolved?.(ap, res);
    } catch (e) { setDone({ status: "error", output: e.message }); }
    finally { setBusy(false); }
  };
  return (
    <div className="rounded-xl border border-warn/40 bg-warn/5 p-3">
      <div className="flex items-start gap-2 text-sm">
        <ShieldAlert size={16} className="text-warn mt-0.5 shrink-0" />
        <div className="min-w-0 flex-1">
          <p className="font-medium">Persetujuan diperlukan: {ap.tool}</p>
          <p className="text-xs text-mute mt-0.5">{ap.reason}</p>
          {ap.args && <pre className="text-[11px] font-mono bg-bg border border-line rounded-md p-2 mt-2 overflow-x-auto max-h-40">{ap.args.command || JSON.stringify(ap.args, null, 2)}</pre>}
        </div>
      </div>
      {done ? (
        <p className="text-xs mt-2 text-mute">Status: <b className="text-ink">{STATUS[done.status]?.label || done.status}</b></p>
      ) : (
        <div className="flex gap-2 mt-3">
          <button className="btn-primary h-8 text-xs" disabled={busy} onClick={() => act(true)}>{busy ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Setujui & jalankan</button>
          <button className="btn-outline h-8 text-xs" disabled={busy} onClick={() => act(false)}><X size={13} /> Tolak</button>
        </div>
      )}
    </div>
  );
}

function Sources({ items }) {
  if (!items?.length) return null;
  return (
    <div className="mb-3">
      <div className="text-xs text-mute mb-1.5 flex items-center gap-1.5"><Globe size={13} /> Sumber ({items.length})</div>
      <div className="flex gap-2 overflow-x-auto pb-1">
        {items.map((s) => {
          let host = ""; try { host = new URL(s.url).hostname.replace(/^www\./, ""); } catch { /* */ }
          return (
            <a key={s.url + s.index} href={s.url} target="_blank" rel="noopener noreferrer"
              className="shrink-0 w-48 rounded-lg border border-line bg-panel/60 hover:bg-panel p-2.5 text-xs">
              <span className="flex items-center gap-1.5 text-mute"><span className="font-mono">[{s.index}]</span><span className="truncate">{host}</span><ExternalLink size={11} className="ml-auto shrink-0" /></span>
              <span className="block mt-1 line-clamp-2 text-ink">{s.title || s.url}</span>
            </a>
          );
        })}
      </div>
    </div>
  );
}

export function Attachments({ items, align = "end" }) {
  if (!items?.length) return null;
  return (
    <div className={`flex flex-wrap gap-2 mb-2 ${align === "end" ? "justify-end" : ""}`}>
      {items.map((a) => (
        <a key={a.file_id || a.id} href={api.url(`/api/files/${a.file_id || a.id}/download?inline=true`)} target="_blank" rel="noopener noreferrer"
          className="flex items-center gap-2 rounded-lg border border-line bg-panel px-2.5 py-1.5 text-xs max-w-[240px]">
          {a.category === "image" ? <img src={api.url(`/api/files/${a.file_id || a.id}/download?inline=true`)} alt="" className="h-8 w-8 rounded object-cover" /> : <FileText size={15} className="text-mute shrink-0" />}
          <span className="min-w-0"><span className="block truncate">{a.name || a.original_name}</span>
            <span className="block text-mute">{formatBytes(a.size ?? a.size_bytes)}</span></span>
        </a>
      ))}
    </div>
  );
}

function SpeakButton({ m }) {
  const [on, setOn] = useState(speakingId() === m.id);
  useEffect(() => { const h = (e) => setOn(e.detail === m.id); window.addEventListener("depai:tts", h); return () => window.removeEventListener("depai:tts", h); }, [m.id]);
  if (!ttsSupported()) return null;
  return (
    <button className={`icon-btn h-7 w-7 ${on ? "text-accent" : ""}`} aria-label={on ? "Hentikan suara" : "Bacakan jawaban"} title={on ? "Hentikan suara" : "Bacakan (suara)"}
      onClick={() => (on ? stopSpeaking() : speak(m.content, m.id).catch(() => {}))}>
      {on ? <Square size={13} fill="currentColor" /> : <Volume2 size={14} />}
    </button>
  );
}

export default function Message({ m, isLast, streaming, onEdit, onRegenerate, onRetry, onApprovalResolved }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(m.content);
  const [copied, setCopied] = useState(false);

  if (m.role === "user") {
    return (
      <div className="group flex flex-col items-end">
        <Attachments items={m.attachments} />
        {editing ? (
          <div className="w-full max-w-[85%] card p-2">
            <textarea className="input min-h-[90px] border-0 focus:ring-0" value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />
            <div className="flex justify-end gap-2 mt-1">
              <button className="btn-ghost h-8 text-xs" onClick={() => { setEditing(false); setDraft(m.content); }}>Batal</button>
              <button className="btn-primary h-8 text-xs" disabled={!draft.trim()} onClick={() => { setEditing(false); onEdit(m, draft.trim()); }}>Kirim ulang</button>
            </div>
          </div>
        ) : (
          m.content && <div className="max-w-[85%] rounded-2xl bg-panel px-4 py-2.5 whitespace-pre-wrap break-words text-[15px] leading-relaxed">{m.content}</div>
        )}
        {!editing && !streaming && (
          <div className="flex gap-0.5 mt-1 opacity-100 sm:opacity-0 group-hover:opacity-100 transition-opacity">
            <button className="icon-btn h-7 w-7" aria-label="Copy" onClick={async () => { await copyText(m.content); setCopied(true); setTimeout(() => setCopied(false), 1200); }}>
              {copied ? <Check size={14} /> : <Copy size={14} />}</button>
            <button className="icon-btn h-7 w-7" aria-label="Edit prompt" onClick={() => setEditing(true)}><Pencil size={14} /></button>
          </div>
        )}
      </div>
    );
  }

  const isStreaming = m.status === "streaming";
  const events = m.tool_events || [];
  const approvals = m.approvals?.length ? m.approvals : events.filter((e) => e.status === "awaiting_approval" && e.execution_id)
    .map((e) => ({ execution_id: e.execution_id, tool: e.name, reason: e.approval_reason, args: e.args }));
  return (
    <div className="group flex gap-3">
      <div className="shrink-0 pt-0.5"><Logo className="h-7 w-7" /></div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 mb-1 text-xs text-mute">
          <span className="font-medium text-ink">DEPAI</span>
          {m.model_name || m.model_id ? <span className="truncate">· {m.model_name || m.model_id}</span> : null}
          {m.mode === "search" && <span className="chip">Search</span>}
          {m.mode === "computer" && <span className="chip">Computer</span>}
        </div>
        <Sources items={m.sources} />
        {events.length > 0 && <div className="space-y-1.5 mb-3">{events.map((ev) => <ToolEvent key={ev.id || ev.execution_id} ev={ev} />)}</div>}
        {approvals.map((ap) => <div key={ap.execution_id} className="mb-3"><Approval ap={ap} onResolved={onApprovalResolved} /></div>)}
        {m.content ? <Markdown text={m.content} /> : isStreaming && !events.length && (
          <div className="flex items-center gap-2 text-sm text-mute h-7"><span className="thinking-dots"><i /><i /><i /></span> {m.phase || "Berpikir…"}</div>
        )}
        {isStreaming && m.content && <span className="caret" />}
        {(m.downloads || []).length > 0 && (
          <div className="flex flex-wrap gap-2 mt-3">
            {m.downloads.map((d) => (
              <a key={d.url} href={api.url(d.url)} className="btn-outline h-9 text-sm"><Download size={15} /> {d.name || "Download"}</a>
            ))}
          </div>
        )}
        {(m.notices || []).map((n, i) => <p key={i} className="text-xs text-mute mt-2">{n}</p>)}
        {m.status === "error" && (
          <div className="mt-3 flex items-start gap-2 rounded-lg border border-danger/30 bg-danger/5 px-3 py-2 text-sm">
            <AlertTriangle size={16} className="text-danger mt-0.5 shrink-0" />
            <div className="flex-1"><p>{m.error_message || "Terjadi kesalahan."}</p></div>
            {isLast && onRetry && <button className="btn-outline h-8 text-xs" onClick={() => onRetry(m)}><RotateCcw size={13} /> Retry</button>}
          </div>
        )}
        {m.status === "stopped" && <p className="text-xs text-mute mt-2">Respons dihentikan.</p>}
        {!isStreaming && !streaming && (
          <div className="flex gap-0.5 mt-2 opacity-100 sm:opacity-0 group-hover:opacity-100 transition-opacity">
            {m.content && <button className="icon-btn h-7 w-7" aria-label="Copy jawaban" onClick={async () => { await copyText(m.content); setCopied(true); setTimeout(() => setCopied(false), 1200); }}>
              {copied ? <Check size={14} /> : <Copy size={14} />}</button>}
            {m.content && m.mode !== "computer" && <SpeakButton m={m} />}
            {isLast && onRegenerate && <button className="icon-btn h-7 w-7" aria-label="Regenerate" title="Regenerate" onClick={() => onRegenerate(m)}><RefreshCw size={14} /></button>}
            {(m.prompt_tokens || m.completion_tokens) ? <span className="text-[11px] text-mute self-center ml-2">{m.prompt_tokens}↑ {m.completion_tokens}↓ token</span> : null}
          </div>
        )}
      </div>
    </div>
  );
}
