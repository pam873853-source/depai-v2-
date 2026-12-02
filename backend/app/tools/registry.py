"""Tool calling DEPAI — setiap tool benar-benar dieksekusi oleh backend.

Tool menerima ToolContext (user, project, conversation) dan argumen JSON dari model.
Tool berisiko mengembalikan `approval` sehingga eksekusi ditunda sampai pengguna menyetujui.
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Awaitable, Callable

import httpx

from app.core.config import settings
from app.core.errors import DepaiError
from app.security.archives import create_zip, extract_archive
from app.security.command_policy import classify
from app.security.netguard import check_url
from app.security.paths import normalize_rel, safe_join
from app.services import files as files_svc
from app.services import sandbox, search, workspace


@dataclass
class ToolContext:
    user_id: Any
    project_id: Any
    conversation_id: Any = None
    execution_id: Any = None
    approved: bool = False


@dataclass
class ToolResult:
    ok: bool
    output: str
    data: dict = field(default_factory=dict)
    exit_code: int | None = None

    def for_model(self, limit: int | None = None) -> str:
        from app.core.config import settings
        limit = limit or settings.tool_output_chars
        s = self.output if self.ok else f"ERROR: {self.output}"
        return s if len(s) <= limit else s[:limit] + f"\n…[dipotong {len(s) - limit} karakter]"


@dataclass
class Tool:
    name: str
    label: str  # label aktivitas untuk UI
    description: str
    parameters: dict
    handler: Callable[[ToolContext, dict], Awaitable[ToolResult]]
    needs_project: bool = True
    approval: Callable[[dict], str | None] | None = None  # kembalikan alasan jika butuh persetujuan

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


def _wd(ctx: ToolContext) -> Path:
    if not ctx.project_id:
        raise DepaiError("Tool ini membutuhkan workspace project")
    return workspace.working_dir(ctx.project_id)


# ------------------------------------------------------------------ file tools
async def t_file_reader(ctx, a):
    text = workspace.read_text(ctx.project_id, a["path"])
    lines = text.splitlines()
    s, e = int(a.get("start_line") or 1), int(a.get("end_line") or len(lines))
    s, e = max(1, s), min(len(lines), e)
    body = "\n".join(f"{i:>5}| {lines[i - 1]}" for i in range(s, e + 1)) if lines else "(file kosong)"
    return ToolResult(True, f"{normalize_rel(a['path'])} (baris {s}-{e} dari {len(lines)})\n{body}")


async def t_file_writer(ctx, a):
    path = normalize_rel(a["path"])
    before = workspace.current_content(ctx.project_id, path) if safe_join(_wd(ctx), path).exists() else None
    if before == a["content"]:
        return ToolResult(True, f"Tidak ada perubahan pada {path}")
    ch = await workspace.record_change(ctx.project_id, ctx.user_id, path, before, a["content"],
                                       summary=a.get("summary", ""), tool_execution_id=ctx.execution_id)
    await workspace.sync_index(ctx.project_id)
    state = "diterapkan" if ch["status"] == "applied" else "menunggu review pengguna (pending)"
    verb = "dibuat" if before is None else "ditulis ulang"
    return ToolResult(True, f"File {path} {verb} ({len(a['content'])} karakter) — perubahan {state}. change_id={ch['id']}",
                      {"change_id": str(ch["id"]), "path": path, "status": ch["status"], "change_type": ch["change_type"]})


async def t_file_editor(ctx, a):
    path = normalize_rel(a["path"])
    before = workspace.read_text(ctx.project_id, path)
    old, new = a["old_string"], a["new_string"]
    count = before.count(old)
    if count == 0:
        return ToolResult(False, f"old_string tidak ditemukan di {path}. Baca file lagi dan salin teks persis.")
    if count > 1 and not a.get("replace_all"):
        return ToolResult(False, f"old_string muncul {count} kali di {path}. Tambahkan konteks agar unik atau set replace_all=true.")
    after = before.replace(old, new) if a.get("replace_all") else before.replace(old, new, 1)
    ch = await workspace.record_change(ctx.project_id, ctx.user_id, path, before, after,
                                       summary=a.get("summary", ""), tool_execution_id=ctx.execution_id)
    await workspace.sync_index(ctx.project_id)
    return ToolResult(True, f"{path} diedit ({count if a.get('replace_all') else 1} penggantian) — status {ch['status']}.\n{ch['diff'][:3000]}",
                      {"change_id": str(ch["id"]), "path": path, "status": ch["status"], "change_type": "modify"})


async def t_file_delete(ctx, a):
    path = normalize_rel(a["path"])
    target = safe_join(_wd(ctx), path)
    if target.is_dir():
        removed = []
        for rel, p in list(workspace._iter_files(target)):
            sub = f"{path}/{rel}"
            before = workspace.current_content(ctx.project_id, sub) if not workspace.is_binary_bytes(p.read_bytes()) else ""
            await workspace.record_change(ctx.project_id, ctx.user_id, sub, before, None, tool_execution_id=ctx.execution_id, apply=True)
            removed.append(sub)
        shutil.rmtree(target, ignore_errors=True)
        await workspace.sync_index(ctx.project_id)
        return ToolResult(True, f"Folder {path} dihapus ({len(removed)} file)")
    before = workspace.read_text(ctx.project_id, path)
    await workspace.record_change(ctx.project_id, ctx.user_id, path, before, None, tool_execution_id=ctx.execution_id, apply=True)
    await workspace.sync_index(ctx.project_id)
    return ToolResult(True, f"File {path} dihapus (dapat dibatalkan dari Change Log)")


async def t_project_scanner(ctx, a):
    root = safe_join(_wd(ctx), a.get("path") or "")
    files = []
    for rel, p in workspace._iter_files(root):
        files.append((rel, p.stat().st_size))
    stats = await workspace.sync_index(ctx.project_id)
    markers = {
        "package.json": "Node.js", "requirements.txt": "Python (pip)", "pyproject.toml": "Python (pyproject)",
        "composer.json": "PHP (Composer)", "artisan": "Laravel", "go.mod": "Go", "Cargo.toml": "Rust", "pom.xml": "Java (Maven)",
        "build.gradle": "Java/Kotlin (Gradle)", "next.config.js": "Next.js", "next.config.mjs": "Next.js", "vite.config.js": "Vite",
        "vite.config.ts": "Vite", "Dockerfile": "Docker", "docker-compose.yml": "Docker Compose", "tailwind.config.js": "Tailwind CSS",
        ".env.example": "Env template", "manage.py": "Django",
    }
    names = {PurePosixPath(f[0]).name for f in files}
    detected = sorted({v for k, v in markers.items() if k in names})
    extra = ""
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            pj = json.loads(pkg.read_text())
            extra += f"\npackage.json scripts: {pj.get('scripts', {})}\ndependencies: {list((pj.get('dependencies') or {}).keys())[:40]}"
        except ValueError:
            extra += "\npackage.json: JSON TIDAK VALID"
    req = root / "requirements.txt"
    if req.is_file():
        extra += f"\nrequirements.txt: {req.read_text(errors='replace')[:800]}"
    listing = "\n".join(f"  {r} ({s} B)" for r, s in files[:400]) + ("\n  …" if len(files) > 400 else "")
    return ToolResult(True, f"Total {len(files)} file · bahasa: {stats['languages']} · framework/tool: {detected or '-'}{extra}\nStruktur:\n{listing or '  (kosong)'}",
                      {"file_count": len(files), "languages": stats["languages"], "detected": detected})


async def t_diff_viewer(ctx, a):
    return ToolResult(True, workspace.diff_against_original(ctx.project_id, a["path"]))


# ------------------------------------------------------------------ archive tools
async def t_zip_extractor(ctx, a):
    dest_rel = normalize_rel(a.get("destination") or "")
    if a.get("file_id"):
        f = await files_svc.get_file(ctx.user_id, a["file_id"])
        if f["category"] != "archive":
            return ToolResult(False, "file_id bukan arsip")
        src, ext = files_svc.file_path(f), f["extension"]
        name = PurePosixPath(f["original_name"]).stem
    elif a.get("path"):
        src = safe_join(_wd(ctx), a["path"])
        ext, name = src.suffix.lower(), src.stem
    else:
        return ToolResult(False, "Sertakan file_id atau path arsip")
    dest_rel = dest_rel or name
    dest = safe_join(_wd(ctx), dest_rel)
    report = extract_archive(src, dest, ext)
    await workspace.sync_index(ctx.project_id)
    return ToolResult(True, f"Diekstrak aman ke {dest_rel}/: {len(report.files)} file, {report.total_bytes} B. Dilewati: {report.skipped[:20]}")


def _exports_dir(ctx) -> Path:
    d = workspace.project_root(ctx.project_id) / "exports"
    d.mkdir(parents=True, exist_ok=True)
    return d


async def t_zip_creator(ctx, a):
    wd = _wd(ctx)
    name = re.sub(r"[^\w.-]", "_", a.get("output_name") or f"bundle-{int(time.time())}")
    if not name.endswith(".zip"):
        name += ".zip"
    tmp = workspace.project_root(ctx.project_id) / f".zipstage-{uuid.uuid4().hex[:8]}"
    count = 0
    try:
        for rel in a["paths"]:
            src = safe_join(wd, rel)
            dst = tmp / normalize_rel(rel)
            if src.is_dir():
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns("node_modules", ".git", "__pycache__"))
            elif src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        count = create_zip(tmp, _exports_dir(ctx) / name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    url = f"/api/projects/{ctx.project_id}/exports/{name}"
    return ToolResult(True, f"ZIP dibuat: {name} ({count} file). Unduh: {url}", {"download_url": url, "name": name})


async def t_project_exporter(ctx, a):
    proj = await workspace.get_project(ctx.user_id, ctx.project_id)
    base = re.sub(r"[^\w.-]", "_", proj["name"])[:60] or "project"
    name = f"{base}-revisi-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    count = create_zip(_wd(ctx), _exports_dir(ctx) / name)
    url = f"/api/projects/{ctx.project_id}/exports/{name}"
    return ToolResult(True, f"Final Project ZIP siap: {name} ({count} file). Unduh: {url}", {"download_url": url, "name": name})


# ------------------------------------------------------------------ execution tools
async def t_terminal_executor(ctx, a):
    cmd = a["command"]
    cwd = safe_join(_wd(ctx), a.get("cwd") or "")
    if a.get("background"):
        info = await sandbox.start_background(str(ctx.project_id), cmd, cwd, workspace.project_root(ctx.project_id) / "logs")
        return ToolResult(True, f"Proses background PID {info['pid']} ({'berjalan' if info['running'] else 'sudah berhenti'}).\nLog awal:\n{info['log_tail']}", info)
    res = await sandbox.run_command(cmd, cwd, a.get("timeout"))
    await workspace.sync_index(ctx.project_id)
    ok = res.exit_code == 0 and not res.timed_out
    return ToolResult(ok, f"$ {cmd}\n{res.as_text()}", {"exit_code": res.exit_code, "timed_out": res.timed_out}, res.exit_code)


def _terminal_approval(a: dict) -> str | None:
    v = classify(a.get("command", ""))
    if v.action == "block":
        raise DepaiError(f"Perintah diblokir: {v.reason}")
    return v.reason if v.action == "approve" else None


RUNNERS = {"python": ("py", "python3 {f}"), "javascript": ("js", "node {f}"), "node": ("js", "node {f}"),
           "bash": ("sh", "bash {f}"), "typescript": ("ts", "npx --yes tsx {f}"), "php": ("php", "php {f}")}


async def t_code_executor(ctx, a):
    lang = a["language"].lower()
    if lang not in RUNNERS:
        return ToolResult(False, f"Bahasa tidak didukung: {lang}. Didukung: {', '.join(RUNNERS)}")
    ext, tmpl = RUNNERS[lang]
    tmpdir = _wd(ctx) / ".depai_tmp"
    tmpdir.mkdir(exist_ok=True)
    f = tmpdir / f"snippet_{uuid.uuid4().hex[:8]}.{ext}"
    f.write_text(a["code"], encoding="utf-8")
    try:
        res = await sandbox.run_command(tmpl.format(f=f"./.depai_tmp/{f.name}"), _wd(ctx), a.get("timeout") or 60)
    finally:
        f.unlink(missing_ok=True)
        if tmpdir.exists() and not any(tmpdir.iterdir()):
            tmpdir.rmdir()
    return ToolResult(res.exit_code == 0 and not res.timed_out, res.as_text(), {"exit_code": res.exit_code}, res.exit_code)


def _code_exec_approval(a: dict) -> str | None:
    if a.get("language", "").lower() == "bash":
        return _terminal_approval({"command": a.get("code", "")})
    return None


async def t_code_analyzer(ctx, a):
    path = normalize_rel(a["path"])
    text = workspace.read_text(ctx.project_id, path)
    ext = PurePosixPath(path).suffix.lower()
    findings: list[str] = []
    if ext == ".py":
        try:
            tree = ast.parse(text, filename=path)
            names = [n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            findings.append(f"Sintaks Python valid. Definisi: {names[:40]}")
            res = await sandbox.run_command(f"python3 -m pyflakes {sandbox.quote(path)} 2>/dev/null || true", _wd(ctx), 30)
            if res.stdout.strip():
                findings.append("pyflakes:\n" + res.stdout.strip())
        except SyntaxError as e:
            findings.append(f"SyntaxError baris {e.lineno}, kolom {e.offset}: {e.msg}\n  {(e.text or '').rstrip()}")
    elif ext in (".js", ".mjs", ".cjs"):
        res = await sandbox.run_command(f"node --check {sandbox.quote(path)}", _wd(ctx), 30)
        findings.append("Sintaks JavaScript valid (node --check)" if res.exit_code == 0 else f"node --check gagal:\n{res.stderr}")
    elif ext == ".json":
        try:
            json.loads(text)
            findings.append("JSON valid")
        except ValueError as e:
            findings.append(f"JSON tidak valid: {e}")
    elif ext == ".php":
        res = await sandbox.run_command(f"command -v php >/dev/null && php -l {sandbox.quote(path)} || echo 'php tidak terpasang di sandbox'", _wd(ctx), 30)
        findings.append(res.stdout.strip() or res.stderr.strip())
    elif ext in (".html", ".htm"):
        from html.parser import HTMLParser
        stack: list[str] = []
        void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr", "!doctype"}

        class P(HTMLParser):
            def handle_starttag(self, tag, attrs):
                if tag not in void:
                    stack.append(tag)

            def handle_endtag(self, tag):
                if tag in stack:
                    while stack and stack.pop() != tag:
                        pass
                else:
                    findings.append(f"Tag penutup tanpa pembuka: </{tag}> (baris {self.getpos()[0]})")
        P().feed(text)
        if stack:
            findings.append(f"Tag tidak ditutup: {stack[-10:]}")
        for m in re.finditer(r'(?:src|href)="([^"#:]+?)"', text):
            ref = m.group(1)
            if not ref.startswith(("/", "data", "mailto", "{")):
                base = PurePosixPath(path).parent
                if not safe_join(_wd(ctx), str(base / ref)).exists():
                    findings.append(f"Referensi file tidak ditemukan: {ref}")
        if not findings:
            findings.append("Struktur HTML seimbang; referensi lokal ditemukan.")
    lines = text.splitlines()
    todo = sum(1 for l in lines if re.search(r"\b(TODO|FIXME|XXX)\b", l))
    secrets = [i + 1 for i, l in enumerate(lines) if re.search(r"(api[_-]?key|secret|password)\s*[:=]\s*['\"][^'\"]{8,}", l, re.I)]
    findings.append(f"{len(lines)} baris · TODO/FIXME: {todo}")
    if secrets:
        findings.append(f"PERINGATAN: kemungkinan kredensial hard-coded di baris {secrets[:10]}")
    return ToolResult(True, f"Analisis {path} ({workspace.language_of(path) or 'unknown'}):\n- " + "\n- ".join(findings))


# ------------------------------------------------------------------ web & api tools
async def t_web_search(ctx, a):
    r = await search.web_search(ctx.user_id, a["query"], int(a.get("max_results") or 5))
    lines = [f"[{i + 1}] {x['title']}\n    {x['url']}\n    {(x.get('published') or '')} {x['snippet'][:400]}" for i, x in enumerate(r["results"])]
    return ToolResult(True, f"Provider: {r['provider']}\n" + "\n".join(lines), {"results": r["results"]})


async def t_webpage_reader(ctx, a):
    p = await search.read_webpage(a["url"], int(a.get("max_chars") or 12000))
    return ToolResult(True, f"# {p['title']}\nURL: {p['url']}\nPublished: {p.get('published') or '-'}\n\n{p['text']}",
                      {"url": p["url"], "title": p["title"], "published": p.get("published")})


async def t_api_tester(ctx, a):
    url = check_url(a["url"], allow_localhost=settings.api_tester_allow_localhost)
    method = a.get("method", "GET").upper()
    if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
        return ToolResult(False, "Method HTTP tidak valid")
    body = a.get("body")
    kwargs: dict = {"headers": a.get("headers") or {}}
    if body is not None:
        if isinstance(body, (dict, list)):
            kwargs["json"] = body
        else:
            kwargs["content"] = str(body)
    t0 = time.monotonic()
    async with httpx.AsyncClient(timeout=float(a.get("timeout") or 20), follow_redirects=False) as c:
        try:
            r = await c.request(method, url, **kwargs)
        except httpx.HTTPError as e:
            return ToolResult(False, f"Request gagal: {e.__class__.__name__}: {e}")
    ms = int((time.monotonic() - t0) * 1000)
    hdrs = {k: v for k, v in r.headers.items() if k.lower() in {"content-type", "content-length", "location", "set-cookie", "cache-control", "access-control-allow-origin"}}
    return ToolResult(r.status_code < 500, f"{method} {url}\nStatus: {r.status_code} · {ms} ms\nHeaders: {hdrs}\nBody:\n{r.text[:6000]}",
                      {"status": r.status_code, "ms": ms})


READONLY_SQL = re.compile(r"^\s*(select|with|explain|pragma\s+table_info|show)\b", re.I)


async def t_database_inspector(ctx, a):
    query = (a.get("query") or "").strip()
    if query and (not READONLY_SQL.match(query) or ";" in query.rstrip(";")):
        return ToolResult(False, "Hanya satu query read-only (SELECT/WITH/EXPLAIN) yang diizinkan")
    target = a["target"]
    if target.startswith(("postgres://", "postgresql://")):
        import psycopg
        async with await psycopg.AsyncConnection.connect(target, connect_timeout=10) as conn:
            await conn.execute("SET TRANSACTION READ ONLY")
            if not query:
                cur = await conn.execute("SELECT table_name, column_name, data_type FROM information_schema.columns "
                                         "WHERE table_schema='public' ORDER BY table_name, ordinal_position")
                rows = await cur.fetchall()
                out: dict[str, list] = {}
                for t, col, typ in rows:
                    out.setdefault(t, []).append(f"{col} {typ}")
                return ToolResult(True, "\n".join(f"{t}: {', '.join(c)}" for t, c in out.items()) or "(tidak ada tabel)")
            cur = await conn.execute(query)
            rows = await cur.fetchmany(50)
            cols = [d.name for d in cur.description or []]
            return ToolResult(True, f"Kolom: {cols}\n" + "\n".join(str(r) for r in rows))
    db_path = safe_join(_wd(ctx), target)
    if not db_path.is_file():
        return ToolResult(False, f"File database tidak ditemukan: {target}")
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        if not query:
            tables = con.execute("SELECT name, sql FROM sqlite_master WHERE type='table'").fetchall()
            parts = []
            for name, sql in tables:
                cnt = con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                parts.append(f"-- {name} ({cnt} baris)\n{sql}")
            return ToolResult(True, "\n\n".join(parts) or "(tidak ada tabel)")
        cur = con.execute(query)
        cols = [d[0] for d in cur.description or []]
        rows = cur.fetchmany(50)
        return ToolResult(True, f"Kolom: {cols}\n" + "\n".join(str(r) for r in rows))
    except sqlite3.Error as e:
        return ToolResult(False, f"SQLite error: {e}")
    finally:
        con.close()


# ------------------------------------------------------------------ registry
S = {"type": "string"}
TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("project_scanner", "Memeriksa struktur project", "Scan struktur folder workspace, deteksi bahasa/framework, scripts & dependency.",
         _obj({"path": {**S, "description": "Subfolder (opsional), default root"}}, []), t_project_scanner),
    Tool("file_reader", "Membaca file", "Baca isi file teks di workspace dengan nomor baris.",
         _obj({"path": S, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, ["path"]), t_file_reader),
    Tool("file_writer", "Menulis file", "Buat file baru atau tulis ulang seluruh isi file.",
         _obj({"path": S, "content": S, "summary": {**S, "description": "Ringkasan perubahan"}}, ["path", "content"]), t_file_writer),
    Tool("file_editor", "Mengedit file", "Ganti potongan teks persis (old_string → new_string) dalam file.",
         _obj({"path": S, "old_string": S, "new_string": S, "replace_all": {"type": "boolean"}, "summary": S}, ["path", "old_string", "new_string"]), t_file_editor),
    Tool("file_delete", "Menghapus file", "Hapus file/folder dari workspace (membutuhkan persetujuan pengguna).",
         _obj({"path": S}, ["path"]), t_file_delete, approval=lambda a: f"Menghapus {a.get('path')}"),
    Tool("diff_viewer", "Membandingkan perubahan", "Tampilkan unified diff file terhadap Original Project.",
         _obj({"path": S}, ["path"]), t_diff_viewer),
    Tool("code_analyzer", "Menganalisis kode", "Cek sintaks & masalah umum file (Python, JS, JSON, PHP, HTML).",
         _obj({"path": S}, ["path"]), t_code_analyzer),
    Tool("code_executor", "Menjalankan kode", "Jalankan snippet kode (python, javascript, typescript, bash, php) di sandbox.",
         _obj({"language": S, "code": S, "timeout": {"type": "integer"}}, ["language", "code"]), t_code_executor, approval=_code_exec_approval),
    Tool("terminal_executor", "Menjalankan perintah terminal", "Jalankan perintah shell di sandbox workspace (install dependency, test, build). background=true untuk server.",
         _obj({"command": S, "cwd": S, "timeout": {"type": "integer"}, "background": {"type": "boolean"}}, ["command"]), t_terminal_executor, approval=_terminal_approval),
    Tool("zip_extractor", "Mengekstrak arsip", "Ekstrak arsip ZIP/7Z/RAR (file_id upload atau path di workspace) secara aman.",
         _obj({"file_id": S, "path": S, "destination": S}, []), t_zip_extractor),
    Tool("zip_creator", "Membuat ZIP", "Buat ZIP dari daftar path tertentu di workspace.",
         _obj({"paths": {"type": "array", "items": S}, "output_name": S}, ["paths"]), t_zip_creator),
    Tool("project_exporter", "Menyiapkan file hasil", "Ekspor seluruh working copy menjadi Final Project ZIP yang dapat diunduh.",
         _obj({}, []), t_project_exporter),
    Tool("web_search", "Mencari di web", "Pencarian web nyata. Kembalikan judul, URL, tanggal, cuplikan.",
         _obj({"query": S, "max_results": {"type": "integer"}}, ["query"]), t_web_search, needs_project=False),
    Tool("webpage_reader", "Membaca halaman web", "Ambil & ekstrak teks halaman web publik (judul, tanggal publikasi, isi).",
         _obj({"url": S, "max_chars": {"type": "integer"}}, ["url"]), t_webpage_reader, needs_project=False),
    Tool("api_tester", "Menguji endpoint API", "Kirim HTTP request untuk menguji API (termasuk server dev di sandbox/localhost).",
         _obj({"method": S, "url": S, "headers": {"type": "object"}, "body": {}, "timeout": {"type": "integer"}}, ["url"]), t_api_tester, needs_project=False),
    Tool("database_inspector", "Memeriksa database", "Inspeksi schema/data database read-only: file SQLite di workspace atau URL PostgreSQL.",
         _obj({"target": S, "query": S}, ["target"]), t_database_inspector),
]}

SEARCH_TOOLS = ["web_search", "webpage_reader"]


def schemas(names: list[str] | None = None) -> list[dict]:
    return [t.schema() for n, t in TOOLS.items() if names is None or n in names]
