// Suara pembacaan (text-to-speech) DEPAI — suara perempuan.
//  engine "ai"      : suara AI natural via backend /api/tts — default.
//                     Mesin utama Seed-TTS 3.0 (mesin suara asisten Dola/Doubao), cadangan Gemini TTS.
//                     Diputar lewat Web Audio API: potongan audio disambung mulus (tanpa jeda patah-patah),
//                     hening di awal/akhir tiap potongan dipangkas dan diberi fade halus.
//  engine "browser" : Web Speech API bawaan perangkat (gratis, offline) — juga jadi cadangan otomatis
// Hanya dipakai di Chat Mode; Computer Mode tidak memakai suara.
import { api } from "./api";

const KEY = "depai-voice";
const VOICE_VERSION = 3; // v2: pindah ke suara Seed-TTS (gaya Dola AI) · v3: suara AI natural jadi default lagi (bukan suara perangkat yang kaku)
export const DEFAULT_AI_VOICE = "multi_female_cesna_v3_uranus_bigtts";
const DEFAULTS = { autoRead: false, engine: "ai", aiVoice: DEFAULT_AI_VOICE, voiceURI: "", rate: 1, pitch: 1.1, voiceVersion: VOICE_VERSION };

export const AI_VOICES = [
  { id: "multi_female_cesna_v3_uranus_bigtts", label: "Cesna — hangat, lembut & ramah (disarankan)", group: "dola" },
  { id: "multi_female_vv_xi_v3_uranus_bigtts", label: "Vivi — suara khas asisten Dola, muda & ceria", group: "dola" },
  { id: "multi_female_bv164_v3_uranus_bigtts", label: "Crew — natural & hidup", group: "dola" },
  { id: "multi_female_bv161dialogue_v3_uranus_bigtts", label: "Sylvia — muda, santai seperti ngobrol", group: "dola" },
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
    if ((saved.voiceVersion || 1) < 2) cfg.aiVoice = DEFAULT_AI_VOICE;
    cfg.engine = "ai"; // suara perangkat (robotik) hanya dipakai sebagai cadangan otomatis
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
    .replace(/\b(utk|dgn|krn|sdh|blm|bgt)\b/gi, (m) => ({ utk: "untuk", dgn: "dengan", krn: "karena", sdh: "sudah", blm: "belum", bgt: "banget" })[m.toLowerCase()])
    .replace(/(\d)\.(?=\d{3}(?!\d))/g, "$1") // 1.000.000 → 1000000 (dibaca sebagai angka utuh)
    .replace(/(\d+(?:,\d+)?)\s?%/g, "$1 persen")
    .replace(/\bRp\.?\s?(\d+(?:,\d+)?)/g, "$1 rupiah")
    .replace(/\bvs\.?(?=\s)/gi, "lawan")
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
  if (!audioCtx || audioCtx.state === "closed") audioCtx = new C({ latencyHint: "interactive" });
  if (audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
  return audioCtx;
}
// Buka kunci audio pada interaksi pertama (agar "bacakan otomatis" & telepon bisa jalan di HP/Safari).
if (typeof window !== "undefined") {
  const unlock = () => { getCtx(); window.removeEventListener("pointerdown", unlock); window.removeEventListener("keydown", unlock); };
  window.addEventListener("pointerdown", unlock);
  window.addEventListener("keydown", unlock);
}
export const unlockAudio = () => getCtx();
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

// ---------- engine browser (cadangan terakhir — hanya bila suara AI benar-benar tidak tersedia)
async function speakBrowser(parts, sid, cfg, lang) {
  if (!browserTtsSupported()) throw new Error("Browser ini belum mendukung suara pembacaan.");
  const voices = await getVoices();
  const voice = voices.find((v) => v.voiceURI === cfg.voiceURI) || rankVoices(voices, lang)[0] || null;
  const female = voice ? isLikelyFemale(voice) : false;
  await new Promise((resolve) => {
    if (!parts.length) return resolve();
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
// Semua potongan SELALU memakai suara & kecepatan yang sama → karakter suara konsisten dari awal sampai akhir.
const speedOf = (cfg) => Math.min(2, Math.max(0.5, Number(cfg.rate) || 1));
const audioKey = (text, cfg) => `${cfg.aiVoice}|${speedOf(cfg).toFixed(2)}|${text}`;
const bytesCache = new Map(); // audio mentah per teks (filler "hmm", salam, potongan yang sering dipakai)
const BYTES_MAX = 80;

async function fetchAudioOnce(text, cfg, signal) {
  const res = await fetch(api.url("/api/tts"), {
    method: "POST", credentials: "include", signal,
    headers: { "Content-Type": "application/json", "X-DEPAI-Client": "web" },
    body: JSON.stringify({ text, voice: cfg.aiVoice, speed: speedOf(cfg) }),
  });
  if (!res.ok) {
    const j = await res.json().catch(() => ({}));
    const e = new Error(j?.error?.message || `Suara AI gagal (${res.status})`);
    e.status = res.status;
    throw e;
  }
  return res.arrayBuffer();
}

/** Ambil audio dengan retry cepat (suara sama) — tidak langsung pindah ke suara lain yang terdengar kaku. */
async function fetchAudio(text, cfg, signal) {
  const key = audioKey(text, cfg);
  if (bytesCache.has(key)) return bytesCache.get(key).slice(0);
  let last;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const ab = await fetchAudioOnce(text, cfg, signal);
      bytesCache.set(key, ab.slice(0));
      while (bytesCache.size > BYTES_MAX) bytesCache.delete(bytesCache.keys().next().value);
      return ab;
    } catch (e) {
      last = e;
      if (e.name === "AbortError" || e.status === 401 || e.status === 402 || e.status === 400) throw e;
      await new Promise((r) => setTimeout(r, 250 * (attempt + 1)));
      if (signal?.aborted) throw e;
    }
  }
  throw last;
}

/** Siapkan audio lebih awal (mis. "hmm" & salam telepon) supaya bisa diputar tanpa jeda. */
export function prefetchSpeech(texts) {
  const cfg = loadVoiceSettings();
  if (cfg.engine === "browser") return Promise.resolve();
  return Promise.allSettled(texts.map((t) => fetchAudio(t, cfg)));
}

/** Pangkas hening panjang di awal/akhir potongan — dengan bantalan cukup agar awal/akhir kata tidak terpotong. */
function trimSilence(ctx, buf, threshold = 0.004) {
  const data = buf.getChannelData(0);
  let s = 0;
  let e = data.length - 1;
  while (s < e && Math.abs(data[s]) < threshold) s++;
  while (e > s && Math.abs(data[e]) < threshold) e--;
  s = Math.max(0, s - Math.floor(buf.sampleRate * 0.06));
  e = Math.min(data.length, e + Math.floor(buf.sampleRate * 0.12));
  if (e - s < buf.sampleRate * 0.1) return buf;
  const out = ctx.createBuffer(buf.numberOfChannels, e - s, buf.sampleRate);
  for (let ch = 0; ch < buf.numberOfChannels; ch++) out.copyToChannel(buf.getChannelData(ch).subarray(s, e), ch);
  return out;
}

const FADE_IN = 0.006;
const FADE_OUT = 0.03;
const gapAfter = (text) => (/[,;:]$/.test(text) ? 0.06 : /[…]$|\.\.\.$/.test(text) ? 0.22 : 0.14); // jeda napas natural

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

/**
 * Antrean suara streaming: teks bisa ditambahkan sedikit demi sedikit (push) sambil jawaban AI masih mengalir.
 * Audio diambil paralel lebih dulu, lalu diputar berurutan di satu timeline Web Audio tanpa jeda patah-patah.
 * Teks yang menumpuk saat audio sebelumnya belum siap digabung jadi satu potongan → intonasi lebih mengalir.
 */
export function createSpeechQueue(id = "x") {
  stopSpeaking();
  const cfg = loadVoiceSettings();
  const sid = session;
  aborter = new AbortController();
  const signal = aborter.signal;
  const items = []; // { text, audio: Promise|null }
  let closed = false;
  let failed = false;
  let wake = null;
  const notify = () => { const w = wake; wake = null; w?.(); };
  const MERGE_MAX = 320;
  const AHEAD = 2;
  let playIdx = 0;
  currentId = id;
  emit();

  const startFetch = () => {
    for (let i = playIdx; i < items.length && i < playIdx + AHEAD; i++) {
      if (!items[i].audio) {
        items[i].audio = fetchAudio(items[i].text, cfg, signal);
        items[i].audio.catch(() => {});
      }
    }
  };

  const push = (text) => {
    const t = (text || "").replace(/\s+/g, " ").trim();
    if (!t || closed || sid !== session) return;
    const last = items[items.length - 1];
    if (last && !last.audio && (last.text + " " + t).length <= MERGE_MAX) last.text = `${last.text} ${t}`;
    else items.push({ text: t, audio: null });
    startFetch();
    notify();
  };
  const close = () => { closed = true; notify(); };

  const lang = () => (/\b(yang|dan|di|ini|itu|untuk|dengan|kamu|saya|tidak|bisa|aku|ada)\b/i.test(items.map((x) => x.text).join(" ")) ? "id" : "en");

  const run = async () => {
    if (cfg.engine === "browser") {
      while (sid === session) {
        if (playIdx < items.length) { await speakBrowser([items[playIdx++].text], sid, cfg, lang()); continue; }
        if (closed) break;
        await new Promise((r) => { wake = r; });
      }
      return;
    }
    const ctx = getCtx();
    if (ctx && ctx.state !== "running") await Promise.race([ctx.resume().catch(() => {}), new Promise((r) => setTimeout(r, 400))]);
    const useWA = ctx && ctx.state === "running";
    let t = 0;
    let lastEnd = Promise.resolve();
    while (sid === session) {
      if (playIdx >= items.length) {
        if (closed) break;
        await new Promise((r) => { wake = r; });
        continue;
      }
      const item = items[playIdx];
      startFetch();
      let ab;
      try {
        ab = await item.audio;
      } catch (e) {
        if (sid !== session || e.name === "AbortError") return;
        failed = true;
        window.dispatchEvent(new CustomEvent("depai:tts-fallback", { detail: e.message }));
        if (!browserTtsSupported()) throw e;
        await lastEnd;
        // suara AI benar-benar tidak tersedia → sisa teks dibacakan suara perangkat (sekali pindah, tidak bolak-balik)
        const rest = () => items.slice(playIdx).map((x) => x.text);
        while (sid === session) {
          const r = rest();
          playIdx = items.length;
          if (r.length) await speakBrowser(r, sid, cfg, lang());
          else if (closed) break;
          else await new Promise((res) => { wake = res; });
        }
        return;
      }
      playIdx++;
      startFetch();
      if (sid !== session) return;
      if (!useWA) { await playBlob(ab, sid); continue; }
      const buf = trimSilence(ctx, await ctx.decodeAudioData(ab));
      if (sid !== session) return;
      const src = ctx.createBufferSource();
      const gain = ctx.createGain();
      src.buffer = buf;
      src.connect(gain).connect(ctx.destination);
      const start = Math.max(t, ctx.currentTime + 0.02);
      const end = start + buf.duration;
      gain.gain.setValueAtTime(0, start);
      gain.gain.linearRampToValueAtTime(1, start + FADE_IN);
      gain.gain.setValueAtTime(1, Math.max(start + FADE_IN, end - FADE_OUT));
      gain.gain.linearRampToValueAtTime(0, end);
      lastEnd = new Promise((resolve) => { src.onended = () => { liveSources = liveSources.filter((x) => x !== src); resolve(); }; });
      liveSources.push(src);
      src.start(start);
      t = end + gapAfter(item.text);
    }
    await lastEnd;
  };

  const done = run().finally(() => finish(sid));
  return { push, close, done, get failed() { return failed; }, get active() { return sid === session; } };
}

/** Bacakan teks dengan suara perempuan. id = penanda pesan (untuk tombol play/stop). */
export async function speak(md, id = "x") {
  const text = speakableText(md);
  if (!text) { stopSpeaking(); return; }
  const q = createSpeechQueue(id);
  // potongan pertama pendek supaya suara cepat mulai; sisanya per beberapa kalimat agar intonasi mengalir & konsisten
  chunks(text, 420, 140).forEach((p) => q.push(p));
  q.close();
  await q.done;
}
