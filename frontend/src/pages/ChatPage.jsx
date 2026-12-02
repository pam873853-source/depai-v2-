import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate, useOutletContext, useParams, useSearchParams } from "react-router-dom";
import { motion } from "framer-motion";
import { Bot, Bug, FileArchive, Globe, ImagePlus, LayoutTemplate, Loader2, MoreHorizontal, Pencil, Phone, Pin, Trash2 } from "lucide-react";
import Composer from "../components/Composer";
import Message from "../components/Message";
import { Logo } from "../components/Logo";
import { AgentRun, ModeToggle } from "../components/ComputerMode";
import { api, streamAgent, streamChat } from "../services/api";
import { getChatMode, loadAgentSettings, setChatModeStored } from "../services/agentSettings";
import { GithubAccessModal, fetchGithubStatus } from "../components/GithubConnect";
import { loadVoiceSettings, speak, stopSpeaking } from "../services/tts";
import { useApp } from "../hooks/useApp";
import VoiceCall, { voiceCallSupported } from "../components/VoiceCall";
import { ConfirmDialog, PromptDialog } from "../components/Modal";

const GREETING = {
  id: "Halo! Saya DEPAI.\n\nAsisten AI pribadi yang siap membantu kamu membuat, mengembangkan, menganalisis, dan menyelesaikan berbagai pekerjaan digital.\n\nMau kita buat sesuatu hari ini?",
  en: "Hello! I'm DEPAI.\n\nYour personal AI assistant, ready to help you think, build, code, explore, and create.\n\nWhat would you like to accomplish today?",
};

const SUGGESTIONS = [
  { icon: LayoutTemplate, title: "Build a Website", text: "Buatkan website landing page responsif untuk bisnis kopi lokal di Bali, lengkap dengan HTML, CSS, dan JavaScript." },
  { icon: Bug, title: "Fix My Code", text: "Tolong periksa dan perbaiki bug pada kode berikut, jelaskan penyebabnya:\n\n```\n\n```" },
  { icon: FileArchive, title: "Analyze ZIP Project", text: "Analisis project ZIP yang saya lampirkan: jelaskan struktur, teknologi, potensi bug, dan saran perbaikan.", pickFile: true, mode: "computer" },
  { icon: Globe, title: "Search The Web", text: "Apa berita teknologi AI terbaru minggu ini?", mode: "search" },
  { icon: ImagePlus, title: "Generate Image", text: "Buatkan gambar kucing astronot lucu melayang di luar angkasa, gaya ilustrasi 3D, warna cerah.", mode: "image" },
  { icon: Bot, title: "Build Telegram Bot", text: "Buatkan bot Telegram dengan Python (python-telegram-bot) yang bisa membalas perintah /start, /help, dan menyimpan catatan pengguna." },
];

let tmpId = 0;
const tid = () => `tmp-${++tmpId}`;

export default function ChatPage() {
  const { id: routeId } = useParams();
  const [sp] = useSearchParams();
  const projectId = sp.get("project") || null;
  const { chatKey } = useOutletContext() || {};
  const nav = useNavigate();
  const { toast, refreshConversations } = useApp();
  const [messages, setMessages] = useState([]);
  const [convId, setConvId] = useState(routeId || null);
  const [conv, setConv] = useState(null);
  const [loading, setLoading] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [model, setModel] = useState(window.__depaiNextModel || "depai-v2");
  const [mode, setMode] = useState("normal");
  const [chatMode, setChatModeState] = useState(getChatMode); // "chat" | "computer"
  const [agentRuns, setAgentRuns] = useState([]);
  const [agentBusy, setAgentBusy] = useState(false);
  const agentAbort = useRef(null);
  const setChatMode = (m) => { setChatModeState(m); setChatModeStored(m); };
  const [seed, setSeed] = useState(null);
  useEffect(() => {
    try {
      const raw = sessionStorage.getItem("depai-seed");
      if (!raw) return;
      sessionStorage.removeItem("depai-seed");
      const sd = JSON.parse(raw);
      if (sd.mode === "computer" || sd.mode === "chat") setChatMode(sd.mode);
      setSeed({ text: sd.text, n: Date.now() });
    } catch { /* */ }
  }, []);
  const abortRef = useRef(null);
  const asstIdRef = useRef(null);
  const skipLoad = useRef(null);
  const scroller = useRef(null);
  const stick = useRef(true);
  const [lang, setLang] = useState("id");
  const [calling, setCalling] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const [optMenu, setOptMenu] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [slot, setSlot] = useState(null);
  useEffect(() => { setSlot(document.getElementById("header-slot")); }, []);

  // model default dari settings
  useEffect(() => {
    const forced = window.__depaiNextModel;
    window.__depaiNextModel = null;
    if (forced) setModel(forced);
    api.get("/api/settings").then((d) => {
      if (d.settings?.language) setLang(d.settings.language);
      if (!forced && !routeId && d.settings?.default_model) setModel(d.settings.default_model);
    }).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chatKey]);
  useEffect(() => {
    const h = (e) => setModel(e.detail);
    window.addEventListener("depai:model", h);
    return () => window.removeEventListener("depai:model", h);
  }, []);

  // muat percakapan
  useEffect(() => {
    if (!routeId) { abortRef.current?.abort(); setMessages([]); setConvId(null); setConv(null); setMode(projectId ? "computer" : "normal"); return; }
    if (skipLoad.current === routeId) { skipLoad.current = null; return; }
    let alive = true;
    setLoading(true); setConvId(routeId);
    api.get(`/api/conversations/${routeId}`).then((d) => {
      if (!alive) return;
      setConv(d.conversation);
      setMessages(d.messages);
      if (d.conversation.model_key) setModel(d.conversation.model_key);
      setMode(d.conversation.mode || "normal");
    }).catch((e) => { toast(e.message, "error"); nav("/", { replace: true }); }).finally(() => alive && setLoading(false));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routeId, chatKey, projectId, reloadKey]);

  // autoscroll
  useEffect(() => {
    const el = scroller.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [messages, agentRuns]);

  const patchAsst = (fn) => { const cur = asstIdRef.current; setMessages((ms) => ms.map((m) => (m.id === cur || m._local === cur) ? fn(m) : m)); };

  const run = useCallback(async (payload, { userMsg, keepUntil } = {}) => {
    const localA = tid();
    asstIdRef.current = localA;
    const placeholder = { id: localA, _local: localA, role: "assistant", content: "", status: "streaming", tool_events: [], sources: [], approvals: [], downloads: [], notices: [], mode: payload.mode, model_key: payload.model };
    setMessages((ms) => {
      let base = keepUntil != null ? ms.slice(0, keepUntil) : ms;
      if (userMsg) base = [...base, userMsg];
      return [...base, placeholder];
    });
    setStreaming(true);
    stick.current = true;
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    let newConv = null;
    await streamChat(payload, (ev) => {
      switch (ev.type) {
        case "conversation":
        case "start":
          if (ev.conversation_id && !payload.conversation_id && !newConv) {
            newConv = ev.conversation_id;
            setConvId(newConv);
            skipLoad.current = newConv;
            nav(`/c/${newConv}`, { replace: true });
            refreshConversations();
          }
          if (ev.type === "start" && ev.conversation_id) {
            setConv((c) => (c && c.id === ev.conversation_id ? c : { id: ev.conversation_id, title: ev.title || "Chat baru", is_pinned: false, project_id: ev.project_id }));
          }
          if (ev.type === "start") {
            patchAsst((m) => ({ ...m, id: ev.assistant_message_id, model_name: ev.model_name, model_id: ev.model_id, mode: ev.mode }));
            asstIdRef.current = ev.assistant_message_id;
            if (ev.user_message_id && userMsg) setMessages((ms) => ms.map((m) => m.id === userMsg.id ? { ...m, id: ev.user_message_id } : m));
          }
          break;
        case "mode":
          if (ev.reason) patchAsst((m) => ({ ...m, notices: [...m.notices, ev.reason] }));
          break;
        case "token":
          patchAsst((m) => ({ ...m, content: m.content + ev.content }));
          break;
        case "reasoning":
          patchAsst((m) => ({ ...m, phase: "Menalar…" }));
          break;
        case "tool_start":
          patchAsst((m) => ({ ...m, tool_events: [...m.tool_events, ev] }));
          break;
        case "tool_end":
          patchAsst((m) => ({ ...m, tool_events: m.tool_events.some((t) => t.id === ev.id) ? m.tool_events.map((t) => t.id === ev.id ? ev : t) : [...m.tool_events, ev] }));
          break;
        case "sources":
          patchAsst((m) => ({ ...m, sources: ev.items }));
          break;
        case "approval_required":
          patchAsst((m) => ({ ...m, approvals: [...m.approvals, ev] }));
          break;
        case "download":
          patchAsst((m) => ({ ...m, downloads: [...m.downloads, ev] }));
          break;
        case "file_change":
          patchAsst((m) => ({ ...m, notices: [...m.notices, `Perubahan file: ${ev.path} (${ev.status})`] }));
          break;
        case "memory":
          toast(ev.action === "saved" ? "Disimpan ke DEPAI Memory" : ev.items?.length ? "Dihapus dari DEPAI Memory" : "Memori tidak ditemukan");
          break;
        case "notice":
          patchAsst((m) => ({ ...m, notices: [...m.notices, ev.message] }));
          break;
        case "error":
          patchAsst((m) => ({ ...m, status: "error", error_message: ev.message }));
          break;
        case "done":
          patchAsst((m) => {
            // suara pembacaan otomatis (opsional, Settings → Suara) — tidak untuk Computer Mode
            if (ev.status === "complete" && m.content && m.mode !== "computer" && payload.mode !== "computer" && loadVoiceSettings().autoRead) speak(m.content, ev.assistant_message_id || m.id).catch(() => {});
            return { ...m, status: m.status === "error" ? "error" : ev.status, prompt_tokens: ev.usage?.prompt_tokens, completion_tokens: ev.usage?.completion_tokens };
          });
          break;
        default:
      }
    }, ctrl.signal);
    if (ctrl.signal.aborted) patchAsst((m) => ({ ...m, status: m.status === "streaming" ? "stopped" : m.status }));
    setStreaming(false);
    abortRef.current = null;
    refreshConversations();
  }, [nav, refreshConversations]);

  // COMPUTER MODE: kirim ke /api/agent/run (bukan /api/chat) dan tampilkan log realtime.
  const runAgent = async (prompt) => {
    const cfg = loadAgentSettings();
    const key = tid();
    const patch = (fn) => setAgentRuns((rs) => rs.map((r) => (r.key === key ? fn(r) : r)));
    setAgentRuns((rs) => [...rs, { key, prompt, status: "running", logs: [], files_changed: [], summary: "", commit_url: null, repo_url: null, error: null }]);
    setAgentBusy(true);
    stick.current = true;
    const ctrl = new AbortController();
    agentAbort.current = ctrl;
    const body = { prompt, model };
    if (cfg.repo_url?.trim()) body.repo_url = cfg.repo_url.trim();
    if (cfg.github_token?.trim()) body.github_token = cfg.github_token.trim();
    if (cfg.workspace_path?.trim()) body.workspace_path = cfg.workspace_path.trim();
    await streamAgent(body, (ev) => {
      if (ev.type === "log") patch((r) => ({ ...r, logs: [...r.logs, ev.line] }));
      else if (ev.type === "result") patch((r) => ({ ...r, status: ev.status, files_changed: ev.files_changed || [], summary: ev.summary || "", commit_url: ev.commit_url, repo_url: ev.repo_url, error: ev.error }));
      else if (ev.type === "error") patch((r) => ({ ...r, status: "error", error: ev.message }));
    }, ctrl.signal);
    if (ctrl.signal.aborted) patch((r) => ({ ...r, status: r.status === "running" ? "error" : r.status, error: r.error || "Tampilan log dihentikan. Agent mungkin masih berjalan di server." }));
    setAgentBusy(false);
    agentAbort.current = null;
  };

  // Saat diminta update project lewat link GitHub, DEPAI meminta akses ke akun GitHub pengguna dulu.
  const [ghAsk, setGhAsk] = useState(null); // { prompt, repo, serverToken }
  const startAgent = async (text) => {
    const m = text.match(/https:\/\/github\.com\/[\w.-]+\/[\w.-]+/i);
    if (m && !loadAgentSettings().github_token?.trim()) {
      const st = await fetchGithubStatus();
      if (!st.connected) { setGhAsk({ prompt: text, repo: m[0].replace(/\.git$/, ""), serverToken: !!st.server_token }); return; }
    }
    runAgent(text);
  };

  const send = (text, files) => {
    stopSpeaking();
    if (chatMode === "computer") { startAgent(text); return; }
    const userMsg = { id: tid(), role: "user", content: text, attachments: files.map((f) => ({ file_id: f.id, name: f.original_name, category: f.category, size: f.size_bytes })) };
    run({ conversation_id: convId, message: text, model, mode, project_id: projectId || conv?.project_id || null, attachments: files.map((f) => ({ file_id: f.id })) }, { userMsg });
  };

  const stop = async () => {
    if (chatMode === "computer") { agentAbort.current?.abort(); return; }
    const id = asstIdRef.current;
    if (id && !String(id).startsWith("tmp-")) api.post(`/api/chat/stop/${id}`).catch(() => {});
    setTimeout(() => abortRef.current?.abort(), 400);
  };

  const regenerate = () => {
    const idx = messages.length - 1;
    run({ conversation_id: convId, model, mode, regenerate: true }, { keepUntil: idx });
  };
  const edit = (m, text) => {
    const idx = messages.findIndex((x) => x.id === m.id);
    if (String(m.id).startsWith("tmp-")) { toast("Tunggu sampai pesan tersimpan", "error"); return; }
    run({ conversation_id: convId, model, mode, message: text, edit_message_id: m.id }, { keepUntil: idx, userMsg: { ...m, content: text } });
  };
  const onApprovalResolved = (ap, res) => {
    if (res.status === "rejected") {
      send(`Saya MENOLAK menjalankan ${ap.tool}${ap.args?.command ? `: \`${ap.args.command}\`` : ""}. Jangan jalankan itu; cari alternatif yang aman.`, []);
    } else {
      send(`Saya menyetujui ${ap.tool}${ap.args?.command ? ` \`${ap.args.command}\`` : ""}. Tool sudah dijalankan oleh sistem dengan status "${res.status}". Output:\n\n\`\`\`\n${(res.output || "").slice(0, 6000)}\n\`\`\`\n\nLanjutkan tugas berdasarkan hasil ini.`, []);
    }
  };

  const computer = chatMode === "computer";
  const empty = computer ? agentRuns.length === 0 : !loading && messages.length === 0;
  const composer = (
    <>
      <ModeToggle value={chatMode} onChange={setChatMode} disabled={streaming || agentBusy} />
      <Composer onSend={send} onStop={stop} streaming={streaming || agentBusy} model={model} setModel={setModel} mode={mode} setMode={setMode}
        conversationId={convId} projectId={projectId} autoFocus seed={seed} agentMode={computer} />
      <GithubAccessModal open={!!ghAsk} repo={ghAsk?.repo} serverToken={ghAsk?.serverToken} onClose={() => setGhAsk(null)}
        onContinue={() => { const p = ghAsk?.prompt; setGhAsk(null); if (p) runAgent(p); }} />
    </>
  );

  // ---------- telepon suara & opsi chat (di header atas)
  const startCall = () => {
    if (!voiceCallSupported()) { toast("Browser ini belum mendukung telepon suara. Coba pakai Google Chrome.", "error"); return; }
    stopSpeaking(); setCalling(true);
  };
  const endCall = (cid) => {
    setCalling(false);
    refreshConversations();
    if (cid && cid !== routeId) nav(`/c/${cid}`); // percakapan telepon tersimpan sebagai chat biasa
    else if (cid) setReloadKey((k) => k + 1);
  };
  const header = slot && createPortal(
    <div className="flex items-center gap-1 ml-1">
      {!computer && (
        <button className="h-8 px-2.5 rounded-full inline-flex items-center gap-1.5 text-sm text-mute hover:text-ink hover:bg-panel transition-colors"
          onClick={startCall} disabled={streaming} title="Telepon DEPAI (ngobrol pakai suara)" aria-label="Telepon DEPAI">
          <Phone size={16} /><span className="hidden sm:inline">Telepon</span>
        </button>
      )}
      {convId && conv && (
        <div className="relative">
          <button className="icon-btn" aria-label="Opsi chat" aria-expanded={optMenu} onClick={() => setOptMenu((v) => !v)}><MoreHorizontal size={18} /></button>
          {optMenu && (
            <>
              <div className="fixed inset-0 z-30" onClick={() => setOptMenu(false)} />
              <div role="menu" className="absolute left-0 top-9 z-40 card shadow-composer p-1 w-44">
                <button role="menuitem" className="w-full flex items-center gap-2 px-2.5 h-9 text-sm rounded-md hover:bg-panel" onClick={() => { setOptMenu(false); setRenaming(true); }}><Pencil size={14} /> Ganti nama</button>
                <button role="menuitem" className="w-full flex items-center gap-2 px-2.5 h-9 text-sm rounded-md hover:bg-panel"
                  onClick={async () => { setOptMenu(false); const r = await api.patch(`/api/conversations/${convId}`, { is_pinned: !conv.is_pinned }).catch((e) => toast(e.message, "error")); if (r) { setConv((c) => ({ ...c, is_pinned: !c.is_pinned })); refreshConversations(); } }}>
                  <Pin size={14} /> {conv.is_pinned ? "Lepas sematan" : "Sematkan"}</button>
                <div className="my-1 border-t border-line" />
                <button role="menuitem" className="w-full flex items-center gap-2 px-2.5 h-9 text-sm rounded-md hover:bg-danger/10 text-danger" onClick={() => { setOptMenu(false); setDeleting(true); }}><Trash2 size={14} /> Hapus chat</button>
              </div>
            </>
          )}
        </div>
      )}
    </div>, slot);
  const overlays = (
    <>
      {header}
      <VoiceCall open={calling} onClose={endCall} conversationId={convId} model={model} />
      <PromptDialog open={renaming} title="Ganti nama chat" label="Judul" initial={conv?.title || ""} onClose={() => setRenaming(false)}
        onSubmit={async (title) => { await api.patch(`/api/conversations/${convId}`, { title }); setConv((c) => ({ ...c, title })); refreshConversations(); toast("Nama chat diperbarui", "success"); }} />
      <ConfirmDialog open={deleting} title="Hapus chat?" danger confirmLabel="Hapus"
        message={`Percakapan "${conv?.title || ""}" beserta seluruh pesannya akan dihapus permanen.`}
        onClose={() => setDeleting(false)}
        onConfirm={async () => { await api.del(`/api/conversations/${convId}`); stopSpeaking(); refreshConversations(); toast("Chat dihapus"); nav("/", { replace: true }); }} />
    </>
  );

  if (empty) {
    const greet = GREETING[lang] || GREETING.id;
    const [h, ...rest] = greet.split("\n\n");
    return (
      <div className="h-full overflow-y-auto">
        {overlays}
        <div className="min-h-full flex flex-col items-center justify-center px-4 pb-10 pt-4">
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45 }} className="w-full max-w-[720px]">
            <div className="flex justify-center mb-4"><Logo className="h-20 w-20 sm:h-24 sm:w-24" /></div>
            <p className="text-xs uppercase tracking-[0.2em] text-mute text-center mb-3">Your Intelligence. Your Creation. Your DEPAI.</p>
            <h1 className="text-center text-3xl sm:text-[40px] font-semibold tracking-tight leading-tight">Hello, I'm DEPAI.</h1>
            <p className="text-center text-mute mt-2 mb-6 text-[15px]">Your intelligent AI assistant. Ready to create something extraordinary?</p>
            <div className="card px-5 py-4 mb-6 text-[15px] leading-relaxed">
              <p className="font-medium">{h}</p>
              {rest.map((t, i) => <p key={i} className="text-mute mt-2">{t}</p>)}
            </div>
            {projectId && <p className="text-xs text-center text-mute mb-2">Chat ini terhubung ke project workspace.</p>}
            {composer}
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 mt-5">
              {SUGGESTIONS.map((s) => (
                <button key={s.title} onClick={() => { if (s.mode) setMode(s.mode); setSeed({ text: s.text, pickFile: s.pickFile, n: Date.now() }); }}
                  className="flex items-center gap-2.5 rounded-xl border border-line bg-elev px-3 py-2.5 text-left text-sm hover:bg-panel transition-colors">
                  <s.icon size={16} className="text-accent shrink-0" /><span className="truncate">{s.title}</span>
                </button>
              ))}
            </div>
          </motion.div>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col">
      {overlays}
      <div ref={scroller} className="flex-1 overflow-y-auto" onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}>
        <div className="max-w-[760px] mx-auto px-4 py-4 space-y-6">
          {!computer && loading && <div className="flex justify-center py-10 text-mute"><Loader2 className="animate-spin" /></div>}
          {!computer && conv?.summary && <p className="text-xs text-mute text-center">Bagian awal percakapan ini sudah diringkas otomatis untuk menghemat konteks.</p>}
          {computer ? agentRuns.map((r) => <AgentRun key={r.key} run={r} />) : messages.map((m, i) => (
            <Message key={m._local || m.id} m={m} isLast={i === messages.length - 1} streaming={streaming}
              onEdit={edit} onRegenerate={regenerate} onRetry={regenerate} onApprovalResolved={onApprovalResolved} />
          ))}
        </div>
      </div>
      <div className="shrink-0 px-3 sm:px-4 pb-3 pt-1 safe-bottom">
        <div className="max-w-[760px] mx-auto">{composer}
          <p className="text-[11px] text-center text-mute mt-2">DEPAI bisa keliru. Periksa kembali informasi penting.</p>
        </div>
      </div>
    </div>
  );
}
