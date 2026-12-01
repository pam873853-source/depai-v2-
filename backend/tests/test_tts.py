"""Tes suara AI natural (OpenRouter TTS di-mock)."""
import asyncio
import json

import httpx
import pytest

from app.api import tts_api
from app.core.errors import ProviderError

WAV = b"RIFF" + b"\0" * 40


def _patch(monkeypatch, handler):
    real = httpx.AsyncClient
    monkeypatch.setattr(tts_api.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))

    async def key(_uid):
        return "sk-test"
    monkeypatch.setattr(tts_api.openrouter, "get_user_key", key)
    tts_api._CACHE.clear()


def test_tts_female_voice_wav(monkeypatch):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        assert str(req.url).endswith("/audio/speech")
        assert req.headers["authorization"] == "Bearer sk-test"
        return httpx.Response(200, content=WAV, headers={"content-type": "audio/wav"})
    _patch(monkeypatch, handler)
    r = asyncio.run(tts_api.speak(tts_api.TTSIn(text="Halo  semua", voice="Hacker"), user={"id": 1}))
    assert r.body == WAV and r.media_type == "audio/wav"
    b = seen[0]
    assert b["voice"] == "Leda" and b["voice"] in tts_api.FEMALE_VOICES  # suara tak dikenal → default cewek
    assert b["response_format"] == "wav" and b["input"] == "Halo semua" and "natural" in b["instructions"]
    asyncio.run(tts_api.speak(tts_api.TTSIn(text="Halo semua", voice="Leda"), user={"id": 1}))
    assert len(seen) == 1  # dari cache


def test_tts_fallback_model_then_error(monkeypatch):
    calls = []

    def handler(req):
        calls.append(json.loads(req.content)["model"])
        return httpx.Response(404, json={"error": {"message": "no endpoints"}})
    _patch(monkeypatch, handler)
    with pytest.raises(ProviderError):
        asyncio.run(tts_api.speak(tts_api.TTSIn(text="tes"), user={"id": 1}))
    assert len(calls) == len(tts_api.MODELS) >= 2


def test_tts_no_credit_stops(monkeypatch):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(402, json={"error": {"message": "Insufficient credits"}})
    _patch(monkeypatch, handler)
    with pytest.raises(Exception):
        asyncio.run(tts_api.speak(tts_api.TTSIn(text="tes"), user={"id": 1}))
    assert calls == [1]
