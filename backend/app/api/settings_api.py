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
PROVIDERS = {"openrouter", "tavily", "brave", "openrouter_provisioning"}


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
    elif provider == "openrouter_provisioning":
        # Provisioning / management key OpenRouter: hanya untuk membaca Activity (statistik sama persis dengan dashboard OpenRouter)
        code, _ = await openrouter.get_activity(key)
        if code in (401, 403):
            raise DepaiError("Key ini bukan provisioning/management key OpenRouter. Buat di openrouter.ai/settings/provisioning-keys.",
                             code="invalid_provisioning_key")
        if code != 200:
            raise DepaiError("Tidak dapat memvalidasi provisioning key ke OpenRouter. Coba lagi.", code="network_error", retryable=True)
        status, msg = "valid", "Provisioning key aktif (Activity OpenRouter)"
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



# ===================================================================== Statistik real-time langsung dari OpenRouter
import asyncio  # noqa: E402
import time as _time  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

_GEN_CACHE: dict[str, dict] = {}
_ACT_CACHE: dict[str, tuple[float, dict]] = {}
KEY_FIELDS = ("label", "usage", "usage_daily", "usage_weekly", "usage_monthly", "byok_usage", "byok_usage_daily", "byok_usage_weekly",
              "byok_usage_monthly", "limit", "limit_remaining", "limit_reset", "is_free_tier", "free_model_daily_requests",
              "include_byok_in_limit", "expires_at", "rate_limit")
GEN_FIELDS = ("id", "model", "provider_name", "total_cost", "upstream_inference_cost", "cache_discount", "tokens_prompt", "tokens_completion",
              "native_tokens_prompt", "native_tokens_completion", "native_tokens_reasoning", "native_tokens_cached", "latency",
              "generation_time", "finish_reason", "streamed", "cancelled", "is_byok", "created_at")


async def _provisioning_key(user_id) -> str | None:
    row = await db.fetch_one("SELECT encrypted_key FROM api_configurations WHERE user_id=%s AND provider='openrouter_provisioning'", user_id)
    return decrypt_secret(row["encrypted_key"]) if row else None


def _summarize_activity(rows: list[dict]) -> dict:
    daily: dict[str, dict] = {}
    models: dict[str, dict] = {}
    providers: dict[str, dict] = {}
    num = ("usage", "byok_usage_inference", "requests", "prompt_tokens", "completion_tokens", "reasoning_tokens")
    for r in rows:
        d = str(r.get("date") or "")[:10]
        for bucket, k in ((daily, d), (models, r.get("model") or r.get("model_permaslug") or "?"), (providers, r.get("provider_name") or "?")):
            b = bucket.setdefault(k, {f: 0 for f in num})
            for f in num:
                b[f] += float(r.get(f) or 0)
    totals = {f: sum(float(r.get(f) or 0) for r in rows) for f in num}
    srt = lambda m, key: [{key: k, **v} for k, v in sorted(m.items(), key=lambda x: -x[1]["usage"] - x[1]["requests"] / 1e9)]  # noqa: E731
    return {"daily": [{"date": k, **v} for k, v in sorted(daily.items())], "by_model": srt(models, "model"),
            "by_provider": srt(providers, "provider"), "totals": totals}


async def _activity(user_id, inference_key: str) -> dict:
    cached = _ACT_CACHE.get(str(user_id))
    if cached and _time.time() - cached[0] < 60:
        return cached[1]
    pkey = await _provisioning_key(user_id)
    code, data = await openrouter.get_activity(pkey or inference_key)
    if code == 200:
        rows = (data or {}).get("data") or []
        out = {"available": True, "source": "provisioning_key" if pkey else "api_key", "rows": rows[:500], **_summarize_activity(rows)}
    elif code in (401, 403):
        out = {"available": False, "reason": "needs_provisioning_key",
               "message": "Data Activity OpenRouter (sama persis dengan halaman Activity) butuh provisioning key. Tambahkan di bawah."}
    else:
        out = {"available": False, "reason": "unavailable", "message": "OpenRouter Activity sedang tidak dapat diakses."}
    _ACT_CACHE[str(user_id)] = (_time.time(), out)
    return out


async def _generation(api_key: str, gen_id: str) -> dict | None:
    if gen_id in _GEN_CACHE:
        return _GEN_CACHE[gen_id]
    g = await openrouter.get_generation(api_key, gen_id)
    if g:
        g = {k: g.get(k) for k in GEN_FIELDS}
        if g.get("total_cost") is not None:  # statistik final → aman di-cache
            if len(_GEN_CACHE) > 5000:
                _GEN_CACHE.clear()
            _GEN_CACHE[gen_id] = g
    return g


@router.get("/usage/live")
async def usage_live(user=CurrentUser):
    """Statistik real-time diambil langsung dari OpenRouter: /key, /credits, /activity, /generation."""
    uid = user["id"]
    try:
        key = await openrouter.get_user_key(uid)
    except DepaiError as exc:
        return {"connected": False, "message": exc.message, "fetched_at": datetime.now(timezone.utc).isoformat()}
    own = await db.fetch_one("SELECT 1 AS x FROM api_configurations WHERE user_id=%s AND provider='openrouter'", uid)
    logs = await db.fetch_all(
        "SELECT generation_id, purpose, mode, created_at, model_id, total_tokens, cost_usd FROM usage_logs "
        "WHERE user_id=%s AND generation_id IS NOT NULL ORDER BY created_at DESC LIMIT 12", uid)
    async def none():
        return None
    if own:
        info, credits, activity, *gens = await asyncio.gather(
            openrouter.get_key_info(key), openrouter.get_credits(key), _activity(uid, key),
            *[_generation(key, lg["generation_id"]) for lg in logs])
    else:  # key bersama milik server: jangan tampilkan saldo/aktivitas akun pemilik server ke user lain
        info, credits, *gens = await asyncio.gather(none(), none(), *[_generation(key, lg["generation_id"]) for lg in logs])
        activity = {"available": False, "reason": "shared_key",
                    "message": "Kamu memakai API key bersama server. Simpan API key OpenRouter milikmu di Settings agar saldo & aktivitas akunmu tampil."}
    generations = []
    for lg, g in zip(logs, gens):
        generations.append({"generation_id": lg["generation_id"], "purpose": lg["purpose"], "logged_at": lg["created_at"],
                            "fallback_model": lg["model_id"], "fallback_tokens": lg["total_tokens"], "fallback_cost": lg["cost_usd"],
                            "openrouter": g})
    if credits:
        credits = {**credits, "remaining": float(credits.get("total_credits") or 0) - float(credits.get("total_usage") or 0)}
    return {"connected": True, "shared_server_key": not own, "fetched_at": datetime.now(timezone.utc).isoformat(),
            "key": {k: info.get(k) for k in KEY_FIELDS} if info else None, "credits": credits, "activity": activity,
            "generations": generations, "has_provisioning_key": bool(await _provisioning_key(uid))}
