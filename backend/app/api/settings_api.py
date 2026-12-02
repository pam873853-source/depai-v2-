from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.agents.runner import ensure_settings
from app.api.deps import CurrentUser
from app.core.config import settings as cfg
from app.core.errors import DepaiError
from app.database import db
from app.database.db import J
from app.security.auth import client_ip
from app.security.crypto import decrypt_secret, encrypt_secret, key_hint
from app.services import openrouter

router = APIRouter(prefix="/api/settings", tags=["settings"])
PROVIDERS = {"openrouter", "tavily", "brave"}


class SettingsPatch(BaseModel):
    theme: str | None = None
    language: str | None = Field(default=None, max_length=10)
    default_model: str | None = Field(default=None, max_length=200)
    streaming_enabled: bool | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_output_tokens: int | None = Field(default=None, ge=64, le=200000)
    max_context_tokens: int | None = Field(default=None, ge=1000, le=2000000)
    auto_summarize: bool | None = None
    search_results_count: int | None = Field(default=None, ge=1, le=10)
    agent_max_steps: int | None = Field(default=None, ge=1, le=50)


class KeyIn(BaseModel):
    api_key: str = Field(min_length=8, max_length=500)


def _cfg_public(r: dict | None) -> dict | None:
    if not r:
        return None
    return {"provider": r["provider"], "key_hint": r["key_hint"], "status": r["status"], "status_message": r["status_message"],
            "last_validated_at": r["last_validated_at"], "metadata": r["metadata"], "updated_at": r["updated_at"]}


@router.get("")
async def get_settings(user=CurrentUser):
    s = await ensure_settings(user["id"])
    keys = await db.fetch_all("SELECT * FROM api_configurations WHERE user_id=%s", user["id"])
    return {"settings": s, "api_keys": {k["provider"]: _cfg_public(k) for k in keys},
            "server": {"openrouter_server_key": bool(cfg.openrouter_server_key), "tavily": bool(cfg.tavily_api_key),
                       "brave": bool(cfg.brave_api_key), "searxng": bool(cfg.searxng_url), "sandbox_backend": cfg.sandbox_backend,
                       "max_upload_mb": cfg.max_upload_mb}}


@router.patch("")
async def patch_settings(body: SettingsPatch, user=CurrentUser):
    await ensure_settings(user["id"])
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if "theme" in fields and fields["theme"] not in ("light", "dark", "system"):
        raise DepaiError("Tema tidak valid")
    if fields:
        sets = ", ".join(f"{k}=%s" for k in fields)
        await db.execute(f"UPDATE user_settings SET {sets} WHERE user_id=%s", *fields.values(), user["id"])
    return await get_settings(user)


async def _validate_and_store(user_id, provider: str, key: str) -> dict:
    status, msg, meta = "unknown", None, {}
    if provider == "openrouter":
        info = await openrouter.validate_key(key)  # raise jika invalid → tidak disimpan
        status, msg = "valid", "Terhubung ke OpenRouter"
        meta = {k: info.get(k) for k in ("label", "limit", "limit_remaining", "usage", "is_free_tier") if k in info}
    row = await db.fetch_one(
        """INSERT INTO api_configurations (user_id, provider, encrypted_key, key_hint, status, status_message, last_validated_at, metadata)
           VALUES (%s,%s,%s,%s,%s,%s, CASE WHEN %s THEN NOW() END, %s)
           ON CONFLICT (user_id, provider) DO UPDATE SET encrypted_key=EXCLUDED.encrypted_key, key_hint=EXCLUDED.key_hint,
             status=EXCLUDED.status, status_message=EXCLUDED.status_message, last_validated_at=EXCLUDED.last_validated_at,
             metadata=EXCLUDED.metadata RETURNING *""",
        user_id, provider, encrypt_secret(key), key_hint(key), status, msg, status == "valid", J(meta))
    return row


@router.put("/api-keys/{provider}")
async def save_key(provider: str, body: KeyIn, request: Request, user=CurrentUser):
    if provider not in PROVIDERS:
        raise DepaiError("Provider tidak dikenal")
    row = await _validate_and_store(user["id"], provider, body.api_key.strip())
    await db.execute("INSERT INTO audit_logs (user_id, action, target, ip_address) VALUES (%s,'api_key_saved',%s,%s)",
                     user["id"], provider, client_ip(request))
    return {"api_key": _cfg_public(row)}


@router.post("/api-keys/openrouter/test")
async def test_key(user=CurrentUser):
    row = await db.fetch_one("SELECT * FROM api_configurations WHERE user_id=%s AND provider='openrouter'", user["id"])
    if not row and not cfg.openrouter_server_key:
        raise DepaiError("Belum ada API key OpenRouter yang disimpan")
    key = decrypt_secret(row["encrypted_key"]) if row else cfg.openrouter_server_key
    try:
        info = await openrouter.validate_key(key)
        status, msg = "valid", "Koneksi berhasil"
    except DepaiError as exc:
        info, status, msg = {}, ("invalid" if exc.code == "invalid_api_key" else "error"), exc.message
    if row:
        meta = {k: info.get(k) for k in ("label", "limit", "limit_remaining", "usage", "is_free_tier") if k in info}
        row = await db.fetch_one("UPDATE api_configurations SET status=%s, status_message=%s, last_validated_at=NOW(), metadata=%s "
                                 "WHERE id=%s RETURNING *", status, msg, J(meta or row["metadata"]), row["id"])
    return {"ok": status == "valid", "status": status, "message": msg, "api_key": _cfg_public(row), "source": "user" if row else "server"}


@router.delete("/api-keys/{provider}")
async def remove_key(provider: str, request: Request, user=CurrentUser):
    await db.execute("DELETE FROM api_configurations WHERE user_id=%s AND provider=%s", user["id"], provider)
    await db.execute("INSERT INTO audit_logs (user_id, action, target, ip_address) VALUES (%s,'api_key_removed',%s,%s)",
                     user["id"], provider, client_ip(request))
    return {"ok": True}


@router.get("/usage")
async def usage(days: int = 30, user=CurrentUser):
    """Statistik pemakaian nyata dari tabel usage_logs (+ sisa kredit OpenRouter langsung dari API OpenRouter)."""
    days = max(1, min(int(days or 30), 365))
    since = f"NOW() - INTERVAL '{days} days'"
    uid = user["id"]
    totals = await db.fetch_one(
        "SELECT COUNT(*) AS requests, COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
        "COALESCE(SUM(total_tokens),0) AS total_tokens, SUM(cost_usd) AS cost_usd FROM usage_logs WHERE user_id=%s", uid)
    period = await db.fetch_one(
        "SELECT COUNT(*) AS requests, COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
        "COALESCE(SUM(total_tokens),0) AS total_tokens, SUM(cost_usd) AS cost_usd, AVG(latency_ms)::int AS avg_latency_ms, "
        f"COUNT(DISTINCT conversation_id) AS conversations FROM usage_logs WHERE user_id=%s AND created_at > {since}", uid)
    by_model = await db.fetch_all(
        "SELECT model_id, COUNT(*) AS requests, SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost_usd FROM usage_logs "
        f"WHERE user_id=%s AND created_at > {since} GROUP BY model_id ORDER BY tokens DESC NULLS LAST LIMIT 20", uid)
    by_purpose = await db.fetch_all(
        "SELECT purpose, COUNT(*) AS requests, SUM(total_tokens) AS tokens, SUM(cost_usd) AS cost_usd FROM usage_logs "
        f"WHERE user_id=%s AND created_at > {since} GROUP BY purpose ORDER BY tokens DESC NULLS LAST", uid)
    daily = await db.fetch_all(
        "SELECT date_trunc('day', created_at) AS day, COUNT(*) AS requests, SUM(total_tokens) AS tokens, SUM(prompt_tokens) AS prompt_tokens, "
        f"SUM(completion_tokens) AS completion_tokens, SUM(cost_usd) AS cost_usd FROM usage_logs WHERE user_id=%s AND created_at > {since} "
        "GROUP BY 1 ORDER BY 1", uid)
    recent = await db.fetch_all(
        "SELECT created_at, model_id, mode, purpose, prompt_tokens, completion_tokens, total_tokens, cost_usd, latency_ms "
        "FROM usage_logs WHERE user_id=%s ORDER BY created_at DESC LIMIT 25", uid)
    credits = None
    try:
        key = await openrouter.get_user_key(uid)
        credits = await openrouter.get_credits(key)
    except DepaiError:
        pass
    return {"days": days, "totals": totals, "period": period, "by_model": by_model, "by_purpose": by_purpose, "daily": daily,
            "recent": recent, "openrouter_credits": credits}
