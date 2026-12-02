"""Tes suara AI natural (OpenRouter TTS di-mock)."""
import asyncio
import json

import httpx
import pytest

from app.api import tts_api
from app.core.errors import ProviderError

WAV = b"RIFF" + b"\0" * 40
MP3 = b"ID3" + b"\0" * 40


def _patch(monkeypatch, handler):
    real = httpx.AsyncClient
    monkeypatch.setattr(tts_api.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))

    async def key(_uid):
        return "sk-test"
    monkeypatch.setattr(tts_api.openrouter, "get_user_key", key)
    monkeypatch.setattr(tts_api, "_HTTP", None)
    tts_api._CACHE.clear()


def test_tts_default_is_seed_dola_voice(monkeypatch):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        assert str(req.url).endswith("/audio/speech")
        assert req.headers["authorization"] == "Bearer sk-test"
        return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    _patch(monkeypatch, handler)
    r = asyncio.run(tts_api.speak(tts_api.TTSIn(text="Halo  semua", voice="Hacker"), user={"id": 1}))
    assert r.body == MP3 and r.media_type == "audio/mpeg"
    b = seen[0]
    assert b["model"] == tts_api.SEED_MODEL and b["voice"] == tts_api.DEFAULT_VOICE in tts_api.SEED_VOICES
    assert b["response_format"] == "mp3" and b["input"] == "Halo semua" and "natural" in b["instructions"]
    assert "speed" not in b
    asyncio.run(tts_api.speak(tts_api.TTSIn(text="Halo semua", voice=None), user={"id": 1}))
    assert len(seen) == 1  # dari cache
    asyncio.run(tts_api.speak(tts_api.TTSIn(text="Halo semua", speed=1.2), user={"id": 1}))
    assert seen[-1]["speed"] == 1.2


def test_tts_seed_falls_back_to_gemini(monkeypatch):
    seen = []

    def handler(req):
        b = json.loads(req.content)
        seen.append(b)
        if b["model"] == tts_api.SEED_MODEL:
            return httpx.Response(503, json={"error": {"message": "down"}})
        return httpx.Response(200, content=WAV, headers={"content-type": "audio/wav"})
    _patch(monkeypatch, handler)
    r = asyncio.run(tts_api.speak(tts_api.TTSIn(text="tes"), user={"id": 1}))
    n = 1 + tts_api.SEED_RETRIES  # suara Seed yang sama dicoba ulang dulu → suara konsisten
    assert [b["model"] for b in seen[:n]] == [tts_api.SEED_MODEL] * n
    assert len({b["voice"] for b in seen[:n]}) == 1
    assert r.media_type == "audio/wav" and seen[n]["voice"] in tts_api.GEMINI_VOICES and seen[n]["response_format"] == "wav"


def test_tts_seed_retry_keeps_same_voice(monkeypatch):
    seen = []

    def handler(req):
        b = json.loads(req.content)
        seen.append(b)
        if len(seen) == 1:
            return httpx.Response(503, json={"error": {"message": "sibuk"}})
        return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    _patch(monkeypatch, handler)
    r = asyncio.run(tts_api.speak(tts_api.TTSIn(text="tes ulang"), user={"id": 1}))
    assert r.media_type == "audio/mpeg" and len(seen) == 2
    assert seen[0]["voice"] == seen[1]["voice"] and seen[1]["model"] == tts_api.SEED_MODEL


def test_tts_gemini_voice_still_supported(monkeypatch):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, content=WAV, headers={"content-type": "audio/wav"})
    _patch(monkeypatch, handler)
    asyncio.run(tts_api.speak(tts_api.TTSIn(text="tes", voice="Leda"), user={"id": 1}))
    assert seen[0]["voice"] == "Leda" and seen[0]["model"].startswith("google/")


def test_tts_fallback_model_then_error(monkeypatch):
    calls = []

    def handler(req):
        calls.append(json.loads(req.content)["model"])
        return httpx.Response(404, json={"error": {"message": "no endpoints"}})
    _patch(monkeypatch, handler)
    with pytest.raises(ProviderError):
        asyncio.run(tts_api.speak(tts_api.TTSIn(text="tes"), user={"id": 1}))
    # 404 dari Seed → tidak diulang, langsung ke cadangan Gemini
    assert calls.count(tts_api.SEED_MODEL) == 1 and len(calls) == len(tts_api.MODELS) + 1 >= 3


def test_tts_no_credit_stops(monkeypatch):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(402, json={"error": {"message": "Insufficient credits"}})
    _patch(monkeypatch, handler)
    with pytest.raises(Exception):
        asyncio.run(tts_api.speak(tts_api.TTSIn(text="tes"), user={"id": 1}))
    assert calls == [1]
