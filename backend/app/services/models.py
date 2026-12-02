"""Resolusi model: profil DEPAI → base model OpenRouter nyata, atau model OpenRouter langsung."""
from __future__ import annotations

from dataclasses import dataclass

from app.agents.profiles import DEPAI_V2_PROMPT, PROFILES, Profile, auto_base_model
from app.core.config import settings
from app.core.errors import DepaiError
from app.database import db
from app.services import credit_saver, openrouter


@dataclass
class Resolved:
    model_key: str
    model_id: str
    meta: dict | None
    profile: Profile | None
    system_prompt: str
    temperature: float
    max_output_tokens: int
    agent_max_steps: int


async def resolve(user_id, model_key: str, user_settings: dict) -> Resolved:
    model_key = (model_key or user_settings.get("default_model") or "depai-v2").strip()
    pref = await db.fetch_one("SELECT * FROM model_preferences WHERE user_id=%s AND model_key=%s", user_id, model_key)
    models = await openrouter.list_models()
    if model_key in PROFILES:
        prof = PROFILES[model_key]
        model_id = (pref or {}).get("base_model_id")
        if not model_id and credit_saver.enabled():
            model_id = credit_saver.primary(prof, models)  # hemat kredit: model gratis/termurah dulu
        model_id = model_id or auto_base_model(prof, models)
        if not model_id:
            raise DepaiError("Tidak menemukan base model yang tersedia untuk profil DEPAI. Pilih base model di Settings.")
        meta = next((m for m in models if m["id"] == model_id), None)
        if not meta:
            raise DepaiError(f"Base model '{model_id}' tidak tersedia lagi di OpenRouter. Ganti di Settings → Model Preferences.",
                             code="model_unavailable")
        temp = float((pref or {}).get("temperature") or prof.temperature)
        mot = credit_saver.output_cap(model_key, int((pref or {}).get("max_output_tokens") or prof.max_output_tokens))
        steps = min(prof.agent_max_steps, int(user_settings.get("agent_max_steps") or prof.agent_max_steps)) \
            if model_key == "depai-v2" else max(prof.agent_max_steps, int(user_settings.get("agent_max_steps") or 0))
        if credit_saver.enabled():
            steps = min(steps, settings.credit_saver_agent_steps)
        return Resolved(model_key, model_id, meta, prof, prof.system_prompt, temp, mot, steps)
    meta = next((m for m in models if m["id"] == model_key), None)
    if not meta:
        raise DepaiError(f"Model '{model_key}' tidak tersedia di OpenRouter.", code="model_unavailable")
    prompt = DEPAI_V2_PROMPT + f"\n\nCatatan identitas: kamu adalah asisten DEPAI yang saat ini berjalan di model {meta.get('name') or model_key} ({model_key}) via OpenRouter."
    temp = float((pref or {}).get("temperature") or user_settings.get("temperature") or 0.7)
    mot = credit_saver.output_cap("", int((pref or {}).get("max_output_tokens") or user_settings.get("max_output_tokens") or 4096))
    return Resolved(model_key, model_key, meta, None, prompt, temp, mot, int(user_settings.get("agent_max_steps") or 15))


def clamp_output_tokens(r: Resolved) -> int:
    top = (r.meta or {}).get("top_provider") or {}
    cap = top.get("max_completion_tokens") or r.max_output_tokens
    return max(64, min(r.max_output_tokens, int(cap)))


def context_window(r: Resolved) -> int:
    return int((r.meta or {}).get("context_length") or 32000)


async def fallback_chain(r: Resolved, need_tools: bool = False) -> list[str]:
    """Model utama + cadangan hemat kredit (gratis → termurah) bila model utama gagal/kredit habis."""
    try:
        models = await openrouter.list_models()
    except Exception:  # pragma: no cover - jangan gagalkan chat karena daftar model
        return [r.model_id]
    return credit_saver.chain(r.model_id, models, r.profile, need_tools)
