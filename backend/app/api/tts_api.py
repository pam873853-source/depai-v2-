"""Suara pembacaan natural (AI TTS) lewat OpenRouter Text-to-Speech API.

POST /api/tts {text, voice?} → audio/wav (Gemini TTS, suara perempuan natural).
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

# Suara perempuan Gemini TTS (nama → karakter suara)
FEMALE_VOICES = {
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
DEFAULT_VOICE = os.getenv("TTS_VOICE", "Leda")
MODELS = [m for m in (os.getenv("TTS_MODEL", ""), "google/gemini-3.8-flash-lite-tts", "google/gemini-2.5-flash-tts") if m]
INSTRUCTIONS = os.getenv("TTS_INSTRUCTIONS", (
    "Bacakan seperti perempuan muda Indonesia yang ramah sedang mengobrol santai: suara jernih dan hangat, "
    "intonasi natural dan ekspresif (tidak datar, tidak kaku, tidak seperti robot), tempo sedang, "
    "pengucapan jelas, jeda wajar di tanda baca. Jika teks berbahasa Inggris, bacakan dengan aksen natural."))
_CACHE: "OrderedDict[str, bytes]" = OrderedDict()
_CACHE_MAX = 40


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=2500)
    voice: str | None = Field(default=None, max_length=40)


@router.get("/voices")
async def voices():
    return {"default": DEFAULT_VOICE, "voices": [{"id": k, "label": v} for k, v in FEMALE_VOICES.items()]}


@router.post("")
async def speak(body: TTSIn, user=CurrentUser):
    voice = body.voice if body.voice in FEMALE_VOICES else DEFAULT_VOICE
    text = " ".join(body.text.split())
    key = hashlib.sha256(f"{voice}|{text}".encode()).hexdigest()
    if key in _CACHE:
        _CACHE.move_to_end(key)
        return Response(_CACHE[key], media_type="audio/wav", headers={"Cache-Control": "private, max-age=86400"})
    api_key = await openrouter.get_user_key(user["id"])
    last: ProviderError | None = None
    async with httpx.AsyncClient(timeout=httpx.Timeout(90, connect=15)) as c:
        for model in MODELS:
            payload = {"model": model, "input": text, "voice": voice, "response_format": "wav", "instructions": INSTRUCTIONS}
            try:
                r = await c.post(f"{settings.openrouter_base_url}/audio/speech", headers=openrouter._headers(api_key), json=payload)
            except httpx.HTTPError as exc:
                last = ProviderError(f"Koneksi TTS gagal: {exc.__class__.__name__}", code="network_error", retryable=True)
                continue
            ctype = r.headers.get("content-type", "")
            if r.status_code == 200 and ctype.startswith("audio/") and r.content:
                _CACHE[key] = r.content
                while len(_CACHE) > _CACHE_MAX:
                    _CACHE.popitem(last=False)
                return Response(r.content, media_type=ctype.split(";")[0] or "audio/wav",
                                headers={"Cache-Control": "private, max-age=86400"})
            last = openrouter.friendly_error(r.status_code if r.status_code != 200 else 502, r.text[:2000])
            if r.status_code in (401, 402):
                break  # key/kredit bermasalah: model lain juga akan gagal
    raise last or ProviderError("Suara AI tidak tersedia saat ini.", code="tts_unavailable", retryable=True)
