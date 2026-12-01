from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.agents.profiles import FAMILIES, PROFILES, auto_base_model, family_of
from app.api.deps import CurrentUser
from app.core.errors import DepaiError
from app.database import db
from app.services import openrouter

router = APIRouter(prefix="/api/models", tags=["models"])


class PrefIn(BaseModel):
    base_model_id: str | None = Field(default=None, max_length=200)
    is_favorite: bool | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_output_tokens: int | None = Field(default=None, ge=64, le=200000)


def _slim(m: dict) -> dict:
    p = m.get("pricing") or {}
    return {"id": m["id"], "name": m.get("name") or m["id"], "family": family_of(m["id"]), "context_length": m.get("context_length"),
            "pricing": {"prompt": p.get("prompt"), "completion": p.get("completion")},
            "is_free": str(p.get("prompt")) == "0" and str(p.get("completion")) == "0",
            "tools": "tools" in (m.get("supported_parameters") or []),
            "vision": "image" in ((m.get("architecture") or {}).get("input_modalities") or []),
            "max_output": (m.get("top_provider") or {}).get("max_completion_tokens"),
            "description": (m.get("description") or "")[:300]}


@router.get("")
async def list_models(refresh: bool = False, user=CurrentUser):
    models = [m for m in await openrouter.list_models(force=refresh) if ":batch" not in m["id"]]
    prefs = {p["model_key"]: p for p in await db.fetch_all("SELECT * FROM model_preferences WHERE user_id=%s", user["id"])}
    depai = []
    for key, prof in PROFILES.items():
        base = (prefs.get(key) or {}).get("base_model_id")
        auto = auto_base_model(prof, models)
        chosen = base or auto
        available = any(m["id"] == chosen for m in models)
        depai.append({"key": key, "name": prof.name, "tagline": prof.tagline, "capabilities": prof.capabilities,
                      "base_model_id": chosen, "base_model_source": "user" if base else "auto", "available": available,
                      "temperature": float((prefs.get(key) or {}).get("temperature") or prof.temperature),
                      "max_output_tokens": (prefs.get(key) or {}).get("max_output_tokens") or prof.max_output_tokens,
                      "agent_max_steps": prof.agent_max_steps})
    return {"depai": depai, "families": {k: v[0] for k, v in FAMILIES.items()}, "models": [_slim(m) for m in models],
            "favorites": [k for k, p in prefs.items() if p["is_favorite"]], "count": len(models)}


@router.put("/preferences/{model_key:path}")
async def set_pref(model_key: str, body: PrefIn, user=CurrentUser):
    if body.base_model_id:
        if model_key not in PROFILES:
            raise DepaiError("base_model_id hanya berlaku untuk profil DEPAI")
        m = await openrouter.get_model(body.base_model_id)
        if not m:
            raise DepaiError("Model tersebut tidak tersedia di OpenRouter", code="model_unavailable")
    row = await db.fetch_one(
        """INSERT INTO model_preferences (user_id, model_key, base_model_id, is_favorite, temperature, max_output_tokens)
           VALUES (%s,%s,%s,COALESCE(%s,FALSE),%s,%s)
           ON CONFLICT (user_id, model_key) DO UPDATE SET
             base_model_id=COALESCE(EXCLUDED.base_model_id, model_preferences.base_model_id),
             is_favorite=COALESCE(%s, model_preferences.is_favorite),
             temperature=COALESCE(EXCLUDED.temperature, model_preferences.temperature),
             max_output_tokens=COALESCE(EXCLUDED.max_output_tokens, model_preferences.max_output_tokens)
           RETURNING *""",
        user["id"], model_key, body.base_model_id, body.is_favorite, body.temperature, body.max_output_tokens, body.is_favorite)
    return {"preference": row}


@router.delete("/preferences/{model_key:path}")
async def reset_pref(model_key: str, user=CurrentUser):
    await db.execute("DELETE FROM model_preferences WHERE user_id=%s AND model_key=%s", user["id"], model_key)
    return {"ok": True}
