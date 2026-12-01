import re
import shutil
import time

from fastapi import APIRouter, File, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser
from app.core.errors import DepaiError, NotFound
from app.database import db
from app.security.archives import create_zip
from app.security.command_policy import classify
from app.security.paths import normalize_rel, safe_join
from app.services import files as files_svc
from app.services import sandbox, workspace

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=5000)
    review_mode: str | None = None


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    review_mode: str | None = None


class FileWrite(BaseModel):
    path: str
    content: str = Field(max_length=5_000_000)


class PathIn(BaseModel):
    path: str


class RenameIn(BaseModel):
    path: str
    new_path: str


class TerminalIn(BaseModel):
    command: str = Field(max_length=4000)
    cwd: str = ""
    confirmed: bool = False
    background: bool = False
    timeout: int | None = None


@router.get("")
async def list_projects(user=CurrentUser):
    return {"items": await db.fetch_all(
        "SELECT p.*, (SELECT COUNT(*) FROM file_changes fc WHERE fc.project_id=p.id AND fc.status='pending') AS pending_changes "
        "FROM projects p WHERE user_id=%s ORDER BY updated_at DESC", user["id"])}


@router.post("")
async def create_project(body: ProjectIn, user=CurrentUser):
    p = await db.fetch_one("INSERT INTO projects (user_id, name, description, review_mode) VALUES (%s,%s,%s,%s) RETURNING *",
                           user["id"], body.name.strip(), body.description, body.review_mode if body.review_mode in ("auto", "manual") else "auto")
    workspace.working_dir(p["id"])
    return {"project": p}


@router.get("/{pid}")
async def get_project(pid: str, user=CurrentUser):
    p = await workspace.get_project(user["id"], pid)
    files = await db.fetch_all("SELECT path, size_bytes, language, is_binary, in_original, is_modified, updated_at FROM project_files "
                               "WHERE project_id=%s ORDER BY path", pid)
    exports_dir = workspace.project_root(pid) / "exports"
    exports = sorted([{"name": e.name, "size": e.stat().st_size, "url": f"/api/projects/{pid}/exports/{e.name}"}
                      for e in exports_dir.glob("*.zip")], key=lambda x: x["name"], reverse=True) if exports_dir.exists() else []
    return {"project": p, "files": files, "has_original": workspace.original_dir(pid).exists(), "exports": exports}


@router.patch("/{pid}")
async def patch_project(pid: str, body: ProjectPatch, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if "review_mode" in fields and fields["review_mode"] not in ("auto", "manual"):
        raise DepaiError("review_mode harus auto atau manual")
    if fields:
        sets = ", ".join(f"{k}=%s" for k in fields)
        await db.execute(f"UPDATE projects SET {sets} WHERE id=%s", *fields.values(), pid)
    return {"ok": True}


@router.delete("/{pid}")
async def delete_project(pid: str, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    sandbox.stop_background(pid)
    await db.execute("DELETE FROM projects WHERE id=%s", pid)
    workspace.delete_project_files(pid)
    return {"ok": True}


# ---------- files
@router.get("/{pid}/file")
async def read_file(pid: str, path: str, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    return {"path": normalize_rel(path), "content": workspace.read_text(pid, path), "language": workspace.language_of(path)}


@router.put("/{pid}/file")
async def write_file(pid: str, body: FileWrite, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    path = normalize_rel(body.path)
    before = workspace.current_content(pid, path) if safe_join(workspace.working_dir(pid), path).is_file() else None
    if before == body.content:
        return {"ok": True, "changed": False}
    ch = await workspace.record_change(pid, user["id"], path, before, body.content, author="user", summary="Diedit manual di editor")
    await workspace.sync_index(pid)
    return {"ok": True, "changed": True, "change_id": ch["id"]}


@router.post("/{pid}/folder")
async def make_folder(pid: str, body: PathIn, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    d = safe_join(workspace.working_dir(pid), body.path)
    d.mkdir(parents=True, exist_ok=True)
    keep = d / ".gitkeep"
    if not any(d.iterdir()):
        keep.write_text("")
    await workspace.sync_index(pid)
    return {"ok": True}


@router.post("/{pid}/delete")
async def delete_path(pid: str, body: PathIn, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    target = safe_join(workspace.working_dir(pid), body.path)
    if not target.exists() or target == workspace.working_dir(pid).resolve():
        raise NotFound("Path tidak ditemukan")
    if target.is_dir():
        shutil.rmtree(target)
    else:
        try:
            before = workspace.read_text(pid, body.path)
            await workspace.record_change(pid, user["id"], body.path, before, None, author="user", summary="Dihapus manual")
        except DepaiError:
            target.unlink()
    await workspace.sync_index(pid)
    return {"ok": True}


@router.post("/{pid}/rename")
async def rename_path(pid: str, body: RenameIn, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    src = safe_join(workspace.working_dir(pid), body.path)
    dst = safe_join(workspace.working_dir(pid), body.new_path)
    if not src.exists():
        raise NotFound("Path asal tidak ditemukan")
    if dst.exists():
        raise DepaiError("Path tujuan sudah ada")
    dst.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dst)
    await workspace.sync_index(pid)
    return {"ok": True}


@router.post("/{pid}/upload")
async def upload_into(pid: str, files: list[UploadFile] = File(...), dir: str = "", user=CurrentUser):
    """Upload file ke project. ZIP pada project kosong → menjadi Original Project."""
    p = await workspace.get_project(user["id"], pid)
    results = []
    for up in files:
        row = await files_svc.save_upload(user["id"], up, project_id=pid)
        if row["category"] == "archive" and p["file_count"] == 0:
            r = await files_svc.import_archive_as_project(user["id"], row["id"], project_id=pid)
            await db.execute("UPDATE projects SET source='zip', original_upload_id=%s WHERE id=%s", row["id"], pid)
            results.append({"name": row["original_name"], "imported": r["report"]})
            continue
        f = await files_svc.get_file(user["id"], row["id"])
        dest = safe_join(workspace.working_dir(pid), f"{normalize_rel(dir)}/{f['original_name']}" if dir else f["original_name"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(files_svc.file_path(f), dest)
        results.append({"name": row["original_name"], "path": str(dest.relative_to(workspace.working_dir(pid).resolve()))})
    await workspace.sync_index(pid)
    return {"results": results}


# ---------- changes, diff, undo
@router.get("/{pid}/changes")
async def list_changes(pid: str, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    return {"items": await db.fetch_all(
        "SELECT id, path, change_type, diff, summary, author, status, created_at, resolved_at FROM file_changes "
        "WHERE project_id=%s ORDER BY created_at DESC LIMIT 500", pid)}


@router.post("/{pid}/changes/{cid}/{action}")
async def change_action(pid: str, cid: str, action: str, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    if action == "apply":
        return await workspace.apply_change(user["id"], cid)
    if action == "reject":
        return await workspace.reject_change(user["id"], cid)
    if action == "revert":
        return await workspace.revert_change(user["id"], cid)
    raise DepaiError("Aksi tidak dikenal")


@router.get("/{pid}/diff")
async def diff(pid: str, path: str, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    return {"diff": workspace.diff_against_original(pid, path)}


@router.post("/{pid}/reset")
async def reset(pid: str, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    workspace.reset_to_original(pid)
    await db.execute("UPDATE file_changes SET status='reverted', resolved_at=NOW() WHERE project_id=%s AND status IN ('applied','pending')", pid)
    await workspace.sync_index(pid)
    return {"ok": True}


# ---------- export
@router.post("/{pid}/export")
async def export(pid: str, user=CurrentUser):
    p = await workspace.get_project(user["id"], pid)
    base = re.sub(r"[^\w.-]", "_", p["name"])[:60] or "project"
    name = f"{base}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    out = workspace.project_root(pid) / "exports" / name
    count = create_zip(workspace.working_dir(pid), out)
    return {"name": name, "files": count, "url": f"/api/projects/{pid}/exports/{name}"}


@router.get("/{pid}/exports/{name}")
async def download_export(pid: str, name: str, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    f = safe_join(workspace.project_root(pid) / "exports", name)
    if not f.is_file():
        raise NotFound("File export tidak ditemukan")
    return FileResponse(f, media_type="application/zip", filename=name)


@router.get("/{pid}/raw")
async def raw_file(pid: str, path: str, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    f = safe_join(workspace.working_dir(pid), path)
    if not f.is_file():
        raise NotFound("File tidak ditemukan")
    return FileResponse(f, filename=f.name)


# ---------- terminal sandbox
@router.post("/{pid}/terminal")
async def terminal(pid: str, body: TerminalIn, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    v = classify(body.command)
    if v.action == "block":
        raise DepaiError(f"Perintah diblokir: {v.reason}")
    if v.action == "approve" and not body.confirmed:
        return {"requires_confirmation": True, "reason": v.reason}
    row = await db.fetch_one("INSERT INTO tool_executions (user_id, project_id, tool_name, arguments, requires_approval, status) "
                             "VALUES (%s,%s,'terminal_executor',%s,%s,'running') RETURNING id",
                             user["id"], pid, db.J({"command": body.command, "source": "user_terminal"}), v.action == "approve")
    cwd = safe_join(workspace.working_dir(pid), body.cwd)
    if body.background:
        info = await sandbox.start_background(pid, body.command, cwd, workspace.project_root(pid) / "logs")
        await db.execute("UPDATE tool_executions SET status='success', output=%s, finished_at=NOW() WHERE id=%s", info["log_tail"], row["id"])
        return {"background": True, **info}
    res = await sandbox.run_command(body.command, cwd, body.timeout)
    await db.execute("UPDATE tool_executions SET status=%s, output=%s, exit_code=%s, duration_ms=%s, finished_at=NOW() WHERE id=%s",
                     "timeout" if res.timed_out else ("success" if res.exit_code == 0 else "error"), res.as_text()[:50000],
                     res.exit_code, res.duration_ms, row["id"])
    await workspace.sync_index(pid)
    return {"exit_code": res.exit_code, "stdout": res.stdout, "stderr": res.stderr, "duration_ms": res.duration_ms, "timed_out": res.timed_out}


@router.get("/{pid}/processes")
async def processes(pid: str, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    return {"items": sandbox.list_background(pid)}


@router.post("/{pid}/processes/stop")
async def stop_processes(pid: str, pid_num: int | None = None, user=CurrentUser):
    await workspace.get_project(user["id"], pid)
    return {"stopped": sandbox.stop_background(pid, pid_num)}
