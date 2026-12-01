"""Project workspace: Original Project, Working Copy, Change Log, diff, undo, export.

Struktur disk per project:
  DATA_DIR/projects/<id>/original/   -> salinan asli dari ZIP (read-only secara logika)
  DATA_DIR/projects/<id>/working/    -> working copy yang diedit AI / user
  DATA_DIR/projects/<id>/logs/       -> log proses background
  DATA_DIR/projects/<id>/exports/    -> ZIP hasil revisi
"""
from __future__ import annotations

import difflib
import hashlib
import shutil
from collections import Counter
from pathlib import Path, PurePosixPath

from app.core.config import settings
from app.core.errors import DepaiError, NotFound
from app.database import db
from app.database.db import J
from app.security.paths import normalize_rel, safe_join

LANG_BY_EXT = {
    ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".scss": "SCSS", ".js": "JavaScript", ".mjs": "JavaScript",
    ".cjs": "JavaScript", ".jsx": "JavaScript (React)", ".ts": "TypeScript", ".tsx": "TypeScript (React)",
    ".vue": "Vue", ".svelte": "Svelte", ".py": "Python", ".php": "PHP", ".java": "Java", ".kt": "Kotlin",
    ".cs": "C#", ".go": "Go", ".rs": "Rust", ".c": "C", ".h": "C", ".cpp": "C++", ".hpp": "C++", ".rb": "Ruby",
    ".json": "JSON", ".yml": "YAML", ".yaml": "YAML", ".toml": "TOML", ".sql": "SQL", ".sh": "Bash",
    ".ps1": "PowerShell", ".md": "Markdown", ".txt": "Text", ".env": "Env", ".xml": "XML", ".dart": "Dart",
    ".swift": "Swift", ".lua": "Lua", ".blade.php": "Blade",
}
TEXT_LIMIT = 2 * 1024 * 1024
IGNORE_DIRS = {"node_modules", ".git", "__pycache__", ".venv", "venv", ".next", "dist", "build", ".cache"}


def language_of(path: str) -> str | None:
    p = path.lower()
    if p.endswith(".blade.php"):
        return "Blade"
    name = PurePosixPath(p).name
    if name == "dockerfile":
        return "Dockerfile"
    if name in (".env", ".env.example"):
        return "Env"
    return LANG_BY_EXT.get(PurePosixPath(p).suffix)


def is_binary_bytes(data: bytes) -> bool:
    if b"\x00" in data[:8192]:
        return True
    try:
        data[:8192].decode("utf-8")
        return False
    except UnicodeDecodeError:
        return True


def project_root(project_id) -> Path:
    return settings.data_dir / "projects" / str(project_id)


def working_dir(project_id) -> Path:
    d = project_root(project_id) / "working"
    d.mkdir(parents=True, exist_ok=True)
    return d


def original_dir(project_id) -> Path:
    return project_root(project_id) / "original"


async def get_project(user_id, project_id) -> dict:
    row = await db.fetch_one("SELECT * FROM projects WHERE id = %s AND user_id = %s", project_id, user_id)
    if not row:
        raise NotFound("Project tidak ditemukan")
    return row


def _iter_files(root: Path):
    if not root.exists():
        return
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part in IGNORE_DIRS for part in rel.parts[:-1]) or p.is_symlink() or not p.is_file():
            continue
        yield rel.as_posix(), p


def build_tree(project_id, max_entries: int = 2000) -> list[dict]:
    files = []
    for i, (rel, p) in enumerate(_iter_files(working_dir(project_id))):
        if i >= max_entries:
            break
        files.append({"path": rel, "size": p.stat().st_size})
    return files


def tree_text(project_id, max_entries: int = 300) -> str:
    files = build_tree(project_id, max_entries + 1)
    lines = [f"{f['path']} ({f['size']} B)" for f in files[:max_entries]]
    if len(files) > max_entries:
        lines.append("… (lebih banyak file)")
    return "\n".join(lines) or "(workspace kosong)"


async def sync_index(project_id) -> dict:
    """Sinkronkan tabel project_files dengan isi working copy di disk."""
    work, orig = working_dir(project_id), original_dir(project_id)
    rows, langs, total = [], Counter(), 0
    for rel, p in _iter_files(work):
        data = p.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        lang = language_of(rel)
        binary = is_binary_bytes(data)
        o = orig / rel
        in_orig = o.is_file()
        modified = (not in_orig) or hashlib.sha256(o.read_bytes()).hexdigest() != sha if orig.exists() else False
        rows.append((project_id, rel, len(data), sha, lang, binary, in_orig, modified))
        if lang:
            langs[lang] += 1
        total += len(data)
    async with db.transaction() as conn:
        await conn.execute("DELETE FROM project_files WHERE project_id = %s", (project_id,))
        if rows:
            async with conn.cursor() as cur:
                await cur.executemany(
                    """INSERT INTO project_files (project_id, path, size_bytes, sha256, language, is_binary, in_original, is_modified)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", rows)
        await conn.execute(
            "UPDATE projects SET file_count=%s, total_bytes=%s, languages=%s WHERE id=%s",
            (len(rows), total, J(dict(langs.most_common())), project_id),
        )
    return {"files": len(rows), "bytes": total, "languages": dict(langs.most_common())}


def read_text(project_id, path: str) -> str:
    target = safe_join(working_dir(project_id), path)
    if not target.is_file():
        raise NotFound(f"File tidak ditemukan: {normalize_rel(path)}")
    data = target.read_bytes()
    if len(data) > TEXT_LIMIT:
        raise DepaiError("File terlalu besar untuk dibaca sebagai teks (>2 MB)")
    if is_binary_bytes(data):
        raise DepaiError("File biner tidak dapat ditampilkan sebagai teks")
    return data.decode("utf-8")


def make_diff(path: str, before: str | None, after: str | None) -> str:
    a = (before or "").splitlines(keepends=True)
    b = (after or "").splitlines(keepends=True)
    return "".join(difflib.unified_diff(a, b, fromfile=f"a/{path}", tofile=f"b/{path}", n=3))


async def record_change(project_id, user_id, path: str, before: str | None, after: str | None, *,
                        author: str = "ai", summary: str = "", tool_execution_id=None, apply: bool | None = None) -> dict:
    """Catat perubahan; terapkan langsung (review_mode=auto) atau simpan sebagai pending (manual)."""
    path = normalize_rel(path)
    if not path:
        raise DepaiError("Path file wajib diisi")
    proj = await db.fetch_one("SELECT review_mode FROM projects WHERE id = %s", project_id)
    if apply is None:
        apply = (proj or {}).get("review_mode", "auto") == "auto" or author == "user"
    ctype = "create" if before is None else ("delete" if after is None else "modify")
    diff = make_diff(path, before, after)
    row = await db.fetch_one(
        """INSERT INTO file_changes (project_id, user_id, tool_execution_id, path, change_type, before_content,
               after_content, diff, summary, author, status, resolved_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, CASE WHEN %s THEN NOW() END) RETURNING *""",
        project_id, user_id, tool_execution_id, path, ctype, before, after, diff, summary[:500], author,
        "applied" if apply else "pending", apply,
    )
    if apply:
        _write_disk(project_id, path, after)
        await db.execute("UPDATE projects SET updated_at = NOW() WHERE id = %s", project_id)
    return row


def _write_disk(project_id, path: str, content: str | None) -> None:
    target = safe_join(working_dir(project_id), path)
    if content is None:
        if target.is_file():
            target.unlink()
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def current_content(project_id, path: str) -> str | None:
    target = safe_join(working_dir(project_id), path)
    if not target.is_file():
        return None
    return read_text(project_id, path)


async def apply_change(user_id, change_id) -> dict:
    ch = await db.fetch_one("SELECT * FROM file_changes WHERE id=%s AND user_id=%s", change_id, user_id)
    if not ch:
        raise NotFound("Perubahan tidak ditemukan")
    if ch["status"] != "pending":
        raise DepaiError("Perubahan ini sudah diproses")
    cur = current_content(ch["project_id"], ch["path"])
    if cur != ch["before_content"]:
        raise DepaiError("File sudah berubah sejak perubahan ini dibuat. Tolak lalu minta AI membuat ulang.")
    _write_disk(ch["project_id"], ch["path"], ch["after_content"])
    await db.execute("UPDATE file_changes SET status='applied', resolved_at=NOW() WHERE id=%s", change_id)
    await sync_index(ch["project_id"])
    return {"ok": True}


async def reject_change(user_id, change_id) -> dict:
    n = await db.execute("UPDATE file_changes SET status='rejected', resolved_at=NOW() WHERE id=%s AND user_id=%s AND status='pending'",
                         change_id, user_id)
    if not n:
        raise DepaiError("Perubahan tidak bisa ditolak (tidak ada atau sudah diproses)")
    return {"ok": True}


async def revert_change(user_id, change_id) -> dict:
    ch = await db.fetch_one("SELECT * FROM file_changes WHERE id=%s AND user_id=%s", change_id, user_id)
    if not ch:
        raise NotFound("Perubahan tidak ditemukan")
    if ch["status"] != "applied":
        raise DepaiError("Hanya perubahan yang sudah diterapkan yang bisa dibatalkan")
    cur = current_content(ch["project_id"], ch["path"])
    if cur != ch["after_content"]:
        raise DepaiError("File sudah diubah lagi setelah perubahan ini. Batalkan perubahan yang lebih baru terlebih dahulu.")
    _write_disk(ch["project_id"], ch["path"], ch["before_content"])
    await db.execute("UPDATE file_changes SET status='reverted', resolved_at=NOW() WHERE id=%s", change_id)
    await sync_index(ch["project_id"])
    return {"ok": True}


def diff_against_original(project_id, path: str) -> str:
    path = normalize_rel(path)
    o = original_dir(project_id) / path
    before = o.read_text(encoding="utf-8", errors="replace") if o.is_file() else None
    after = current_content(project_id, path)
    return make_diff(path, before, after) or "(tidak ada perbedaan dengan Original Project)"


def reset_to_original(project_id) -> None:
    orig = original_dir(project_id)
    if not orig.exists():
        raise DepaiError("Project ini tidak memiliki Original Project (bukan dari ZIP)")
    work = project_root(project_id) / "working"
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(orig, work)


def delete_project_files(project_id) -> None:
    shutil.rmtree(project_root(project_id), ignore_errors=True)
