"""Menjalankan schema.sql (satu file, idempotent) ke DATABASE_URL.

python -m app.database.migrate
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import psycopg

from app.core.config import settings

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"  # backend/app/database/schema.sql


async def run_migrations(dsn: str | None = None) -> None:
    dsn = dsn or settings.database_url
    if not dsn:
        raise RuntimeError("DATABASE_URL belum diatur")
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    async with await psycopg.AsyncConnection.connect(dsn, autocommit=True) as conn:
        await conn.execute(sql)


if __name__ == "__main__":
    asyncio.run(run_migrations())
    print(f"Schema diterapkan dari {SCHEMA_PATH}")
