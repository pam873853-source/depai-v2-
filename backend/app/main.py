"""DEPAI AI — FastAPI entrypoint."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

import asyncio
import time
import uuid

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from psycopg import Error as PgError
from pydantic import BaseModel, Field

from app import agent as agent_mod

from app.api.deps import CurrentUser
from app.api import auth, chat, conversations, files_api, models_api, projects_api, settings_api, tools_api, admin_api, github_api, images_api, tts_api, studio_api, memory_api, terminal_api, public_api
from app.core.config import settings
from app.core.errors import DepaiError
from app.core.logging import log, setup_logging
from app.database import db
from app.database.migrate import run_migrations

setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    if os.getenv("AUTO_MIGRATE", "true").lower() in ("1", "true", "yes"):
        await run_migrations()
        log.info("schema.sql diterapkan")
    await db.init_pool()
    yield
    await db.close_pool()


app = FastAPI(title="DEPAI AI API", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Public API v1 tidak memakai cookie sesi (auth = API key AI di header/body) → bebas CSRF
PUBLIC_API_PREFIX = "/api/v1"


@app.middleware("http")
async def security_headers(request: Request, call_next):
    # CSRF: request yang mengubah data wajib membawa header custom (tidak bisa dikirim form lintas situs)
    if request.url.path.startswith("/api/") and not request.url.path.startswith(PUBLIC_API_PREFIX) and request.method not in SAFE_METHODS and request.headers.get("x-depai-client") != "web":
        return JSONResponse({"error": {"code": "csrf", "message": "Header X-DEPAI-Client wajib ada"}}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return resp


MAINTENANCE_EXEMPT = ("/api/health", "/api/maintenance", "/api/admin/", "/api/auth/")


@app.middleware("http")
async def maintenance_guard(request: Request, call_next):
    """Mode maintenance: hanya owner/admin yang bisa memakai DEPAI V2."""
    path = request.url.path
    if path.startswith("/api/") and request.method != "OPTIONS" and not path.startswith(MAINTENANCE_EXEMPT):
        from app.services import maintenance
        state = await maintenance.get_state()
        if state["enabled"] and not admin_api.is_admin_request(request):
            return JSONResponse({"error": {"code": "maintenance", "message": state["message"], "retryable": True},
                                 "maintenance": {"enabled": True, "message": state["message"], "started_at": state["started_at"]}},
                                status_code=503, headers={"Retry-After": "30", "Cache-Control": "no-store"})
    return await call_next(request)


@app.get("/api/maintenance")
async def maintenance_status(request: Request):
    """Status maintenance publik (dipantau frontend secara berkala)."""
    from app.services import maintenance
    state = await maintenance.get_state()
    return JSONResponse({"enabled": state["enabled"], "message": state["message"], "started_at": state["started_at"],
                         "updated_at": state["updated_at"], "admin": admin_api.is_admin_request(request)},
                        headers={"Cache-Control": "no-store"})


@app.exception_handler(DepaiError)
async def depai_error(_: Request, exc: DepaiError):
    return JSONResponse({"error": {"code": exc.code, "message": exc.message, "retryable": exc.retryable}}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(x) for x in first.get("loc", [])[1:])
    return JSONResponse({"error": {"code": "validation_error", "message": f"Input tidak valid: {field} — {first.get('msg', '')}"}}, status_code=422)


@app.exception_handler(PgError)
async def db_error(_: Request, exc: PgError):
    log.exception("database error")
    return JSONResponse({"error": {"code": "database_error", "message": "Terjadi kesalahan database. Coba lagi.", "retryable": True}}, status_code=500)


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    log.exception("unhandled error")
    return JSONResponse({"error": {"code": "internal_error", "message": "Terjadi kesalahan internal. Detail tercatat di log server.", "retryable": True}}, status_code=500)


for r in (auth, chat, conversations, files_api, models_api, projects_api, settings_api, tools_api, admin_api, github_api, images_api, tts_api, studio_api, memory_api, terminal_api, public_api):
    app.include_router(r.router)


@app.get("/api/docs/endpoints")
async def docs_endpoints():
    """Daftar endpoint API DEPAI yang benar-benar terpasang di server ini (dibaca dari OpenAPI FastAPI)."""
    spec = app.openapi()
    groups: dict[str, list] = {}
    for path, ops in spec.get("paths", {}).items():
        for method, op in ops.items():
            if method not in ("get", "post", "put", "patch", "delete"):
                continue
            tag = (op.get("tags") or ["umum"])[0]
            desc = (op.get("description") or "").strip().split("\n")[0]
            groups.setdefault(tag, []).append({"method": method.upper(), "path": path, "summary": op.get("summary") or "",
                                               "description": desc})
    return {"version": spec.get("info", {}).get("version"), "groups": [{"tag": k, "endpoints": v} for k, v in sorted(groups.items())]}


@app.get("/api/health")
async def health():
    db_ok = True
    try:
        await db.fetch_one("SELECT 1")
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "version": "2.0.0", "sandbox": settings.sandbox_backend}


# ---------- COMPUTER MODE / AGENT MODE
class AgentRunIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=50_000)
    repo_url: str | None = Field(default=None, max_length=300)
    github_token: str | None = Field(default=None, max_length=400)
    mode: str = "computer"
    model: str | None = Field(default=None, max_length=200)
    workspace_path: str | None = Field(default=None, max_length=500)
    max_steps: int | None = Field(default=None, ge=1, le=50)
    stream: bool = False


def get_agent_llm():
    """Factory LLM untuk agent — memakai provider OpenRouter + resolusi model DEPAI yang sama dengan chat."""
    from app.agents.runner import ensure_settings
    from app.services import credit_saver, models as model_svc, openrouter, token_saver

    async def factory(user: dict, model_key: str | None):
        user_settings = await ensure_settings(user["id"])
        resolved = await model_svc.resolve(user["id"], model_key or "depai-v2.0", user_settings)
        api_key = await openrouter.get_user_key(user["id"])
        chain = await model_svc.fallback_chain(resolved, need_tools=True)  # hemat kredit: cadangan gratis/termurah

        async def llm(messages: list[dict], tools: list[dict]) -> dict:
            # Hemat token: padatkan hasil/argumen tool lama + prompt caching + batasi reasoning.
            token_saver.compact_agent_messages(messages)
            payload = {"model": resolved.model_id, "messages": token_saver.apply_prompt_cache(messages, resolved.model_id),
                       "tools": tools, "tool_choice": "auto",
                       "temperature": min(resolved.temperature, 0.4), "max_tokens": model_svc.clamp_output_tokens(resolved),
                       **token_saver.reasoning_params(resolved.model_key, resolved.meta)}
            data = await credit_saver.chat(openrouter, api_key, payload, chain)
            choices = data.get("choices") or []
            if not choices:
                raise DepaiError("Model tidak mengembalikan jawaban.", code="empty_response", status_code=502)
            return choices[0].get("message") or {}
        return llm
    return factory


def _agent_allowed(user: dict) -> None:
    allowed = [e.strip().lower() for e in os.getenv("AGENT_ALLOWED_EMAILS", "").split(",") if e.strip()]
    if allowed and (user.get("email") or "").lower() not in allowed:
        raise DepaiError("Akun ini tidak diizinkan memakai Computer Mode.", code="forbidden", status_code=403)
    if os.getenv("AGENT_ENABLED", "true").lower() in ("0", "false", "no"):
        raise DepaiError("Computer Mode dinonaktifkan di server ini.", code="agent_disabled", status_code=403)


@app.post("/api/agent/run")
async def agent_run(body: AgentRunIn, request: Request, user=CurrentUser, llm_factory=Depends(get_agent_llm)):
    _agent_allowed(user)
    if body.mode != "computer":
        raise DepaiError("mode harus 'computer'", code="validation_error", status_code=422)
    repo_url = (body.repo_url or "").strip() or None
    try:
        if repo_url:
            agent_mod.parse_repo_url(repo_url)
    except agent_mod.AgentError as exc:
        raise DepaiError(str(exc), code="invalid_repo_url", status_code=422)
    uid = str(user["id"])
    if any(r.status == "running" for r in agent_mod.runs_for(uid)):
        raise DepaiError("Masih ada agent yang berjalan. Tunggu sampai selesai.", code="agent_busy", status_code=409)

    llm = await llm_factory(user, body.model)
    workspace = None
    if body.workspace_path and body.workspace_path.strip():
        workspace = body.workspace_path.strip()
    elif not repo_url and not agent_mod.find_repo_in_prompt(body.prompt):
        repo_url = agent_mod.DEFAULT_REPO_URL or None  # tanpa link: kerjakan di workspace depai-v2-

    state = agent_mod.RunState(run_id=uuid.uuid4().hex[:12], user_id=uid, prompt=body.prompt[:300],
                               max_steps=body.max_steps or agent_mod.MAX_STEPS)
    agent_mod.RUNS[state.run_id] = state
    agent_mod.USER_RUNS.setdefault(uid, []).append(state.run_id)
    del agent_mod.USER_RUNS[uid][:-10]  # simpan 10 run terakhir per user
    queue: asyncio.Queue = asyncio.Queue()

    def on_log(line: str):
        state.logs.append(line)
        queue.put_nowait({"type": "log", "line": line})

    gh_token = (body.github_token or "").strip() or await github_api.get_user_github_token(user["id"])
    ag = agent_mod.Agent(llm=llm, github_token=gh_token, workspace=workspace, max_steps=state.max_steps, on_log=on_log)
    secrets = ag._secrets()

    async def work() -> dict:
        try:
            res = await ag.run(body.prompt, repo_url=repo_url, state=state)
            state.status, state.files_changed, state.summary, state.commit_url = "done", res["files_changed"], res["summary"], res["commit_url"]
            state.workspace, state.repo_url = res["workspace"], res["repo_url"]
        except (agent_mod.AgentError, DepaiError) as exc:
            state.status, state.error = "error", agent_mod.redact(getattr(exc, "message", str(exc)), secrets)
            on_log(f"[ERROR] {state.error}")
        except Exception as exc:  # pragma: no cover - dicatat di log server
            log.exception("agent run crashed")
            state.status, state.error = "error", f"Agent gagal ({exc.__class__.__name__})."
            on_log(f"[ERROR] {state.error}")
        finally:
            state.finished_at = time.time()
            queue.put_nowait(None)
        return state.public()

    def result_payload() -> dict:
        return {"run_id": state.run_id, "status": state.status, "logs": state.logs, "files_changed": state.files_changed,
                "summary": state.summary, "commit_url": state.commit_url, "repo_url": state.repo_url,
                "workspace": state.workspace, "error": state.error}

    wants_stream = body.stream or "text/event-stream" in request.headers.get("accept", "")
    if not wants_stream:
        await work()
        return result_payload()

    from app.agents.runner import sse
    task = asyncio.create_task(work())

    async def gen():
        yield sse({"type": "start", "run_id": state.run_id})
        while True:
            try:
                ev = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if ev is None:
                break
            yield sse(ev)
        await task
        yield sse({"type": "result", **result_payload()})
        yield sse({"type": "done", "status": state.status})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@app.get("/api/agent/status")
async def agent_status(run_id: str | None = None, user=CurrentUser):
    runs = agent_mod.runs_for(str(user["id"]))
    if run_id:
        r = next((x for x in runs if x.run_id == run_id), None)
        if not r:
            raise DepaiError("Run tidak ditemukan", code="not_found", status_code=404)
        return r.public()
    cur = next((x for x in reversed(runs) if x.status == "running"), None)
    return {
        "status": "running" if cur else "idle",
        "current": cur.public() if cur else None,
        "recent": [x.public(with_logs=False) for x in reversed(runs)][:10],
        "git_available": agent_mod.git_available(),
        "git_mode": "git" if agent_mod.git_available() else "github_api",
        "github_token_configured": bool(os.getenv("GITHUB_TOKEN")),
        "workspace_root": str(agent_mod.WORKSPACE_ROOT),
        "default_repo_url": agent_mod.DEFAULT_REPO_URL,
        "max_steps": agent_mod.MAX_STEPS,
        "shell_timeout": agent_mod.SHELL_TIMEOUT,
    }


# ---------- frontend build (opsional: satu server untuk API + SPA)
DIST = Path(os.getenv("FRONTEND_DIST", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"error": {"code": "not_found", "message": "Endpoint tidak ditemukan"}}, status_code=404)
        f = DIST / full_path
        if full_path and f.is_file() and DIST.resolve() in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
