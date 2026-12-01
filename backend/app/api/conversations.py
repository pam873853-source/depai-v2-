from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser
from app.core.errors import NotFound
from app.database import db

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


class ConvPatch(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    is_pinned: bool | None = None
    is_archived: bool | None = None


@router.get("")
async def list_conversations(q: str = "", project_id: str | None = None, limit: int = 200, user=CurrentUser):
    sql = ("SELECT c.id, c.title, c.model_key, c.mode, c.project_id, c.is_pinned, c.created_at, c.updated_at "
           "FROM conversations c WHERE c.user_id=%s AND NOT c.is_archived")
    params: list = [user["id"]]
    if q:
        sql += (" AND (c.title ILIKE %s OR EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id=c.id AND m.content ILIKE %s))")
        params += [f"%{q}%", f"%{q}%"]
    if project_id:
        sql += " AND c.project_id=%s"
        params.append(project_id)
    sql += " ORDER BY c.is_pinned DESC, c.updated_at DESC LIMIT %s"
    params.append(min(limit, 500))
    return {"items": await db.fetch_all(sql, *params)}


@router.get("/{cid}")
async def get_conversation(cid: str, user=CurrentUser):
    c = await db.fetch_one("SELECT * FROM conversations WHERE id=%s AND user_id=%s", cid, user["id"])
    if not c:
        raise NotFound("Percakapan tidak ditemukan")
    msgs = await db.fetch_all(
        "SELECT id, role, content, model_key, model_id, mode, status, attachments, sources, tool_events, error_message, "
        "prompt_tokens, completion_tokens, created_at FROM messages WHERE conversation_id=%s ORDER BY created_at", cid)
    return {"conversation": c, "messages": msgs}


@router.patch("/{cid}")
async def patch_conversation(cid: str, body: ConvPatch, user=CurrentUser):
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if fields:
        sets = ", ".join(f"{k}=%s" for k in fields)
        await db.execute(f"UPDATE conversations SET {sets} WHERE id=%s AND user_id=%s", *fields.values(), cid, user["id"])
    return {"ok": True}


@router.delete("/{cid}")
async def delete_conversation(cid: str, user=CurrentUser):
    n = await db.execute("DELETE FROM conversations WHERE id=%s AND user_id=%s", cid, user["id"])
    if not n:
        raise NotFound("Percakapan tidak ditemukan")
    return {"ok": True}


@router.delete("")
async def delete_all(user=CurrentUser):
    n = await db.execute("DELETE FROM conversations WHERE user_id=%s", user["id"])
    return {"ok": True, "deleted": n}
