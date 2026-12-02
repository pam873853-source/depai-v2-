"""AI Playground & AI Code Studio.

- AI Playground : editor web (HTML/CSS/JS) + preview langsung. AI membuat / memperbaiki website dan
                  mengembalikan file lengkap; proyek playground tersimpan di database (tabel playgrounds).
- AI Code Studio: jelaskan, perbaiki, refactor, optimasi, review, buat test, atau konversi kode; hasil berupa
                  kode baru + unified diff. Kode Python / JavaScript bisa dijalankan sungguhan di sandbox.

Semua panggilan AI memakai model DEPAI (OpenRouter) yang sama dengan chat, termasuk penghemat kredit
(model gratis dulu + fallback otomatis), dan tercatat di usage_logs (purpose: playground / code_studio / github).
"""
from __future__ import annotations

import difflib
import re
import tempfile
import time
import uuid
from pathlib import Path
from typing import AsyncIterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.errors import DepaiError, NotFound
from app.core.logging import log
from app.database import db
from app.database.db import J
from app.services import credit_saver, openrouter, sandbox
from app.services import models as model_svc

router = APIRouter(tags=["studio"])

MAX_FILE_CHARS = 120_000
STUDIO_MAX_OUTPUT = 8000  # website lengkap butuh output lebih panjang dari chat biasa


def sse(event: dict) -> str:
    import json
    return f"data: {json.dumps(event, default=str, ensure_ascii=False)}\n\n"


def streaming(gen: AsyncIterator[dict]) -> StreamingResponse:
    async def wrap():
        try:
            async for ev in gen:
                yield sse(ev)
        except DepaiError as exc:
            yield sse({"type": "error", "message": exc.message, "code": exc.code})
        except Exception:  # pragma: no cover
            log.exception("studio stream failed")
            yield sse({"type": "error", "message": "Terjadi kesalahan internal.", "code": "internal_error"})
        yield sse({"type": "done"})
    return StreamingResponse(wrap(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def llm_stream(user: dict, model_key: str | None, system: str, prompt: str, purpose: str,
                     big_output: bool = False, temperature: float = 0.3) -> AsyncIterator[dict]:
    """Streaming LLM generik (dipakai Playground, Code Studio, analisis GitHub). Yield event start/token/notice/_text."""
    from app.agents.runner import ensure_settings
    us = await ensure_settings(user["id"])
    resolved = await model_svc.resolve(user["id"], model_key or us.get("default_model") or "depai-v2", us)
    api_key = await openrouter.get_user_key(user["id"])
    chain = await model_svc.fallback_chain(resolved)
    out = model_svc.clamp_output_tokens(resolved)
    if big_output:
        cap = int(((resolved.meta or {}).get("top_provider") or {}).get("max_completion_tokens") or STUDIO_MAX_OUTPUT)
        out = max(out, min(STUDIO_MAX_OUTPUT, cap))
    payload: dict = {"model": resolved.model_id, "max_tokens": out,
                     "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    if openrouter.supports(resolved.meta, "temperature"):
        payload["temperature"] = temperature
    yield {"type": "start", "model_id": resolved.model_id, "model_name": (resolved.meta or {}).get("name")}
    parts: list[str] = []
    model_used = resolved.model_id
    t0 = time.monotonic()
    usage: dict = {}
    finish = None
    gen_id = None
    async for chunk in credit_saver.stream(openrouter, api_key, payload, chain):
        if "_depai_model" in chunk:
            model_used = chunk["_depai_model"]
            yield {"type": "notice", "message": f"Hemat kredit: otomatis pindah ke model {model_used}."}
            continue
        if chunk.get("usage"):
            usage = chunk["usage"]
        gen_id = chunk.get("id") or gen_id
        for ch in chunk.get("choices") or []:
            d = (ch.get("delta") or {}).get("content")
            if d:
                parts.append(d)
                yield {"type": "token", "content": d}
            finish = ch.get("finish_reason") or finish
    if usage:
        await db.execute(
            "INSERT INTO usage_logs (user_id, model_key, model_id, mode, purpose, prompt_tokens, completion_tokens, total_tokens, cost_usd, "
            "latency_ms, generation_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            user["id"], resolved.model_key, model_used, "studio", purpose, usage.get("prompt_tokens") or 0,
            usage.get("completion_tokens") or 0, usage.get("total_tokens") or 0, usage.get("cost"), int((time.monotonic() - t0) * 1000), gen_id)
    if finish == "length":
        yield {"type": "notice", "message": "Jawaban AI terpotong karena batas token. Minta 'lanjutkan' atau pecah permintaan."}
    yield {"type": "_text", "text": "".join(parts), "usage": usage, "model_id": model_used}


# ===================================================================== parsing file / kode
_FILE_RE = re.compile(r'<file\s+path\s*=\s*["\']([^"\']+)["\']\s*>\s*\n?(.*?)\n?\s*</file>', re.S | re.I)
_FENCE_RE = re.compile(r"```([\w+-]*)[^\n]*\n(.*?)```", re.S)
_LANG_FILE = {"html": "index.html", "htm": "index.html", "css": "style.css", "js": "script.js", "javascript": "script.js"}
_SAFE_PATH = re.compile(r"^[\w][\w./-]{0,120}$")


def parse_files(text: str) -> dict[str, str]:
    """Ambil file dari jawaban AI: format <file path="..."> … </file>, cadangan blok kode ```html/css/js```."""
    files: dict[str, str] = {}
    for path, body in _FILE_RE.findall(text):
        path = re.sub(r"^(\./)+|^/+", "", path.strip())
        if re.match(r"^[\w.][\w./ -]{0,160}$", path) and ".." not in path.split("/"):
            body = re.sub(r"^```[\w+-]*\n|\n?```\s*$", "", body.strip("\n"))  # model kadang membungkus isi dgn ```
            files[path] = body.strip("\n") + "\n"
    if files:
        return files
    for lang, body in _FENCE_RE.findall(text):
        name = _LANG_FILE.get(lang.lower())
        if name and name not in files:
            files[name] = body.strip("\n") + "\n"
    return files


def strip_files(text: str) -> str:
    """Teks penjelasan saja (tanpa isi file)."""
    t = _FILE_RE.sub("", text)
    t = re.sub(r'<file\s+path=.*$', "", t, flags=re.S)  # file yang belum tertutup
    return re.sub(r"\n{3,}", "\n\n", t).strip()


_RESULT_RE = re.compile(r"<result(?:\s+lang\s*=\s*[\"']?([\w+#.-]*)[\"']?)?\s*>\s*\n?(.*?)\n?\s*</result>", re.S | re.I)


def parse_result(text: str) -> tuple[str | None, str | None]:
    m = _RESULT_RE.search(text)
    if not m:
        return None, None
    body = re.sub(r"^```[\w+#.-]*\n|\n?```\s*$", "", m.group(2).strip("\n"))
    return body.rstrip() + "\n", (m.group(1) or None)


def unified_diff(a: str, b: str, name_a: str = "sebelum", name_b: str = "sesudah") -> str:
    return "".join(difflib.unified_diff(a.splitlines(keepends=True), b.splitlines(keepends=True), name_a, name_b, n=3))


# ===================================================================== AI PLAYGROUND
PLAYGROUND_SYSTEM = """Kamu adalah DEPAI Playground, web developer front-end senior.
Tugas: membuat atau memperbaiki website statis yang berjalan langsung di browser (HTML + CSS + JavaScript murni,
boleh CDN publik seperti Tailwind CDN, Google Fonts, Chart.js bila perlu). Tanpa build step, tanpa backend.

ATURAN OUTPUT (wajib):
1. Tulis 1–3 kalimat singkat apa yang kamu buat/ubah.
2. Lalu tulis SETIAP file yang dibuat atau diubah SECARA LENGKAP (bukan potongan, tanpa "..." ) dengan format persis:
<file path="index.html">
...isi lengkap...
</file>
3. Struktur default: index.html, style.css, script.js. index.html memuat <link rel="stylesheet" href="style.css">
   dan <script src="script.js"></script>. File yang tidak berubah TIDAK perlu ditulis ulang.
4. Desain modern, responsif (mobile-first), aksesibel, kontras cukup, tanpa error console.
5. Jangan membungkus isi file dengan ``` di dalam tag <file>."""


class PlaygroundIn(BaseModel):
    instruction: str = Field(min_length=1, max_length=8000)
    files: dict[str, str] = Field(default_factory=dict)
    model: str | None = None
    console_errors: list[str] = Field(default_factory=list, max_length=20)


@router.post("/api/studio/playground")
async def playground_generate(body: PlaygroundIn, user=CurrentUser):
    files = {k: v[:MAX_FILE_CHARS] for k, v in list(body.files.items())[:12] if _SAFE_PATH.match(k)}

    async def gen():
        ctx = "\n\n".join(f'<file path="{p}">\n{c}\n</file>' for p, c in files.items() if c.strip())
        prompt = (f"FILE SAAT INI:\n{ctx}\n\n" if ctx else "Belum ada file (buat dari nol).\n\n")
        if body.console_errors:
            prompt += "ERROR DI CONSOLE PREVIEW:\n" + "\n".join(e[:400] for e in body.console_errors) + "\n\n"
        prompt += f"PERMINTAAN PENGGUNA:\n{body.instruction}"
        async for ev in llm_stream(user, body.model, PLAYGROUND_SYSTEM, prompt, "playground", big_output=True, temperature=0.4):
            if ev["type"] != "_text":
                yield ev
                continue
            changed = parse_files(ev["text"])
            if not changed:
                raise DepaiError("AI tidak mengembalikan file. Coba perjelas permintaan atau ganti model.", code="no_files")
            yield {"type": "files", "files": changed, "merged": {**files, **changed}, "summary": strip_files(ev["text"]),
                   "model_id": ev["model_id"]}
    return streaming(gen())


class PlaygroundSave(BaseModel):
    title: str = Field(default="Playground baru", max_length=200)
    files: dict[str, str] = Field(default_factory=dict)


def _clean_files(files: dict[str, str]) -> dict[str, str]:
    out = {k: v for k, v in list(files.items())[:30] if _SAFE_PATH.match(k) and ".." not in k}
    if sum(len(v) for v in out.values()) > 1_000_000:
        raise DepaiError("Total isi file playground maksimal 1 MB.")
    return out


@router.get("/api/playgrounds")
async def list_playgrounds(user=CurrentUser):
    return {"items": await db.fetch_all(
        "SELECT id, title, created_at, updated_at FROM playgrounds WHERE user_id=%s ORDER BY updated_at DESC LIMIT 200", user["id"])}


@router.post("/api/playgrounds")
async def create_playground(body: PlaygroundSave, user=CurrentUser):
    return await db.fetch_one("INSERT INTO playgrounds (user_id, title, files) VALUES (%s,%s,%s) RETURNING *",
                              user["id"], body.title.strip() or "Playground baru", J(_clean_files(body.files)))


@router.get("/api/playgrounds/{pid}")
async def get_playground(pid: str, user=CurrentUser):
    row = await db.fetch_one("SELECT * FROM playgrounds WHERE id=%s AND user_id=%s", pid, user["id"])
    if not row:
        raise NotFound("Playground tidak ditemukan")
    return row


@router.put("/api/playgrounds/{pid}")
async def update_playground(pid: str, body: PlaygroundSave, user=CurrentUser):
    row = await db.fetch_one("UPDATE playgrounds SET title=%s, files=%s, updated_at=NOW() WHERE id=%s AND user_id=%s RETURNING *",
                             body.title.strip() or "Playground baru", J(_clean_files(body.files)), pid, user["id"])
    if not row:
        raise NotFound("Playground tidak ditemukan")
    return row


@router.delete("/api/playgrounds/{pid}")
async def delete_playground(pid: str, user=CurrentUser):
    await db.execute("DELETE FROM playgrounds WHERE id=%s AND user_id=%s", pid, user["id"])
    return {"ok": True}


# ===================================================================== AI CODE STUDIO
ACTIONS = {
    "explain": ("Jelaskan kode ini dengan jelas: tujuan, alur, bagian penting, dan potensi masalah.", False),
    "fix": ("Temukan dan perbaiki SEMUA bug / error pada kode ini. Jelaskan singkat tiap perbaikan.", True),
    "refactor": ("Refactor kode ini agar lebih bersih, mudah dibaca, dan mudah dirawat tanpa mengubah perilakunya.", True),
    "optimize": ("Optimalkan performa & efisiensi kode ini tanpa mengubah perilakunya. Jelaskan peningkatannya.", True),
    "comment": ("Tambahkan komentar & docstring yang berguna (bahasa Indonesia) tanpa mengubah logika.", True),
    "test": ("Tulis unit test lengkap untuk kode ini (framework standar bahasanya). Hasil = file test saja.", True),
    "review": ("Lakukan code review menyeluruh: bug, keamanan, performa, gaya. Beri daftar temuan + saran konkret.", False),
    "security": ("Audit keamanan kode ini (injection, XSS, secrets, validasi input, dll.) lalu berikan versi yang sudah aman.", True),
    "convert": ("Konversi kode ini ke bahasa {target} dengan perilaku yang sama dan gaya idiomatik bahasa tersebut.", True),
    "custom": ("{instruction}", True),
}

CODE_SYSTEM = """Kamu adalah DEPAI Code Studio, software engineer senior. Jawab dalam bahasa Indonesia yang ringkas dan teknis.
Jika tugas menghasilkan kode baru/terubah, tulis penjelasan singkat (markdown) LALU kode hasil LENGKAP (bukan potongan) di:
<result lang="BAHASA">
...kode lengkap tanpa ```...
</result>
Hanya satu blok <result>. Jika tugas hanya penjelasan/review, JANGAN tulis blok <result>."""


class CodeIn(BaseModel):
    action: str = Field(default="explain")
    code: str = Field(default="", max_length=MAX_FILE_CHARS)
    language: str = Field(default="", max_length=40)
    target_language: str = Field(default="", max_length=40)
    instruction: str = Field(default="", max_length=6000)
    model: str | None = None


@router.post("/api/studio/code")
async def code_studio(body: CodeIn, user=CurrentUser):
    if body.action not in ACTIONS:
        raise DepaiError("Aksi Code Studio tidak dikenal.")
    if not body.code.strip() and body.action != "custom":
        raise DepaiError("Tempel atau tulis kodenya dulu.")
    if body.action == "custom" and not body.instruction.strip():
        raise DepaiError("Tulis instruksinya dulu.")
    if body.action == "convert" and not body.target_language.strip():
        raise DepaiError("Pilih bahasa tujuan konversi.")
    task, edits = ACTIONS[body.action]
    task = task.format(target=body.target_language, instruction=body.instruction.strip())
    if body.instruction.strip() and body.action != "custom":
        task += f"\nCatatan tambahan pengguna: {body.instruction.strip()}"

    async def gen():
        prompt = f"TUGAS: {task}\n\nBAHASA: {body.language or 'deteksi otomatis'}\n\nKODE:\n```{body.language}\n{body.code}\n```"
        async for ev in llm_stream(user, body.model, CODE_SYSTEM, prompt, "code_studio", big_output=edits, temperature=0.2):
            if ev["type"] != "_text":
                yield ev
                continue
            code, lang = parse_result(ev["text"]) if edits else (None, None)
            explanation = _RESULT_RE.sub("", ev["text"]).strip()
            yield {"type": "result", "explanation": explanation, "code": code, "language": lang or body.target_language or body.language,
                   "diff": unified_diff(body.code, code) if code and body.action not in ("test", "convert") else None,
                   "model_id": ev["model_id"]}
    return streaming(gen())


RUNNERS = {"python": ("main.py", "python3 main.py"), "javascript": ("main.js", "node main.js")}


class RunIn(BaseModel):
    language: str
    code: str = Field(max_length=MAX_FILE_CHARS)
    stdin: str = Field(default="", max_length=20000)


@router.post("/api/studio/run")
async def run_code(body: RunIn, user=CurrentUser):
    """Jalankan kode Python / JavaScript sungguhan di sandbox (timeout & batas memori sama seperti terminal project)."""
    lang = body.language.lower()
    lang = {"py": "python", "js": "javascript", "node": "javascript"}.get(lang, lang)
    if lang not in RUNNERS:
        raise DepaiError("Saat ini yang bisa dijalankan: Python dan JavaScript (Node.js).")
    fname, cmd = RUNNERS[lang]
    base = Path(settings.data_dir) / "studio" / str(user["id"])
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="run-", dir=base))
    (work / fname).write_text(body.code, encoding="utf-8")
    if body.stdin:
        (work / "stdin.txt").write_text(body.stdin, encoding="utf-8")
        cmd += " < stdin.txt"
    res = await sandbox.run_command(cmd, work, timeout=min(30, settings.sandbox_timeout))
    try:
        for f in work.iterdir():
            f.unlink(missing_ok=True) if f.is_file() else None
        work.rmdir()
    except OSError:
        pass
    return {"id": uuid.uuid4().hex[:8], "exit_code": res.exit_code, "stdout": res.stdout, "stderr": res.stderr,
            "duration_ms": res.duration_ms, "timed_out": res.timed_out, "truncated": res.truncated}


# ===================================================================== DEPAI Studio
# Tempat khusus membuat website, bot Telegram, bot WhatsApp, REST API, dan aplikasi dengan AI.
# Hasilnya proyek NYATA di Workspace DEPAI (file di disk + riwayat perubahan) yang bisa diedit, dijalankan di
# terminal sandbox, di-download ZIP, dan dikembangkan lagi dengan AI.
from app.services import workspace  # noqa: E402

STACKS: dict[str, dict[str, dict]] = {
    "website": {
        "static": {"label": "HTML + CSS + JS", "install": "", "start": "python3 -m http.server 8080",
                   "guide": "Website statis: index.html, style.css, script.js (+ halaman lain bila perlu). Tanpa build step, tanpa CDN wajib."},
        "tailwind": {"label": "HTML + Tailwind CDN", "install": "", "start": "python3 -m http.server 8080",
                     "guide": "Website statis memakai Tailwind via <script src=\"https://cdn.tailwindcss.com\"></script>, ditambah script.js."},
    },
    "telegram": {
        "python": {"label": "Python (python-telegram-bot)", "install": "pip install -r requirements.txt", "start": "python3 bot.py",
                   "guide": "Python 3.10+, python-telegram-bot>=21 (async, Application.builder()), python-dotenv. File: bot.py, "
                            "requirements.txt, .env.example (TELEGRAM_BOT_TOKEN, opsional OPENROUTER_API_KEY untuk balasan AI via "
                            "https://openrouter.ai/api/v1/chat/completions memakai httpx), README.md."},
        "node": {"label": "Node.js (Telegraf)", "install": "npm install", "start": "node index.js",
                 "guide": "Node.js 18+, telegraf ^4, dotenv. File: index.js, package.json (\"type\":\"module\" bila pakai import), "
                          ".env.example (TELEGRAM_BOT_TOKEN, opsional OPENROUTER_API_KEY memakai fetch bawaan), README.md."},
    },
    "whatsapp": {
        "baileys": {"label": "Node.js (Baileys, scan QR)", "install": "npm install", "start": "node index.js",
                    "guide": "Node.js 18+, @whiskeysockets/baileys (makeWASocket, useMultiFileAuthState('auth'), tampilkan QR di terminal "
                             "dengan qrcode-terminal, reconnect otomatis kecuali logout), pino, dotenv. File: index.js, package.json "
                             "(\"type\":\"module\"), .env.example, README.md (cara scan QR dari WhatsApp → Perangkat tertaut)."},
        "cloud": {"label": "WhatsApp Cloud API (resmi Meta)", "install": "npm install", "start": "node server.js",
                  "guide": "Node.js 18+, express, dotenv. Webhook GET verifikasi (hub.mode/hub.verify_token/hub.challenge) dan POST pesan "
                           "masuk; balas lewat https://graph.facebook.com/v21.0/{PHONE_NUMBER_ID}/messages dengan fetch. File: server.js, "
                           "package.json, .env.example (WHATSAPP_TOKEN, PHONE_NUMBER_ID, VERIFY_TOKEN, PORT), README.md (setup Meta Developer)."},
    },
    "api": {
        "fastapi": {"label": "Python (FastAPI)", "install": "pip install -r requirements.txt", "start": "uvicorn main:app --host 0.0.0.0 --port 8000",
                    "guide": "FastAPI + Pydantic v2 + uvicorn. Struktur: main.py (atau app/ bila besar), requirements.txt, .env.example, "
                             "README.md dengan contoh curl, tests/test_api.py (pytest + fastapi.testclient). Gunakan SQLite (sqlite3) bila perlu data."},
        "express": {"label": "Node.js (Express)", "install": "npm install", "start": "node server.js",
                    "guide": "Express 4, validasi input manual, error handler JSON, CORS. File: server.js, package.json, .env.example, "
                             "README.md dengan contoh curl."},
    },
    "app": {
        "webapp": {"label": "Web app (HTML/JS, tanpa build)", "install": "", "start": "python3 -m http.server 8080",
                   "guide": "Aplikasi web satu halaman: index.html, style.css, app.js. State di localStorage, UI responsif seperti aplikasi mobile, "
                            "bisa di-install sebagai PWA (manifest.json + service-worker.js sederhana)."},
        "fullstack": {"label": "Full-stack (Express + frontend)", "install": "npm install", "start": "node server.js",
                      "guide": "Backend Express (server.js) dengan REST API + penyimpanan file JSON (data.json) dan frontend statis di "
                               "public/ (index.html, style.css, app.js) yang memanggil API dengan fetch. package.json, README.md."},
        "streamlit": {"label": "Python (Streamlit)", "install": "pip install -r requirements.txt", "start": "streamlit run app.py --server.port 8501",
                      "guide": "Aplikasi data/AI dengan Streamlit: app.py, requirements.txt, README.md."},
    },
}
KIND_LABEL = {"website": "Website", "telegram": "Bot Telegram", "whatsapp": "Bot WhatsApp", "api": "REST API", "app": "Aplikasi"}

BUILD_SYSTEM = """Kamu adalah DEPAI Studio, senior software engineer yang membangun proyek LENGKAP dan SIAP JALAN.
Jenis proyek: {kind_label}. Stack: {stack_label}.
Panduan stack: {guide}

ATURAN OUTPUT (wajib):
1. Tulis SETIAP file dengan format persis:
<file path="path/relatif.ext">
...isi file lengkap...
</file>
2. Kode harus lengkap, bisa langsung dijalankan, tanpa placeholder "TODO"/"...". Rahasia (token, API key) HANYA lewat environment
   variable + file .env.example — jangan pernah menulis token asli.
3. Selalu sertakan README.md (bahasa Indonesia): fitur, cara install, cara menjalankan, konfigurasi env, dan cara deploy singkat.
4. Setelah semua file, tulis satu baris: <run install="perintah install" start="perintah menjalankan" />
5. Di luar tag file, tulis ringkasan singkat (maks 6 poin) dalam bahasa Indonesia.
6. Saat MENGUBAH proyek yang sudah ada, tulis ulang HANYA file yang berubah/baru (isi lengkap). Untuk menghapus file tulis
   <delete path="path/file" />.
7. Jangan membungkus isi file dengan ``` di dalam tag <file>."""

_STUDIO_PATH = re.compile(r"^[\w.][\w./ -]{0,160}$")


def _ok_path(p: str) -> bool:
    return bool(_STUDIO_PATH.match(p)) and ".." not in p.split("/") and not p.startswith(".git/")


_RUN_RE = re.compile(r'<run\s+install\s*=\s*"([^"]*)"\s+start\s*=\s*"([^"]*)"\s*/?>', re.I)
_DEL_RE = re.compile(r'<delete\s+path\s*=\s*"([^"]+)"\s*/?>', re.I)


class BuildIn(BaseModel):
    kind: str = Field(default="website")
    stack: str = Field(default="", max_length=40)
    description: str = Field(default="", max_length=8000)
    name: str = Field(default="", max_length=120)
    project_id: str | None = None
    instruction: str = Field(default="", max_length=8000)
    model: str | None = None


def _project_context(pid, limit: int = 60000) -> str:
    root = workspace.working_dir(pid)
    blocks, used = [], 0
    skip = {"node_modules", ".git", "__pycache__", "venv", ".venv", "auth", "dist", "build"}
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root).as_posix()
        if not f.is_file() or any(part in skip for part in f.relative_to(root).parts) or f.stat().st_size > 120_000:
            continue
        try:
            txt = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if used + len(txt) > limit:
            blocks.append(f"(file {rel} tidak disertakan karena batas konteks)")
            continue
        used += len(txt)
        blocks.append(f'<file path="{rel}">\n{txt}\n</file>')
    return "\n\n".join(blocks)


@router.get("/api/studio/stacks")
async def studio_stacks():
    return {"kinds": [{"kind": k, "label": KIND_LABEL[k], "stacks": [{"id": sid, **{x: v[x] for x in ("label", "install", "start")}}
                                                                   for sid, v in st.items()]} for k, st in STACKS.items()]}


@router.get("/api/studio/builds")
async def studio_builds(user=CurrentUser):
    return {"items": await db.fetch_all(
        "SELECT id, name, description, studio_kind, studio_stack, file_count, updated_at FROM projects "
        "WHERE user_id=%s AND studio_kind IS NOT NULL ORDER BY updated_at DESC LIMIT 100", user["id"])}


@router.post("/api/studio/build")
async def studio_build(body: BuildIn, user=CurrentUser):
    existing = None
    if body.project_id:
        existing = await workspace.get_project(user["id"], body.project_id)
        kind = existing.get("studio_kind") or body.kind
        stack = existing.get("studio_stack") or body.stack
        if not body.instruction.strip():
            raise DepaiError("Tulis perubahan yang diinginkan.")
    else:
        kind, stack = body.kind, body.stack
        if not body.description.strip():
            raise DepaiError("Jelaskan dulu apa yang ingin dibuat.")
    if kind not in STACKS:
        raise DepaiError("Jenis proyek tidak dikenal.")
    stack = stack if stack in STACKS[kind] else next(iter(STACKS[kind]))
    spec = STACKS[kind][stack]
    system = BUILD_SYSTEM.format(kind_label=KIND_LABEL[kind], stack_label=spec["label"], guide=spec["guide"])

    async def gen():
        nonlocal existing
        if existing:
            pid = existing["id"]
            yield {"type": "status", "message": "Membaca file proyek…"}
            prompt = (f"PROYEK SAAT INI ({existing['name']}):\n{_project_context(pid)}\n\n"
                      f"DESKRIPSI AWAL:\n{existing.get('description') or '-'}\n\nPERUBAHAN YANG DIMINTA:\n{body.instruction.strip()}")
        else:
            name = (body.name.strip() or body.description.strip().split("\n")[0])[:80] or KIND_LABEL[kind]
            existing = await db.fetch_one(
                "INSERT INTO projects (user_id, name, description, source, review_mode, studio_kind, studio_stack) "
                "VALUES (%s,%s,%s,'agent','auto',%s,%s) RETURNING *", user["id"], name, body.description.strip(), kind, stack)
            pid = existing["id"]
            workspace.working_dir(pid)
            yield {"type": "project", "project_id": str(pid), "name": name, "kind": kind, "stack": stack}
            prompt = f"BUAT PROYEK BARU.\n\nKEBUTUHAN PENGGUNA:\n{body.description.strip()}"
            if body.instruction.strip():
                prompt += f"\n\nCATATAN TAMBAHAN:\n{body.instruction.strip()}"
        async for ev in llm_stream(user, body.model, system, prompt, "depai_studio", big_output=True, temperature=0.3):
            if ev["type"] != "_text":
                yield ev
                continue
            text = ev["text"]
            files = {p.strip(): c for p, c in parse_files(text).items() if _ok_path(p.strip())}
            deletes = [p for p in _DEL_RE.findall(text) if _ok_path(p)]
            if not files and not deletes:
                raise DepaiError("AI tidak mengembalikan file. Perjelas permintaan atau ganti model.", code="no_files")
            written = []
            for path, content in files.items():
                before = workspace.current_content(pid, path)
                if before == content:
                    continue
                await workspace.record_change(pid, user["id"], path, before, content, author="ai",
                                              summary=f"DEPAI Studio: {'ubah' if before is not None else 'buat'} {path}", apply=True)
                written.append({"path": path, "action": "modify" if before is not None else "create", "size": len(content)})
            for path in deletes:
                before = workspace.current_content(pid, path)
                if before is not None:
                    await workspace.record_change(pid, user["id"], path, before, None, author="ai", summary="DEPAI Studio: hapus", apply=True)
                    written.append({"path": path, "action": "delete", "size": 0})
            await workspace.sync_index(pid)
            m = _RUN_RE.search(text)
            run = {"install": (m.group(1) if m else spec["install"]).strip(), "start": (m.group(2) if m else spec["start"]).strip()}
            summary = _DEL_RE.sub("", _RUN_RE.sub("", strip_files(text))).strip()
            yield {"type": "built", "project_id": str(pid), "files": written, "run": run, "summary": summary, "model_id": ev["model_id"],
                   "kind": kind, "stack": stack}
    return streaming(gen())
