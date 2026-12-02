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


# ===================================================================== GitHub Integration (browser repo + AI)
# Semua data diambil langsung dari GitHub REST API memakai token milik user (atau anonim untuk repo publik). Tidak ada data tiruan.
import base64  # noqa: E402
import re as _re  # noqa: E402

GH_API = "https://api.github.com"
_NAME = _re.compile(r"^[\w.-]{1,100}$")
TEXT_LIMIT = 400_000


async def _token_for(user_id) -> str | None:
    # Hanya token milik user sendiri. Token server (GITHUB_TOKEN) sengaja TIDAK dipakai agar user lain
    # tidak bisa membaca repo privat pemilik server; tanpa token = akses anonim ke repo publik.
    return await get_user_github_token(user_id) or None


def _check(owner: str, repo: str) -> None:
    if not _NAME.match(owner) or not _NAME.match(repo):
        raise DepaiError("Nama repository tidak valid.", status_code=400)


async def gh(user_id, method: str, path: str, *, params: dict | None = None, json: dict | None = None, need_token: bool = False):
    token = await _token_for(user_id)
    if need_token and not token:
        raise DepaiError("Hubungkan akun GitHub dulu (menu GitHub → Hubungkan).", code="github_not_connected", status_code=400)
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "DEPAI", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient(timeout=30) as c:
        try:
            r = await c.request(method, GH_API + path, headers=headers, params=params, json=json)
        except httpx.HTTPError:
            raise DepaiError("Tidak dapat terhubung ke GitHub. Coba lagi.", code="network_error", status_code=502, retryable=True)
    if r.status_code in (401,):
        raise DepaiError("Token GitHub tidak valid atau sudah dicabut. Hubungkan ulang akun GitHub.", code="invalid_github_token", status_code=400)
    if r.status_code == 403 and r.headers.get("x-ratelimit-remaining") == "0":
        raise DepaiError("Batas akses GitHub API tercapai. Hubungkan akun GitHub agar batasnya lebih besar.", code="github_rate_limit", status_code=429)
    if r.status_code == 404:
        raise DepaiError("Repository / file tidak ditemukan (atau privat dan belum ada akses).", code="github_not_found", status_code=404)
    if r.status_code == 409 and "empty" in r.text.lower():
        raise DepaiError("Repository masih kosong.", code="github_empty", status_code=400)
    if r.status_code >= 400:
        try:
            msg = r.json().get("message", "")
        except ValueError:
            msg = r.text[:200]
        raise DepaiError(f"GitHub menolak permintaan ({r.status_code}): {msg}", code="github_error", status_code=400)
    return r.json() if r.content else {}


@router.get("/repos")
async def list_repos(page: int = 1, q: str = "", user=CurrentUser):
    if q.strip():
        me = await gh(user["id"], "GET", "/user", need_token=True)
        data = await gh(user["id"], "GET", "/search/repositories",
                        params={"q": f"{q.strip()} user:{me['login']} fork:true", "per_page": 50, "page": page})
        items = data.get("items") or []
    else:
        items = await gh(user["id"], "GET", "/user/repos", need_token=True,
                         params={"sort": "updated", "per_page": 50, "page": max(1, page), "affiliation": "owner,collaborator,organization_member"})
    keep = ("full_name", "name", "private", "description", "language", "stargazers_count", "forks_count", "updated_at",
            "default_branch", "html_url", "open_issues_count", "size")
    return {"items": [{k: it.get(k) for k in keep} | {"owner": (it.get("owner") or {}).get("login")} for it in items],
            "page": page, "has_more": len(items) == 50}


@router.get("/repo/{owner}/{repo}")
async def repo_info(owner: str, repo: str, user=CurrentUser):
    _check(owner, repo)
    info = await gh(user["id"], "GET", f"/repos/{owner}/{repo}")
    langs = await gh(user["id"], "GET", f"/repos/{owner}/{repo}/languages")
    branches = await gh(user["id"], "GET", f"/repos/{owner}/{repo}/branches", params={"per_page": 100})
    try:
        commits = await gh(user["id"], "GET", f"/repos/{owner}/{repo}/commits", params={"per_page": 10, "sha": info.get("default_branch")})
    except DepaiError:
        commits = []
    readme = None
    try:
        rd = await gh(user["id"], "GET", f"/repos/{owner}/{repo}/readme")
        readme = base64.b64decode(rd.get("content") or "").decode("utf-8", errors="replace")[:30000]
    except DepaiError:
        pass
    return {
        "full_name": info.get("full_name"), "description": info.get("description"), "private": info.get("private"),
        "html_url": info.get("html_url"), "default_branch": info.get("default_branch"), "stars": info.get("stargazers_count"),
        "forks": info.get("forks_count"), "open_issues": info.get("open_issues_count"), "updated_at": info.get("updated_at"),
        "permissions": info.get("permissions") or {}, "languages": langs, "readme": readme,
        "branches": [b.get("name") for b in branches],
        "commits": [{"sha": c.get("sha", "")[:7], "message": ((c.get("commit") or {}).get("message") or "").split("\n")[0],
                     "author": ((c.get("commit") or {}).get("author") or {}).get("name"), "date": ((c.get("commit") or {}).get("author") or {}).get("date"),
                     "url": c.get("html_url")} for c in commits],
    }


@router.get("/repo/{owner}/{repo}/tree")
async def repo_tree(owner: str, repo: str, ref: str = "", user=CurrentUser):
    _check(owner, repo)
    if not ref:
        ref = (await gh(user["id"], "GET", f"/repos/{owner}/{repo}")).get("default_branch") or "main"
    data = await gh(user["id"], "GET", f"/repos/{owner}/{repo}/git/trees/{ref}", params={"recursive": "1"})
    items = [{"path": t["path"], "type": "dir" if t["type"] == "tree" else "file", "size": t.get("size")}
             for t in data.get("tree") or [] if t.get("type") in ("tree", "blob")]
    return {"ref": ref, "items": items[:20000], "truncated": bool(data.get("truncated")) or len(items) > 20000}


def _decode(content_b64: str) -> tuple[str | None, bool]:
    raw = base64.b64decode(content_b64 or "")
    if b"\x00" in raw[:8000]:
        return None, True
    return raw.decode("utf-8", errors="replace"), False


@router.get("/repo/{owner}/{repo}/file")
async def repo_file(owner: str, repo: str, path: str, ref: str = "", user=CurrentUser):
    _check(owner, repo)
    params = {"ref": ref} if ref else None
    data = await gh(user["id"], "GET", f"/repos/{owner}/{repo}/contents/{path.lstrip('/')}", params=params)
    if isinstance(data, list):
        raise DepaiError("Path ini adalah folder.", status_code=400)
    if (data.get("size") or 0) > TEXT_LIMIT or not data.get("content"):
        return {"path": path, "sha": data.get("sha"), "size": data.get("size"), "content": None, "binary": False, "too_large": True,
                "html_url": data.get("html_url")}
    text, binary = _decode(data["content"])
    return {"path": path, "sha": data.get("sha"), "size": data.get("size"), "content": text, "binary": binary, "too_large": False,
            "html_url": data.get("html_url")}


class CommitIn(BaseModel):
    path: str = Field(min_length=1, max_length=400)
    content: str = Field(max_length=TEXT_LIMIT)
    message: str = Field(min_length=1, max_length=500)
    sha: str | None = None
    branch: str | None = None


@router.put("/repo/{owner}/{repo}/file")
async def commit_file(owner: str, repo: str, body: CommitIn, user=CurrentUser):
    """Commit sungguhan ke GitHub (Contents API) memakai akun GitHub user."""
    _check(owner, repo)
    if ".." in body.path.split("/"):
        raise DepaiError("Path tidak valid.")
    payload = {"message": body.message, "content": base64.b64encode(body.content.encode()).decode()}
    if body.sha:
        payload["sha"] = body.sha
    if body.branch:
        payload["branch"] = body.branch
    data = await gh(user["id"], "PUT", f"/repos/{owner}/{repo}/contents/{body.path.lstrip('/')}", json=payload, need_token=True)
    c = data.get("commit") or {}
    return {"ok": True, "sha": (data.get("content") or {}).get("sha"), "commit_sha": (c.get("sha") or "")[:7], "commit_url": c.get("html_url")}


class AnalyzeIn(BaseModel):
    question: str = Field(default="", max_length=6000)
    ref: str = ""
    paths: list[str] = Field(default_factory=list, max_length=25)
    model: str | None = None


KEY_FILES = ("package.json", "requirements.txt", "pyproject.toml", "go.mod", "Cargo.toml", "composer.json", "pom.xml",
             "build.gradle", "Dockerfile", "docker-compose.yml", "vite.config.js", "next.config.js", "vercel.json", "render.yaml",
             "main.py", "app.py", "index.js", "server.js", "src/main.jsx", "src/App.jsx", "src/index.js", "manage.py")

ANALYZE_SYSTEM = """Kamu adalah DEPAI GitHub Assistant, software architect senior. Kamu menerima data NYATA dari repository GitHub
(struktur file, README, dan isi file). Jawab berdasarkan data itu saja; jika informasi tidak ada di data, katakan terus terang.
Jawab dalam bahasa Indonesia, markdown rapi, sebut path file saat merujuk kode. Bila diminta mengembangkan fitur,
berikan rencana konkret + potongan kode siap pakai per file."""


@router.post("/repo/{owner}/{repo}/analyze")
async def analyze_repo(owner: str, repo: str, body: AnalyzeIn, user=CurrentUser):
    _check(owner, repo)
    from app.api.studio_api import llm_stream, streaming

    async def gen():
        info = await gh(user["id"], "GET", f"/repos/{owner}/{repo}")
        ref = body.ref or info.get("default_branch") or "main"
        yield {"type": "status", "message": "Membaca struktur repository…"}
        tree = await gh(user["id"], "GET", f"/repos/{owner}/{repo}/git/trees/{ref}", params={"recursive": "1"})
        paths = [t["path"] for t in tree.get("tree") or [] if t.get("type") == "blob"]
        skip = ("node_modules/", "dist/", "build/", ".git/", "vendor/", "__pycache__/", ".next/")
        shown = [p for p in paths if not p.startswith(skip) and "/node_modules/" not in p][:600]
        wanted = [p for p in body.paths if p in paths] or [p for p in KEY_FILES if p in paths]
        readme = next((p for p in paths if p.lower() in ("readme.md", "readme", "readme.rst")), None)
        if readme and readme not in wanted:
            wanted.insert(0, readme)
        budget, blocks = 60000, []
        for p in wanted[:25]:
            if budget <= 0:
                break
            yield {"type": "status", "message": f"Membaca {p}…"}
            try:
                f = await gh(user["id"], "GET", f"/repos/{owner}/{repo}/contents/{p}", params={"ref": ref})
                text, binary = _decode(f.get("content") or "") if isinstance(f, dict) else (None, True)
            except DepaiError:
                continue
            if text and not binary:
                text = text[: min(budget, 20000)]
                budget -= len(text)
                blocks.append(f"=== {p} ===\n{text}")
        q = body.question.strip() or ("Analisis repository ini: tujuan, teknologi, arsitektur, struktur folder, kualitas kode, "
                                      "potensi bug/keamanan, dan 5 saran pengembangan paling berdampak.")
        prompt = (f"REPOSITORY: {info.get('full_name')} (branch {ref})\nDeskripsi: {info.get('description') or '-'}\n"
                  f"Bahasa utama: {info.get('language') or '-'} · {len(paths)} file\n\nSTRUKTUR FILE ({len(shown)} ditampilkan):\n"
                  + "\n".join(shown) + "\n\nISI FILE:\n" + "\n\n".join(blocks) + f"\n\nPERTANYAAN / TUGAS:\n{q}")
        yield {"type": "status", "message": f"Menganalisis {len(blocks)} file dengan AI…"}
        async for ev in llm_stream(user, body.model, ANALYZE_SYSTEM, prompt, "github"):
            if ev["type"] == "_text":
                yield {"type": "result", "files_read": [b.split(" ===")[0][4:] for b in blocks], "model_id": ev["model_id"]}
            else:
                yield ev
    return streaming(gen())
