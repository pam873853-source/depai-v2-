"""Akses akun GitHub pengguna untuk Computer Mode.

Saat user menyuruh DEPAI meng-update project lewat link GitHub, DEPAI meminta akses ke akun GitHub user:
  1. OAuth "Login with GitHub" (bila server punya GITHUB_CLIENT_ID + GITHUB_CLIENT_SECRET), atau
  2. Personal Access Token yang ditempel user.
Token disimpan TERENKRIPSI di database (tabel api_configurations, provider='github') dan tidak pernah
dikirim balik ke browser. Agent memakai token ini otomatis.
"""
from __future__ import annotations

import os
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.errors import DepaiError
from app.database import db
from app.database.db import J
from app.security.crypto import decrypt_secret, encrypt_secret, key_hint

router = APIRouter(prefix="/api/github", tags=["github"])

STATE_COOKIE = "depai_gh_state"
OAUTH_SCOPE = "repo"
TOKEN_URL_HELP = "https://github.com/settings/tokens/new?scopes=repo&description=DEPAI%20Computer%20Mode"


def _oauth() -> tuple[str, str] | None:
    cid, sec = os.getenv("GITHUB_CLIENT_ID", ""), os.getenv("GITHUB_CLIENT_SECRET", "")
    return (cid, sec) if cid and sec else None


async def _gh_user(token: str) -> tuple[dict, str]:
    async with httpx.AsyncClient(timeout=20) as c:
        try:
            r = await c.get("https://api.github.com/user", headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                                                    "User-Agent": "DEPAI"})
        except httpx.HTTPError:
            raise DepaiError("Tidak dapat terhubung ke GitHub. Coba lagi.", code="network_error", status_code=502, retryable=True)
    if r.status_code != 200:
        raise DepaiError("Token GitHub tidak valid atau sudah dicabut.", code="invalid_github_token", status_code=400)
    return r.json(), r.headers.get("x-oauth-scopes", "")


async def _store(user_id, token: str, how: str) -> dict:
    gh, scopes = await _gh_user(token)
    meta = {"login": gh.get("login"), "avatar_url": gh.get("avatar_url"), "html_url": gh.get("html_url"), "scopes": scopes, "via": how}
    await db.execute(
        """INSERT INTO api_configurations (user_id, provider, encrypted_key, key_hint, status, status_message, last_validated_at, metadata)
           VALUES (%s,'github',%s,%s,'valid',%s,NOW(),%s)
           ON CONFLICT (user_id, provider) DO UPDATE SET encrypted_key=EXCLUDED.encrypted_key, key_hint=EXCLUDED.key_hint,
             status='valid', status_message=EXCLUDED.status_message, last_validated_at=NOW(), metadata=EXCLUDED.metadata""",
        user_id, encrypt_secret(token), key_hint(token), f"Terhubung sebagai {gh.get('login')}", J(meta))
    return meta


async def get_user_github_token(user_id) -> str | None:
    """Dipakai agent: token GitHub milik user (terenkripsi di DB), atau None."""
    try:
        row = await db.fetch_one("SELECT encrypted_key FROM api_configurations WHERE user_id=%s AND provider='github'", user_id)
    except Exception:
        return None
    if not row:
        return None
    try:
        return decrypt_secret(row["encrypted_key"])
    except RuntimeError:
        return None


@router.get("/status")
async def status(user=CurrentUser):
    row = await db.fetch_one("SELECT metadata, last_validated_at FROM api_configurations WHERE user_id=%s AND provider='github'", user["id"])
    meta = (row or {}).get("metadata") or {}
    return {"connected": bool(row), "login": meta.get("login"), "avatar_url": meta.get("avatar_url"), "html_url": meta.get("html_url"),
            "scopes": meta.get("scopes"), "via": meta.get("via"), "oauth_available": bool(_oauth()),
            "server_token": bool(os.getenv("GITHUB_TOKEN")), "token_help_url": TOKEN_URL_HELP}


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=400)


@router.put("/token")
async def save_token(body: TokenIn, user=CurrentUser):
    meta = await _store(user["id"], body.token.strip(), "token")
    return {"connected": True, "login": meta["login"], "avatar_url": meta["avatar_url"], "scopes": meta["scopes"]}


@router.delete("/token")
async def remove_token(user=CurrentUser):
    await db.execute("DELETE FROM api_configurations WHERE user_id=%s AND provider='github'", user["id"])
    return {"connected": False}


@router.get("/oauth/start")
async def oauth_start(request: Request, user=CurrentUser):
    cfg = _oauth()
    if not cfg:
        raise DepaiError("Login GitHub (OAuth) belum dikonfigurasi di server. Pakai Personal Access Token.", code="oauth_unavailable", status_code=400)
    state = secrets.token_urlsafe(24)
    base = os.getenv("PUBLIC_BASE_URL", str(request.base_url).rstrip("/"))
    q = urlencode({"client_id": cfg[0], "scope": OAUTH_SCOPE, "state": state, "allow_signup": "true",
                   "redirect_uri": f"{base}/api/github/oauth/callback"})
    resp = RedirectResponse(f"https://github.com/login/oauth/authorize?{q}", status_code=302)
    resp.set_cookie(STATE_COOKIE, state, max_age=600, httponly=True, secure=settings.cookie_secure, samesite="lax", path="/api/github")
    return resp


@router.get("/oauth/callback")
async def oauth_callback(request: Request, code: str = "", state: str = "", user=CurrentUser):
    cfg = _oauth()
    expected = request.cookies.get(STATE_COOKIE)
    if not cfg or not code or not state or not expected or not secrets.compare_digest(state, expected):
        return RedirectResponse("/?github=error", status_code=302)
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post("https://github.com/login/oauth/access_token", headers={"Accept": "application/json"},
                         data={"client_id": cfg[0], "client_secret": cfg[1], "code": code})
    token = (r.json() if r.status_code == 200 else {}).get("access_token")
    if not token:
        return RedirectResponse("/?github=error", status_code=302)
    await _store(user["id"], token, "oauth")
    resp = RedirectResponse("/?github=connected", status_code=302)
    resp.delete_cookie(STATE_COOKIE, path="/api/github")
    return resp
