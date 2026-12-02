"""DEPAI Public API v1 — dipakai dari PHP/cURL/aplikasi lain dengan API key AI milik pengguna sendiri.

Base URL: https://depai-v2.vercel.app/api/v1

Dua gaya pemanggilan (hasilnya sama):
  1. Gaya panel (seperti API SMM):  POST /api/v1   field: key, action, ...   (form-urlencoded ATAU JSON)
  2. Gaya REST:                     POST /api/v1/chat, GET /api/v1/providers, POST /api/v1/models, ...

API key boleh dari provider mana pun (OpenAI/ChatGPT, Anthropic/Claude, Google Gemini, DeepSeek,
OpenRouter, Groq, Mistral, xAI). Jenisnya terdeteksi otomatis. Key TIDAK disimpan maupun dicatat di log;
server hanya menyimpan hash SHA-256 untuk memisahkan sesi/ingatan antar-pemilik key.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
from collections import defaultdict, deque
from typing import Any, AsyncIterator

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.core.logging import log
from app.database import db

router = APIRouter(prefix="/api/v1", tags=["public-api"])

API_VERSION = "1.0.0"
PUBLIC_BASE = os.getenv("PUBLIC_API_BASE_URL", "https://depai-v2.vercel.app/api/v1")

# provider: (format, base url, model default, label, contoh awalan key)
PROVIDERS: dict[str, tuple[str, str, str, str, str]] = {
    "openai": ("openai", "https://api.openai.com/v1", "gpt-6-luna", "ChatGPT / OpenAI", "sk-proj-… / sk-…"),
    "anthropic": ("anthropic", "https://api.anthropic.com/v1", "claude-haiku-5-5", "Claude / Anthropic", "sk-ant-…"),
    "gemini": ("gemini", "https://generativelanguage.googleapis.com/v1beta", "gemini-3.8-flash", "Google Gemini", "AIza…"),
    "deepseek": ("openai", "https://api.deepseek.com/v1", "deepseek-chat", "DeepSeek", "sk- + 32 karakter hex"),
    "openrouter": ("openai", "https://openrouter.ai/api/v1", "openrouter/auto", "OpenRouter", "sk-or-…"),
    "groq": ("openai", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile", "Groq", "gsk_…"),
    "mistral": ("openai", "https://api.mistral.ai/v1", "mistral-small-latest", "Mistral", "32 karakter"),
    "xai": ("openai", "https://api.x.ai/v1", "grok-3-mini", "xAI / Grok", "xai-…"),
}
ALIASES = {"chatgpt": "openai", "gpt": "openai", "claude": "anthropic", "google": "gemini", "grok": "xai", "x": "xai"}

DEFAULT_SYSTEM = ("Kamu DEPAI, asisten AI dari DEPAI AI. Pakai bahasa pengguna (default Indonesia santai-sopan). "
                  "Jawab langsung ke inti; obrolan ringan cukup 1-3 kalimat. Kalau diminta kode/detail, beri lengkap & benar. "
                  "Jujur bila tidak yakin.")
ACTIONS = ("chat", "providers", "detect", "models", "check", "memory", "remember", "forget", "memory_clear", "history", "reset", "info")

HISTORY_CHARS = 6000
MAX_MEMORY = 30
RATE_PER_MIN = int(os.getenv("PUBLIC_API_RATE_PER_MIN", "40"))
_hits: dict[str, deque] = defaultdict(deque)


class ApiError(Exception):
    def __init__(self, message: str, code: str = "bad_request", status: int = 400):
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


def _upstream(provider: str) -> str:
    # override hanya untuk test/self-host (env server, bukan input pengguna → aman dari SSRF)
    return os.getenv(f"DEPAI_UPSTREAM_{provider.upper()}") or PROVIDERS[provider][1]


def detect_provider(key: str) -> str | None:
    if key.startswith("sk-ant-"):
        return "anthropic"
    if key.startswith("sk-or-"):
        return "openrouter"
    if key.startswith("AIza"):
        return "gemini"
    if key.startswith("gsk_"):
        return "groq"
    if key.startswith("xai-"):
        return "xai"
    if re.fullmatch(r"sk-[a-f0-9]{32}", key):
        return "deepseek"
    if key.startswith("sk-"):
        return "openai"
    if re.fullmatch(r"[A-Za-z0-9]{32}", key):
        return "mistral"
    return None


def resolve_provider(key: str, provider: str | None) -> str:
    p = (provider or "auto").strip().lower()
    p = ALIASES.get(p, p)
    if p in ("", "auto"):
        d = detect_provider(key)
        if not d:
            raise ApiError("Jenis API key tidak dikenali. Kirim field 'provider' (openai, anthropic, gemini, deepseek, "
                           "openrouter, groq, mistral, xai).", "unknown_provider", 400)
        return d
    if p not in PROVIDERS:
        raise ApiError(f"Provider '{provider}' tidak didukung. Pilihan: {', '.join(PROVIDERS)}.", "unknown_provider", 400)
    return p


# ---------- input ----------

async def _params(request: Request) -> dict[str, Any]:
    """Gabungkan query string + body (JSON atau form) — seperti API panel SMM."""
    # key TIDAK diterima dari query string (agar tidak tercatat di log URL)
    data: dict[str, Any] = {k: v for k, v in request.query_params.items() if k not in ("key", "api_key")}
    if request.method in ("POST", "PUT", "PATCH"):
        ctype = request.headers.get("content-type", "")
        raw = await request.body()
        if len(raw) > 400_000:
            raise ApiError("Body terlalu besar (maks 400 KB).", "too_large", 413)
        if raw:
            if "json" in ctype or raw.lstrip()[:1] in (b"{", b"["):
                try:
                    body = json.loads(raw)
                except ValueError:
                    raise ApiError("Body JSON tidak valid.", "invalid_json", 400)
                if not isinstance(body, dict):
                    raise ApiError("Body JSON harus berupa objek.", "invalid_json", 400)
                data.update(body)
            else:
                form = await request.form()
                for k in form.keys():
                    vals = form.getlist(k)
                    data[k] = vals if k.endswith("[]") or len(vals) > 1 else vals[0]
    # field array gaya PHP: memory[]=a&memory[]=b
    for k in list(data):
        if k.endswith("[]"):
            data[k[:-2]] = data.pop(k) if isinstance(data[k], list) else [data.pop(k)]
    return data


def _api_key(request: Request, p: dict) -> str:
    auth = request.headers.get("authorization", "")
    key = (request.headers.get("x-api-key") or request.headers.get("x-depai-key") or (auth[7:] if auth.lower().startswith("bearer ") else "")
           or p.get("key") or p.get("api_key") or "")
    key = str(key).strip()
    if not key:
        raise ApiError("API key wajib dikirim: field 'key', header 'X-API-Key' / 'X-DEPAI-Key', atau 'Authorization: Bearer <key>'.",
                       "missing_key", 401)
    if len(key) > 300 or not re.fullmatch(r"[\x21-\x7e]+", key):
        raise ApiError("Format API key tidak valid.", "invalid_key", 401)
    return key


def _bool(v: Any) -> bool:
    return v is True or str(v).strip().lower() in ("1", "true", "yes", "on", "ya")


def _num(p: dict, name: str, lo: float, hi: float, default: float, cast=float):
    v = p.get(name)
    if v in (None, ""):
        return default
    try:
        x = cast(v)
    except (TypeError, ValueError):
        raise ApiError(f"Field '{name}' harus angka.", "validation_error", 422)
    if not lo <= x <= hi:
        raise ApiError(f"Field '{name}' harus antara {lo:g} dan {hi:g}.", "validation_error", 422)
    return x


def _session_id(key: str, session: Any) -> str | None:
    if session in (None, ""):
        return None
    s = str(session)
    if not re.fullmatch(r"[A-Za-z0-9_.:@\-]{1,64}", s):
        raise ApiError("Field 'session' hanya boleh huruf, angka, dan _ . : @ - (maks 64).", "validation_error", 422)
    return hashlib.sha256(f"{key}\x00{s}".encode()).hexdigest()


def _rate_limit(request: Request, key: str) -> None:
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    bucket = _hits[hashlib.sha256(f"{ip}|{key}".encode()).hexdigest()[:24]]
    now = time.monotonic()
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= RATE_PER_MIN:
        raise ApiError(f"Terlalu banyak permintaan (maks {RATE_PER_MIN}/menit). Coba lagi sebentar.", "rate_limited", 429)
    bucket.append(now)
    if len(_hits) > 5000:
        _hits.clear()


# ---------- sesi & ingatan (Postgres) ----------

async def _load(sid: str | None) -> tuple[list, list]:
    if not sid:
        return [], []
    row = await db.fetch_one("SELECT history, memory FROM api_sessions WHERE id=%s", sid)
    return (list(row["history"] or []), list(row["memory"] or [])) if row else ([], [])


async def _save(sid: str | None, history: list, memory: list) -> None:
    if not sid:
        return
    await db.execute(
        "INSERT INTO api_sessions (id, history, memory) VALUES (%s, %s, %s) "
        "ON CONFLICT (id) DO UPDATE SET history=EXCLUDED.history, memory=EXCLUDED.memory, updated_at=NOW()",
        sid, db.J(_trim(history)), db.J(memory[-MAX_MEMORY:]))
    if random.random() < 0.02:
        await db.execute("DELETE FROM api_sessions WHERE updated_at < NOW() - INTERVAL '30 days'")


def _trim(history: list) -> list:
    out, total = [], 0
    for m in reversed(history):
        total += len(m.get("content", ""))
        if total > HISTORY_CHARS and len(out) >= 2:
            break
        out.append(m)
    out.reverse()
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def _memory_command(msg: str, memory: list) -> str | None:
    m = re.match(r"^\s*(?:tolong\s+)?(?:ingat(?:lah|kan)?|catat(?:lah)?|remember)(?:\s+(?:bahwa|kalau|ya))?\s*[:,\-]?\s+(.{3,400})$", msg, re.I | re.S)
    if m:
        fact = m.group(1).strip()
        if fact not in memory:
            memory.append(fact)
        return f"Oke, sudah aku ingat: {fact}"
    m = re.match(r"^\s*(?:tolong\s+)?(?:lupakan|lupain|forget)(?:\s+(?:soal|tentang))?\s*[:,\-]?\s+(.{2,200})$", msg, re.I | re.S)
    if m:
        needle = m.group(1).strip().lower()
        before = len(memory)
        memory[:] = [x for x in memory if needle not in x.lower()]
        return "Sudah aku lupakan." if len(memory) < before else "Hmm, aku nggak menemukan ingatan soal itu."
    return None


# ---------- panggilan ke provider ----------

def _friendly(status: int, provider: str, detail: str) -> ApiError:
    label = PROVIDERS[provider][3]
    d = f" ({detail[:200]})" if detail else ""
    low = detail.lower()
    if status in (401, 403) or "api key not valid" in low or "api_key_invalid" in low or "invalid api key" in low:
        return ApiError(f"API key {label} salah, tidak aktif, atau tidak punya akses.{d}", "invalid_key", 401)
    if status == 402:
        return ApiError(f"Saldo/kredit {label} habis. Isi saldo atau pakai key lain.{d}", "insufficient_credit", 402)
    if status == 404:
        return ApiError(f"Model tidak ditemukan di {label}. Cek nama model.{d}", "model_not_found", 404)
    if status == 429:
        return ApiError(f"{label} menolak karena limit/kuota habis. Coba lagi nanti.{d}", "rate_limited", 429)
    if status == 400:
        return ApiError(f"Permintaan ditolak {label}.{d}", "provider_bad_request", 400)
    return ApiError(f"{label} sedang bermasalah (HTTP {status}). Coba lagi.{d}", "provider_error", 502)


def _err_detail(body: bytes) -> str:
    try:
        j = json.loads(body)
    except ValueError:
        return body[:200].decode(errors="replace").strip()
    e = j.get("error", j) if isinstance(j, dict) else j
    if isinstance(e, dict):
        return str(e.get("message") or e.get("status") or "")
    if isinstance(e, list) and e and isinstance(e[0], dict):
        return str(e[0].get("error", {}).get("message", ""))
    return str(e)


def _build(provider: str, key: str, model: str, system: str, messages: list, temperature: float | None, max_tokens: int, stream: bool):
    fmt = PROVIDERS[provider][0]
    base = _upstream(provider).rstrip("/")
    if fmt == "anthropic":
        merged: list[dict] = []
        for m in messages:
            role = "assistant" if m["role"] == "assistant" else "user"
            if merged and merged[-1]["role"] == role:
                merged[-1]["content"] += "\n\n" + m["content"]
            else:
                merged.append({"role": role, "content": m["content"]})
        body = {"model": model, "system": system, "messages": merged, "max_tokens": max_tokens}
        if temperature is not None:
            body["temperature"] = min(temperature, 1.0)
        if stream:
            body["stream"] = True
        return f"{base}/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"}, body
    if fmt == "gemini":
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in messages]
        gen = {"maxOutputTokens": max_tokens}
        if temperature is not None:
            gen["temperature"] = temperature
        body = {"contents": contents, "systemInstruction": {"parts": [{"text": system}]}, "generationConfig": gen}
        url = f"{base}/models/{model}:" + ("streamGenerateContent?alt=sse" if stream else "generateContent")
        return url, {"x-goog-api-key": key}, body
    body = {"model": model, "messages": [{"role": "system", "content": system}] + messages}
    # OpenAI model baru (GPT-5/6) memakai max_completion_tokens & hanya temperature default
    # (model reasoning memakai sebagian budget untuk berpikir → beri ruang agar jawaban tidak kosong)
    if provider == "openai":
        body["max_completion_tokens"] = max(max_tokens, 4096)
    else:
        body["max_tokens"] = max_tokens
    if temperature is not None:
        body["temperature"] = temperature
    if stream:
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
    headers = {"Authorization": f"Bearer {key}"}
    if provider == "openrouter":
        headers.update({"HTTP-Referer": "https://depai-v2.vercel.app", "X-Title": "DEPAI API"})
    return f"{base}/chat/completions", headers, body


def _parse(provider: str, j: dict) -> tuple[str, dict]:
    fmt = PROVIDERS[provider][0]
    if fmt == "anthropic":
        text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
        u = j.get("usage") or {}
        return text, {"prompt_tokens": u.get("input_tokens", 0), "completion_tokens": u.get("output_tokens", 0)}
    if fmt == "gemini":
        cands = j.get("candidates") or []
        parts = (cands[0].get("content") or {}).get("parts", []) if cands else []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        u = j.get("usageMetadata") or {}
        return text, {"prompt_tokens": u.get("promptTokenCount", 0), "completion_tokens": u.get("candidatesTokenCount", 0)}
    ch = (j.get("choices") or [{}])[0]
    u = j.get("usage") or {}
    return (ch.get("message") or {}).get("content") or "", {"prompt_tokens": u.get("prompt_tokens", 0), "completion_tokens": u.get("completion_tokens", 0)}


# Pola pemilihan model otomatis bila model default sudah tidak tersedia (deprecated/retired)
MODEL_PREFS: dict[str, list[str]] = {
    "openai": [r"^gpt-\d+(\.\d+)?-luna$", r"^gpt-\d+(\.\d+)?-mini$", r"^gpt-\d+(\.\d+)?-(terra|sol)$", r"^gpt-\d"],
    "anthropic": [r"^claude-haiku-\d", r"^claude-sonnet-\d", r"^claude-"],
    "gemini": [r"^gemini-\d+(\.\d+)?-flash$", r"^gemini-\d+(\.\d+)?-flash-lite$", r"^gemini-\d+(\.\d+)?-pro$"],
    "deepseek": [r"^deepseek-chat$", r"^deepseek-"],
    "openrouter": [r"^openrouter/auto$", r":free$"],
    "groq": [r"llama-\d.*versatile", r"llama", r"."],
    "mistral": [r"^mistral-small-latest$", r"small", r"latest$"],
    "xai": [r"^grok-\d+(\.\d+)?-mini", r"^grok-\d+(\.\d+)?$", r"^grok-"],
}
_MODEL_CACHE: dict[str, tuple[float, str]] = {}
_SKIP = re.compile(r"(embed|tts|audio|realtime|transcribe|image|vision-preview|moderation|search|dall-e|whisper|guard|preview-\d|-instruct$|codex|computer|live)", re.I)


def _natkey(m: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", m)]


def pick_model(provider: str, models: list[str]) -> str | None:
    usable = [m for m in models if not _SKIP.search(m)]
    for pat in MODEL_PREFS.get(provider, []):
        hits = [m for m in usable if re.search(pat, m)]
        if hits:
            # versi terbaru dulu; hindari snapshot bertanggal bila ada alias
            hits.sort(key=lambda m: (bool(re.search(r"\d{4}-?\d{2}-?\d{2}$", m)), [-x if isinstance(x, int) else x for x in _natkey(m)]))
            return hits[0]
    return None


def _model_gone(status: int, detail: str) -> bool:
    d = detail.lower()
    return status == 404 or (status == 400 and "model" in d and any(w in d for w in (
        "not found", "does not exist", "no longer available", "deprecated", "decommissioned", "invalid model", "not supported", "unknown model", "retired")))


async def _auto_model(provider: str, key: str) -> str | None:
    hit = _MODEL_CACHE.get(provider)
    if hit and time.monotonic() - hit[0] < 6 * 3600:
        return hit[1]
    try:
        m = pick_model(provider, await list_models(provider, key))
    except ApiError:
        return None
    if m:
        _MODEL_CACHE[provider] = (time.monotonic(), m)
    return m


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(120, connect=15))


async def _post_once(provider, key, model, system, messages, temperature, max_tokens):
    url, headers, body = _build(provider, key, model, system, messages, temperature, max_tokens, False)
    try:
        async with _client() as c:
            r = await c.post(url, headers=headers, json=body)
    except httpx.HTTPError as e:
        raise ApiError(f"Gagal terhubung ke {PROVIDERS[provider][3]}: {type(e).__name__}", "provider_unreachable", 502)
    return r


async def call_provider(provider, key, model, system, messages, temperature, max_tokens, auto_model=False) -> tuple[str, dict, str]:
    """Panggil provider. Bila model default sudah tidak tersedia, pilih model terbaru otomatis.
    Bila model menolak 'temperature', ulangi tanpa temperature."""
    r = await _post_once(provider, key, model, system, messages, temperature, max_tokens)
    if r.status_code == 400 and temperature is not None and "temperature" in _err_detail(r.content).lower():
        temperature = None
        r = await _post_once(provider, key, model, system, messages, None, max_tokens)
    if r.status_code >= 400 and auto_model and _model_gone(r.status_code, _err_detail(r.content)):
        alt = await _auto_model(provider, key)
        if alt and alt != model:
            model = alt
            r = await _post_once(provider, key, model, system, messages, temperature, max_tokens)
    if r.status_code >= 400:
        raise _friendly(r.status_code, provider, _err_detail(r.content))
    try:
        j = r.json()
    except ValueError:
        raise ApiError("Jawaban provider bukan JSON.", "provider_error", 502)
    text, usage = _parse(provider, j)
    if not text.strip():
        raise ApiError("Model tidak mengembalikan jawaban (mungkin terfilter atau max_tokens terlalu kecil).", "empty_response", 502)
    return text, usage, model


class _Retry(Exception):
    def __init__(self, status: int, detail: str):
        self.status, self.detail = status, detail


async def stream_provider(provider, key, model, system, messages, temperature, max_tokens, auto_model=False, state=None) -> AsyncIterator[tuple[str, dict | None]]:
    """Streaming dengan percobaan ulang yang sama seperti call_provider (sebelum ada teks terkirim)."""
    state = state if state is not None else {}
    state["model"] = model
    for attempt in range(3):
        try:
            async for item in _stream_once(provider, key, state["model"], system, messages, temperature, max_tokens):
                yield item
            return
        except _Retry as e:
            if e.status == 400 and temperature is not None and "temperature" in e.detail.lower() and attempt < 2:
                temperature = None
                continue
            if auto_model and attempt < 2 and _model_gone(e.status, e.detail):
                alt = await _auto_model(provider, key)
                if alt and alt != state["model"]:
                    state["model"] = alt
                    auto_model = False
                    continue
            raise _friendly(e.status, provider, e.detail)


async def _stream_once(provider, key, model, system, messages, temperature, max_tokens) -> AsyncIterator[tuple[str, dict | None]]:
    url, headers, body = _build(provider, key, model, system, messages, temperature, max_tokens, True)
    fmt = PROVIDERS[provider][0]
    usage: dict = {"prompt_tokens": 0, "completion_tokens": 0}
    try:
        async with _client() as c, c.stream("POST", url, headers=headers, json=body) as r:
            if r.status_code >= 400:
                raise _Retry(r.status_code, _err_detail(await r.aread()))
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if not data or data == "[DONE]":
                    continue
                try:
                    j = json.loads(data)
                except ValueError:
                    continue
                piece = ""
                if fmt == "anthropic":
                    if j.get("type") == "content_block_delta":
                        piece = (j.get("delta") or {}).get("text", "")
                    elif j.get("type") == "message_start":
                        usage["prompt_tokens"] = ((j.get("message") or {}).get("usage") or {}).get("input_tokens", 0)
                    elif j.get("type") == "message_delta":
                        usage["completion_tokens"] = (j.get("usage") or {}).get("output_tokens", 0)
                elif fmt == "gemini":
                    t, u = _parse(provider, j)
                    piece = t
                    if u["prompt_tokens"] or u["completion_tokens"]:
                        usage = u
                else:
                    ch = (j.get("choices") or [{}])[0] if j.get("choices") else {}
                    piece = (ch.get("delta") or {}).get("content") or ""
                    if j.get("usage"):
                        usage = {"prompt_tokens": j["usage"].get("prompt_tokens", 0), "completion_tokens": j["usage"].get("completion_tokens", 0)}
                if piece:
                    yield piece, None
    except httpx.HTTPError as e:
        raise ApiError(f"Koneksi ke {PROVIDERS[provider][3]} terputus: {type(e).__name__}", "provider_unreachable", 502)
    yield "", usage


async def list_models(provider: str, key: str) -> list[str]:
    fmt = PROVIDERS[provider][0]
    base = _upstream(provider).rstrip("/")
    if fmt == "anthropic":
        url, headers = f"{base}/models?limit=100", {"x-api-key": key, "anthropic-version": "2023-06-01"}
    elif fmt == "gemini":
        url, headers = f"{base}/models?pageSize=200", {"x-goog-api-key": key}
    else:
        url, headers = f"{base}/models", {"Authorization": f"Bearer {key}"}
    try:
        async with _client() as c:
            r = await c.get(url, headers=headers)
    except httpx.HTTPError as e:
        raise ApiError(f"Gagal terhubung ke {PROVIDERS[provider][3]}: {type(e).__name__}", "provider_unreachable", 502)
    if r.status_code >= 400:
        raise _friendly(r.status_code, provider, _err_detail(r.content))
    j = r.json()
    if fmt == "gemini":
        return sorted(m["name"].removeprefix("models/") for m in j.get("models", [])
                      if "generateContent" in m.get("supportedGenerationMethods", ["generateContent"]))
    return sorted(m.get("id", "") for m in j.get("data", []) if m.get("id"))


# ---------- aksi ----------

def _messages_from(p: dict) -> tuple[str | None, list | None]:
    msg = p.get("message", p.get("prompt", p.get("text")))
    msgs = p.get("messages")
    if isinstance(msgs, str) and msgs.strip():
        try:
            msgs = json.loads(msgs)
        except ValueError:
            raise ApiError("Field 'messages' harus array JSON [{role, content}].", "validation_error", 422)
    if msgs is not None:
        if not isinstance(msgs, list) or not msgs or len(msgs) > 60:
            raise ApiError("Field 'messages' harus array berisi 1-60 pesan.", "validation_error", 422)
        clean = []
        for m in msgs:
            if not isinstance(m, dict) or m.get("role") not in ("user", "assistant", "system") or not isinstance(m.get("content"), str):
                raise ApiError("Setiap pesan wajib {role: user|assistant|system, content: string}.", "validation_error", 422)
            clean.append({"role": m["role"], "content": m["content"][:40000]})
        return None, clean
    if msg is None or not str(msg).strip():
        raise ApiError("Field 'message' wajib diisi.", "validation_error", 422)
    msg = str(msg)
    if len(msg) > 40000:
        raise ApiError("Pesan terlalu panjang (maks 40.000 karakter).", "validation_error", 422)
    return msg.strip(), None


def _memory_list(p: dict) -> list[str]:
    mem = p.get("memory")
    if mem in (None, ""):
        return []
    if isinstance(mem, str):
        try:
            mem = json.loads(mem) if mem.strip().startswith("[") else [mem]
        except ValueError:
            mem = [mem]
    if not isinstance(mem, list):
        raise ApiError("Field 'memory' harus array teks.", "validation_error", 422)
    return [str(x)[:400] for x in mem[:MAX_MEMORY] if str(x).strip()]


async def do_chat(request: Request, p: dict):
    key = _api_key(request, p)
    provider = resolve_provider(key, p.get("provider"))
    auto_model = not p.get("model")
    model = str(p.get("model") or PROVIDERS[provider][2]).strip()
    if not re.fullmatch(r"[\w.\-/:@]{1,120}", model):
        raise ApiError("Nama model tidak valid.", "validation_error", 422)
    temperature = None if p.get("temperature") in (None, "") else _num(p, "temperature", 0, 2, 0.7)
    max_tokens = _num(p, "max_tokens", 1, 8192, 1024, int)
    system = str(p.get("system") or DEFAULT_SYSTEM)[:8000]
    stream = _bool(p.get("stream"))
    msg, msgs = _messages_from(p)
    sid = _session_id(key, p.get("session"))
    history, memory = await _load(sid)
    for fact in _memory_list(p):
        if fact not in memory:
            memory.append(fact)
    _rate_limit(request, key)

    base = {"ok": True, "provider": provider, "provider_name": PROVIDERS[provider][3], "model": model,
            "session": p.get("session") or None}
    if msg is not None:
        cmd = _memory_command(msg, memory)
        if cmd is not None:
            await _save(sid, history, memory)
            out = {**base, "reply": cmd, "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, "memory": memory}
            if stream:
                return _sse_single(out)
            return out
        convo = history + [{"role": "user", "content": msg}]
    else:
        sys_extra = [m["content"] for m in msgs if m["role"] == "system"]
        if sys_extra:
            system = "\n".join(sys_extra)[:8000]
        convo = [m for m in msgs if m["role"] != "system"]
        if not convo or convo[-1]["role"] != "user":
            raise ApiError("Pesan terakhir di 'messages' harus dari role 'user'.", "validation_error", 422)
    if memory:
        system += "\nINGATAN tentang pengguna (pakai bila relevan):\n" + "\n".join(f"- {m}" for m in memory)

    if not stream:
        t0 = time.monotonic()
        reply, usage, model = await call_provider(provider, key, model, system, convo, temperature, max_tokens, auto_model)
        base["model"] = model
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        if msg is not None:
            await _save(sid, convo + [{"role": "assistant", "content": reply}], memory)
        return {**base, "reply": reply, "usage": usage, "memory": memory, "time_ms": int((time.monotonic() - t0) * 1000)}

    async def gen():
        full = []
        state: dict = {}
        try:
            yield _ev({"type": "start", **base})
            async for piece, usage in stream_provider(provider, key, model, system, convo, temperature, max_tokens, auto_model, state):
                if usage is None:
                    full.append(piece)
                    yield _ev({"type": "delta", "delta": piece})
                else:
                    reply = "".join(full)
                    base["model"] = state.get("model", model)
                    usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
                    if msg is not None and reply:
                        await _save(sid, convo + [{"role": "assistant", "content": reply}], memory)
                    yield _ev({"type": "done", **base, "reply": reply, "usage": usage, "memory": memory})
        except ApiError as e:
            yield _ev({"type": "error", "ok": False, "error": {"code": e.code, "message": e.message, "status": e.status}})
        except Exception:
            log.exception("public api stream error")
            yield _ev({"type": "error", "ok": False, "error": {"code": "internal_error", "message": "Terjadi kesalahan internal."}})
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _ev(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def _sse_single(out: dict) -> StreamingResponse:
    async def gen():
        yield _ev({"type": "start", **{k: out[k] for k in ("ok", "provider", "provider_name", "model", "session")}})
        yield _ev({"type": "delta", "delta": out["reply"]})
        yield _ev({"type": "done", **out})
        yield "data: [DONE]\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


def providers_info() -> dict:
    return {"ok": True, "providers": [
        {"id": pid, "name": v[3], "format": v[0], "default_model": v[2], "key_prefix": v[4]} for pid, v in PROVIDERS.items()
    ], "aliases": ALIASES}


async def run_action(request: Request, p: dict):
    action = str(p.get("action") or ("chat" if any(k in p for k in ("message", "messages", "prompt")) else "info")).lower()
    if action not in ACTIONS:
        raise ApiError(f"Action '{action}' tidak dikenal. Pilihan: {', '.join(ACTIONS)}.", "unknown_action", 400)
    if action == "info":
        return info()
    if action == "providers":
        return providers_info()
    if action == "chat":
        return await do_chat(request, p)
    key = _api_key(request, p)
    if action == "detect":
        d = detect_provider(key)
        return {"ok": True, "provider": d, "provider_name": PROVIDERS[d][3] if d else None,
                "default_model": PROVIDERS[d][2] if d else None, "detected": bool(d)}
    provider = resolve_provider(key, p.get("provider"))
    if action in ("models", "check"):
        _rate_limit(request, key)
        models = await list_models(provider, key)
        if action == "check":
            return {"ok": True, "valid": True, "provider": provider, "provider_name": PROVIDERS[provider][3],
                    "default_model": PROVIDERS[provider][2], "models_count": len(models)}
        return {"ok": True, "provider": provider, "models": models, "count": len(models)}
    sid = _session_id(key, p.get("session") or "default")
    history, memory = await _load(sid)
    if action == "memory":
        return {"ok": True, "session": p.get("session") or "default", "memory": memory}
    if action == "history":
        return {"ok": True, "session": p.get("session") or "default", "history": history}
    if action == "remember":
        facts = _memory_list({"memory": p.get("memory") or p.get("text") or p.get("message")})
        if not facts:
            raise ApiError("Kirim field 'text' berisi hal yang mau diingat.", "validation_error", 422)
        for f in facts:
            if f not in memory:
                memory.append(f)
        await _save(sid, history, memory)
        return {"ok": True, "memory": memory[-MAX_MEMORY:]}
    if action == "forget":
        needle = str(p.get("text") or p.get("message") or "").strip().lower()
        if not needle:
            raise ApiError("Kirim field 'text' berisi kata kunci ingatan yang mau dihapus.", "validation_error", 422)
        before = len(memory)
        memory = [m for m in memory if needle not in m.lower()]
        await _save(sid, history, memory)
        return {"ok": True, "removed": before - len(memory), "memory": memory}
    if action == "memory_clear":
        await _save(sid, history, [])
        return {"ok": True, "memory": []}
    # reset: hapus riwayat (ingatan tetap)
    await _save(sid, [], memory)
    return {"ok": True, "history": [], "memory": memory}


def info() -> dict:
    return {
        "ok": True, "name": "DEPAI API", "version": API_VERSION, "base_url": PUBLIC_BASE,
        "auth": "Kirim API key AI milikmu (ChatGPT, Claude, Gemini, DeepSeek, OpenRouter, Groq, Mistral, xAI) lewat field 'key', header 'X-API-Key', atau 'Authorization: Bearer'.",
        "actions": list(ACTIONS),
        "endpoints": {
            "POST /api/v1": "gaya panel: key + action (chat, providers, detect, models, check, memory, remember, forget, memory_clear, history, reset)",
            "POST /api/v1/chat": "chat (message, session, provider, model, system, temperature, max_tokens, stream, memory[])",
            "GET /api/v1/providers": "daftar provider & model default",
            "POST /api/v1/detect": "deteksi jenis API key",
            "POST /api/v1/check": "uji API key ke provider",
            "POST /api/v1/models": "daftar model dari provider",
            "POST /api/v1/memory": "lihat ingatan sesi",
            "POST /api/v1/reset": "hapus riwayat percakapan sesi",
        },
        "docs": "https://depai-v2.vercel.app/docs?s=php",
    }


def _resp(request: Request, fn):
    async def run():
        try:
            out = await fn()
        except ApiError as e:
            return JSONResponse({"ok": False, "error": {"code": e.code, "message": e.message, "status": e.status}}, status_code=e.status)
        if isinstance(out, StreamingResponse):
            return out
        return JSONResponse(out, headers={"Cache-Control": "no-store"})
    return run()


@router.api_route("", methods=["GET", "POST"])
async def panel(request: Request):
    """Gaya panel (seperti API SMM): field key + action. Terima form-urlencoded atau JSON."""
    async def fn():
        return await run_action(request, await _params(request))
    return await _resp(request, fn)


@router.get("/providers")
async def providers_route():
    return providers_info()


@router.api_route("/{action}", methods=["GET", "POST"])
async def rest(action: str, request: Request):
    """Gaya REST: /api/v1/chat, /api/v1/detect, /api/v1/models, /api/v1/check, /api/v1/memory, /api/v1/reset, ..."""
    async def fn():
        p = await _params(request)
        if action not in ACTIONS:
            raise ApiError(f"Endpoint '/api/v1/{action}' tidak ada. Pilihan: {', '.join(ACTIONS)}.", "not_found", 404)
        if action == "chat" and request.method != "POST":
            raise ApiError("Gunakan metode POST untuk /api/v1/chat.", "method_not_allowed", 405)
        p["action"] = action
        return await run_action(request, p)
    return await _resp(request, fn)
