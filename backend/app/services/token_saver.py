"""Penghemat token DEPAI V2.

Semua strategi di sini mengurangi jumlah token yang dikirim ke OpenRouter tanpa mengubah alur chat:

1. Prompt caching   — system prompt (dan pesan user terakhir untuk Claude) diberi `cache_control` sehingga
                       token yang sama tidak ditagih penuh berulang kali (Anthropic & Gemini via OpenRouter;
                       OpenAI/DeepSeek/Grok sudah caching otomatis selama awal prompt tetap sama).
2. Riwayat ramping   — pesan lama yang sangat panjang (mis. dump kode) dipotong; hanya beberapa pesan terakhir
                       yang dikirim utuh. Jatah token riwayat dibatasi (CHAT_HISTORY_MAX_TOKENS).
3. Kompaksi agent    — di Computer Mode, hasil tool & argumen tool (mis. isi file_writer) dari langkah-langkah
                       lama dipadatkan, jadi setiap langkah baru tidak mengirim ulang seluruh output lama.
4. Model hemat       — ringkasan percakapan memakai model murah (bukan model utama yang mahal).
5. Reasoning hemat   — effort reasoning dibatasi untuk model yang mendukungnya.

Semua bisa diatur lewat environment variable (lihat app/core/config.py & .env.example).
"""
from __future__ import annotations

import json
import re
from typing import Any

from app.core.config import settings

MARK = "…[dipadatkan untuk hemat token]"


def est_tokens(text: str) -> int:
    return int(len(text or "") / 3.5) + 4


# ------------------------------------------------------------------ 1. prompt caching
def _needs_explicit_cache(model_id: str) -> bool:
    return (model_id or "").startswith(("anthropic/", "google/"))


def _as_parts(content: Any) -> list[dict] | None:
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else None
    if isinstance(content, list):
        return [dict(p) for p in content]
    return None


def _mark_last_text(parts: list[dict]) -> bool:
    for p in reversed(parts):
        if p.get("type") == "text" and p.get("text"):
            p["cache_control"] = {"type": "ephemeral"}
            return True
    return False


def apply_prompt_cache(messages: list[dict], model_id: str) -> list[dict]:
    """Kembalikan salinan `messages` dengan breakpoint cache_control (tidak mengubah list asli)."""
    if not settings.prompt_cache or not _needs_explicit_cache(model_id) or not messages:
        return messages
    out = list(messages)
    targets: list[int] = []
    if out[0].get("role") == "system":
        targets.append(0)
    # Claude mendukung beberapa breakpoint: cache juga prefix sampai pesan user terakhir.
    if model_id.startswith("anthropic/"):
        for i in range(len(out) - 1, 0, -1):
            if out[i].get("role") == "user":
                targets.append(i)
                break
    for i in targets:
        parts = _as_parts(out[i].get("content"))
        if parts and _mark_last_text(parts):
            out[i] = {**out[i], "content": parts}
    return out


# ------------------------------------------------------------------ 2. riwayat chat ramping
def _shorten(text: str, limit: int) -> str:
    if not text or len(text) <= limit or MARK in text:
        return text
    head = int(limit * 0.7)
    tail = max(0, limit - head)
    return f"{text[:head]}\n{MARK} ({len(text) - limit} karakter dihapus)\n{text[-tail:] if tail else ''}"


def slim_history(history: list[dict]) -> list[dict]:
    """Pesan lama yang panjang dipotong; `history_keep_full` pesan terakhir tetap utuh."""
    limit, keep = settings.history_msg_chars, settings.history_keep_full
    if settings.credit_saver and settings.credit_saver_msg_chars > 0:
        limit = min(limit, settings.credit_saver_msg_chars) if limit > 0 else settings.credit_saver_msg_chars
        keep = min(keep, settings.credit_saver_keep_full)
    if limit <= 0:
        return history
    cut = max(0, len(history) - keep)
    return [{**h, "content": _shorten(h.get("content") or "", limit)} if i < cut else h for i, h in enumerate(history)]


def history_budget(budget_tokens: int) -> int:
    cap = settings.chat_history_max_tokens
    if settings.credit_saver:
        cap = min(cap, settings.credit_saver_history_tokens)
    return min(budget_tokens, cap) if cap > 0 else budget_tokens


def should_summarize(dropped: list[dict]) -> bool:
    """Ringkas secara berkelompok, bukan di setiap pesan (tiap ringkasan = 1 panggilan LLM tambahan)."""
    if not dropped:
        return False
    need = settings.summary_min_tokens
    if settings.credit_saver:  # riwayat dipangkas lebih ketat → ringkas lebih sering agar ingatan tetap utuh
        need = min(need, settings.credit_saver_summary_tokens)
    return sum(est_tokens(r.get("content") or "") for r in dropped) >= need or len(dropped) >= 6


# ------------------------------------------------------------------ 3. kompaksi loop agent
def _compact_args(raw: str, limit: int) -> str:
    if not raw or len(raw) <= limit or MARK in raw:
        return raw
    try:
        data = json.loads(raw)
    except ValueError:
        return raw
    if not isinstance(data, dict):
        return raw
    for k, v in data.items():
        if isinstance(v, str) and len(v) > limit:
            data[k] = v[:160] + f"{MARK} ({len(v)} karakter, sudah dieksekusi)"
    return json.dumps(data, ensure_ascii=False)


def compact_agent_messages(messages: list[dict]) -> list[dict]:
    """Padatkan hasil tool & argumen tool lama, IN-PLACE (aman dipanggil berulang di setiap langkah).

    `agent_keep_tool_results` hasil tool terakhir tetap utuh, karena biasanya itulah yang sedang dikerjakan.
    """
    keep, old_limit, args_limit = settings.agent_keep_tool_results, settings.agent_old_tool_chars, settings.agent_old_args_chars
    if keep <= 0:
        return messages
    tool_idx = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
    if len(tool_idx) <= keep:
        return messages
    boundary = tool_idx[-keep]  # semua sebelum indeks ini dianggap "lama"
    for i in range(boundary):
        m = messages[i]
        if m.get("role") == "tool" and isinstance(m.get("content"), str):
            m["content"] = _shorten(m["content"], old_limit)
        elif m.get("role") == "assistant" and m.get("tool_calls"):
            for tc in m["tool_calls"]:
                fn = tc.get("function") or {}
                if isinstance(fn.get("arguments"), str):
                    fn["arguments"] = _compact_args(fn["arguments"], args_limit)
    return messages


# ------------------------------------------------------------------ 4 & 5. model & reasoning hemat
async def summary_model(default_model_id: str) -> str:
    if settings.summary_model:
        return settings.summary_model
    try:
        from app.agents.profiles import PROFILES, auto_base_model
        from app.services import openrouter
        models = await openrouter.list_models()
        if settings.credit_saver:
            from app.services import credit_saver
            free = credit_saver.free_models(models, need_tools=False)
            if free:
                return free[0]
        cheap = auto_base_model(PROFILES["depai-v2"], models)
        return cheap or default_model_id
    except Exception:  # jangan pernah menggagalkan chat karena pemilihan model ringkasan
        return default_model_id


# ------------------------------------------------------------------ 6. chat super hemat
def lite_chat(mode: str, model_key: str) -> bool:
    from app.agents.profiles import LITE_PROMPTS
    return settings.credit_saver and settings.chat_lite_prompt and mode != "computer" and model_key in LITE_PROMPTS


_LONG = re.compile(
    r"```|\b(kode|code|coding|script|skrip|program|fungsi|function|class|api|html|css|js|javascript|typescript|python|php|java|"
    r"golang|sql|query|database|react|vue|laravel|node|bot|website|web|aplikasi|app|error|bug|debug|perbaiki|fix|"
    r"jelaskan|penjelasan|detail|lengkap|langkah|tutorial|cara|contoh|panduan|artikel|esai|essay|cerita|puisi|surat|"
    r"ringkas|rangkum|terjemah|translate|bandingkan|analisis|analisa|daftar|list|tabel|rencana|strategi|soal|hitung|"
    r"rumus|resep|makalah|laporan|proposal|caption|skripsi)\w*", re.I)


def is_light_message(text: str, attachments: list | None = None) -> bool:
    """Obrolan/pertanyaan ringan (sapaan, tanya singkat) → boleh dibatasi jawaban pendek. Tanpa AI (gratis)."""
    t = (text or "").strip()
    return bool(t) and not attachments and len(t) <= 220 and t.count("\n") <= 2 and not _LONG.search(t)


def no_reasoning_params(meta: dict | None) -> dict:
    """Matikan reasoning bila model mendukung & tidak mewajibkannya."""
    if not meta or "reasoning" not in (meta.get("supported_parameters") or []):
        return {}
    r = meta.get("reasoning") if isinstance(meta.get("reasoning"), dict) else {}
    if r.get("mandatory"):
        return {"reasoning": {"effort": "minimal"}}
    efforts = r.get("supported_efforts")
    if efforts and "none" not in efforts:
        return {"reasoning": {"effort": "minimal" if "minimal" in efforts else efforts[-1]}}
    return {"reasoning": {"effort": "none"}}


def reasoning_params(model_key: str, meta: dict | None) -> dict:
    if not meta or "reasoning" not in (meta.get("supported_parameters") or []):
        return {}
    effort = {"depai-v2": settings.reasoning_effort_v2, "depai-v2.0": settings.reasoning_effort_v20}.get(model_key)
    effort = (effort or "").strip().lower()
    if settings.credit_saver:
        if model_key == "depai-v2":
            return {"reasoning": {"effort": "minimal"}} if effort else {}  # chat cepat: tanpa "berpikir" panjang
        if effort in ("medium", "high"):
            effort = "low"  # reasoning panjang = token output mahal
    if effort in ("minimal", "low", "medium", "high"):
        return {"reasoning": {"effort": effort}}
    return {}
