"""Klien OpenRouter: validasi key, daftar model, kredit, chat (stream & non-stream)."""
from __future__ import annotations

import json
import time
from typing import Any, AsyncIterator

import httpx

from app.core.config import settings
from app.core.errors import DepaiError, ProviderError
from app.core.logging import log
from app.database import db
from app.security.crypto import decrypt_secret

_MODELS_CACHE: dict[str, Any] = {"at": 0.0, "data": []}
MODELS_TTL = 600


def _headers(api_key: str) -> dict:
    return {
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": settings.openrouter_app_url,
        "X-Title": "DEPAI AI",
        "Content-Type": "application/json",
    }


def friendly_error(status: int, body: str) -> ProviderError:
    try:
        msg = json.loads(body).get("error", {}).get("message", "")
    except (ValueError, AttributeError):
        msg = ""
    log.warning("OpenRouter error %s: %s", status, body[:500])
    mapping = {
        400: ("bad_request", f"Permintaan ditolak oleh model: {msg or 'parameter tidak valid'}", False),
        401: ("invalid_api_key", "API key OpenRouter tidak valid atau sudah dicabut. Perbarui di Settings.", False),
        402: ("insufficient_credits", "Kredit OpenRouter tidak cukup. Tambah kredit atau pilih model gratis/lebih murah.", False),
        403: ("forbidden", f"Akses ditolak oleh provider (moderasi/izin). {msg}".strip(), False),
        404: ("model_unavailable", f"Model tidak tersedia di OpenRouter. {msg}".strip(), False),
        408: ("timeout", "Permintaan ke model timeout. Coba lagi.", True),
        413: ("token_limit", "Pesan/konteks terlalu panjang untuk model ini. Kurangi lampiran atau mulai chat baru.", False),
        429: ("rate_limit", "Batas rate limit tercapai. Tunggu sebentar lalu coba lagi.", True),
        502: ("provider_down", "Provider model sedang bermasalah. Coba lagi atau ganti model.", True),
        503: ("provider_down", "Tidak ada provider yang tersedia untuk model ini saat ini. Coba lagi atau ganti model.", True),
    }
    code, text, retry = mapping.get(status, ("provider_error", f"Error dari OpenRouter ({status}). {msg}".strip(), status >= 500))
    if status == 400 and ("context" in msg.lower() or "token" in msg.lower()):
        code, text = "token_limit", f"Konteks melebihi batas token model. {msg}"
    err = ProviderError(text, code=code, retryable=retry)
    err.raw = msg  # pesan asli provider (mis. "can only afford N tokens") untuk penghemat kredit
    return err


async def get_user_key(user_id) -> str:
    row = await db.fetch_one("SELECT encrypted_key FROM api_configurations WHERE user_id=%s AND provider='openrouter'", user_id)
    if row:
        return decrypt_secret(row["encrypted_key"])
    if settings.openrouter_server_key:
        return settings.openrouter_server_key
    raise DepaiError("OpenRouter API key belum diatur. Buka Settings → API Configuration.", code="missing_api_key")


async def validate_key(api_key: str) -> dict:
    async with httpx.AsyncClient(timeout=20) as c:
        try:
            r = await c.get(f"{settings.openrouter_base_url}/key", headers=_headers(api_key))
        except httpx.HTTPError as exc:
            raise ProviderError(f"Tidak dapat terhubung ke OpenRouter: {exc.__class__.__name__}", code="network_error", retryable=True)
    if r.status_code != 200:
        raise friendly_error(r.status_code, r.text)
    return r.json().get("data", {})


async def get_credits(api_key: str) -> dict | None:
    async with httpx.AsyncClient(timeout=20) as c:
        try:
            r = await c.get(f"{settings.openrouter_base_url}/credits", headers=_headers(api_key))
        except httpx.HTTPError:
            return None
    if r.status_code != 200:
        return None
    return r.json().get("data")


async def _get_json(api_key: str, path: str, params: dict | None = None, timeout: float = 15) -> tuple[int, Any]:
    """GET mentah ke OpenRouter; kembalikan (status_code, json|None). Tidak raise untuk status HTTP."""
    async with httpx.AsyncClient(timeout=timeout) as c:
        try:
            r = await c.get(f"{settings.openrouter_base_url}{path}", headers=_headers(api_key), params=params)
        except httpx.HTTPError:
            return 0, None
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, None


async def get_key_info(api_key: str) -> dict | None:
    """GET /key: usage (total/harian/mingguan/bulanan), limit, sisa limit, kuota model gratis, BYOK."""
    code, data = await _get_json(api_key, "/key")
    return (data or {}).get("data") if code == 200 else None


async def get_activity(api_key: str, date: str | None = None) -> tuple[int, Any]:
    """GET /activity: aktivitas harian per model endpoint (30 hari) — butuh provisioning/management key."""
    return await _get_json(api_key, "/activity", {"date": date} if date else None, timeout=25)


async def get_generation(api_key: str, gen_id: str) -> dict | None:
    """GET /generation?id=…: statistik persis satu permintaan (biaya, token native, provider, latensi)."""
    code, data = await _get_json(api_key, "/generation", {"id": gen_id}, timeout=10)
    return (data or {}).get("data") if code == 200 else None


async def list_models(force: bool = False) -> list[dict]:
    if not force and _MODELS_CACHE["data"] and time.time() - _MODELS_CACHE["at"] < MODELS_TTL:
        return _MODELS_CACHE["data"]
    async with httpx.AsyncClient(timeout=30) as c:
        try:
            r = await c.get(f"{settings.openrouter_base_url}/models")
        except httpx.HTTPError as exc:
            if _MODELS_CACHE["data"]:
                return _MODELS_CACHE["data"]
            raise ProviderError(f"Gagal mengambil daftar model: {exc.__class__.__name__}", code="network_error", retryable=True)
    if r.status_code != 200:
        raise friendly_error(r.status_code, r.text)
    data = r.json().get("data", [])
    _MODELS_CACHE.update(at=time.time(), data=data)
    return data


async def get_model(model_id: str) -> dict | None:
    for m in await list_models():
        if m.get("id") == model_id:
            return m
    return None


def supports(model: dict | None, param: str) -> bool:
    return bool(model) and param in (model.get("supported_parameters") or [])


def accepts_images(model: dict | None) -> bool:
    return bool(model) and "image" in ((model.get("architecture") or {}).get("input_modalities") or [])


async def chat(api_key: str, payload: dict) -> dict:
    payload = {**payload, "stream": False, "usage": {"include": True}}
    async with httpx.AsyncClient(timeout=settings.openrouter_timeout) as c:
        try:
            r = await c.post(f"{settings.openrouter_base_url}/chat/completions", headers=_headers(api_key), json=payload)
        except httpx.TimeoutException:
            raise ProviderError("Model terlalu lama merespons (timeout).", code="timeout", retryable=True)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Koneksi ke OpenRouter gagal: {exc.__class__.__name__}", code="network_error", retryable=True)
    if r.status_code != 200:
        raise friendly_error(r.status_code, r.text)
    data = r.json()
    if "error" in data:
        raise friendly_error(int(data["error"].get("code") or 502), json.dumps(data))
    return data


async def chat_stream(api_key: str, payload: dict) -> AsyncIterator[dict]:
    """Yield chunk SSE OpenRouter (format OpenAI) sebagai dict."""
    payload = {**payload, "stream": True, "usage": {"include": True}}
    timeout = httpx.Timeout(settings.openrouter_timeout, connect=20)
    async with httpx.AsyncClient(timeout=timeout) as c:
        try:
            async with c.stream("POST", f"{settings.openrouter_base_url}/chat/completions",
                                headers=_headers(api_key), json=payload) as r:
                if r.status_code != 200:
                    body = (await r.aread()).decode(errors="replace")
                    raise friendly_error(r.status_code, body)
                async for line in r.aiter_lines():
                    if not line or line.startswith(":"):
                        continue  # komentar keep-alive OpenRouter
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if "error" in chunk:
                        err = chunk["error"]
                        raise friendly_error(int(err.get("code") or 502) if str(err.get("code", "")).isdigit() else 502, json.dumps(chunk))
                    yield chunk
        except httpx.TimeoutException:
            raise ProviderError("Streaming terputus karena timeout.", code="timeout", retryable=True)
        except httpx.RemoteProtocolError:
            raise ProviderError("Streaming terputus oleh server provider.", code="stream_interrupted", retryable=True)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Koneksi streaming gagal: {exc.__class__.__name__}", code="network_error", retryable=True)
