// Suara pembacaan (text-to-speech) DEPAI — suara perempuan.
//  engine "ai"      : suara AI natural via backend /api/tts — default.
//                     Mesin utama Seed-TTS 3.0 (mesin suara asisten Dola/Doubao), cadangan Gemini TTS.
//                     Diputar lewat Web Audio API: potongan audio disambung mulus (tanpa jeda patah-patah),
//                     hening di awal/akhir tiap potongan dipangkas dan diberi fade halus.
//  engine "browser" : Web Speech API bawaan perangkat (gratis, offline) — juga jadi cadangan otomatis
// Hanya dipakai di Chat Mode; Computer Mode tidak memakai suara.
import { api } from "./api";

const KEY = "depai-voice";
const VOICE_VERSION = 2; // v2: pindah ke suara Seed-TTS (gaya Dola AI)
export const DEFAULT_AI_VOICE = "multi_female_cesna_v3_uranus_bigtts";
const DEFAULTS = { autoRead: false, engine: "ai", aiVoice: DEFAULT_AI_VOICE, voiceURI: "", rate: 1, pitch: 1.1, voiceVersion: VOICE_VERSION };

export const AI_VOICES = [
  { id: "multi_female_cesna_v3_uranus_bigtts", label: "Cesna — hangat, lembut & ramah (disarankan)", group: "dola" },
  { id: "multi_female_vv_xi_v3_uranus_bigtts", label: "Vivi — suara khas asisten Dola, muda & ceria", group: "dola" },
  { id: "multi_female_bv164_v3_uranus_bigtts", label: "Crew — natural & hidup", group: "dola" },
  { id: "multi_female_bv161dialogue_v3_uranus_bigtts", label: "Sylvia — cewek muda, santai seperti ngobrol", group: "dola" },
  { id: "multi_female_cesnaoc_v3_uranus_bigtts", label: "Oca — cewek muda Indonesia, ringan & akrab", group: "dola" },
  { id: "multi_female_cesnaft_v3_uranus_bigtts", label: "Nia — cewek muda Indonesia, lembut & santai", group: "dola" },
  { id: "multi_female_emohindunlia_v3_uranus_bigtts", label: "Lia — ekspresif & penuh rasa", group: "dola" },
  { id: "multi_female_csputrisyahfitri_v3_uranus_bigtts", label: "Putri — ramah", group: "dola" },
  { id: "multi_female_f20_v3_uranus_bigtts", label: "Chloe — enerjik & ceria", group: "dola" },
  { id: "multi_female_phulia_v3_uranus_bigtts", label: "Phulia — riang & ekspresif", group: "dola" },
  { id: "multi_female_keziaoktaviana_v3_uranus_bigtts", label: "Kezia", group: "dola" },
  { id: "multi_female_yet_v3_uranus_bigtts", label: "Ayu", group: "dola" },
  { id: "multi_female_sita_v3_uranus_bigtts", label: "Citra", group: "dola" },
  { id: "multi_female_rahayu_v3_uranus_bigtts", label: "Dewi", group: "dola" },
  { id: "Leda", label: "Leda — muda & ceria", group: "gemini" },
  { id: "Despina", label: "Despina — halus & lembut", group: "gemini" },
  { id: "Aoede", label: "Aoede — santai & natural", group: "gemini" },
  { id: "Zephyr", label: "Zephyr — cerah & jelas", group: "gemini" },
  { id: "Laomedeia", label: "Laomedeia — riang & semangat", group: "gemini" },
  { id: "Sulafat", label: "Sulafat — hangat", group: "gemini" },
  { id: "Achernar", label: "Achernar — lembut", group: "gemini" },
  { id: "Vindemiatrix", label: "Vindemiatrix — kalem", group: "gemini" },
  { id: "Kore", label: "Kore — tegas & profesional", group: "gemini" },
  { id: "Erinome", label: "Erinome — jernih", group: "gemini" },
];

// nama suara perempuan yang umum di Chrome/Android/Edge/Safari (id-ID & en)
const FEMALE = /(gadis|damayanti|female|wanita|perempuan|google bahasa indonesia|indonesia.*(female|#1|1)|zira|aria|jenny|sonia|libby|natasha|samantha|karen|moira|tessa|serena|victoria|fiona|google us english|google uk english female|ava|allison|susan|salli|joanna|kimberly|ivy|siti|sari)/i;
const MALE = /(ardi|andika|male|pria|laki|david|mark|guy|george|ryan|daniel|alex|fred|thomas|google uk english male)/i;

export const browserTtsSupported = () => typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
export const ttsSupported = () => typeof window !== "undefined" && ("Audio" in window || browserTtsSupported());

export function loadVoiceSettings() {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch { /* */ }
  const cfg = { ...DEFAULTS, ...saved };
  // Migrasi sekali: pengguna lama (suara Gemini yang terasa kaku) dipindah ke suara baru gaya Dola.
  if ((saved.voiceVersion || 1) < VOICE_VERSION) {
    cfg.aiVoice = DEFAULT_AI_VOICE;
    cfg.voiceVersion = VOICE_VERSION;
    try { localStorage.setItem(KEY, JSON.stringify(cfg)); } catch { /* */ }
  }
  if (!AI_VOICES.some((v) => v.id === cfg.aiVoice)) cfg.aiVoice = DEFAULT_AI_VOICE;
  return cfg;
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

/** Bersihkan markdown agar enak & mengalir saat dibacakan. */
export function speakableText(md) {
  const end = (line) => (/[.!?…:;,]$/.test(line) ? line : `${line}.`); // beri jeda natural di akhir baris
  return (md || "")
    .replace(/```[\s\S]*?```/g, "\n Kodenya bisa kamu lihat langsung di layar ya.\n")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/https?:\/\/\S+/g, " tautan ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s*(?:->|→|=>)\s*/g, ", lalu ")
    .replace(/^[ \t]*\|?[ \t]*:?-{2,}.*$/gm, "")
    .replace(/^[ \t]*\|(.*)\|[ \t]*$/gm, (_, row) => row.split("|").map((c) => c.trim()).filter(Boolean).join(", "))
    .replace(/^[ \t]{0,3}#{1,6}[ \t]+/gm, "")
    .replace(/^[ \t]*(?:[-*+]|\d+[.)])[ \t]+/gm, "")
    .replace(/[*_~>#|]/g, "")
    .replace(/\[(\d+)\]/g, "")
    .replace(/\p{Extended_Pictographic}|\uFE0F/gu, "")
    .replace(/\s&\s/g, " dan ")
    .replace(/\b(dll|dsb|dst)\.?(?=\s|$)/gi, (m) => ({ dll: "dan lain-lain", dsb: "dan sebagainya", dst: "dan seterusnya" })[m.replace(".", "").toLowerCase()])
    .replace(/\byg\b/gi, "yang").replace(/\btdk\b/gi, "tidak").replace(/\bgak\b/gi, "nggak")
    .split(/\n+/).map((l) => l.trim()).filter(Boolean).map(end).join(" ")
    .replace(/\s+([.,!?:;])/g, "$1")
    .replace(/([.,!?]){2,}/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}

/** Potong teks per kalimat (tidak pernah memotong di tengah kata). */
function chunks(text, max = 180, first = max) {
  const sentences = text.match(/[^.!?…]+[.!?…]*\s*/g) || [text];
  const pieces = [];
  const lim0 = Math.min(first, max);
  for (const s of sentences) {
    if (s.length <= lim0) { pieces.push(s); continue; }
    // kalimat sangat panjang: pecah di koma, lalu di spasi
    let cur = "";
    for (const w of s.split(/(?<=[,;:])\s+|\s+/)) {
      if ((cur + " " + w).length > lim0 && cur) { pieces.push(cur + " "); cur = w; } else cur = cur ? `${cur} ${w}` : w;
    }
    if (cur) pieces.push(cur + " ");
  }
  const out = [];
  let cur = "";
  for (const p of pieces) {
    const lim = out.length === 0 ? first : max;
    if ((cur + p).length > lim && cur) { out.push(cur.trim()); cur = ""; }
    cur += p;
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}

let currentId = null;
let session = 0;
let audioEl = null;
let aborter = null;
let audioCtx = null;
let liveSources = [];

function getCtx() {
  const C = typeof window !== "undefined" && (window.AudioContext || window.webkitAudioContext);
  if (!C) return null;
  if (!audioCtx || audioCtx.state === "closed") audioCtx = new C();
  if (audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
  return audioCtx;
}
// Buka kunci audio pada interaksi pertama (agar "bacakan otomatis" bisa jalan di HP/Safari).
if (typeof window !== "undefined") {
  const unlock = () => { getCtx(); window.removeEventListener("pointerdown", unlock); window.removeEventListener("keydown", unlock); };
  window.addEventListener("pointerdown", unlock);
  window.addEventListener("keydown", unlock);
}
const emit = () => window.dispatchEvent(new CustomEvent("depai:tts", { detail: currentId }));
export const speakingId = () => currentId;

export function stopSpeaking() {
  session++;
  aborter?.abort(); aborter = null;
  liveSources.forEach((src) => { try { src.stop(); } catch { /* */ } });
  liveSources = [];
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
async function fetchAudio(text, cfg, signal) {
  const res = await fetch(api.url("/api/tts"), {
    method: "POST", credentials: "include", signal,
    headers: { "Content-Type": "application/json", "X-DEPAI-Client": "web" },
    body: JSON.stringify({ text, voice: cfg.aiVoice, speed: Math.min(2, Math.max(0.5, Number(cfg.rate) || 1)), style: cfg.style || "chat" }),
  });
  if (!res.ok) {
    const j = await res.json().catch(() => ({}));
    throw new Error(j?.error?.message || `Suara AI gagal (${res.status})`);
  }
  return res.arrayBuffer();
}

/** Pangkas hening panjang di awal/akhir potongan — lembut, supaya awal/akhir kata & napas tidak ikut terpotong. */
function trimSilence(ctx, buf, threshold = 0.004) {
  const data = buf.getChannelData(0);
  let s = 0;
  let e = data.length - 1;
  while (s < e && Math.abs(data[s]) < threshold) s++;
  while (e > s && Math.abs(data[e]) < threshold) e--;
  const pad = Math.floor(buf.sampleRate * 0.09);
  s = Math.max(0, s - Math.floor(pad * 0.7));
  e = Math.min(data.length, e + pad * 2); // ekor kalimat (suara meluruh) dibiarkan utuh
  if (e - s < buf.sampleRate * 0.1) return buf;
  const out = ctx.createBuffer(buf.numberOfChannels, e - s, buf.sampleRate);
  for (let ch = 0; ch < buf.numberOfChannels; ch++) out.copyToChannel(buf.getChannelData(ch).subarray(s, e), ch);
  return out;
}

const GAP = 0.22; // jeda napas natural antarpotongan (detik)
const FADE = 0.025;

/** Samakan kekerasan suara tiap potongan (RMS) supaya tidak naik-turun tiba-tiba. */
function loudnessGain(buf) {
  const d = buf.getChannelData(0);
  let sum = 0; let n = 0; let peak = 0;
  for (let i = 0; i < d.length; i += 4) { const v = Math.abs(d[i]); if (v > 0.01) { sum += v * v; n++; } if (v > peak) peak = v; }
  if (!n || !peak) return 1;
  const rms = Math.sqrt(sum / n);
  return Math.min(1.6, 0.16 / rms, 0.95 / peak, 4) || 1;
}

let master = null;
function out(ctx) {
  // kompresor lembut: puncak suara dihaluskan, suara pelan tetap jelas (lebih "halus" di speaker HP)
  if (master && master.context === ctx) return master;
  const comp = ctx.createDynamicsCompressor();
  comp.threshold.value = -20; comp.knee.value = 24; comp.ratio.value = 2.5; comp.attack.value = 0.008; comp.release.value = 0.25;
  comp.connect(ctx.destination);
  master = comp;
  return comp;
}

/** Putar semua potongan back-to-back di timeline Web Audio (tanpa jeda patah-patah). */
async function speakAIWebAudio(ctx, parts, sid, cfg, signal) {
  const decoded = [];
  const get = (i) => (decoded[i] ||= fetchAudio(parts[i], cfg, signal)
    .then((ab) => ctx.decodeAudioData(ab))
    .then((b) => trimSilence(ctx, b)));
  let t = 0;
  let lastEnd = Promise.resolve();
  for (let i = 0; i < parts.length; i++) {
    if (sid !== session) return;
    const buf = await get(i);
    for (let k = 1; k <= 2 && i + k < parts.length; k++) get(i + k).catch(() => {}); // siapkan 2 potongan berikutnya
    if (sid !== session) return;
    const src = ctx.createBufferSource();
    const gain = ctx.createGain();
    src.buffer = buf;
    src.connect(gain).connect(out(ctx));
    const level = loudnessGain(buf);
    const start = Math.max(t, ctx.currentTime + 0.03);
    const end = start + buf.duration;
    gain.gain.setValueAtTime(0, start);
    gain.gain.linearRampToValueAtTime(level, start + FADE);
    gain.gain.setValueAtTime(level, Math.max(start + FADE, end - FADE * 3));
    gain.gain.linearRampToValueAtTime(0, end);
    lastEnd = new Promise((resolve) => { src.onended = () => { liveSources = liveSources.filter((x) => x !== src); resolve(); }; });
    liveSources.push(src);
    src.start(start);
    t = end + GAP;
  }
  await lastEnd;
}

// cadangan bila Web Audio tidak tersedia
function playBlob(ab, sid) {
  return new Promise((resolve, reject) => {
    if (sid !== session) return resolve();
    const url = URL.createObjectURL(new Blob([ab]));
    audioEl = audioEl || new Audio();
    audioEl.src = url;
    audioEl.onended = () => { URL.revokeObjectURL(url); resolve(); };
    audioEl.onerror = () => { URL.revokeObjectURL(url); reject(new Error("Audio tidak bisa diputar")); };
    audioEl.play().catch(reject);
  });
}

async function speakAI(parts, sid, cfg) {
  aborter = new AbortController();
  const signal = aborter.signal;
  const ctx = getCtx();
  if (ctx && ctx.state !== "running") {
    await Promise.race([ctx.resume().catch(() => {}), new Promise((r) => setTimeout(r, 400))]);
  }
  // Web Audio hanya bila benar-benar aktif (browser bisa memblokir audio sebelum ada interaksi pengguna)
  if (ctx && ctx.state === "running") return speakAIWebAudio(ctx, parts, sid, cfg, signal);
  const fetches = [];
  const get = (i) => (fetches[i] ||= fetchAudio(parts[i], cfg, signal));
  for (let i = 0; i < parts.length; i++) {
    if (sid !== session) return;
    const ab = await get(i);
    if (i + 1 < parts.length) get(i + 1).catch(() => {});
    await playBlob(ab, sid);
  }
}

// Suara telepon: dipilih langsung di layar telepon. Default Sylvia — suara "dialogue" cewek muda untuk obrolan
// sehari-hari (Cesna aslinya suara tipe customer service, jadi lebih formal/kaku untuk ngobrol santai).
export const CALL_VOICES = [
  { id: "multi_female_bv161dialogue_v3_uranus_bigtts", name: "Sylvia", desc: "Cewek muda, santai ngobrol sehari-hari" },
  { id: "multi_female_cesnaoc_v3_uranus_bigtts", name: "Oca", desc: "Cewek muda, ringan & akrab" },
  { id: "multi_female_cesnaft_v3_uranus_bigtts", name: "Nia", desc: "Cewek muda, lembut & santai" },
  { id: "multi_female_emohindunlia_v3_uranus_bigtts", name: "Lia", desc: "Ekspresif & penuh rasa" },
  { id: "multi_female_bv164_v3_uranus_bigtts", name: "Crew", desc: "Natural & hidup" },
  { id: "multi_female_keziaoktaviana_v3_uranus_bigtts", name: "Kezia", desc: "Cewek Indonesia" },
  { id: "multi_female_cesna_v3_uranus_bigtts", name: "Cesna", desc: "Hangat & ramah (lebih formal)" },
];
export const DEFAULT_CALL_VOICE = CALL_VOICES[0].id;
// Suara kloning berizin (ElevenLabs) — muncul paling atas & jadi default bila server sudah dikonfigurasi.
export const CLONE_VOICE_ID = "eleven_sylvi";
let cloneLoaded = null;
export function loadCloneVoice() {
  if (!cloneLoaded) {
    cloneLoaded = api.get("/api/tts/voices").then((r) => {
      const c = r?.clone;
      if (c && !CALL_VOICES.some((v) => v.id === CLONE_VOICE_ID)) {
        CALL_VOICES.unshift({ id: CLONE_VOICE_ID, name: c.name || "Sylvi", desc: "Suara manusia natural (kloning berizin)" });
      }
      if (c && !loadVoiceSettings().cloneDefaulted) saveVoiceSettings({ callVoice: CLONE_VOICE_ID, cloneDefaulted: true }); // sekali: pindah ke suara kloning
      return !!c;
    }).catch(() => { cloneLoaded = null; return false; });
  }
  return cloneLoaded;
}
export const CALL_VOICE_SAMPLE = "Hai, ini suaraku kalau lagi ngobrol sama kamu. Enak didengar nggak? Hehe, kalau cocok, pilih aku aja ya.";
export function getCallVoice() {
  const v = loadVoiceSettings().callVoice;
  if (CALL_VOICES.some((x) => x.id === v)) return v;
  return CALL_VOICES.some((x) => x.id === CLONE_VOICE_ID) ? CLONE_VOICE_ID : DEFAULT_CALL_VOICE;
}
export const setCallVoice = (id) => saveVoiceSettings({ callVoice: id });

/** Bacakan teks dengan suara perempuan. id = penanda pesan (untuk tombol play/stop). id "call" = mode telepon. */
export async function speak(md, id = "x") {
  stopSpeaking();
  const text = speakableText(md);
  if (!text) return;
  const call = id === "call";
  const cfg = call ? { ...loadVoiceSettings(), engine: "ai", aiVoice: getCallVoice(), rate: 1, style: "call" } : loadVoiceSettings();
  const lang = /\b(yang|dan|di|ini|itu|untuk|dengan|kamu|saya|tidak|bisa|aku|ada)\b/i.test(text) ? "id" : "en";
  const sid = session;
  currentId = id;
  emit();
  try {
    if (cfg.engine !== "browser") {
      // potongan pertama pendek supaya suara cepat mulai; sisanya panjang agar intonasi mengalir
      // telepon: jawaban dibacakan utuh dalam satu tarikan (intonasi mengalir, tidak patah di tengah)
      const parts = call ? chunks(text, 1500, 1500) : chunks(text, 900, 220);
      try {
        try {
          await speakAI(parts, sid, cfg);
        } catch (e) {
          if (!call || sid !== session || e.name === "AbortError") throw e;
          await speakAI(parts, sid, cfg); // coba sekali lagi dengan suara telepon yang sama sebelum pindah ke cadangan
        }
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
