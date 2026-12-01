import re

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.errors import DepaiError, Unauthorized
from app.database import db
from app.security.auth import client_ip, create_session, revoke_session
from app.security.passwords import hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=120)


class LoginIn(BaseModel):
    email: str
    password: str


class ProfileIn(BaseModel):
    display_name: str = Field(max_length=120)


class PasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


def _public(u: dict) -> dict:
    return {"id": str(u["id"]), "email": u["email"], "display_name": u["display_name"], "role": u["role"], "created_at": u["created_at"]}


@router.post("/register")
async def register(body: RegisterIn, request: Request, response: Response):
    if not settings.allow_registration:
        raise DepaiError("Registrasi dinonaktifkan oleh administrator", status_code=403)
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise DepaiError("Format email tidak valid")
    if not re.search(r"[A-Za-z]", body.password) or not re.search(r"\d", body.password):
        raise DepaiError("Password minimal 8 karakter dan mengandung huruf serta angka")
    if await db.fetch_one("SELECT 1 FROM users WHERE email=%s", email):
        raise DepaiError("Email sudah terdaftar", status_code=409)
    u = await db.fetch_one(
        "INSERT INTO users (email, password_hash, display_name) VALUES (%s,%s,%s) RETURNING *",
        email, hash_password(body.password), body.display_name.strip() or email.split("@")[0])
    await db.execute("INSERT INTO user_settings (user_id) VALUES (%s) ON CONFLICT DO NOTHING", u["id"])
    await db.execute("INSERT INTO subscriptions (user_id, plan, status) VALUES (%s,'free','active')", u["id"])
    await create_session(u["id"], request, response)
    return {"user": _public(u)}


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response):
    email = body.email.strip().lower()
    ip = client_ip(request)
    fails = await db.fetch_one(
        "SELECT COUNT(*) AS n FROM login_attempts WHERE email=%s AND success=FALSE AND created_at > NOW() - INTERVAL '15 minutes'", email)
    if fails and fails["n"] >= 5:
        raise DepaiError("Terlalu banyak percobaan login gagal. Coba lagi dalam 15 menit.", status_code=429)
    u = await db.fetch_one("SELECT * FROM users WHERE email=%s AND is_active", email)
    ok = bool(u) and verify_password(body.password, u["password_hash"])
    await db.execute("INSERT INTO login_attempts (email, ip_address, success) VALUES (%s,%s,%s)", email, ip, ok)
    if not ok:
        raise Unauthorized("Email atau password salah")
    await db.execute("UPDATE users SET last_login_at=NOW() WHERE id=%s", u["id"])
    await create_session(u["id"], request, response)
    return {"user": _public(u)}


@router.post("/logout")
async def logout(request: Request, response: Response):
    await revoke_session(request, response)
    return {"ok": True}


@router.get("/me")
async def me(user=CurrentUser):
    return {"user": _public(user)}


@router.patch("/profile")
async def update_profile(body: ProfileIn, user=CurrentUser):
    u = await db.fetch_one("UPDATE users SET display_name=%s WHERE id=%s RETURNING *", body.display_name.strip(), user["id"])
    return {"user": _public(u)}


@router.post("/password")
async def change_password(body: PasswordIn, request: Request, user=CurrentUser):
    u = await db.fetch_one("SELECT password_hash FROM users WHERE id=%s", user["id"])
    if not verify_password(body.current_password, u["password_hash"]):
        raise DepaiError("Password saat ini salah")
    await db.execute("UPDATE users SET password_hash=%s WHERE id=%s", hash_password(body.new_password), user["id"])
    await db.execute("UPDATE sessions SET revoked_at=NOW() WHERE user_id=%s AND id<>%s AND revoked_at IS NULL", user["id"], user["session_id"])
    await db.execute("INSERT INTO audit_logs (user_id, action, ip_address) VALUES (%s,'password_changed',%s)", user["id"], client_ip(request))
    return {"ok": True}


@router.delete("/account")
async def delete_account(request: Request, response: Response, user=CurrentUser):
    from app.services import workspace
    for p in await db.fetch_all("SELECT id FROM projects WHERE user_id=%s", user["id"]):
        workspace.delete_project_files(p["id"])
    await db.execute("DELETE FROM users WHERE id=%s", user["id"])
    response.delete_cookie("depai_session", path="/")
    return {"ok": True}
