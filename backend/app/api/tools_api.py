from fastapi import APIRouter

from app.agents.runner import execute_tool
from app.api.deps import CurrentUser
from app.core.errors import DepaiError, NotFound
from app.database import db
from app.tools.registry import TOOLS

router = APIRouter(prefix="/api/tools", tags=["tools"])


@router.get("")
async def list_tools(user=CurrentUser):
    return {"items": [{"name": t.name, "label": t.label, "description": t.description, "requires_approval": bool(t.approval)} for t in TOOLS.values()]}


@router.get("/executions")
async def executions(conversation_id: str | None = None, project_id: str | None = None, status: str | None = None, user=CurrentUser):
    sql = "SELECT * FROM tool_executions WHERE user_id=%s"
    params: list = [user["id"]]
    for col, val in (("conversation_id", conversation_id), ("project_id", project_id), ("status", status)):
        if val:
            sql += f" AND {col}=%s"
            params.append(val)
    return {"items": await db.fetch_all(sql + " ORDER BY started_at DESC LIMIT 200", *params)}


@router.post("/executions/{eid}/approve")
async def approve(eid: str, user=CurrentUser):
    ex = await db.fetch_one("SELECT * FROM tool_executions WHERE id=%s AND user_id=%s", eid, user["id"])
    if not ex:
        raise NotFound("Eksekusi tidak ditemukan")
    if ex["status"] != "awaiting_approval":
        raise DepaiError("Eksekusi ini tidak sedang menunggu persetujuan")
    await db.execute("UPDATE tool_executions SET status='running' WHERE id=%s", eid)
    _, status, res, _ = await execute_tool(user["id"], ex["tool_name"], ex["arguments"], project_id=ex["project_id"],
                                           conversation_id=ex["conversation_id"], message_id=ex["message_id"], approved=True, execution_id=eid)
    return {"status": status, "ok": res.ok if res else False, "output": (res.output if res else "")[:20000]}


@router.post("/executions/{eid}/reject")
async def reject(eid: str, user=CurrentUser):
    n = await db.execute("UPDATE tool_executions SET status='rejected', finished_at=NOW() WHERE id=%s AND user_id=%s AND status='awaiting_approval'",
                         eid, user["id"])
    if not n:
        raise DepaiError("Eksekusi tidak bisa ditolak")
    return {"ok": True}
