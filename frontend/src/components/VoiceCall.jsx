// Mode TELEPON DEPAI (seperti panggilan suara di Dola): ngobrol langsung pakai suara.
// Alur: dengar (Speech Recognition bawaan browser, gratis) → DEPAI menjawab singkat (voice: true, hemat token)
//       → dibacakan suara AI cewek muda natural (Seed-TTS, suara bisa dipilih) → dengar lagi, terus sampai panggilan ditutup.
// Ketuk lingkaran saat DEPAI bicara untuk memotong (barge-in) dan langsung bicara.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { motion } from "framer-motion";
import { Check, ChevronDown, Mic, MicOff, PhoneOff } from "lucide-react";
import { streamChat } from "../services/api";
import { CALL_VOICES, CALL_VOICE_SAMPLE, getCallVoice, loadCloneVoice, setCallVoice, speak, stopSpeaking } from "../services/tts";
import { Logo } from "./Logo";

const SR = typeof window !== "undefined" ? (window.SpeechRecognition || window.webkitSpeechRecognition) : null;
export const voiceCallSupported = () => !!SR;

const GREETINGS = [
  "Halo, aku DEPAI. Mau ngobrol apa hari ini?",
  "Hai, aku di sini. Ada yang bisa aku bantu?",
  "Halo. Senang dengar suaramu, mau cerita apa nih?",
];

const LABEL = {
  connecting: "Menghubungkan…",
  listening: "Mendengarkan…",
  thinking: "DEPAI sedang berpikir…",
  speaking: "DEPAI sedang bicara · ketuk untuk memotong",
  muted: "Mikrofon dimatikan",
  error: "",
};

const fmt = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;

export default function VoiceCall({ open, onClose, conversationId, model, onConversation }) {
  const [phase, setPhase] = useState("connecting");
  const [heard, setHeard] = useState("");
  const [reply, setReply] = useState("");
  const [err, setErr] = useState("");
  const [muted, setMuted] = useState(false);
  const [secs, setSecs] = useState(0);
  const [voiceId, setVoiceId] = useState(getCallVoice);
  const [picker, setPicker] = useState(false);
  const alive = useRef(false);
  const mutedRef = useRef(false);
  const rec = useRef(null);
  const abort = useRef(null);
  const conv = useRef(conversationId || null);
  const turn = useRef(0);

  const stopRec = () => { const r = rec.current; rec.current = null; if (r) { r.onend = null; r.onresult = null; r.onerror = null; try { r.abort(); } catch { /* */ } } };

  const say = async (text) => {
    if (!alive.current) return;
    setPhase("speaking"); setReply(text);
    try { await speak(text, "call"); } catch { /* suara gagal → tetap lanjut mendengar */ }
  };

  const listen = () => {
    if (!alive.current) return;
    stopRec();
    if (mutedRef.current) { setPhase("muted"); return; }
    if (!SR) { setPhase("error"); setErr("Browser ini belum mendukung pengenalan suara. Coba pakai Google Chrome."); return; }
    const r = new SR();
    r.lang = "id-ID"; r.interimResults = true; r.continuous = false; r.maxAlternatives = 1;
    let finalText = "";
    let gotAny = false;
    r.onresult = (e) => {
      gotAny = true;
      let interim = "";
      finalText = "";
      for (const res of e.results) (res.isFinal ? (finalText += res[0].transcript) : (interim += res[0].transcript));
      setHeard((finalText + " " + interim).trim());
    };
    r.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        alive.current && (setPhase("error"), setErr("Izin mikrofon ditolak. Izinkan mikrofon di browser lalu mulai telepon lagi."));
        r.onend = null;
      }
    };
    r.onend = () => {
      if (rec.current !== r || !alive.current) return;
      rec.current = null;
      const text = finalText.trim() || (gotAny ? heardRef.current.trim() : "");
      if (text) think(text);
      else setTimeout(listen, 200); // hening → dengarkan lagi
    };
    rec.current = r;
    setPhase("listening"); setHeard("");
    try { r.start(); } catch { setTimeout(listen, 400); }
  };

  const heardRef = useRef("");
  useEffect(() => { heardRef.current = heard; }, [heard]);

  const think = async (text) => {
    if (!alive.current) return;
    const my = ++turn.current;
    setPhase("thinking"); setHeard(text); setReply("");
    const ctrl = new AbortController();
    abort.current = ctrl;
    let answer = "";
    let error = "";
    await streamChat({ conversation_id: conv.current, message: text, model, mode: "normal", voice: true }, (ev) => {
      if ((ev.type === "start" || ev.type === "conversation") && ev.conversation_id && !conv.current) {
        conv.current = ev.conversation_id;
        onConversation?.(ev.conversation_id, false);
      } else if (ev.type === "token") {
        answer += ev.content;
        setReply(answer);
      } else if (ev.type === "error") error = ev.message;
    }, ctrl.signal);
    abort.current = null;
    if (!alive.current || my !== turn.current) return;
    if (error && !answer.trim()) {
      setErr(error);
      await say("Aduh, kayaknya lagi ada gangguan nih. Coba ulangi bentar lagi ya.");
    } else {
      setErr("");
      await say(answer.trim() || "Hmm, aku belum nangkep maksudmu. Bisa diulang?");
    }
    if (alive.current && my === turn.current) listen();
  };

  // mulai / akhiri panggilan
  useEffect(() => {
    if (!open) return undefined;
    alive.current = true;
    conv.current = conversationId || null;
    mutedRef.current = false;
    setMuted(false); setErr(""); setHeard(""); setReply(""); setSecs(0);
    const t = setInterval(() => setSecs((s) => s + 1), 1000);
    (async () => {
      setPhase("connecting");
      await Promise.race([loadCloneVoice(), new Promise((r) => setTimeout(r, 1500))]);
      setVoiceId(getCallVoice());
      await say(GREETINGS[Math.floor(Math.random() * GREETINGS.length)]);
      listen();
    })();
    return () => {
      clearInterval(t);
      alive.current = false;
      turn.current++;
      stopRec();
      abort.current?.abort();
      stopSpeaking();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const tapOrb = () => {
    if (phase === "speaking") { turn.current++; stopSpeaking(); listen(); }
    else if (phase === "muted" || phase === "error") { mutedRef.current = false; setMuted(false); setErr(""); listen(); }
  };
  const toggleMute = () => {
    const m = !mutedRef.current;
    mutedRef.current = m; setMuted(m);
    if (m) { stopRec(); if (phase === "listening") setPhase("muted"); }
    else if (phase === "muted" || phase === "listening") listen();
  };
  const hangUp = () => { onClose?.(conv.current); };
  // ganti suara telepon langsung dari layar panggilan + dengarkan contohnya
  const pickVoice = async (id) => {
    setCallVoice(id); setVoiceId(id);
    const my = ++turn.current;
    stopRec(); abort.current?.abort(); stopSpeaking();
    await say(CALL_VOICE_SAMPLE);
    if (alive.current && my === turn.current) listen();
  };
  const voiceName = (CALL_VOICES.find((v) => v.id === voiceId) || CALL_VOICES[0]).name;

  if (!open) return null;
  const active = phase === "speaking" || phase === "listening";
  return createPortal(
    <motion.div className="fixed inset-0 z-[70] flex flex-col items-center text-white select-none"
      style={{ background: "radial-gradient(120% 80% at 50% 0%, #3b2a6b 0%, #161233 45%, #07060f 100%)" }}
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} role="dialog" aria-label="Telepon DEPAI">
      <div className="w-full flex items-center justify-between px-5 pt-[max(1.25rem,env(safe-area-inset-top))]">
        <span className="text-sm text-white/60 tabular-nums">{fmt(secs)}</span>
        <span className="text-sm font-medium tracking-wide">DEPAI · Telepon</span>
        <button type="button" onClick={() => setPicker((p) => !p)} aria-expanded={picker} aria-label="Pilih suara telepon"
          className="flex items-center gap-1 rounded-full bg-white/10 hover:bg-white/20 px-3 py-1 text-xs">
          Suara: {voiceName} <ChevronDown size={14} />
        </button>
      </div>
      {picker && (
        <div className="absolute right-4 top-[calc(max(1.25rem,env(safe-area-inset-top))+2.25rem)] z-10 w-72 max-w-[calc(100vw-2rem)] rounded-2xl bg-[#1d1840]/95 backdrop-blur border border-white/10 p-2 shadow-2xl">
          <p className="px-2 pt-1 pb-2 text-xs text-white/60">Pilih suara — ketuk untuk dengar contohnya</p>
          {CALL_VOICES.map((v) => (
            <button key={v.id} type="button" onClick={() => pickVoice(v.id)}
              className={`w-full flex items-center justify-between gap-2 rounded-xl px-3 py-2 text-left hover:bg-white/10 ${v.id === voiceId ? "bg-white/10" : ""}`}>
              <span><span className="block text-sm font-medium">{v.name}</span><span className="block text-xs text-white/60">{v.desc}</span></span>
              {v.id === voiceId && <Check size={16} className="shrink-0 text-violet-300" />}
            </button>
          ))}
          <button type="button" onClick={() => setPicker(false)} className="mt-1 w-full rounded-xl py-2 text-xs text-white/70 hover:bg-white/10">Selesai</button>
        </div>
      )}

      <div className="flex-1 w-full flex flex-col items-center justify-center px-6">
        <button type="button" onClick={tapOrb} className="relative h-56 w-56 sm:h-64 sm:w-64 grid place-items-center rounded-full outline-none focus-visible:ring-4 focus-visible:ring-white/30"
          aria-label={phase === "speaking" ? "Potong dan bicara" : "Status panggilan"}>
          {[0, 1, 2].map((i) => (
            <motion.span key={i} className="absolute inset-0 rounded-full"
              style={{ background: phase === "speaking" ? "rgba(167,139,250,0.22)" : phase === "listening" ? "rgba(96,165,250,0.2)" : "rgba(255,255,255,0.06)" }}
              animate={active ? { scale: [1, 1.18 + i * 0.12, 1], opacity: [0.7, 0, 0.7] } : phase === "thinking" ? { scale: [1, 1.05, 1], opacity: [0.5, 0.8, 0.5] } : { scale: 1, opacity: 0.4 }}
              transition={{ duration: phase === "speaking" ? 1.4 : 2.2, repeat: Infinity, delay: i * 0.45, ease: "easeInOut" }} />
          ))}
          <motion.span className="relative h-40 w-40 sm:h-44 sm:w-44 rounded-full grid place-items-center shadow-2xl"
            style={{ background: phase === "listening" ? "linear-gradient(140deg,#60a5fa,#a78bfa)" : "linear-gradient(140deg,#a78bfa,#f472b6)" }}
            animate={phase === "speaking" ? { scale: [1, 1.06, 0.98, 1.04, 1] } : phase === "thinking" ? { rotate: [0, 360] } : { scale: 1 }}
            transition={phase === "thinking" ? { duration: 3, repeat: Infinity, ease: "linear" } : { duration: 1.1, repeat: Infinity }}>
            <span className="h-24 w-24 rounded-full bg-white/15 backdrop-blur grid place-items-center"><Logo className="h-14 w-14" /></span>
          </motion.span>
        </button>

        <p className="mt-8 text-sm text-white/70 min-h-[1.25rem] text-center" aria-live="polite">{err && phase === "error" ? err : LABEL[phase]}</p>
        <div className="mt-4 w-full max-w-md min-h-[5.5rem] text-center space-y-2">
          {heard && <p className="text-white/60 text-sm line-clamp-2">“{heard}”</p>}
          {reply && phase !== "listening" && <p className="text-[17px] leading-relaxed line-clamp-4">{reply}</p>}
          {err && phase !== "error" && <p className="text-xs text-rose-300/90">{err}</p>}
        </div>
      </div>

      <div className="w-full flex items-center justify-center gap-10 pb-[max(2.5rem,env(safe-area-inset-bottom))]">
        <div className="flex flex-col items-center gap-2">
          <button type="button" onClick={toggleMute} aria-pressed={muted} aria-label={muted ? "Nyalakan mikrofon" : "Matikan mikrofon"}
            className={`h-16 w-16 rounded-full grid place-items-center transition-colors ${muted ? "bg-white text-[#161233]" : "bg-white/15 hover:bg-white/25"}`}>
            {muted ? <MicOff size={26} /> : <Mic size={26} />}
          </button>
          <span className="text-xs text-white/60">{muted ? "Bisu" : "Mikrofon"}</span>
        </div>
        <div className="flex flex-col items-center gap-2">
          <button type="button" onClick={hangUp} aria-label="Akhiri panggilan" className="h-16 w-16 rounded-full grid place-items-center bg-rose-500 hover:bg-rose-600 transition-colors">
            <PhoneOff size={26} />
          </button>
          <span className="text-xs text-white/60">Akhiri</span>
        </div>
      </div>
    </motion.div>,
    document.body,
  );
}
