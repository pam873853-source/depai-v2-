"""Panel Owner / Admin DEPAI.

Login admin terpisah dari akun user biasa: username + password owner.
Password TIDAK disimpan dalam bentuk teks — hanya hash bcrypt. Ganti lewat env:
    ADMIN_USERNAME=...           (default: OLPI STORE)
    ADMIN_PASSWORD_HASH=$2b$...  (hash bcrypt)  atau  ADMIN_PASSWORD=... (teks, di-hash saat start)
Frontend menyimpan username/password admin di localStorage dan mengirimnya lewat header
X-DEPAI-Admin-User / X-DEPAI-Admin-Pass; backend memverifikasi dengan bcrypt (tanpa cookie/enkripsi).
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time

from urllib.parse import unquote

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app import agent as agent_mod
from app.core.config import settings
from app.core.errors import DepaiError
from app.database import db
from app.security.passwords import hash_password, verify_password
from app.services import maintenance

router = APIRouter(prefix="/api/admin", tags=["admin"])

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "OLPI STORE")
_DEFAULT_HASH = "$2b$12$csIIKgm0A.jtJy8QCDDHauTpL6ZtsLBDTmg5TJXU8nk7rGgNLTYtm"  # bcrypt default owner
ADMIN_PASSWORD_HASH = os.getenv("ADMIN_PASSWORD_HASH") or (hash_password(os.environ["ADMIN_PASSWORD"]) if os.getenv("ADMIN_PASSWORD") else _DEFAULT_HASH)

LINKS = {
    "base_url": os.getenv("PUBLIC_BASE_URL", "https://depai-v2.vercel.app"),
    "whatsapp_channel": os.getenv("WHATSAPP_CHANNEL_URL", "https://whatsapp.com/channel/0029VbEbK4dHgZWWJmXFP52o"),
    "github": os.getenv("OWNER_GITHUB_URL", "https://github.com/pam873853-source"),
}

_FAILS: dict[str, list[float]] = {}
_OK_CACHE: dict[tuple[str, str], float] = {}  # (user, sha256(pass)) -> expiry; hindari bcrypt tiap request


class MaintenanceIn(BaseModel):
    enabled: bool
    message: str | None = Field(default=None, max_length=500)


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


def _ip(request: Request) -> str:
    return (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()


def check_credentials(username: str, password: str) -> bool:
    """Cek username + password owner. Hanya bcrypt — tidak butuh ENCRYPTION_KEY / database."""
    if not username or not password:
        return False
    k = (username.strip().upper(), hashlib.sha256(password.encode()).hexdigest())
    if _OK_CACHE.get(k, 0) > time.time():
        return True
    ok_user = hmac.compare_digest(k[0], ADMIN_USERNAME.strip().upper())
    try:
        ok_pass = verify_password(password, ADMIN_PASSWORD_HASH)
    except Exception:
        ok_pass = False
    if ok_user and ok_pass:
        _OK_CACHE[k] = time.time() + 600
        return True
    return False


def _rate_check(ip: str) -> list[float]:
    now = time.time()
    fails = [t for t in _FAILS.get(ip, []) if now - t < 900]
    if len(fails) >= 8:
        raise DepaiError("Terlalu banyak percobaan login admin. Coba lagi 15 menit lagi.", code="rate_limit", status_code=429)
    return fails


def is_admin_request(request: Request) -> bool:
    """True bila header admin valid (tanpa melempar error) — dipakai middleware maintenance."""
    u = unquote(request.headers.get("x-depai-admin-user", ""))
    p = unquote(request.headers.get("x-depai-admin-pass", ""))
    if not u or not p:
        return False
    ip = _ip(request)
    if len([t for t in _FAILS.get(ip, []) if time.time() - t < 900]) >= 8:
        return False
    if check_credentials(u, p):
        return True
    _FAILS[ip] = _FAILS.get(ip, []) + [time.time()]
    return False


def require_admin(request: Request) -> None:
    """Frontend menyimpan username/password admin di localStorage dan mengirimnya lewat header."""
    u = unquote(request.headers.get("x-depai-admin-user", ""))
    p = unquote(request.headers.get("x-depai-admin-pass", ""))
    ip = _ip(request)
    fails = _rate_check(ip)
    if not check_credentials(u, p):
        _FAILS[ip] = fails + [time.time()]
        raise DepaiError("Login owner/admin diperlukan.", code="admin_required", status_code=401)


@router.post("/login")
async def login(body: LoginIn, request: Request):
    ip = _ip(request)
    fails = _rate_check(ip)
    if not check_credentials(body.username, body.password):
        _FAILS[ip] = fails + [time.time()]
        raise DepaiError("Username atau password admin salah.", code="invalid_credentials", status_code=401)
    _FAILS.pop(ip, None)
    return {"ok": True, "admin": True, "username": ADMIN_USERNAME}


async def _count(sql: str) -> int:
    try:
        row = await db.fetch_one(sql)
        return int(next(iter(row.values()))) if row else 0
    except Exception:
        return 0


@router.get("/overview")
async def overview(request: Request):
    require_admin(request)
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


@router.get("/maintenance")
async def get_maintenance(request: Request):
    require_admin(request)
    return await maintenance.get_state(fresh=True)


@router.put("/maintenance")
async def put_maintenance(body: MaintenanceIn, request: Request):
    """Aktifkan / matikan maintenance. Langsung berlaku untuk semua pengguna (disimpan di database)."""
    require_admin(request)
    return await maintenance.set_state(body.enabled, body.message, ADMIN_USERNAME)
