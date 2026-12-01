"""Mode maintenance DEPAI V2 — status disimpan di database (berlaku untuk semua instance server).

Saat aktif, semua endpoint /api/* (kecuali health, status maintenance, auth, admin) menolak
request dengan 503 — kecuali request dari owner/admin (header X-DEPAI-Admin-User/Pass yang valid).
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from app.core.logging import log
from app.database import db

KEY = "maintenance"
DEFAULT_MESSAGE = "DEPAI V2 sedang dalam perbaikan. Kami akan segera kembali — terima kasih atas kesabarannya."
CACHE_TTL = 2.0  # detik; sumber kebenaran tetap database
_cache: dict = {"at": 0.0, "state": None}
_table_ready = False

_DDL = """CREATE TABLE IF NOT EXISTS app_settings (
    key         VARCHAR(100) PRIMARY KEY,
    value       JSONB        NOT NULL DEFAULT '{}'::jsonb,
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
)"""


def _off() -> dict:
    return {"enabled": False, "message": DEFAULT_MESSAGE, "started_at": None, "updated_at": None, "updated_by": None}


async def _ensure_table() -> None:
    global _table_ready
    if not _table_ready:
        await db.execute(_DDL)
        _table_ready = True


async def get_state(fresh: bool = False) -> dict:
    now = time.monotonic()
    if not fresh and _cache["state"] is not None and now - _cache["at"] < CACHE_TTL:
        return _cache["state"]
    try:
        await _ensure_table()
        row = await db.fetch_one("SELECT value, updated_at FROM app_settings WHERE key = %s", KEY)
        state = _off()
        if row:
            state.update({k: v for k, v in (row["value"] or {}).items() if k in state})
            state["updated_at"] = row["updated_at"].isoformat() if row.get("updated_at") else None
        state["enabled"] = bool(state["enabled"])
        state["message"] = state["message"] or DEFAULT_MESSAGE
    except Exception:
        log.exception("gagal membaca status maintenance")
        state = _cache["state"] or _off()  # pakai status terakhir yang diketahui
    _cache.update(at=now, state=state)
    return state


async def set_state(enabled: bool, message: str | None, by: str) -> dict:
    await _ensure_table()
    cur = await get_state(fresh=True)
    started = cur.get("started_at") if (cur["enabled"] and enabled) else (datetime.now(timezone.utc).isoformat() if enabled else None)
    value = {"enabled": bool(enabled), "message": (message or "").strip() or DEFAULT_MESSAGE,
             "started_at": started, "updated_by": by}
    await db.execute(
        "INSERT INTO app_settings (key, value, updated_at) VALUES (%s, %s, NOW()) "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()", KEY, db.J(value))
    log.info("maintenance %s oleh %s", "AKTIF" if enabled else "NONAKTIF", by)
    return await get_state(fresh=True)
