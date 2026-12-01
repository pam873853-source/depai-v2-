"""Session berbasis cookie httpOnly. Token acak disimpan sebagai hash SHA-256."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Request, Response

from app.core.config import settings
from app.core.errors import Unauthorized
from app.database import db

COOKIE_NAME = "depai_session"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


async def create_session(user_id, request: Request, response: Response) -> str:
    token = secrets.token_urlsafe(48)
    expires = datetime.now(timezone.utc) + timedelta(days=settings.session_days)
    await db.execute(
        "INSERT INTO sessions (user_id, token_hash, user_agent, ip_address, expires_at) VALUES (%s,%s,%s,%s,%s)",
        user_id, _hash(token), (request.headers.get("user-agent") or "")[:500], client_ip(request), expires,
    )
    response.set_cookie(
        COOKIE_NAME, token, max_age=settings.session_days * 86400, httponly=True,
        secure=settings.cookie_secure, samesite=settings.cookie_samesite, path="/",
    )
    return token


async def revoke_session(request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        await db.execute("UPDATE sessions SET revoked_at = NOW() WHERE token_hash = %s", _hash(token))
    response.delete_cookie(COOKIE_NAME, path="/")


async def current_user(request: Request) -> dict:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise Unauthorized("Silakan login terlebih dahulu.")
    row = await db.fetch_one(
        """SELECT u.id, u.email, u.display_name, u.role, u.avatar_url, u.created_at, s.id AS session_id
           FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash = %s AND s.revoked_at IS NULL AND s.expires_at > NOW() AND u.is_active""",
        _hash(token),
    )
    if not row:
        raise Unauthorized("Sesi berakhir. Silakan login kembali.")
    await db.execute("UPDATE sessions SET last_seen_at = NOW() WHERE id = %s", row["session_id"])
    return row
