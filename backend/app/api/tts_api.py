"""Suara pembacaan natural (AI TTS) lewat OpenRouter Text-to-Speech API.

POST /api/tts {text, voice?, speed?} → audio (mp3/wav), suara cewek natural.

Mesin utama : ByteDance Seed-TTS 3.0 (mesin suara yang sama dengan asisten Dola / Doubao) —
              suara cewek muda Indonesia yang smooth, hangat, dan tidak kaku.
Cadangan    : Gemini TTS (suara lama: Leda, Despina, dst.) bila Seed gagal / tidak tersedia.
Memakai API key OpenRouter milik user (atau key server). Hanya untuk Chat Mode di frontend.
"""
from __future__ import annotations

import hashlib
import os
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
    "multi_female_bv161dialogue_v3_uranus_bigtts": "Sylvia — muda, santai seperti ngobrol",
    "multi_female_f20_v3_uranus_bigtts": "Chloe — enerjik & ceria",
    "multi_female_phulia_v3_uranus_bigtts": "Phulia — riang & ekspresif",
    "multi_female_keziaoktaviana_v3_uranus_bigtts": "Kezia — suara cewek Indonesia",
    "multi_female_yet_v3_uranus_bigtts": "Ayu — suara cewek Indonesia",
    "multi_female_sita_v3_uranus_bigtts": "Citra — suara cewek Indonesia",
    "multi_female_rahayu_v3_uranus_bigtts": "Dewi — suara cewek Indonesia",
}
SEED_INSTRUCTIONS = os.getenv("TTS_SEED_INSTRUCTIONS", (
    "Ngobrol santai seperti cewek muda yang ramah dan hangat sedang bicara dengan teman dekat. "
    "Intonasi mengalir natural dan ekspresif, tersenyum dalam suara, tempo sedang, tidak kaku dan tidak seperti membaca."))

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
FEMALE_VOICES = {**SEED_VOICES, **GEMINI_VOICES}  # semua suara yang diizinkan (semuanya perempuan)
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
_CACHE_MAX = 200
SEED_RETRIES = 2  # percobaan ulang suara Seed yang SAMA sebelum pindah ke Gemini (agar suara tidak berganti-ganti)
_HTTP: httpx.AsyncClient | None = None


def _client() -> httpx.AsyncClient:
    """Satu koneksi HTTP yang dipakai ulang (keep-alive) → tanpa handshake TLS tiap kalimat, suara lebih cepat keluar."""
    global _HTTP
    if _HTTP is None or _HTTP.is_closed:
        _HTTP = httpx.AsyncClient(timeout=httpx.Timeout(45, connect=10),
                                  limits=httpx.Limits(max_keepalive_connections=20, keepalive_expiry=60))
    return _HTTP


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    voice: str | None = Field(default=None, max_length=80)
    speed: float | None = Field(default=None, ge=0.5, le=2.0)


def _attempts(voice: str, speed: float) -> list[dict]:
    """Urutan percobaan (model, suara, format). Seed dulu untuk suara Seed, Gemini dulu untuk suara Gemini."""
    seed = {"model": SEED_MODEL, "voice": voice if voice in SEED_VOICES else DEFAULT_VOICE if DEFAULT_VOICE in SEED_VOICES
            else "multi_female_cesna_v3_uranus_bigtts", "response_format": "mp3", "instructions": SEED_INSTRUCTIONS}
    if abs(speed - 1.0) > 0.01:
        seed["speed"] = round(speed, 2)
    gem_voice = voice if voice in GEMINI_VOICES else GEMINI_FALLBACK_VOICE
    gem = [{"model": m, "voice": gem_voice, "response_format": "wav", "instructions": INSTRUCTIONS} for m in MODELS]
    if voice in GEMINI_VOICES:
        return gem + [seed]
    # Seed dicoba ulang dengan suara yang sama dulu → karakter suara konsisten; Gemini hanya cadangan terakhir.
    return [seed] * (1 + SEED_RETRIES) + gem


@router.get("/voices")
async def voices():
    return {"default": DEFAULT_VOICE, "voices": [
        *({"id": k, "label": v, "engine": "seed"} for k, v in SEED_VOICES.items()),
        *({"id": k, "label": v, "engine": "gemini"} for k, v in GEMINI_VOICES.items())]}


def _remember(key: str, data: bytes, mtype: str) -> Response:
    _CACHE[key] = (data, mtype)
    while len(_CACHE) > _CACHE_MAX:
        _CACHE.popitem(last=False)
    return Response(data, media_type=mtype, headers={"Cache-Control": "private, max-age=86400"})


@router.post("")
async def speak(body: TTSIn, user=CurrentUser):
    voice = body.voice if body.voice in FEMALE_VOICES else DEFAULT_VOICE
    speed = float(body.speed or 1.0)
    text = " ".join(body.text.split())
    key = hashlib.sha256(f"{voice}|{speed:.2f}|{text}".encode()).hexdigest()
    if key in _CACHE:
        _CACHE.move_to_end(key)
        data, mtype = _CACHE[key]
        return Response(data, media_type=mtype, headers={"Cache-Control": "private, max-age=86400"})
    api_key = await openrouter.get_user_key(user["id"])
    last: ProviderError | None = None
    c = _client()
    skip_seed = False
    for attempt in _attempts(voice, speed):
        if skip_seed and attempt["model"] == SEED_MODEL:
            continue
        payload = {**attempt, "input": text}
        try:
            r = await c.post(f"{settings.openrouter_base_url}/audio/speech", headers=openrouter._headers(api_key), json=payload)
        except httpx.HTTPError as exc:
            last = ProviderError(f"Koneksi TTS gagal: {exc.__class__.__name__}", code="network_error", retryable=True)
            continue
        ctype = r.headers.get("content-type", "")
        if r.status_code == 200 and ctype.startswith("audio/") and r.content:
            mtype = ctype.split(";")[0] or ("audio/mpeg" if attempt["response_format"] == "mp3" else "audio/wav")
            return _remember(key, r.content, mtype)
        last = openrouter.friendly_error(r.status_code if r.status_code != 200 else 502, r.text[:2000])
        if r.status_code in (401, 402):
            break  # key/kredit bermasalah: model lain juga akan gagal
        if attempt["model"] == SEED_MODEL and r.status_code in (400, 404):
            skip_seed = True  # Seed memang tidak tersedia → tidak perlu diulang
    raise last or ProviderError("Suara AI tidak tersedia saat ini.", code="tts_unavailable", retryable=True)
