// Suara pembacaan (text-to-speech) DEPAI — memakai Web Speech API bawaan browser, suara perempuan.
// Hanya dipakai di Chat Mode; Computer Mode tidak memakai suara.
const KEY = "depai-voice";
const DEFAULTS = { autoRead: false, voiceURI: "", rate: 1, pitch: 1.1 };

// nama suara perempuan yang umum di Chrome/Android/Edge/Safari (id-ID & en)
const FEMALE = /(gadis|damayanti|female|wanita|perempuan|google bahasa indonesia|indonesia.*(female|#1|1)|zira|aria|jenny|sonia|libby|natasha|samantha|karen|moira|tessa|serena|victoria|fiona|google us english|google uk english female|ava|allison|susan|salli|joanna|kimberly|ivy|siti|sari)/i;
const MALE = /(ardi|andika|male|pria|laki|david|mark|guy|george|ryan|daniel|alex|fred|thomas|google uk english male)/i;

export const ttsSupported = () => typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;

export function loadVoiceSettings() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || "{}") }; } catch { return { ...DEFAULTS }; }
}
export function saveVoiceSettings(patch) {
  const next = { ...loadVoiceSettings(), ...patch };
  try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* */ }
  return next;
}

export function getVoices() {
  if (!ttsSupported()) return Promise.resolve([]);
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

function chunks(text, max = 180) {
  const parts = text.match(/[^.!?。\n]+[.!?。]?/g) || [text];
  const out = [];
  let cur = "";
  for (const p of parts) {
    if ((cur + p).length > max && cur) { out.push(cur.trim()); cur = ""; }
    if (p.length > max) { for (let i = 0; i < p.length; i += max) out.push(p.slice(i, i + max)); continue; }
    cur += p;
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}

let currentId = null;
const emit = () => window.dispatchEvent(new CustomEvent("depai:tts", { detail: currentId }));
export const speakingId = () => currentId;

export function stopSpeaking() {
  if (!ttsSupported()) return;
  speechSynthesis.cancel();
  currentId = null;
  emit();
}

/** Bacakan teks dengan suara perempuan. id = penanda pesan (untuk tombol play/stop). */
export async function speak(md, id = "x") {
  if (!ttsSupported()) throw new Error("Browser ini belum mendukung suara pembacaan.");
  stopSpeaking();
  const text = speakableText(md);
  if (!text) return;
  const cfg = loadVoiceSettings();
  const lang = /[a-z]/i.test(text) && !/\b(yang|dan|di|ini|itu|untuk|dengan|kamu|saya|tidak|bisa)\b/i.test(text) ? "en" : "id";
  const voices = await getVoices();
  const voice = voices.find((v) => v.voiceURI === cfg.voiceURI) || rankVoices(voices, lang)[0] || null;
  const female = voice ? isLikelyFemale(voice) : false;
  currentId = id;
  emit();
  const list = chunks(text);
  list.forEach((part, i) => {
    const u = new SpeechSynthesisUtterance(part);
    if (voice) { u.voice = voice; u.lang = voice.lang; } else u.lang = lang === "id" ? "id-ID" : "en-US";
    u.rate = Number(cfg.rate) || 1;
    // bila suara perempuan tidak tersedia di perangkat, naikkan pitch agar terdengar lebih feminin
    u.pitch = female ? Number(cfg.pitch) || 1.1 : Math.max(1.35, Number(cfg.pitch) || 1.1);
    if (i === list.length - 1) u.onend = u.onerror = () => { if (currentId === id) { currentId = null; emit(); } };
    speechSynthesis.speak(u);
  });
}
