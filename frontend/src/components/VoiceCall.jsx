// Mode TELEPON DEPAI (seperti panggilan suara di Dola): ngobrol langsung pakai suara.
// Alur: dengar (Speech Recognition, deteksi selesai bicara ±0,7 dtk) → langsung "hmm…" (audio sudah disiapkan,
//       tanpa jeda) → jawaban DEPAI di-stream & dibacakan per kalimat SAAT MASIH DITULIS (tidak menunggu selesai)
//       → dengar lagi. Satu suara Seed-TTS yang sama dipakai sepanjang panggilan supaya konsisten.
// Ketuk lingkaran saat DEPAI bicara untuk memotong (barge-in) dan langsung bicara.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { motion } from "framer-motion";
import { Mic, MicOff, PhoneOff } from "lucide-react";
import { streamChat } from "../services/api";
import { createSpeechQueue, prefetchSpeech, speakableText, stopSpeaking, unlockAudio } from "../services/tts";
import { Logo } from "./Logo";

const SR = typeof window !== "undefined" ? (window.SpeechRecognition || window.webkitSpeechRecognition) : null;
export const voiceCallSupported = () => !!SR;

const GREETINGS = [
  "Halo, aku DEPAI. Mau ngobrol apa hari ini?",
  "Hai, aku di sini. Ada yang bisa aku bantu?",
  "Halo. Senang dengar suaramu, mau cerita apa nih?",
];
// "hmm" diputar seketika setelah kamu selesai bicara — seperti orang asli yang sedang mikir sebelum menjawab.
const FILLERS = ["Hmm…", "Hmm…", "Hmm, oke…", "Hmm, bentar ya…", "Hmm, gitu ya…"];
const END_SILENCE_MS = 700; // jeda hening = kamu selesai bicara

const LABEL = {
  connecting: "Menghubungkan…",
  listening: "Mendengarkan…",
  thinking: "DEPAI sedang berpikir…",
  speaking: "DEPAI sedang bicara · ketuk untuk memotong",
  muted: "Mikrofon dimatikan",
  error: "",
};

const fmt = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
// buang "hmm"/"oke" di awal jawaban AI bila filler sudah diucapkan (supaya tidak "hmm… hmm")
const stripLeadFiller = (t) => t.replace(/^\s*(?:h+m+[.,!…\s]*|e+m+[.,!…\s]*)+/i, "");
const isGreeting = (t) => t.split(/\s+/).length <= 3 && /^(halo|hai|hi|hello|hey|pagi|siang|sore|malam|selamat|assalam|p\b)/i.test(t.trim());

/** Pecah teks yang sedang mengalir menjadi kalimat siap ucap. */
function takeSentences(buf, first) {
  const out = [];
  let rest = buf;
  for (;;) {
    const m = rest.match(/^[\s\S]*?[.!?…]+["')\]]*(?=\s)/);
    if (m && m[0].trim().length >= 2) { out.push(m[0]); rest = rest.slice(m[0].length); continue; }
    // kalimat pertama panjang tanpa titik → potong di koma supaya suara cepat mulai
    if (first && !out.length) {
      const c = rest.match(/^[\s\S]{28,}?[,;:](?=\s)/);
      if (c) { out.push(c[0]); rest = rest.slice(c[0].length); }
    }
    break;
  }
  return [out, rest];
}

export default function VoiceCall({ open, onClose, conversationId, model, onConversation }) {
  const [phase, setPhase] = useState("connecting");
  const [heard, setHeard] = useState("");
  const [reply, setReply] = useState("");
  const [err, setErr] = useState("");
  const [muted, setMuted] = useState(false);
  const [secs, setSecs] = useState(0);
  const alive = useRef(false);
  const mutedRef = useRef(false);
  const rec = useRef(null);
  const abort = useRef(null);
  const conv = useRef(conversationId || null);
  const turn = useRef(0);
  const lastFiller = useRef("");

  const stopRec = () => { const r = rec.current; rec.current = null; if (r) { r.onend = null; r.onresult = null; r.onerror = null; clearTimeout(r._silence); try { r.abort(); } catch { /* */ } } };

  const say = async (text) => {
    if (!alive.current) return;
    setPhase("speaking"); setReply(text);
    const q = createSpeechQueue("call");
    q.push(text); q.close();
    try { await q.done; } catch { /* suara gagal → tetap lanjut mendengar */ }
  };

  const listen = () => {
    if (!alive.current) return;
    stopRec();
    if (mutedRef.current) { setPhase("muted"); return; }
    if (!SR) { setPhase("error"); setErr("Browser ini belum mendukung pengenalan suara. Coba pakai Google Chrome."); return; }
    const r = new SR();
    r.lang = "id-ID"; r.interimResults = true; r.continuous = true; r.maxAlternatives = 1;
    let text = "";
    let done = false;
    const finalize = () => {
      if (done || rec.current !== r || !alive.current) return;
      done = true;
      clearTimeout(r._silence);
      rec.current = null;
      r.onend = null; r.onresult = null;
      try { r.abort(); } catch { /* */ }
      const t = text.trim();
      if (t) think(t); else setTimeout(listen, 150);
    };
    r.onresult = (e) => {
      let fin = "";
      let interim = "";
      for (const res of e.results) (res.isFinal ? (fin += res[0].transcript + " ") : (interim += res[0].transcript));
      text = (fin + interim).replace(/\s+/g, " ").trim();
      setHeard(text);
      clearTimeout(r._silence);
      // langsung jawab begitu kamu berhenti bicara (tidak menunggu timeout bawaan browser yang lama)
      if (text) r._silence = setTimeout(finalize, interim ? END_SILENCE_MS + 250 : END_SILENCE_MS);
    };
    r.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        alive.current && (setPhase("error"), setErr("Izin mikrofon ditolak. Izinkan mikrofon di browser lalu mulai telepon lagi."));
        r.onend = null;
      }
    };
    r.onend = () => {
      if (rec.current !== r || !alive.current) return;
      if (text.trim()) finalize();
      else { rec.current = null; setTimeout(listen, 120); } // hening → dengarkan lagi
    };
    rec.current = r;
    setPhase("listening"); setHeard("");
    try { r.start(); } catch { setTimeout(listen, 300); }
  };

  const think = async (text) => {
    if (!alive.current) return;
    const my = ++turn.current;
    setHeard(text); setReply("");
    // 1) "hmm…" seketika (audio sudah disiapkan saat panggilan dimulai)
    const q = createSpeechQueue("call");
    const options = isGreeting(text) ? [] : FILLERS.filter((f) => f !== lastFiller.current);
    const filler = options.length ? options[Math.floor(Math.random() * options.length)] : "";
    if (filler) { lastFiller.current = filler; q.push(filler); }
    setPhase(filler ? "speaking" : "thinking");
    // 2) jawaban AI di-stream; tiap kalimat yang selesai langsung dibacakan
    const ctrl = new AbortController();
    abort.current = ctrl;
    let answer = "";
    let pending = "";
    let spoken = 0;
    let error = "";
    const flush = (all) => {
      let src = pending;
      if (!spoken && filler) src = stripLeadFiller(src);
      const [sentences, rest] = takeSentences(src, spoken === 0);
      pending = rest;
      if (all && rest.trim()) { sentences.push(rest); pending = ""; }
      for (const s of sentences) {
        const say1 = speakableText(s);
        if (say1) { q.push(say1); spoken++; setPhase("speaking"); }
      }
    };
    await streamChat({ conversation_id: conv.current, message: text, model, mode: "normal", voice: true }, (ev) => {
      if (my !== turn.current) return;
      if ((ev.type === "start" || ev.type === "conversation") && ev.conversation_id && !conv.current) {
        conv.current = ev.conversation_id;
        onConversation?.(ev.conversation_id, false);
      } else if (ev.type === "token") {
        answer += ev.content;
        pending += ev.content;
        setReply(filler && !spoken ? stripLeadFiller(answer) : answer);
        flush(false);
      } else if (ev.type === "error") error = ev.message;
    }, ctrl.signal);
    abort.current = null;
    if (!alive.current || my !== turn.current) return;
    flush(true);
    if (error && !answer.trim()) {
      setErr(error);
      q.push("Maaf, sepertinya ada gangguan. Coba ulangi sebentar lagi ya.");
    } else {
      setErr("");
      if (!spoken) q.push(answer.trim() ? speakableText(answer) || "Aku belum menangkap maksudmu. Bisa diulang?" : "Aku belum menangkap maksudmu. Bisa diulang?");
    }
    setPhase("speaking");
    q.close();
    try { await q.done; } catch { /* */ }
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
      unlockAudio();
      const greet = GREETINGS[Math.floor(Math.random() * GREETINGS.length)];
      // siapkan salam + semua "hmm" sekaligus → nanti diputar tanpa menunggu server
      prefetchSpeech([...new Set(FILLERS)]);
      await prefetchSpeech([greet]);
      await say(greet);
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
    if (phase === "speaking" || phase === "thinking") { turn.current++; abort.current?.abort(); stopSpeaking(); listen(); }
    else if (phase === "muted" || phase === "error") { mutedRef.current = false; setMuted(false); setErr(""); listen(); }
  };
  const toggleMute = () => {
    const m = !mutedRef.current;
    mutedRef.current = m; setMuted(m);
    if (m) { stopRec(); if (phase === "listening") setPhase("muted"); }
    else if (phase === "muted" || phase === "listening") listen();
  };
  const hangUp = () => { onClose?.(conv.current); };

  if (!open) return null;
  const active = phase === "speaking" || phase === "listening";
  return createPortal(
    <motion.div className="fixed inset-0 z-[70] flex flex-col items-center text-white select-none"
      style={{ background: "radial-gradient(120% 80% at 50% 0%, #3b2a6b 0%, #161233 45%, #07060f 100%)" }}
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} role="dialog" aria-label="Telepon DEPAI">
      <div className="w-full flex items-center justify-between px-5 pt-[max(1.25rem,env(safe-area-inset-top))]">
        <span className="text-sm text-white/60 tabular-nums">{fmt(secs)}</span>
        <span className="text-sm font-medium tracking-wide">DEPAI · Telepon</span>
        <span className="w-10" />
      </div>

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
