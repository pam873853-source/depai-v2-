"""Terminal AI real-time: shell PTY sungguhan + asisten AI (model gratis lebih dulu) yang membaca output nyata."""
from __future__ import annotations

import asyncio
import json
import re

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser
from app.core.errors import DepaiError, NotFound
from app.core.logging import log
from app.database import db
from app.database.db import J
from app.security.command_policy import classify
from app.services import credit_saver, openrouter, workspace
from app.services import terminal as term

router = APIRouter(prefix="/api/terminal", tags=["terminal"])
TERMINAL_TAG = "depai:terminal"


class OpenIn(BaseModel):
    project_id: str | None = None
    rows: int = 30
    cols: int = 100


class InputIn(BaseModel):
    data: str = Field(max_length=100_000)
    confirmed: bool = False


class RunIn(BaseModel):
    command: str = Field(min_length=1, max_length=8000)
    confirmed: bool = False


class SizeIn(BaseModel):
    rows: int
    cols: int


class AiIn(BaseModel):
    prompt: str = Field(default="", max_length=4000)
    session_id: str | None = None
    project_id: str | None = None
    mode: str = "command"  # command | explain


def _sess(user, sid: str) -> term.Session:
    s = term.get(user["id"], sid)
    if not s:
        raise NotFound("Sesi terminal tidak ditemukan atau sudah ditutup. Buka sesi baru.")
    return s


async def _workspace_project(user_id) -> dict:
    row = await db.fetch_one("SELECT * FROM projects WHERE user_id=%s AND description=%s ORDER BY created_at LIMIT 1", user_id, TERMINAL_TAG)
    if not row:
        row = await db.fetch_one("INSERT INTO projects (user_id, name, description, source) VALUES (%s,'Terminal DEPAI',%s,'blank') RETURNING *",
                                 user_id, TERMINAL_TAG)
    workspace.working_dir(row["id"])
    return row


async def _log(user_id, project_id, command: str, source: str) -> None:
    try:
        await db.execute("INSERT INTO tool_executions (user_id, project_id, tool_name, arguments, status, finished_at) "
                         "VALUES (%s,%s,'terminal_executor',%s,'success',NOW())", user_id, project_id,
                         J({"command": command[:4000], "source": source}))
    except Exception:
        log.info("log terminal gagal", exc_info=True)


@router.post("/sessions")
async def open_session(body: OpenIn, user=CurrentUser):
    term.reap_idle()
    proj = await workspace.get_project(user["id"], body.project_id) if body.project_id else await _workspace_project(user["id"])
    cwd = workspace.working_dir(proj["id"])
    try:
        s = await term.open_session(user["id"], proj["id"], cwd, body.rows, body.cols)
    except OSError as exc:
        raise DepaiError(f"Gagal membuka terminal di server: {exc}", code="terminal_unavailable")
    return {"session": s.info(), "project": {"id": str(proj["id"]), "name": proj["name"]}}


@router.get("/sessions")
async def list_sessions(user=CurrentUser):
    term.reap_idle()
    return {"items": [s.info() for s in term.SESSIONS.values() if s.user_id == str(user["id"])]}


@router.get("/sessions/{sid}/stream")
async def stream(sid: str, request: Request, user=CurrentUser):
    s = _sess(user, sid)
    q: asyncio.Queue = asyncio.Queue(maxsize=5000)

    async def gen():
        s.listeners.add(q)
        try:
            yield "data: " + json.dumps({"type": "ready", "session": s.info()}) + "\n\n"
            if s.buffer:
                yield "data: " + json.dumps({"type": "out", "data": s.buffer, "replay": True}) + "\n\n"
            if s.closed:
                yield "data: " + json.dumps({"type": "exit", "code": s.exit_code}) + "\n\n"
                return
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        return
                    yield ": ping\n\n"
                    continue
                # gabungkan potongan output yang menumpuk → lebih sedikit event, tetap real-time
                if ev["type"] == "out":
                    while not q.empty() and len(ev["data"]) < 32768:
                        nxt = q.get_nowait()
                        if nxt["type"] != "out":
                            yield "data: " + json.dumps(ev) + "\n\n"
                            ev = nxt
                            break
                        ev = {"type": "out", "data": ev["data"] + nxt["data"]}
                yield "data: " + json.dumps(ev) + "\n\n"
                if ev["type"] == "exit":
                    return
        finally:
            s.listeners.discard(q)
            s.last_active = __import__("time").monotonic()

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@router.post("/sessions/{sid}/input")
async def send_input(sid: str, body: InputIn, user=CurrentUser):
    s = _sess(user, sid)
    res = term.write_input(s, body.data, body.confirmed)
    for line in res.pop("lines", None) or []:
        await _log(user["id"], s.project_id, line, "terminal_keyboard")
    return res


@router.post("/sessions/{sid}/run")
async def run(sid: str, body: RunIn, user=CurrentUser):
    s = _sess(user, sid)
    res = term.run_line(s, body.command, body.confirmed)
    if res.get("ok"):
        await _log(user["id"], s.project_id, body.command, "terminal_command_bar")
    return res


@router.post("/sessions/{sid}/resize")
async def resize(sid: str, body: SizeIn, user=CurrentUser):
    term.resize(_sess(user, sid), body.rows, body.cols)
    return {"ok": True}


@router.post("/sessions/{sid}/interrupt")
async def interrupt(sid: str, user=CurrentUser):
    term.interrupt(_sess(user, sid))
    return {"ok": True}


@router.delete("/sessions/{sid}")
async def close_session(sid: str, user=CurrentUser):
    s = _sess(user, sid)
    try:
        await workspace.sync_index(s.project_id)
    except Exception:
        pass
    return {"closed": term.close(sid)}


# ------------------------------------------------------------------ asisten AI terminal
AI_PROMPT = """Kamu DEPAI Terminal Assistant di shell bash Linux SUNGGUHAN (folder kerja = root project pengguna).
Tugas: ubah permintaan pengguna menjadi perintah shell yang benar, aman, dan langsung bisa dijalankan; atau jelaskan error dari output nyata.
Aturan: jangan pakai sudo; jangan keluar dari folder project; satu baris (gabungkan dengan && bila perlu); jangan mengarang output.
Balas HANYA JSON: {"command": "<perintah atau kosong>", "explanation": "<penjelasan singkat bahasa Indonesia, maks 3 kalimat>"}"""


def _parse(text: str) -> dict:
    m = re.search(r"\{[\s\S]*\}", text or "")
    if m:
        try:
            return json.loads(m.group(0))
        except ValueError:
            pass
    cmd = re.search(r"```(?:bash|sh)?\s*\n?(.+?)```", text or "", re.S)
    return {"command": cmd.group(1).strip() if cmd else "", "explanation": (text or "").strip()[:600]}


@router.post("/ai")
async def ai(body: AiIn, user=CurrentUser):
    s = term.get(user["id"], body.session_id) if body.session_id else None
    pid = (s.project_id if s else None) or body.project_id
    if pid:
        await workspace.get_project(user["id"], pid)
    api_key = await openrouter.get_user_key(user["id"])
    models = await openrouter.list_models()
    chain = credit_saver.free_models(models, need_tools=False)[:4]
    try:
        from app.agents.profiles import PROFILES, auto_base_model
        cheap = auto_base_model(PROFILES["depai-v2"], models)
        if cheap and cheap not in chain:
            chain.append(cheap)
    except Exception:
        pass
    if not chain:
        raise DepaiError("Belum ada model AI yang tersedia untuk asisten terminal.", code="no_model")
    ctx = []
    if pid:
        ctx.append("STRUKTUR PROJECT:\n" + workspace.tree_text(pid, 80))
    if s:
        ctx.append("OUTPUT TERMINAL TERAKHIR (nyata):\n" + term.tail(s, 3500 if body.mode == "explain" else 1500))
    task = body.prompt.strip() or ("Jelaskan error/output terakhir dan beri perintah perbaikan bila ada." if body.mode == "explain" else "")
    if not task:
        raise DepaiError("Tulis dulu apa yang ingin kamu lakukan di terminal.")
    payload = {"max_tokens": 400, "temperature": 0.1, "messages": [
        {"role": "system", "content": AI_PROMPT}, {"role": "user", "content": "\n\n".join(ctx + [f"PERMINTAAN: {task}"])}]}
    data = await credit_saver.chat(openrouter, api_key, {**payload, "model": chain[0]}, chain)
    out = _parse(data["choices"][0]["message"].get("content") or "")
    command = str(out.get("command") or "").strip().strip("`").strip()
    v = classify(command) if command else None
    return {"command": command, "explanation": str(out.get("explanation") or "").strip(), "model": data.get("model"),
            "policy": {"action": v.action, "reason": v.reason} if v else None}
