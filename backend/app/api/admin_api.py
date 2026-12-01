"""Panel Owner / Admin DEPAI.

Login admin terpisah dari akun user biasa: username + password owner.
Password TIDAK disimpan dalam bentuk teks — hanya hash bcrypt. Ganti lewat env:
    ADMIN_USERNAME=...           (default: OLPI STORE)
    ADMIN_PASSWORD_HASH=$2b$...  (hash bcrypt)  atau  ADMIN_PASSWORD=... (teks, di-hash saat start)
Sesi admin = cookie httpOnly terenkripsi (Fernet) yang berlaku 12 jam.
"""
from __future__ import annotations

import hmac
import json
import os
import time

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app import agent as agent_mod
from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.errors import DepaiError
from app.database import db
from app.security.crypto import decrypt_secret, encrypt_secret
from app.security.passwords import hash_password, verify_password

router = APIRouter(prefix="/api/admin", tags=["admin"])

COOKIE = "depai_admin"
TTL = 12 * 3600
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "OLPI STORE")
_DEFAULT_HASH = "$2b$12$csIIKgm0A.jtJy8QCDDHauTpL6ZtsLBDTmg5TJXU8nk7rGgNLTYtm"  # bcrypt default owner
ADMIN_PASSWORD_HASH = os.getenv("ADMIN_PASSWORD_HASH") or (hash_password(os.environ["ADMIN_PASSWORD"]) if os.getenv("ADMIN_PASSWORD") else _DEFAULT_HASH)

LINKS = {
    "base_url": os.getenv("PUBLIC_BASE_URL", "https://depai-v2.vercel.app"),
    "whatsapp_channel": os.getenv("WHATSAPP_CHANNEL_URL", "https://whatsapp.com/channel/0029VbEbK4dHgZWWJmXFP52o"),
    "github": os.getenv("OWNER_GITHUB_URL", "https://github.com/pam873853-source"),
}

_FAILS: dict[str, list[float]] = {}


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


def _ip(request: Request) -> str:
    return (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()


def is_admin(request: Request, user: dict) -> bool:
    raw = request.cookies.get(COOKIE)
    if not raw:
        return False
    try:
        data = json.loads(decrypt_secret(raw))
    except Exception:
        return False
    return data.get("uid") == str(user["id"]) and float(data.get("exp", 0)) > time.time()


def require_admin(request: Request, user: dict) -> None:
    if not is_admin(request, user):
        raise DepaiError("Login owner/admin diperlukan.", code="admin_required", status_code=401)


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response, user=CurrentUser):
    ip = _ip(request)
    now = time.time()
    fails = [t for t in _FAILS.get(ip, []) if now - t < 900]
    if len(fails) >= 8:
        raise DepaiError("Terlalu banyak percobaan login admin. Coba lagi 15 menit lagi.", code="rate_limit", status_code=429)
    ok_user = hmac.compare_digest(body.username.strip().upper(), ADMIN_USERNAME.strip().upper())
    ok_pass = verify_password(body.password, ADMIN_PASSWORD_HASH)
    if not (ok_user and ok_pass):
        _FAILS[ip] = fails + [now]
        raise DepaiError("Username atau password admin salah.", code="invalid_credentials", status_code=401)
    _FAILS.pop(ip, None)
    token = encrypt_secret(json.dumps({"uid": str(user["id"]), "exp": now + TTL}))
    response.set_cookie(COOKIE, token, max_age=TTL, httponly=True, secure=settings.cookie_secure,
                        samesite=settings.cookie_samesite, path="/api")
    return {"ok": True, "admin": True, "username": ADMIN_USERNAME}


@router.post("/logout")
async def logout(response: Response, user=CurrentUser):
    response.delete_cookie(COOKIE, path="/api")
    return {"ok": True}


@router.get("/me")
async def me(request: Request, user=CurrentUser):
    return {"admin": is_admin(request, user), "username": ADMIN_USERNAME if is_admin(request, user) else None}


async def _count(sql: str) -> int:
    try:
        row = await db.fetch_one(sql)
        return int(next(iter(row.values()))) if row else 0
    except Exception:
        return 0


@router.get("/overview")
async def overview(request: Request, user=CurrentUser):
    require_admin(request, user)
    stats = {
        "users": await _count("SELECT COUNT(*) AS n FROM users"),
        "users_today": await _count("SELECT COUNT(*) AS n FROM users WHERE created_at >= NOW() - INTERVAL '1 day'"),
        "conversations": await _count("SELECT COUNT(*) AS n FROM conversations"),
        "messages": await _count("SELECT COUNT(*) AS n FROM messages"),
        "projects": await _count("SELECT COUNT(*) AS n FROM projects"),
    }
    try:
        recent = await db.fetch_all("SELECT email, display_name, role, created_at, last_login_at FROM users ORDER BY created_at DESC LIMIT 20")
    except Exception:
        recent = []
    runs = sorted(agent_mod.RUNS.values(), key=lambda r: r.started_at, reverse=True)[:10]
    return {
        "username": ADMIN_USERNAME,
        "links": LINKS,
        "stats": stats,
        "recent_users": recent,
        "agent": {"running": sum(1 for r in agent_mod.RUNS.values() if r.status == "running"),
                  "recent": [r.public(with_logs=False) for r in runs],
                  "git_mode": "git" if agent_mod.git_available() else "github_api"},
        "server": {"env": settings.env, "sandbox": settings.sandbox_backend, "vercel": bool(os.getenv("VERCEL")),
                   "github_oauth": bool(os.getenv("GITHUB_CLIENT_ID") and os.getenv("GITHUB_CLIENT_SECRET"))},
    }


@router.get("/links")
async def links():
    """Link publik (base URL, saluran WhatsApp, GitHub) — dipakai sidebar."""
    return LINKS
