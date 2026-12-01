"""Entrypoint Vercel Serverless Function (Python) untuk backend FastAPI DEPAI AI.

Vercel me-route semua /api/* ke file ini (lihat vercel.json).
Filesystem Vercel read-only kecuali /tmp, jadi DATA_DIR diarahkan ke /tmp
(bersifat sementara — file upload/project TIDAK permanen di Vercel).
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("DATA_DIR", "/tmp/depai-data")
os.environ.setdefault("APP_ENV", "production")
os.environ.setdefault("COOKIE_SECURE", "true")
# Frontend disajikan oleh CDN Vercel, bukan oleh FastAPI
os.environ.setdefault("FRONTEND_DIST", "/nonexistent")

from app.main import app  # noqa: E402,F401
