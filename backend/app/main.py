"""DEPAI AI — FastAPI entrypoint."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg import Error as PgError

from app.api import auth, chat, conversations, files_api, models_api, projects_api, settings_api, tools_api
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


@app.middleware("http")
async def security_headers(request: Request, call_next):
    # CSRF: request yang mengubah data wajib membawa header custom (tidak bisa dikirim form lintas situs)
    if request.url.path.startswith("/api/") and request.method not in SAFE_METHODS and request.headers.get("x-depai-client") != "web":
        return JSONResponse({"error": {"code": "csrf", "message": "Header X-DEPAI-Client wajib ada"}}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return resp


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


for r in (auth, chat, conversations, files_api, models_api, projects_api, settings_api, tools_api):
    app.include_router(r.router)


@app.get("/api/health")
async def health():
    db_ok = True
    try:
        await db.fetch_one("SELECT 1")
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "version": "2.0.0", "sandbox": settings.sandbox_backend}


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
