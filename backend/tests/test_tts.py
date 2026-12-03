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
    # suara Cesna dicoba ulang dulu (suara sama), baru pindah ke cadangan
    assert seen[0]["model"] == seen[1]["model"] == tts_api.SEED_MODEL and seen[0]["voice"] == seen[1]["voice"]
    assert r.media_type == "audio/wav" and seen[2]["voice"] in tts_api.GEMINI_VOICES and seen[2]["response_format"] == "wav"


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
    assert len(calls) == len(tts_api.MODELS) + 1 >= 3


def test_tts_no_credit_stops(monkeypatch):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(402, json={"error": {"message": "Insufficient credits"}})
    _patch(monkeypatch, handler)
    with pytest.raises(Exception):
        asyncio.run(tts_api.speak(tts_api.TTSIn(text="tes"), user={"id": 1}))
    assert calls == [1]


def test_tts_call_style_uses_casual_instructions(monkeypatch):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    _patch(monkeypatch, handler)
    sylvia = "multi_female_bv161dialogue_v3_uranus_bigtts"
    asyncio.run(tts_api.speak(tts_api.TTSIn(text="Hai", voice=sylvia, style="call"), user={"id": 1}))
    assert seen[0]["voice"] == sylvia and seen[0]["instructions"] == tts_api.CALL_INSTRUCTIONS
    assert "customer service" in tts_api.CALL_INSTRUCTIONS
    asyncio.run(tts_api.speak(tts_api.TTSIn(text="Hai", voice=sylvia), user={"id": 1}))
    assert len(seen) == 2 and seen[1]["instructions"] == tts_api.SEED_INSTRUCTIONS  # cache dipisah per gaya
    for v in ("multi_female_cesnaoc_v3_uranus_bigtts", "multi_female_cesnaft_v3_uranus_bigtts", "multi_female_emohindunlia_v3_uranus_bigtts"):
        assert v in tts_api.SEED_VOICES


def test_tts_clone_elevenlabs_and_fallback(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "el-test")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "vid123")
    seen = []
    fail = {"on": False}

    def handler(req):
        if "elevenlabs" in str(req.url):
            seen.append(("el", str(req.url), json.loads(req.content), req.headers["xi-api-key"]))
            if fail["on"]:
                return httpx.Response(429, json={"detail": "quota"})
            return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
        seen.append(("or", json.loads(req.content)))
        return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    _patch(monkeypatch, handler)
    v = asyncio.run(tts_api.voices())
    assert v["clone"]["id"] == tts_api.CLONE_ID
    r = asyncio.run(tts_api.speak(tts_api.TTSIn(text="Hai kamu", voice=tts_api.CLONE_ID, style="call"), user={"id": 1}))
    assert r.body == MP3
    kind, url, body, key = seen[0]
    assert "/text-to-speech/vid123" in url and key == "el-test" and body["text"] == "Hai kamu"
    assert body["voice_settings"]["stability"] < 0.5
    fail["on"] = True
    asyncio.run(tts_api.speak(tts_api.TTSIn(text="Lagi", voice=tts_api.CLONE_ID, style="call"), user={"id": 1}))
    assert seen[-1][0] == "or" and seen[-1][1]["voice"] == tts_api.CLONE_FALLBACK


def test_tts_clone_hidden_without_config(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    assert asyncio.run(tts_api.voices())["clone"] is None


def test_tts_clone_default_voice_id(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "el-test")
    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    assert tts_api.eleven_voice() == "Wqclo0zByd49jo8dSPFk" and tts_api.clone_ready()
