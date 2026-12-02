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
    async for chunk in credit_saver.stream(openrouter, api_key, payload, chain):
        if "_depai_model" in chunk:
            model_used = chunk["_depai_model"]
            yield {"type": "notice", "message": f"Hemat kredit: otomatis pindah ke model {model_used}."}
            continue
        if chunk.get("usage"):
            usage = chunk["usage"]
        for ch in chunk.get("choices") or []:
            d = (ch.get("delta") or {}).get("content")
            if d:
                parts.append(d)
                yield {"type": "token", "content": d}
            finish = ch.get("finish_reason") or finish
    if usage:
        await db.execute(
            "INSERT INTO usage_logs (user_id, model_key, model_id, mode, purpose, prompt_tokens, completion_tokens, total_tokens, cost_usd, latency_ms) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            user["id"], resolved.model_key, model_used, "studio", purpose, usage.get("prompt_tokens") or 0,
            usage.get("completion_tokens") or 0, usage.get("total_tokens") or 0, usage.get("cost"), int((time.monotonic() - t0) * 1000))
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
        path = path.strip().lstrip("./")
        if _SAFE_PATH.match(path) and ".." not in path:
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
