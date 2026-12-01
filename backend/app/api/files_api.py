from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.api.deps import CurrentUser
from app.core.errors import DepaiError
from app.database import db
from app.services import files as files_svc

router = APIRouter(prefix="/api/files", tags=["files"])


class ImportIn(BaseModel):
    name: str | None = None


@router.post("")
async def upload(files: list[UploadFile] = File(...), conversation_id: str | None = Form(None),
                 project_id: str | None = Form(None), user=CurrentUser):
    if len(files) > 10:
        raise DepaiError("Maksimal 10 file per upload")
    out, errors = [], []
    for f in files:
        try:
            out.append(await files_svc.save_upload(user["id"], f, conversation_id, project_id))
        except DepaiError as exc:
            errors.append({"name": f.filename, "error": exc.message})
    if not out and errors:
        raise DepaiError("; ".join(f"{e['name']}: {e['error']}" for e in errors))
    return {"files": out, "errors": errors}


@router.get("")
async def list_files(category: str | None = None, user=CurrentUser):
    sql = ("SELECT id, original_name, mime_type, extension, size_bytes, category, analysis, status, project_id, conversation_id, created_at "
           "FROM uploaded_files WHERE user_id=%s")
    params: list = [user["id"]]
    if category:
        sql += " AND category=%s"
        params.append(category)
    return {"items": await db.fetch_all(sql + " ORDER BY created_at DESC LIMIT 500", *params)}


@router.get("/{fid}")
async def get_file(fid: str, user=CurrentUser):
    f = await files_svc.get_file(user["id"], fid)
    preview = (f.get("extracted_text") or "")[:20000]
    f = {k: v for k, v in f.items() if k not in ("extracted_text", "storage_path", "user_id")}
    return {"file": f, "preview": preview}


@router.get("/{fid}/download")
async def download(fid: str, inline: bool = False, user=CurrentUser):
    f = await files_svc.get_file(user["id"], fid)
    p = files_svc.file_path(f)
    if not p.exists():
        raise DepaiError("File fisik tidak ditemukan", status_code=404)
    media = f["mime_type"] if inline and f["category"] == "image" and f["extension"] != ".svg" else "application/octet-stream"
    return FileResponse(p, media_type=media, filename=f["original_name"],
                        content_disposition_type="inline" if inline else "attachment")


@router.post("/{fid}/import")
async def import_project(fid: str, body: ImportIn, user=CurrentUser):
    return await files_svc.import_archive_as_project(user["id"], fid, body.name)


@router.delete("/{fid}")
async def delete(fid: str, user=CurrentUser):
    f = await files_svc.get_file(user["id"], fid)
    files_svc.file_path(f).unlink(missing_ok=True)
    await db.execute("DELETE FROM uploaded_files WHERE id=%s", fid)
    return {"ok": True}
