"""Pool koneksi PostgreSQL (Neon) berbasis psycopg 3 async."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from app.core.config import settings

_pool: AsyncConnectionPool | None = None


async def init_pool(dsn: str | None = None) -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        dsn = dsn or settings.database_url
        if not dsn:
            raise RuntimeError("DATABASE_URL belum diatur. Lihat .env.example")
        _pool = AsyncConnectionPool(
            dsn, min_size=1, max_size=10, open=False,
            kwargs={"row_factory": dict_row, "autocommit": True, "prepare_threshold": None},
        )
        await _pool.open(wait=True, timeout=30)
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


@asynccontextmanager
async def connection() -> AsyncIterator[Any]:
    if _pool is None:
        await init_pool()
    assert _pool is not None
    async with _pool.connection() as conn:
        yield conn


@asynccontextmanager
async def transaction() -> AsyncIterator[Any]:
    async with connection() as conn:
        async with conn.transaction():
            yield conn


async def fetch_one(sql: str, *params: Any) -> dict | None:
    async with connection() as conn:
        cur = await conn.execute(sql, params)
        return await cur.fetchone()


async def fetch_all(sql: str, *params: Any) -> list[dict]:
    async with connection() as conn:
        cur = await conn.execute(sql, params)
        return await cur.fetchall()


async def execute(sql: str, *params: Any) -> int:
    async with connection() as conn:
        cur = await conn.execute(sql, params)
        return cur.rowcount


def J(value: Any) -> Jsonb:
    """Bungkus nilai Python menjadi JSONB."""
    return Jsonb(value)
