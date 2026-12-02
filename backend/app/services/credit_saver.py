"""Penghemat kredit OpenRouter DEPAI.

Saat CREDIT_SAVER aktif (default):
1. Base model profil DEPAI otomatis memakai model GRATIS (``:free``) yang mendukung tools bila tersedia,
   lalu model berbayar termurah — kecuali pengguna memilih base model sendiri di Settings.
2. Bila OpenRouter menolak karena kredit habis (402), rate limit, atau model sedang tidak tersedia,
   DEPAI otomatis pindah ke model gratis/termurah berikutnya, jadi chat tetap jalan walau kredit 0.
3. Bila kredit tinggal sedikit ("can only afford N tokens"), max_tokens otomatis diturunkan lalu dicoba ulang.
4. Batas token output, langkah agent, dan riwayat chat diperketat.
"""
from __future__ import annotations

import fnmatch
import re
from typing import AsyncIterator

from app.core.config import settings
from app.core.errors import ProviderError
from app.core.logging import log

# urutan model gratis yang disukai (model chat umum berkualitas baik + mendukung tools)
FREE_PATTERNS = (
    "deepseek/deepseek-chat*:free", "deepseek/deepseek-v3*:free", "google/gemma-4-31b*:free", "nvidia/nemotron-3-ultra*:free",
    "qwen/qwen3*:free", "google/gemini-*:free", "meta-llama/llama-4*:free", "openai/gpt-oss*:free", "z-ai/*:free",
    "moonshotai/*:free", "baidu/ernie-*:free", "nvidia/nemotron-3.5-super*:free", "google/gemma-4*:free",
    "mistralai/*:free", "deepseek/*:free", "meta-llama/*:free", "qwen/*:free", "nvidia/nemotron*:free", "google/gemma*:free",
)
# model khusus (bukan chat umum) — mis. "scaledown/toolcall" hanya bisa membalas tool call → error di chat biasa
BLOCK_PATTERNS = ("*toolcall*", "*tool-call*", "*tool_call*", "*function*", "*xlam*", "*guard*", "*embed*", "*rerank*",
                  "*moderat*", "*classif*", "*-tts*", "*seed-tts*", "*whisper*", "*transcri*", "*router*", "*:batch*")
_SIZE = re.compile(r"(\d+(?:\.\d+)?)b\b", re.I)


def blocked(model_id: str) -> bool:
    return any(fnmatch.fnmatch(model_id.lower(), p) for p in BLOCK_PATTERNS)


def _size_b(model_id: str) -> float:
    """Perkiraan ukuran model (miliar parameter) dari namanya; tidak diketahui = dianggap sedang."""
    sizes = [float(x) for x in _SIZE.findall(model_id)]
    return max(sizes) if sizes else 30.0


FALLBACK_CODES = {"insufficient_credits", "rate_limit", "model_unavailable", "provider_down", "provider_error", "forbidden",
                  "bad_request"}  # bad_request: model menolak format permintaan → coba model lain
MAX_CHAIN = 4


def enabled() -> bool:
    return settings.credit_saver


def _usable(m: dict, need_tools: bool) -> bool:
    mid = m.get("id", "")
    if blocked(mid):
        return False
    if "text" not in ((m.get("architecture") or {}).get("output_modalities") or ["text"]):
        return False
    return not need_tools or "tools" in (m.get("supported_parameters") or [])


def _price(m: dict) -> float:
    p = m.get("pricing") or {}
    try:
        # output biasanya jauh lebih mahal & jawaban chat didominasi output → bobot 3x
        return float(p.get("prompt") or 0) + 3 * float(p.get("completion") or 0)
    except (TypeError, ValueError):
        return 1e9


def is_free(model_id: str) -> bool:
    return model_id.endswith(":free")


def free_models(models: list[dict], need_tools: bool = True) -> list[str]:
    usable = [m for m in models if _usable(m, need_tools) and m.get("id", "").endswith(":free")]
    out: list[str] = []
    for pat in FREE_PATTERNS:
        for m in usable:
            if fnmatch.fnmatch(m["id"], pat) and m["id"] not in out:
                out.append(m["id"])
    # model gratis lain yang belum dikenal: yang besar dulu, model mini (< 7B) paling akhir
    rest = sorted((m for m in usable if m["id"] not in out), key=lambda m: -_size_b(m["id"]))
    return out + [m["id"] for m in rest if _size_b(m["id"]) >= 7] + [m["id"] for m in rest if _size_b(m["id"]) < 7]


def cheapest_paid(models: list[dict], patterns: tuple[str, ...], need_tools: bool = True) -> list[str]:
    usable = [m for m in models if _usable(m, need_tools) and not m.get("id", "").endswith(":free")]
    match = [m for m in usable if any(fnmatch.fnmatch(m["id"], p) for p in patterns)] or usable
    return [m["id"] for m in sorted(match, key=_price)]


def primary(profile, models: list[dict]) -> str | None:
    """Base model hemat untuk profil DEPAI (dipakai bila pengguna belum memilih base model sendiri)."""
    if settings.credit_saver_prefer_free:
        free = free_models(models)
        if free:
            return free[0]
    paid = cheapest_paid(models, profile.candidates)
    return paid[0] if paid else None


def chain(model_id: str, models: list[dict], profile=None, need_tools: bool = False) -> list[str]:
    """Urutan model yang dicoba: model terpilih → model gratis → model berbayar termurah."""
    ids = [model_id]
    if not enabled():
        return ids
    pats = profile.candidates if profile else ("*",)
    for mid in free_models(models, need_tools) + cheapest_paid(models, pats, need_tools)[:2]:
        if mid not in ids:
            ids.append(mid)
        if len(ids) >= MAX_CHAIN:
            break
    return ids


def output_cap(model_key: str, mot: int) -> int:
    if not enabled():
        return mot
    cap = settings.credit_saver_max_output_v20 if model_key == "depai-v2.0" else settings.credit_saver_max_output_v2
    return max(256, min(mot, cap))


_AFFORD = re.compile(r"afford\s+(\d+)", re.I)


def affordable_tokens(err: ProviderError) -> int | None:
    m = _AFFORD.search(getattr(err, "raw", "") or "") or _AFFORD.search(err.message or "")
    return int(m.group(1)) if m else None


def _attempts(payload: dict, models_chain: list[str]):
    for i, mid in enumerate(models_chain):
        p = {**payload, "model": mid}
        if i > 0:
            p.pop("reasoning", None)  # model cadangan belum tentu mendukung reasoning
        yield i, mid, p


def _shrink(p: dict, err: ProviderError) -> dict | None:
    n = affordable_tokens(err)
    if err.code == "insufficient_credits" and n and n >= 200 and n - 40 < int(p.get("max_tokens") or 10 ** 9):
        return {**p, "max_tokens": n - 40}
    return None


async def stream(openrouter, api_key: str, payload: dict, models_chain: list[str]) -> AsyncIterator[dict]:
    """Seperti openrouter.chat_stream, tetapi otomatis pindah model bila kredit habis / model gagal.

    Saat pindah model, chunk khusus ``{"_depai_model": id, "_reason": code}`` di-yield lebih dulu.
    """
    last: ProviderError | None = None
    for i, mid, p in _attempts(payload, models_chain):
        if i > 0:
            yield {"_depai_model": mid, "_reason": last.code if last else ""}
        for _try in range(2):
            started = False
            try:
                async for ch in openrouter.chat_stream(api_key, p):
                    started = True
                    yield ch
                return
            except ProviderError as exc:
                if started:
                    raise
                last = exc
                smaller = _shrink(p, exc)
                if smaller and _try == 0:
                    log.info("credit_saver: max_tokens %s → %s (%s)", p.get("max_tokens"), smaller["max_tokens"], mid)
                    p = smaller
                    continue
                if exc.code not in FALLBACK_CODES or not enabled():
                    raise
                log.info("credit_saver: %s gagal (%s), coba model berikutnya", mid, exc.code)
                break
    if last:
        raise last


async def chat(openrouter, api_key: str, payload: dict, models_chain: list[str]) -> dict:
    """Seperti openrouter.chat (non-stream) dengan fallback model yang sama."""
    last: ProviderError | None = None
    for _i, mid, p in _attempts(payload, models_chain):
        for _try in range(2):
            try:
                return await openrouter.chat(api_key, p)
            except ProviderError as exc:
                last = exc
                smaller = _shrink(p, exc)
                if smaller and _try == 0:
                    p = smaller
                    continue
                if exc.code not in FALLBACK_CODES or not enabled():
                    raise
                break
    raise last  # type: ignore[misc]
