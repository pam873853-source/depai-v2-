from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agents.runner import STOP_FLAGS, run_chat, sse
from app.api.deps import CurrentUser
from app.core.errors import DepaiError
from app.core.logging import log
from app.database import db

router = APIRouter(prefix="/api/chat", tags=["chat"])


class Attachment(BaseModel):
    file_id: str


class ChatIn(BaseModel):
    conversation_id: str | None = None
    message: str = Field(default="", max_length=200_000)
    model: str | None = None
    mode: str = "normal"
    attachments: list[Attachment] = []
    project_id: str | None = None
    regenerate: bool = False
    edit_message_id: str | None = None
    voice: bool = False  # mode telepon suara: jawaban singkat & natural untuk dibacakan


@router.post("/stream")
async def stream(body: ChatIn, user=CurrentUser):
    req = body.model_dump()
    req["attachments"] = [a for a in req["attachments"]]

    async def gen():
        try:
            async for ev in run_chat(user, req):
                yield sse(ev)
        except DepaiError as exc:
            yield sse({"type": "error", "message": exc.message, "code": exc.code, "retryable": exc.retryable})
            yield sse({"type": "done", "status": "error"})
        except Exception:
            log.exception("stream failed")
            yield sse({"type": "error", "message": "Terjadi kesalahan internal.", "code": "internal_error", "retryable": True})
            yield sse({"type": "done", "status": "error"})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@router.post("/stop/{message_id}")
async def stop(message_id: str, user=CurrentUser):
    m = await db.fetch_one("SELECT id FROM messages WHERE id=%s AND user_id=%s AND status='streaming'", message_id, user["id"])
    if m:
        STOP_FLAGS.add(str(m["id"]))
    return {"ok": True, "stopping": bool(m)}
