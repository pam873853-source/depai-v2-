import { useEffect, useRef, useState } from "react";
import { ArrowUp, FileText, Globe, Image as ImageIcon, Loader2, Mic, MicOff, Monitor, Paperclip, Square, X } from "lucide-react";
import { api, formatBytes } from "../services/api";
import { useApp } from "../hooks/useApp";
import ModelSelector from "./ModelSelector";

const SR = typeof window !== "undefined" ? (window.SpeechRecognition || window.webkitSpeechRecognition) : null;

export default function Composer({ onSend, onStop, streaming, model, setModel, mode, setMode, conversationId, projectId, autoFocus, placeholder, seed, agentMode }) {
  const { toast } = useApp();
  const [text, setText] = useState("");
  const [files, setFiles] = useState([]); // {local id, name, size, status, file}
  const [listening, setListening] = useState(false);
  const ta = useRef(null);
  const input = useRef(null);
  const rec = useRef(null);

  useEffect(() => {
    if (!ta.current) return;
    ta.current.style.height = "auto";
    ta.current.style.height = Math.min(ta.current.scrollHeight, 220) + "px";
  }, [text]);
  useEffect(() => { if (autoFocus) ta.current?.focus(); }, [autoFocus]);
  useEffect(() => { if (seed?.text != null) { setText(seed.text); ta.current?.focus(); } if (seed?.pickFile) input.current?.click(); }, [seed]);

  const upload = async (list) => {
    const arr = [...list];
    if (!arr.length) return;
    const pending = arr.map((f) => ({ key: Math.random().toString(36).slice(2), name: f.name, size: f.size, status: "uploading" }));
    setFiles((p) => [...p, ...pending]);
    try {
      const r = await api.upload("/api/files", arr, { conversation_id: conversationId, project_id: projectId });
      setFiles((p) => {
        const rest = p.filter((x) => !pending.some((q) => q.key === x.key));
        return [...rest, ...r.files.map((f) => ({ key: f.id, name: f.original_name, size: f.size_bytes, status: "ready", file: f }))];
      });
      r.errors?.forEach((e) => toast(`${e.name}: ${e.message}`, "error"));
    } catch (e) {
      setFiles((p) => p.filter((x) => !pending.some((q) => q.key === x.key)));
      toast(e.message, "error");
    }
  };

  const uploading = files.some((f) => f.status === "uploading");
  const canSend = !streaming && !uploading && (text.trim() || files.length);
  const submit = () => {
    if (!canSend) return;
    onSend(text.trim(), files.filter((f) => f.file).map((f) => f.file));
    setText(""); setFiles([]);
    // HP/tablet: tutup keyboard begitu pesan terkirim (tidak perlu tekan Back).
    if (window.matchMedia?.("(pointer: coarse)").matches || "ontouchstart" in window) {
      ta.current?.blur();
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    }
  };

  const toggleMic = () => {
    if (!SR) return;
    if (listening) { rec.current?.stop(); return; }
    const r = new SR();
    // continuous: tidak terputus saat kamu berhenti sebentar; berhenti otomatis setelah ±2,5 dtk hening
    r.lang = "id-ID"; r.interimResults = true; r.continuous = true; r.maxAlternatives = 1;
    const base = text;
    let idle = null;
    r.onresult = (e) => {
      let said = "";
      for (const x of e.results) said += x[0].transcript + (x.isFinal ? " " : "");
      said = said.replace(/\s+/g, " ").trim();
      if (said) said = said[0].toUpperCase() + said.slice(1);
      setText(base + (base && said ? " " : "") + said);
      clearTimeout(idle);
      idle = setTimeout(() => { try { r.stop(); } catch { /* */ } }, 2500);
    };
    r.onerror = (e) => { if (e.error !== "aborted" && e.error !== "no-speech") toast(e.error === "not-allowed" ? "Izin mikrofon ditolak" : "Mikrofon gagal", "error"); };
    r.onend = () => { clearTimeout(idle); setListening(false); ta.current?.focus(); };
    rec.current = r; r.start(); setListening(true);
  };

  return (
    <div className="w-full">
      {!agentMode && mode !== "normal" && (
        <div className="flex justify-center mb-2">
          <span className={`inline-flex items-center gap-1.5 h-6 px-2.5 rounded-full text-[11px] font-semibold tracking-wider ${mode === "computer" ? "bg-ink text-bg" : "bg-accent-soft text-accent"}`}>
            {mode === "search" ? <Globe size={12} /> : mode === "image" ? <ImageIcon size={12} /> : <Monitor size={12} />}
            {mode === "search" ? "SEARCH MODE ACTIVE" : mode === "image" ? "IMAGE MODE · BUAT GAMBAR" : "COMPUTER MODE ACTIVE"}
          </span>
        </div>
      )}
      <div
        className={`rounded-[26px] border bg-elev shadow-composer transition-colors ${agentMode ? "border-ink/50" : mode === "search" || mode === "image" ? "border-accent/50" : mode === "computer" ? "border-ink/40" : "border-line"}`}
        onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); upload(e.dataTransfer.files); }}>
        {files.length > 0 && (
          <div className="flex flex-wrap gap-2 px-3 pt-3">
            {files.map((f) => (
              <div key={f.key} className="flex items-center gap-2 rounded-xl border border-line bg-panel pl-2 pr-1 py-1.5 text-xs max-w-[220px]">
                {f.status === "uploading" ? <Loader2 size={14} className="animate-spin text-mute" /> :
                  f.file?.category === "image" ? <img src={api.url(`/api/files/${f.file.id}/download?inline=true`)} alt="" className="h-7 w-7 rounded object-cover" /> : <FileText size={14} className="text-mute" />}
                <span className="min-w-0"><span className="block truncate">{f.name}</span><span className="block text-mute">{f.status === "uploading" ? "Mengunggah…" : `${formatBytes(f.size)} · ${f.file?.category || ""}`}</span></span>
                <button className="icon-btn h-6 w-6" aria-label={`Hapus ${f.name}`} onClick={() => setFiles((p) => p.filter((x) => x.key !== f.key))}><X size={12} /></button>
              </div>
            ))}
          </div>
        )}
        <textarea ref={ta} rows={1} enterKeyHint="send" value={text} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); } }}
          onPaste={(e) => { if (e.clipboardData.files.length) { e.preventDefault(); upload(e.clipboardData.files); } }}
          placeholder={agentMode ? "Minta DEPAI Computer mengerjakan tugas (bisa sertakan link https://github.com/…)" : placeholder || (mode === "search" ? "Cari apa saja di web…" : mode === "image" ? "Deskripsikan gambar yang ingin dibuat…" : mode === "computer" ? "Minta DEPAI mengerjakan tugas di workspace…" : "Tanya atau minta DEPAI membuat sesuatu…")}
          className="block w-full resize-none bg-transparent px-4 pt-3.5 pb-1 text-[15px] leading-relaxed outline-none placeholder:text-mute max-h-[220px]" aria-label="Pesan" />
        <div className="flex items-center gap-1 px-2 pb-2 pt-1">
          <input ref={input} type="file" multiple hidden onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />
          {!agentMode && <>
          <button className="icon-btn" title="Tambah file" aria-label="Tambah file" onClick={() => input.current?.click()}><Paperclip size={18} /></button>
          <button className={`h-8 inline-flex items-center gap-1.5 rounded-full px-2.5 text-xs font-medium transition-colors ${mode === "search" ? "bg-accent-soft text-accent" : "text-mute hover:text-ink hover:bg-panel"}`}
            aria-pressed={mode === "search"} title="Search Mode" onClick={() => setMode(mode === "search" ? "normal" : "search")}>
            <Globe size={16} /><span className="hidden sm:inline">Search</span></button>
          <button className={`h-8 inline-flex items-center gap-1.5 rounded-full px-2.5 text-xs font-medium transition-colors ${mode === "image" ? "bg-accent-soft text-accent" : "text-mute hover:text-ink hover:bg-panel"}`}
            aria-pressed={mode === "image"} title="Buat gambar (Image Mode)" onClick={() => setMode(mode === "image" ? "normal" : "image")}>
            <ImageIcon size={16} /><span className="hidden sm:inline">Gambar</span></button>
          <button className={`h-8 inline-flex items-center gap-1.5 rounded-full px-2.5 text-xs font-medium transition-colors ${mode === "computer" ? "bg-ink text-bg" : "text-mute hover:text-ink hover:bg-panel"}`}
            aria-pressed={mode === "computer"} title="Computer Mode" onClick={() => setMode(mode === "computer" ? "normal" : "computer")}>
            <Monitor size={16} /><span className="hidden sm:inline">Computer</span></button>
          </>}
          <ModelSelector value={model} onChange={setModel} compact />
          <div className="ml-auto flex items-center gap-1">
            {SR && <button className={`icon-btn ${listening ? "text-danger" : ""}`} aria-label="Input suara" title="Input suara" onClick={toggleMic}>{listening ? <MicOff size={18} /> : <Mic size={18} />}</button>}
            {streaming ? (
              <button className="h-9 w-9 grid place-items-center rounded-full bg-ink text-bg" onClick={onStop} aria-label="Stop"><Square size={14} fill="currentColor" /></button>
            ) : (
              <button className="h-9 w-9 grid place-items-center rounded-full bg-ink text-bg disabled:opacity-30 transition-opacity" disabled={!canSend} onClick={submit} aria-label="Kirim"><ArrowUp size={18} /></button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
