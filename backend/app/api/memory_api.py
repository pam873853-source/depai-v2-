"""DEPAI Memory API — lihat, tambah, ubah, pin, hapus memori & nyalakan/matikan fitur."""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser
from app.core.errors import NotFound
from app.database import db
from app.services import memory as memory_svc
from app.services import workspace

router = APIRouter(prefix="/api/memory", tags=["memory"])


class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    kind: str | None = None
    project_id: str | None = None
    pinned: bool = False


class MemoryPatch(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=500)
    kind: str | None = None
    pinned: bool | None = None
    project_id: str | None = None
    clear_project: bool = False


class MemorySettings(BaseModel):
    enabled: bool


async def _own(user_id, mid: str) -> dict:
    row = await db.fetch_one("SELECT * FROM user_memories WHERE id=%s AND user_id=%s", mid, user_id)
    if not row:
        raise NotFound("Memori tidak ditemukan")
    return row


@router.get("")
async def list_memory(project_id: str | None = None, scope: str = "all", user=CurrentUser):
    items = await memory_svc.list_items(user["id"], project_id, scope)
    return {"enabled": await memory_svc.enabled(user["id"]), "items": [memory_svc.public(r) for r in items]}


@router.post("")
async def add_memory(body: MemoryIn, user=CurrentUser):
    if body.project_id:
        await workspace.get_project(user["id"], body.project_id)
    row = await memory_svc.add(user["id"], body.content, kind=body.kind, project_id=body.project_id, source="manual", pinned=body.pinned)
    return memory_svc.public(row)


@router.patch("/{mid}")
async def patch_memory(mid: str, body: MemoryPatch, user=CurrentUser):
    row = await _own(user["id"], mid)
    content = " ".join(body.content.split()) if body.content is not None else row["content"]
    kind = body.kind if body.kind in memory_svc.KINDS else row["kind"]
    pinned = row["pinned"] if body.pinned is None else body.pinned
    project_id = None if body.clear_project else (body.project_id or row["project_id"])
    if body.project_id:
        await workspace.get_project(user["id"], body.project_id)
    row = await db.fetch_one("UPDATE user_memories SET content=%s, kind=%s, pinned=%s, project_id=%s, updated_at=NOW() WHERE id=%s RETURNING *",
                             content, kind, pinned, project_id, mid)
    return memory_svc.public(row)


@router.delete("/{mid}")
async def delete_memory(mid: str, user=CurrentUser):
    await _own(user["id"], mid)
    await db.execute("DELETE FROM user_memories WHERE id=%s", mid)
    return {"ok": True}


@router.delete("")
async def clear_memory(project_id: str | None = None, user=CurrentUser):
    if project_id:
        n = await db.fetch_one("WITH d AS (DELETE FROM user_memories WHERE user_id=%s AND project_id=%s RETURNING 1) SELECT COUNT(*) AS n FROM d",
                               user["id"], project_id)
    else:
        n = await db.fetch_one("WITH d AS (DELETE FROM user_memories WHERE user_id=%s RETURNING 1) SELECT COUNT(*) AS n FROM d", user["id"])
    return {"deleted": n["n"]}


@router.put("/settings")
async def memory_settings(body: MemorySettings, user=CurrentUser):
    await db.execute("INSERT INTO user_settings (user_id, memory_enabled) VALUES (%s,%s) "
                     "ON CONFLICT (user_id) DO UPDATE SET memory_enabled=EXCLUDED.memory_enabled", user["id"], body.enabled)
    return {"enabled": body.enabled}
