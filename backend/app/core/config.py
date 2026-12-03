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
    # Penghemat token (lihat app/services/token_saver.py)
    prompt_cache: bool = field(default_factory=lambda: _bool("PROMPT_CACHE", True))
    chat_history_max_tokens: int = field(default_factory=lambda: _int("CHAT_HISTORY_MAX_TOKENS", 6000))
    history_msg_chars: int = field(default_factory=lambda: _int("HISTORY_MSG_CHARS", 2500))
    history_keep_full: int = field(default_factory=lambda: _int("HISTORY_KEEP_FULL", 4))
    summary_min_tokens: int = field(default_factory=lambda: _int("SUMMARY_MIN_TOKENS", 1200))
    summary_model: str = field(default_factory=lambda: os.getenv("SUMMARY_MODEL", ""))
    agent_keep_tool_results: int = field(default_factory=lambda: _int("AGENT_KEEP_TOOL_RESULTS", 4))
    agent_old_tool_chars: int = field(default_factory=lambda: _int("AGENT_OLD_TOOL_CHARS", 600))
    agent_old_args_chars: int = field(default_factory=lambda: _int("AGENT_OLD_ARGS_CHARS", 400))
    tool_output_chars: int = field(default_factory=lambda: _int("TOOL_OUTPUT_CHARS", 8000))
    project_tree_entries: int = field(default_factory=lambda: _int("PROJECT_TREE_ENTRIES", 120))
    search_page_chars: int = field(default_factory=lambda: _int("SEARCH_PAGE_CHARS", 2500))
    reasoning_effort_v2: str = field(default_factory=lambda: os.getenv("REASONING_EFFORT_V2", "low"))
    reasoning_effort_v20: str = field(default_factory=lambda: os.getenv("REASONING_EFFORT_V20", "medium"))
    # Hemat kredit OpenRouter (lihat app/services/credit_saver.py)
    credit_saver: bool = field(default_factory=lambda: _bool("CREDIT_SAVER", True))
    credit_saver_prefer_free: bool = field(default_factory=lambda: _bool("CREDIT_SAVER_PREFER_FREE", True))
    credit_saver_max_output_v2: int = field(default_factory=lambda: _int("CREDIT_SAVER_MAX_OUTPUT_V2", 1200))
    credit_saver_max_output_v20: int = field(default_factory=lambda: _int("CREDIT_SAVER_MAX_OUTPUT_V20", 3200))
    credit_saver_agent_steps: int = field(default_factory=lambda: _int("CREDIT_SAVER_AGENT_STEPS", 12))
    credit_saver_history_tokens: int = field(default_factory=lambda: _int("CREDIT_SAVER_HISTORY_TOKENS", 320))
    credit_saver_msg_chars: int = field(default_factory=lambda: _int("CREDIT_SAVER_MSG_CHARS", 500))
    credit_saver_keep_full: int = field(default_factory=lambda: _int("CREDIT_SAVER_KEEP_FULL", 2))
    credit_saver_summary_tokens: int = field(default_factory=lambda: _int("CREDIT_SAVER_SUMMARY_TOKENS", 250))
    credit_saver_summary_words: int = field(default_factory=lambda: _int("CREDIT_SAVER_SUMMARY_WORDS", 70))
    # Chat super hemat: prompt sistem ringkas (±120 token) + batas jawaban untuk obrolan ringan
    chat_lite_prompt: bool = field(default_factory=lambda: _bool("CHAT_LITE_PROMPT", True))
    chat_short_max_output: int = field(default_factory=lambda: _int("CHAT_SHORT_MAX_OUTPUT", 140))
    # DEPAI tahu segalanya: pencarian web otomatis untuk berita/viral/kasus terkini (tanpa harus Search Mode)
    auto_web_search: bool = field(default_factory=lambda: _bool("AUTO_WEB_SEARCH", True))
    # Batas token jawaban untuk penjelasan mendalam (sains/astronomi) & rangkuman berita
    knowledge_max_output: int = field(default_factory=lambda: _int("KNOWLEDGE_MAX_OUTPUT", 3000))
    # Jawaban singkat ("jelaskan singkat …"): prompt mini, tanpa memori/riwayat panjang, output dibatasi
    brief_mode: bool = field(default_factory=lambda: _bool("BRIEF_MODE", True))
    brief_max_output: int = field(default_factory=lambda: _int("BRIEF_MAX_OUTPUT", 260))
    brief_history_tokens: int = field(default_factory=lambda: _int("BRIEF_HISTORY_TOKENS", 0))
    memory_block_chars_lite: int = field(default_factory=lambda: _int("MEMORY_BLOCK_CHARS_LITE", 300))
    memory_enabled: bool = field(default_factory=lambda: _bool("DEPAI_MEMORY", True))
    terminal_timeout: int = field(default_factory=lambda: _int("TERMINAL_TIMEOUT", 900))
    terminal_max_output: int = field(default_factory=lambda: _int("TERMINAL_MAX_OUTPUT", 2_000_000))
    voice_call_max_tokens: int = field(default_factory=lambda: _int("VOICE_CALL_MAX_TOKENS", 260))
    app_port: int = field(default_factory=lambda: _int("PORT", 8000))

    @property
    def is_production(self) -> bool:
        return self.env == "production"


settings = Settings()
