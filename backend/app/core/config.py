"""Konfigurasi DEPAI — seluruh nilai berasal dari environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # muat .env (backend/.env lalu root .env) bila ada; env var asli tetap prioritas
    from dotenv import load_dotenv
    _here = Path(__file__).resolve().parents[2]
    load_dotenv(_here / ".env", override=False)
    load_dotenv(_here.parent / ".env", override=False)
except ImportError:  # pragma: no cover
    pass


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    app_name: str = "DEPAI AI"
    env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", ""))
    encryption_key: str = field(default_factory=lambda: os.getenv("ENCRYPTION_KEY", ""))
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", "/tmp/depai-data" if os.getenv("VERCEL") else "./data")).resolve())
    cors_origins: list[str] = field(
        default_factory=lambda: [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
    )
    cookie_secure: bool = field(default_factory=lambda: _bool("COOKIE_SECURE", False))
    cookie_samesite: str = field(default_factory=lambda: os.getenv("COOKIE_SAMESITE", "lax"))
    session_days: int = field(default_factory=lambda: _int("SESSION_DAYS", 14))
    allow_registration: bool = field(default_factory=lambda: _bool("ALLOW_REGISTRATION", True))

    # OpenRouter
    openrouter_base_url: str = field(default_factory=lambda: os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"))
    openrouter_app_url: str = field(default_factory=lambda: os.getenv("OPENROUTER_APP_URL", "http://localhost:5173"))
    openrouter_timeout: int = field(default_factory=lambda: _int("OPENROUTER_TIMEOUT", 180))
    # Kunci server-wide opsional (fallback bila user belum menyimpan kunci sendiri)
    openrouter_server_key: str = field(default_factory=lambda: os.getenv("OPENROUTER_API_KEY", ""))

    # Web search (opsional; fallback = plugin web OpenRouter)
    tavily_api_key: str = field(default_factory=lambda: os.getenv("TAVILY_API_KEY", ""))
    brave_api_key: str = field(default_factory=lambda: os.getenv("BRAVE_API_KEY", ""))
    searxng_url: str = field(default_factory=lambda: os.getenv("SEARXNG_URL", ""))
    search_fallback_model: str = field(default_factory=lambda: os.getenv("SEARCH_FALLBACK_MODEL", ""))

    # Upload & ZIP
    max_upload_mb: int = field(default_factory=lambda: _int("MAX_UPLOAD_MB", 50))
    max_extract_mb: int = field(default_factory=lambda: _int("MAX_EXTRACT_MB", 300))
    max_archive_files: int = field(default_factory=lambda: _int("MAX_ARCHIVE_FILES", 5000))
    max_compression_ratio: int = field(default_factory=lambda: _int("MAX_COMPRESSION_RATIO", 200))

    # Sandbox
    sandbox_backend: str = field(default_factory=lambda: os.getenv("SANDBOX_BACKEND", "local"))  # local | docker
    sandbox_docker_image: str = field(default_factory=lambda: os.getenv("SANDBOX_DOCKER_IMAGE", "depai-sandbox:latest"))
    sandbox_timeout: int = field(default_factory=lambda: _int("SANDBOX_TIMEOUT", 120))
    sandbox_max_output: int = field(default_factory=lambda: _int("SANDBOX_MAX_OUTPUT", 20000))
    sandbox_memory_mb: int = field(default_factory=lambda: _int("SANDBOX_MEMORY_MB", 1024))
    sandbox_allow_network: bool = field(default_factory=lambda: _bool("SANDBOX_ALLOW_NETWORK", True))
    api_tester_allow_localhost: bool = field(default_factory=lambda: _bool("API_TESTER_ALLOW_LOCALHOST", True))
    app_port: int = field(default_factory=lambda: _int("PORT", 8000))

    @property
    def is_production(self) -> bool:
        return self.env == "production"


settings = Settings()
