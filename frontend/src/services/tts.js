// Suara pembacaan (text-to-speech) DEPAI — suara perempuan.
//  engine "ai"      : suara AI natural (Gemini TTS via backend /api/tts) — default, tidak kaku
//  engine "browser" : Web Speech API bawaan perangkat (gratis, offline) — juga jadi cadangan otomatis
// Hanya dipakai di Chat Mode; Computer Mode tidak memakai suara.
import { api } from "./api";

const KEY = "depai-voice";
const DEFAULTS = { autoRead: false, engine: "ai", aiVoice: "Leda", voiceURI: "", rate: 1, pitch: 1.1 };

export const AI_VOICES = [
  { id: "Leda", label: "Leda — muda & ceria" },
  { id: "Zephyr", label: "Zephyr — cerah & jelas" },
  { id: "Aoede", label: "Aoede — santai & natural" },
  { id: "Laomedeia", label: "Laomedeia — riang & semangat" },
  { id: "Despina", label: "Despina — halus & lembut" },
  { id: "Sulafat", label: "Sulafat — hangat" },
  { id: "Achernar", label: "Achernar — lembut" },
  { id: "Vindemiatrix", label: "Vindemiatrix — kalem" },
  { id: "Kore", label: "Kore — tegas & profesional" },
  { id: "Erinome", label: "Erinome — jernih" },
];

// nama suara perempuan yang umum di Chrome/Android/Edge/Safari (id-ID & en)
const FEMALE = /(gadis|damayanti|female|wanita|perempuan|google bahasa indonesia|indonesia.*(female|#1|1)|zira|aria|jenny|sonia|libby|natasha|samantha|karen|moira|tessa|serena|victoria|fiona|google us english|google uk english female|ava|allison|susan|salli|joanna|kimberly|ivy|siti|sari)/i;
const MALE = /(ardi|andika|male|pria|laki|david|mark|guy|george|ryan|daniel|alex|fred|thomas|google uk english male)/i;

export const browserTtsSupported = () => typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
export const ttsSupported = () => typeof window !== "undefined" && ("Audio" in window || browserTtsSupported());

export function loadVoiceSettings() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || "{}") }; } catch { return { ...DEFAULTS }; }
}
export function saveVoiceSettings(patch) {
  const next = { ...loadVoiceSettings(), ...patch };
  try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* */ }
  return next;
}

export function getVoices() {
  if (!browserTtsSupported()) return Promise.resolve([]);
  const v = speechSynthesis.getVoices();
  if (v.length) return Promise.resolve(v);
  return new Promise((res) => {
    const done = () => res(speechSynthesis.getVoices());
    speechSynthesis.addEventListener("voiceschanged", done, { once: true });
    setTimeout(done, 1500);
  });
}

/** Urutkan suara: perempuan + bahasa yang cocok dulu. */
export function rankVoices(voices, lang = "id") {
  const score = (v) => {
    let s = 0;
    if (v.lang?.toLowerCase().startsWith(lang)) s += 10;
    if (FEMALE.test(v.name)) s += 6;
    if (MALE.test(v.name)) s -= 8;
    if (/natural|neural|online|google/i.test(v.name)) s += 2;
    return s;
  };
  return [...voices].sort((a, b) => score(b) - score(a));
}

export const isLikelyFemale = (v) => FEMALE.test(v.name) && !MALE.test(v.name);

/** Bersihkan markdown agar enak dibacakan. */
export function speakableText(md) {
  return (md || "")
    .replace(/```[\s\S]*?```/g, " (kode program) ")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/https?:\/\/\S+/g, " tautan ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/^\s{0,3}#{1,6}\s+/gm, "")
    .replace(/^\s*[-*+]\s+/gm, "")
    .replace(/^\s*\|.*\|\s*$/gm, " ")
    .replace(/[*_~>#|]/g, "")
    .replace(/\[(\d+)\]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function chunks(text, max = 180, first = max) {
  const parts = text.match(/[^.!?。\n]+[.!?。]?/g) || [text];
  const out = [];
  let cur = "";
  for (const p of parts) {
    const lim = out.length === 0 ? first : max;
    if ((cur + p).length > lim && cur) { out.push(cur.trim()); cur = ""; }
    if (p.length > max) { for (let i = 0; i < p.length; i += max) out.push(p.slice(i, i + max)); continue; }
    cur += p;
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}

let currentId = null;
let session = 0;
let audioEl = null;
let aborter = null;
const emit = () => window.dispatchEvent(new CustomEvent("depai:tts", { detail: currentId }));
export const speakingId = () => currentId;

export function stopSpeaking() {
  session++;
  aborter?.abort(); aborter = null;
  if (audioEl) { audioEl.pause(); audioEl.removeAttribute("src"); audioEl.load(); }
  if (browserTtsSupported()) speechSynthesis.cancel();
  if (currentId !== null) { currentId = null; emit(); }
}

const finish = (sid) => { if (sid === session && currentId !== null) { currentId = null; emit(); } };

// ---------- engine browser
async function speakBrowser(parts, sid, cfg, lang) {
  if (!browserTtsSupported()) throw new Error("Browser ini belum mendukung suara pembacaan.");
  const voices = await getVoices();
  const voice = voices.find((v) => v.voiceURI === cfg.voiceURI) || rankVoices(voices, lang)[0] || null;
  const female = voice ? isLikelyFemale(voice) : false;
  await new Promise((resolve) => {
    parts.forEach((part, i) => {
      const u = new SpeechSynthesisUtterance(part);
      if (voice) { u.voice = voice; u.lang = voice.lang; } else u.lang = lang === "id" ? "id-ID" : "en-US";
      u.rate = Number(cfg.rate) || 1;
      u.pitch = female ? Number(cfg.pitch) || 1.1 : Math.max(1.35, Number(cfg.pitch) || 1.1);
      if (i === parts.length - 1) u.onend = u.onerror = resolve;
      if (sid === session) speechSynthesis.speak(u);
    });
  });
}

// ---------- engine AI (natural)
async function fetchAudio(text, voice, signal) {
  const res = await fetch(api.url("/api/tts"), {
    method: "POST", credentials: "include", signal,
    headers: { "Content-Type": "application/json", "X-DEPAI-Client": "web" },
    body: JSON.stringify({ text, voice }),
  });
  if (!res.ok) {
    const j = await res.json().catch(() => ({}));
    throw new Error(j?.error?.message || `Suara AI gagal (${res.status})`);
  }
  return URL.createObjectURL(await res.blob());
}

function playUrl(url, rate, sid) {
  return new Promise((resolve, reject) => {
    if (sid !== session) return resolve();
    audioEl = audioEl || new Audio();
    audioEl.src = url;
    audioEl.playbackRate = Number(rate) || 1;
    audioEl.preservesPitch = true;
    audioEl.onended = () => resolve();
    audioEl.onerror = () => reject(new Error("Audio tidak bisa diputar"));
    audioEl.play().catch(reject);
  });
}

async function speakAI(parts, sid, cfg) {
  aborter = new AbortController();
  const signal = aborter.signal;
  const fetches = [];
  const get = (i) => (fetches[i] ||= fetchAudio(parts[i], cfg.aiVoice, signal));
  for (let i = 0; i < parts.length; i++) {
    if (sid !== session) return;
    const url = await get(i);
    if (i + 1 < parts.length) get(i + 1).catch(() => {}); // siapkan bagian berikutnya selagi memutar
    try { await playUrl(url, cfg.rate, sid); } finally { URL.revokeObjectURL(url); }
  }
}

/** Bacakan teks dengan suara perempuan. id = penanda pesan (untuk tombol play/stop). */
export async function speak(md, id = "x") {
  stopSpeaking();
  const text = speakableText(md);
  if (!text) return;
  const cfg = loadVoiceSettings();
  const lang = /\b(yang|dan|di|ini|itu|untuk|dengan|kamu|saya|tidak|bisa|aku|ada)\b/i.test(text) ? "id" : "en";
  const sid = session;
  currentId = id;
  emit();
  try {
    if (cfg.engine !== "browser") {
      // bagian pertama pendek supaya suara cepat mulai
      const parts = chunks(text, 420, 170);
      try {
        await speakAI(parts, sid, cfg);
        return;
      } catch (e) {
        if (sid !== session || e.name === "AbortError") return;
        window.dispatchEvent(new CustomEvent("depai:tts-fallback", { detail: e.message }));
        if (!browserTtsSupported()) throw e;
      }
    }
    await speakBrowser(chunks(text, 180), sid, cfg, lang);
  } finally {
    finish(sid);
  }
}
