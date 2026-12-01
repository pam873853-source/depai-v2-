"""Upload, validasi, dan ekstraksi isi file (PDF, DOCX, XLSX, CSV, kode, gambar, arsip)."""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import mimetypes
import re
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from fastapi import UploadFile

from app.core.config import settings
from app.core.errors import DepaiError, NotFound
from app.core.logging import log
from app.database import db
from app.database.db import J
from app.services import workspace
from app.security.archives import extract_archive

ARCHIVE_EXT = {".zip", ".rar", ".7z"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}
DOC_EXT = {".pdf", ".docx"}
SHEET_EXT = {".xlsx", ".csv"}
CODE_EXT = set(workspace.LANG_BY_EXT) - {".md", ".txt"}
TEXT_EXT = {".md", ".txt", ".log", ".ini", ".cfg", ".conf", ".env"}
BLOCKED_UPLOAD_EXT = {".exe", ".dll", ".scr", ".msi", ".com", ".bat", ".cmd", ".vbs"}
MAX_TEXT_CHARS = 200_000


def _category(ext: str) -> str:
    if ext in ARCHIVE_EXT:
        return "archive"
    if ext in IMAGE_EXT:
        return "image"
    if ext in DOC_EXT:
        return "document"
    if ext in SHEET_EXT:
        return "spreadsheet"
    if ext in CODE_EXT:
        return "code"
    if ext in TEXT_EXT:
        return "text"
    return "other"


def _safe_name(name: str) -> str:
    name = PurePosixPath((name or "file").replace("\\", "/")).name
    name = re.sub(r"[^\w.\- ()\[\]]+", "_", name).strip() or "file"
    return name[:200]


def _sniff_ok(ext: str, head: bytes) -> bool:
    """Validasi magic bytes agar ekstensi tidak dipalsukan."""
    sigs = {
        ".zip": [b"PK\x03\x04", b"PK\x05\x06"], ".docx": [b"PK\x03\x04"], ".xlsx": [b"PK\x03\x04"],
        ".7z": [b"7z\xbc\xaf\x27\x1c"], ".rar": [b"Rar!\x1a\x07"], ".pdf": [b"%PDF"],
        ".png": [b"\x89PNG"], ".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"], ".gif": [b"GIF8"],
    }
    if ext in sigs:
        return any(head.startswith(s) for s in sigs[ext])
    if ext == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if head[:2] == b"MZ" or head[:4] == b"\x7fELF":
        return False  # executable yang menyamar
    return True


def extract_text(path: Path, ext: str) -> str | None:
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            pages = []
            for i, page in enumerate(reader.pages[:200]):
                pages.append(f"--- Halaman {i + 1} ---\n{page.extract_text() or ''}")
            return "\n".join(pages)[:MAX_TEXT_CHARS]
        if ext == ".docx":
            import docx
            d = docx.Document(str(path))
            parts = [p.text for p in d.paragraphs]
            for t in d.tables:
                for r in t.rows:
                    parts.append(" | ".join(c.text for c in r.cells))
            return "\n".join(parts)[:MAX_TEXT_CHARS]
        if ext == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
            out = []
            for ws in wb.worksheets[:20]:
                out.append(f"### Sheet: {ws.title}")
                for i, row in enumerate(ws.iter_rows(values_only=True)):
                    if i >= 500:
                        out.append("… (baris dipotong)")
                        break
                    out.append(" | ".join("" if v is None else str(v) for v in row))
            return "\n".join(out)[:MAX_TEXT_CHARS]
        if ext == ".csv":
            raw = path.read_text(encoding="utf-8", errors="replace")
            rows = list(csv.reader(io.StringIO(raw)))[:1000]
            return "\n".join(" | ".join(r) for r in rows)[:MAX_TEXT_CHARS]
        if ext in IMAGE_EXT and ext != ".svg":
            return None
        data = path.read_bytes()
        if workspace.is_binary_bytes(data):
            return None
        return data.decode("utf-8", errors="replace")[:MAX_TEXT_CHARS]
    except Exception as exc:  # file rusak -> jangan crash
        log.warning("extract_text failed for %s: %s", path, exc)
        return None


def _archive_listing(path: Path, ext: str) -> dict:
    if ext != ".zip":
        return {}
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
            names = [i.filename for i in infos if not i.is_dir()]
            return {"entries": len(names), "uncompressed_bytes": sum(i.file_size for i in infos), "preview": names[:100]}
    except zipfile.BadZipFile:
        raise DepaiError("File ZIP rusak atau tidak valid")


async def save_upload(user_id, up: UploadFile, conversation_id=None, project_id=None) -> dict:
    name = _safe_name(up.filename or "file")
    ext = (".blade.php" if name.lower().endswith(".blade.php") else PurePosixPath(name.lower()).suffix)
    if ext in BLOCKED_UPLOAD_EXT:
        raise DepaiError("Tipe file executable tidak diizinkan")
    fid = uuid.uuid4()
    rel = f"uploads/{user_id}/{fid}{ext if len(ext) <= 12 else ''}"
    dest = settings.data_dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    limit = settings.max_upload_mb * 1024 * 1024
    h, size, head = hashlib.sha256(), 0, b""
    with open(dest, "wb") as out:
        while chunk := await up.read(1024 * 1024):
            if not head:
                head = chunk[:16]
            size += len(chunk)
            if size > limit:
                out.close()
                dest.unlink(missing_ok=True)
                raise DepaiError(f"Ukuran file melebihi batas {settings.max_upload_mb} MB", status_code=413)
            h.update(chunk)
            out.write(chunk)
    if size == 0:
        dest.unlink(missing_ok=True)
        raise DepaiError("File kosong")
    if not _sniff_ok(ext, head):
        dest.unlink(missing_ok=True)
        raise DepaiError("Isi file tidak sesuai dengan ekstensinya (ditolak demi keamanan)")
    category = _category(ext)
    analysis, text = {}, None
    if category == "archive":
        analysis = _archive_listing(dest, ext)
    else:
        text = extract_text(dest, ext)
        analysis = {"chars": len(text or ""), "language": workspace.language_of(name)}
    mime = up.content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
    row = await db.fetch_one(
        """INSERT INTO uploaded_files (id, user_id, conversation_id, project_id, original_name, storage_path, mime_type,
               extension, size_bytes, sha256, category, extracted_text, analysis)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           RETURNING id, original_name, mime_type, extension, size_bytes, category, analysis, status, created_at""",
        fid, user_id, conversation_id, project_id, name, rel, mime[:160], ext[:20], size, h.hexdigest(), category, text, J(analysis),
    )
    return row


async def get_file(user_id, file_id) -> dict:
    row = await db.fetch_one("SELECT * FROM uploaded_files WHERE id=%s AND user_id=%s", file_id, user_id)
    if not row:
        raise NotFound("File tidak ditemukan")
    return row


def file_path(row: dict) -> Path:
    return settings.data_dir / row["storage_path"]


def image_data_url(row: dict) -> str | None:
    p = file_path(row)
    if row["category"] != "image" or not p.exists() or row["size_bytes"] > 8 * 1024 * 1024:
        return None
    mime = row["mime_type"] if row["mime_type"].startswith("image/") else "image/png"
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"


async def import_archive_as_project(user_id, file_id, name: str | None = None, project_id=None) -> dict:
    """Ekstrak arsip secara aman ke Original Project + Working Copy."""
    f = await get_file(user_id, file_id)
    if f["category"] != "archive":
        raise DepaiError("File ini bukan arsip ZIP/RAR/7Z")
    if project_id is None:
        proj = await db.fetch_one(
            "INSERT INTO projects (user_id, name, description, source, original_upload_id) VALUES (%s,%s,%s,'zip',%s) RETURNING *",
            user_id, (name or PurePosixPath(f["original_name"]).stem)[:160], f"Diimpor dari {f['original_name']}", file_id,
        )
        project_id = proj["id"]
    root = workspace.project_root(project_id)
    orig = root / "original"
    import shutil
    shutil.rmtree(orig, ignore_errors=True)
    shutil.rmtree(root / "working", ignore_errors=True)
    try:
        report = extract_archive(file_path(f), orig, f["extension"])
    except DepaiError:
        shutil.rmtree(orig, ignore_errors=True)
        await db.execute("UPDATE uploaded_files SET status='rejected' WHERE id=%s", file_id)
        raise
    shutil.copytree(orig, root / "working")
    stats = await workspace.sync_index(project_id)
    analysis = {**(f["analysis"] or {}), "extracted_files": len(report.files), "skipped": report.skipped[:50],
                "root_stripped": report.root_stripped, "project_id": str(project_id), **stats}
    await db.execute("UPDATE uploaded_files SET analysis=%s, project_id=%s WHERE id=%s", J(analysis), project_id, file_id)
    return {"project_id": str(project_id), "report": analysis}
