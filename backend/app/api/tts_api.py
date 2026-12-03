"""Suara pembacaan natural (AI TTS) lewat OpenRouter Text-to-Speech API.

POST /api/tts {text, voice?, speed?} → audio (mp3/wav), suara cewek natural.

Mesin utama : ByteDance Seed-TTS 3.0 (mesin suara yang sama dengan asisten Dola / Doubao) —
              suara cewek muda Indonesia yang smooth, hangat, dan tidak kaku.
Cadangan    : Gemini TTS (suara lama: Leda, Despina, dst.) bila Seed gagal / tidak tersedia.
Memakai API key OpenRouter milik user (atau key server). Hanya untuk Chat Mode di frontend.

Suara kloning berizin (opsional): ElevenLabs. Aktif bila ELEVENLABS_API_KEY di-set (voice ID default Wqclo0zByd49jo8dSPFk, bisa ditimpa ELEVENLABS_VOICE_ID)
(voice ID hasil Instant Voice Clone dari rekaman milik sendiri / orang yang sudah memberi izin).
ID suara di aplikasi: "eleven_sylvi" — dipakai default untuk telepon Sylvi, cadangan otomatis ke Seed-TTS Sylvia.
"""
from __future__ import annotations

import hashlib
import os
from typing import Literal
from collections import OrderedDict

import httpx
from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.errors import ProviderError
from app.services import openrouter

router = APIRouter(prefix="/api/tts", tags=["tts"])

# ---- Seed-TTS 3.0 (gaya suara Dola AI). ID diverifikasi dari daftar supported_voices OpenRouter.
SEED_MODEL = os.getenv("TTS_SEED_MODEL", "bytedance-seed/seed-tts-3-0")
SEED_VOICES = {
    "multi_female_cesna_v3_uranus_bigtts": "Cesna — hangat, lembut & ramah (disarankan)",
    "multi_female_vv_xi_v3_uranus_bigtts": "Vivi — suara khas asisten Dola/Doubao, muda & ceria",
    "multi_female_bv164_v3_uranus_bigtts": "Crew — natural & hidup",
    "multi_female_bv161dialogue_v3_uranus_bigtts": "Sylvia — cewek muda, santai seperti ngobrol sehari-hari",
    "multi_female_cesnaoc_v3_uranus_bigtts": "Oca — cewek muda Indonesia, ringan & akrab",
    "multi_female_cesnaft_v3_uranus_bigtts": "Nia — cewek muda Indonesia, lembut & santai",
    "multi_female_emohindunlia_v3_uranus_bigtts": "Lia — cewek Indonesia, ekspresif & penuh rasa",
    "multi_female_csputrisyahfitri_v3_uranus_bigtts": "Putri — cewek Indonesia, ramah",
    "multi_female_f20_v3_uranus_bigtts": "Chloe — enerjik & ceria",
    "multi_female_phulia_v3_uranus_bigtts": "Phulia — riang & ekspresif",
    "multi_female_keziaoktaviana_v3_uranus_bigtts": "Kezia — suara cewek Indonesia",
    "multi_female_yet_v3_uranus_bigtts": "Ayu — suara cewek Indonesia",
    "multi_female_sita_v3_uranus_bigtts": "Citra — suara cewek Indonesia",
    "multi_female_rahayu_v3_uranus_bigtts": "Dewi — suara cewek Indonesia",
}
SEED_INSTRUCTIONS = os.getenv("TTS_SEED_INSTRUCTIONS", (
    "Ngobrol santai seperti cewek muda yang ramah dan hangat sedang menelepon teman dekat. "
    "Suara lembut dan halus, intonasi mengalir natural naik-turun, kalimat disambung mulus tanpa jeda kaku, "
    "tersenyum dalam suara, tempo sedang dan santai, tidak datar, tidak kaku, dan tidak seperti membaca teks."))

# Telepon: arahan singkat berbahasa Inggris (paling dipatuhi Seed-TTS 3.0) — gaya ngobrol cewek muda, bukan CS/pembaca.
CALL_INSTRUCTIONS = os.getenv("TTS_CALL_INSTRUCTIONS", (
    "Casual phone chat with a close friend. A young Indonesian woman in her early twenties talking naturally in "
    "everyday spoken Indonesian: relaxed, warm, smiling, light and soft, flowing intonation with natural little pauses "
    "and breaths. Sound spontaneous and genuinely engaged, never formal, never like a customer service agent, "
    "an announcer, or someone reading a script."))

# ---- ElevenLabs (suara kloning berizin)
CLONE_ID = "eleven_sylvi"
ELEVEN_BASE = os.getenv("ELEVENLABS_BASE_URL", "https://api.elevenlabs.io/v1")
ELEVEN_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2")
CLONE_NAME = os.getenv("ELEVENLABS_VOICE_NAME", "Sylvi")
DEFAULT_ELEVEN_VOICE = "Wqclo0zByd49jo8dSPFk"  # suara Sylvi (ElevenLabs) — bisa ditimpa ELEVENLABS_VOICE_ID
CLONE_FALLBACK = "multi_female_bv161dialogue_v3_uranus_bigtts"  # Seed-TTS Sylvia


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def eleven_key() -> str:
    return os.getenv("ELEVENLABS_API_KEY", "").strip()


def eleven_voice() -> str:
    return os.getenv("ELEVENLABS_VOICE_ID", "").strip() or DEFAULT_ELEVEN_VOICE


def clone_ready() -> bool:
    return bool(eleven_key() and eleven_voice())


def eleven_settings(style: str | None) -> dict:
    """Stabilitas agak rendah = intonasi lebih hidup & manusiawi (gaya ngobrol), similarity tinggi = mirip aslinya."""
    call = style == "call"
    return {"stability": _f("ELEVENLABS_STABILITY", 0.38 if call else 0.5),
            "similarity_boost": _f("ELEVENLABS_SIMILARITY", 0.85),
            "style": _f("ELEVENLABS_STYLE", 0.35 if call else 0.2),
            "use_speaker_boost": True}


# ---- Gemini TTS (cadangan & pilihan suara lama)
GEMINI_VOICES = {
    "Leda": "Muda & ceria",
    "Zephyr": "Cerah & jelas",
    "Aoede": "Santai & natural",
    "Laomedeia": "Riang & semangat",
    "Despina": "Halus & lembut",
    "Sulafat": "Hangat",
    "Achernar": "Lembut",
    "Vindemiatrix": "Kalem",
    "Kore": "Tegas & profesional",
    "Callirrhoe": "Santai",
    "Erinome": "Jernih",
    "Autonoe": "Cerah",
}
FEMALE_VOICES = {**SEED_VOICES, **GEMINI_VOICES, CLONE_ID: "Suara kloning berizin (ElevenLabs)"}  # semua suara yang diizinkan (semuanya perempuan)
DEFAULT_VOICE = os.getenv("TTS_VOICE", "multi_female_cesna_v3_uranus_bigtts")
if DEFAULT_VOICE not in FEMALE_VOICES:
    DEFAULT_VOICE = "multi_female_cesna_v3_uranus_bigtts"
GEMINI_FALLBACK_VOICE = "Despina"
MODELS = [m for m in (os.getenv("TTS_MODEL", ""), "google/gemini-3.8-flash-tts", "google/gemini-2.5-flash-tts") if m]
INSTRUCTIONS = os.getenv("TTS_INSTRUCTIONS", (
    "Bicara seperti cewek muda Indonesia (sekitar 20-an) yang ramah, manis, dan hangat, sedang mengobrol santai "
    "dengan teman: alur bicara mengalir mulus (smooth), intonasi naik-turun natural dan ekspresif, terdengar tersenyum, "
    "tempo sedang, jeda napas wajar di tanda baca. Jangan datar, jangan kaku, jangan seperti robot atau membaca teks. "
    "Jika teks berbahasa Inggris, bacakan dengan aksen natural."))
_CACHE: "OrderedDict[str, tuple[bytes, str]]" = OrderedDict()
_CACHE_MAX = 60


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    voice: str | None = Field(default=None, max_length=80)
    speed: float | None = Field(default=None, ge=0.5, le=2.0)
    style: Literal["chat", "call"] | None = None  # "call" = gaya ngobrol telepon


def _attempts(voice: str, speed: float, style: str | None = None) -> list[dict]:
    """Urutan percobaan (model, suara, format). Seed dulu untuk suara Seed, Gemini dulu untuk suara Gemini."""
    seed = {"model": SEED_MODEL, "voice": voice if voice in SEED_VOICES else DEFAULT_VOICE if DEFAULT_VOICE in SEED_VOICES
            else "multi_female_cesna_v3_uranus_bigtts", "response_format": "mp3",
            "instructions": CALL_INSTRUCTIONS if style == "call" else SEED_INSTRUCTIONS}
    if abs(speed - 1.0) > 0.01:
        seed["speed"] = round(speed, 2)
    gem_voice = voice if voice in GEMINI_VOICES else GEMINI_FALLBACK_VOICE
    gem = [{"model": m, "voice": gem_voice, "response_format": "wav", "instructions": INSTRUCTIONS} for m in MODELS]
    # Seed dicoba 2x dengan suara yang SAMA dulu — supaya suara tidak tiba-tiba berganti ke suara cadangan
    return gem + [seed] if voice in GEMINI_VOICES else [seed, {**seed, "_retry": True}] + gem


@router.get("/voices")
async def voices():
    clone = {"id": CLONE_ID, "name": CLONE_NAME, "engine": "elevenlabs"} if clone_ready() else None
    return {"default": DEFAULT_VOICE, "clone": clone, "voices": [
        *([{"id": CLONE_ID, "label": f"{CLONE_NAME} — suara kloning natural", "engine": "elevenlabs"}] if clone else []),
        *({"id": k, "label": v, "engine": "seed"} for k, v in SEED_VOICES.items()),
        *({"id": k, "label": v, "engine": "gemini"} for k, v in GEMINI_VOICES.items())]}


@router.post("")
async def speak(body: TTSIn, user=CurrentUser):
    voice = body.voice if body.voice in FEMALE_VOICES else DEFAULT_VOICE
    speed = float(body.speed or 1.0)
    text = " ".join(body.text.split())
    key = hashlib.sha256(f"{voice}|{speed:.2f}|{body.style}|{text}".encode()).hexdigest()
    if key in _CACHE:
        _CACHE.move_to_end(key)
        data, mtype = _CACHE[key]
        return Response(data, media_type=mtype, headers={"Cache-Control": "private, max-age=86400"})
    if voice == CLONE_ID:
        if clone_ready():
            try:
                data = await _eleven(text, speed, body.style)
                _CACHE[key] = (data, "audio/mpeg")
                while len(_CACHE) > _CACHE_MAX:
                    _CACHE.popitem(last=False)
                return Response(data, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=86400"})
            except ProviderError:
                pass  # ElevenLabs gagal/kuota habis → cadangan Seed-TTS Sylvia
        voice = CLONE_FALLBACK
        key = hashlib.sha256(f"{voice}|{speed:.2f}|{body.style}|{text}".encode()).hexdigest()
    api_key = await openrouter.get_user_key(user["id"])
    last: ProviderError | None = None
    async with httpx.AsyncClient(timeout=httpx.Timeout(90, connect=15)) as c:
        last_status = 0
        for attempt in _attempts(voice, speed, body.style):
            if attempt.pop("_retry", False) and last_status in (400, 404, 422):
                continue  # model/suara memang tidak tersedia → tidak perlu diulang
            payload = {**attempt, "input": text}
            try:
                r = await c.post(f"{settings.openrouter_base_url}/audio/speech", headers=openrouter._headers(api_key), json=payload)
            except httpx.HTTPError as exc:
                last = ProviderError(f"Koneksi TTS gagal: {exc.__class__.__name__}", code="network_error", retryable=True)
                continue
            ctype = r.headers.get("content-type", "")
            if r.status_code == 200 and ctype.startswith("audio/") and r.content:
                mtype = ctype.split(";")[0] or ("audio/mpeg" if attempt["response_format"] == "mp3" else "audio/wav")
                _CACHE[key] = (r.content, mtype)
                while len(_CACHE) > _CACHE_MAX:
                    _CACHE.popitem(last=False)
                return Response(r.content, media_type=mtype, headers={"Cache-Control": "private, max-age=86400"})
            last_status = r.status_code
            last = openrouter.friendly_error(r.status_code if r.status_code != 200 else 502, r.text[:2000])
            if r.status_code in (401, 402):
                break  # key/kredit bermasalah: model lain juga akan gagal
    raise last or ProviderError("Suara AI tidak tersedia saat ini.", code="tts_unavailable", retryable=True)


async def _eleven(text: str, speed: float, style: str | None) -> bytes:
    settings_ = eleven_settings(style)
    if abs(speed - 1.0) > 0.01:
        settings_["speed"] = max(0.7, min(1.2, round(speed, 2)))  # batas speed ElevenLabs
    payload = {"text": text, "model_id": ELEVEN_MODEL, "voice_settings": settings_}
    if ELEVEN_MODEL != "eleven_multilingual_v2":
        payload["language_code"] = "id"  # multilingual_v2 tidak menerima language_code
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60, connect=15)) as c:
            r = await c.post(f"{ELEVEN_BASE}/text-to-speech/{eleven_voice()}", params={"output_format": "mp3_44100_128"},
                             headers={"xi-api-key": eleven_key(), "accept": "audio/mpeg"}, json=payload)
    except httpx.HTTPError as exc:
        raise ProviderError(f"Koneksi ElevenLabs gagal: {exc.__class__.__name__}", code="network_error", retryable=True)
    if r.status_code == 200 and r.headers.get("content-type", "").startswith("audio/") and r.content:
        return r.content
    raise ProviderError(f"ElevenLabs error {r.status_code}", code="tts_unavailable", retryable=True)
