"""DEPAI Memory — DEPAI mengingat preferensi & konteks proyek pengguna lintas percakapan.

Cara kerja (hemat kredit):
1. Perintah eksplisit langsung disimpan TANPA panggilan AI:
   "ingat bahwa aku pakai Laravel", "catat: jawab selalu pakai bahasa santai", "lupakan soal Laravel".
2. Pembelajaran otomatis hanya berjalan bila pesan pengguna memang berisi info pribadi/preferensi/proyek
   (deteksi pola, tanpa AI). Ekstraksinya memakai model GRATIS lebih dulu, di latar belakang (tidak memperlambat chat).
3. Memori relevan (global + project aktif) disuntikkan ke system prompt sebagai daftar ringkas (maks. ~1.400 karakter),
   jadi DEPAI tetap "ingat" walau riwayat chat yang dikirim ke model dipangkas untuk menghemat token.
"""
from __future__ import annotations

import asyncio
import difflib
import json
import re

from app.core.logging import log
from app.database import db

KINDS = ("preference", "fact", "project", "instruction")
KIND_LABEL = {"preference": "preferensi", "fact": "fakta", "project": "proyek", "instruction": "instruksi"}
MAX_PER_USER = 300
BLOCK_CHARS = 1400
BLOCK_ITEMS = 30

_REMEMBER = re.compile(
    r"^\s*(?:tolong\s+|please\s+|dep(?:ai)?,?\s+)?(?:ingat(?:lah|kan|in)?|catat(?:lah|kan)?|simpan(?:\s+(?:ke|di|dalam)\s+memori)?|remember)"
    r"(?:\s+(?:ya|yah|ini|bahwa|kalau|kalo|that))*\s*[:,\-]?\s+(?P<c>.{3,480})$", re.I | re.S)
_FORGET = re.compile(r"^\s*(?:tolong\s+)?(?:lupakan|lupain|hapus\s+(?:dari\s+)?memori(?:\s+tentang)?|forget)"
                     r"(?:\s+(?:soal|tentang|bahwa|kalau|about))?\s*[:,\-]?\s+(?P<q>.{2,200})$", re.I | re.S)
# pesan yang kemungkinan berisi info yang layak diingat (tanpa AI → gratis)
_TRIGGER = re.compile(
    r"\b(aku|saya|gue|gw|ku|my|i)\b[^.?!\n]{0,60}\b(suka|lebih suka|nggak suka|gak suka|tidak suka|benci|prefer|biasa(nya)?|selalu|"
    r"pakai|pake|menggunakan|kerja|bekerja|tinggal|domisili|nama(ku)?|umur|lahir|hobi|lagi (bikin|buat|ngerjain)|sedang (membuat|mengerjakan)|"
    r"punya|developer|programmer|mahasiswa|pelajar|guru|owner|pemilik)\b"
    r"|\b(nama (aku|saya|gue)|panggil (aku|saya|gue))\b"
    r"|\b(project|proyek|repo|aplikasi|app|website|bot)\s+(ini|aku|saya|ku|gue)\b"
    r"|\b(stack|framework|database|bahasa pemrograman)\b[^.?!\n]{0,40}\b(pakai|pake|menggunakan|adalah|=)\b"
    r"|\b(mulai sekarang|ke ?depannya|seterusnya|jangan pernah|selalu jawab|tolong selalu|setiap kali)\b", re.I)
_PROJECT_HINT = re.compile(r"\b(project|proyek|repo|stack|framework|database|backend|frontend|deploy|server|api|aplikasi|website|bot)\b", re.I)
_PREF_HINT = re.compile(r"\b(suka|prefer|lebih suka|gaya|bahasa|panggil|jawab|selalu|jangan|singkat|santai|formal|detail)\b", re.I)
_INSTR_HINT = re.compile(r"\b(selalu|jangan pernah|mulai sekarang|setiap kali|tolong selalu|harus)\b", re.I)


def _norm(t: str) -> str:
    return re.sub(r"[^\w\s]", "", (t or "").lower()).strip()


def similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def guess_kind(content: str, project_id=None) -> str:
    if _INSTR_HINT.search(content):
        return "instruction"
    if project_id or _PROJECT_HINT.search(content):
        return "project"
    if _PREF_HINT.search(content):
        return "preference"
    return "fact"


def parse_command(text: str) -> tuple[str, str] | None:
    """('remember', isi) / ('forget', kata kunci) bila pesan adalah perintah memori eksplisit."""
    t = (text or "").strip()
    if not t or len(t) > 500 or "\n\n" in t:
        return None
    m = _REMEMBER.match(t)
    if m:
        c = m.group("c").strip().rstrip(".")
        return ("remember", c[0].upper() + c[1:]) if len(c) >= 3 else None
    m = _FORGET.match(t)
    if m:
        return "forget", m.group("q").strip().rstrip(".?!")
    return None


def worth_learning(text: str) -> bool:
    t = (text or "").strip()
    return 8 <= len(t) <= 4000 and bool(_TRIGGER.search(t))


# ------------------------------------------------------------------ penyimpanan
async def enabled(user_id) -> bool:
    row = await db.fetch_one("SELECT memory_enabled FROM user_settings WHERE user_id=%s", user_id)
    return True if not row or row.get("memory_enabled") is None else bool(row["memory_enabled"])


async def list_items(user_id, project_id=None, scope: str = "all") -> list[dict]:
    if scope == "project" and project_id:
        return await db.fetch_all("SELECT * FROM user_memories WHERE user_id=%s AND project_id=%s ORDER BY pinned DESC, updated_at DESC",
                                  user_id, project_id)
    if scope == "global":
        return await db.fetch_all("SELECT * FROM user_memories WHERE user_id=%s AND project_id IS NULL ORDER BY pinned DESC, updated_at DESC", user_id)
    return await db.fetch_all("SELECT * FROM user_memories WHERE user_id=%s ORDER BY pinned DESC, updated_at DESC", user_id)


async def add(user_id, content: str, *, kind: str | None = None, project_id=None, source: str = "manual",
              conversation_id=None, pinned: bool = False) -> dict:
    """Simpan memori; bila sudah ada yang sangat mirip, perbarui yang lama (tidak dobel)."""
    content = " ".join((content or "").split())[:500]
    if not content:
        raise ValueError("Isi memori kosong")
    kind = kind if kind in KINDS else guess_kind(content, project_id)
    rows = await db.fetch_all("SELECT * FROM user_memories WHERE user_id=%s AND project_id IS NOT DISTINCT FROM %s", user_id, project_id)
    for r in rows:
        if similar(r["content"], content) >= 0.82:
            return await db.fetch_one("UPDATE user_memories SET content=%s, kind=%s, updated_at=NOW(), pinned=pinned OR %s WHERE id=%s RETURNING *",
                                      content, kind, pinned, r["id"])
    row = await db.fetch_one(
        "INSERT INTO user_memories (user_id, project_id, conversation_id, kind, content, source, pinned) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        user_id, project_id, conversation_id, kind, content, source, pinned)
    # batas per pengguna: buang memori otomatis tertua yang tidak dipin
    await db.execute(
        "DELETE FROM user_memories WHERE id IN (SELECT id FROM user_memories WHERE user_id=%s AND NOT pinned "
        "ORDER BY (source='auto') DESC, COALESCE(last_used_at, updated_at) ASC OFFSET %s)", user_id, MAX_PER_USER)
    return row


async def forget(user_id, query: str, project_id=None) -> list[dict]:
    q = _norm(query)
    rows = await db.fetch_all("SELECT * FROM user_memories WHERE user_id=%s", user_id)
    hit = [r for r in rows if (q and q in _norm(r["content"])) or similar(r["content"], query) >= 0.6
           or (len(q.split()) <= 4 and all(w in _norm(r["content"]) for w in q.split() if len(w) > 2) and any(len(w) > 2 for w in q.split()))]
    for r in hit:
        await db.execute("DELETE FROM user_memories WHERE id=%s", r["id"])
    return hit


_WORD = re.compile(r"[a-z0-9]{3,}")
_STOP = {"yang", "dan", "ini", "itu", "untuk", "dengan", "aku", "kamu", "saya", "pengguna", "apa", "bisa", "ada", "tidak",
         "nggak", "gak", "mau", "dong", "deh", "sih", "kok", "juga", "lagi", "sama", "the", "and", "for", "you"}


def _words(t: str) -> set[str]:
    return {w for w in _WORD.findall((t or "").lower()) if w not in _STOP}


async def context_block(user_id, project_id=None, query: str | None = None, compact: bool = False) -> str:
    """Blok ringkas untuk system prompt: memori global + memori project aktif (yang dipin & terbaru dulu).

    compact=True (chat super hemat): hanya memori yang relevan dengan pesan saat ini — yang dipin, preferensi &
    instruksi (selalu berlaku), lalu yang kata kuncinya cocok — dengan batas karakter kecil. Semua memori tetap
    tersimpan; yang tidak relevan cukup tidak dikirim di pesan ini."""
    rows = await db.fetch_all(
        "SELECT m.id, m.kind, m.content, m.project_id, m.pinned, p.name AS project_name FROM user_memories m "
        "LEFT JOIN projects p ON p.id = m.project_id WHERE m.user_id=%s AND (m.project_id IS NULL OR m.project_id=%s) "
        "ORDER BY m.pinned DESC, (m.project_id IS NOT NULL) DESC, m.updated_at DESC LIMIT %s", user_id, project_id, BLOCK_ITEMS)
    if not rows:
        return ""
    limit = BLOCK_CHARS
    if compact:
        from app.core.config import settings
        limit = settings.memory_block_chars_lite
        q = _words(query or "")

        def score(r):
            hit = len(q & _words(r["content"]))
            return (bool(r.get("pinned")), hit > 0, r["kind"] in ("instruction", "preference"), hit)
        rows = sorted((r for r in rows if r.get("pinned") or r["kind"] in ("instruction", "preference")
                       or (q & _words(r["content"])) or (r.get("project_id") and project_id)), key=score, reverse=True)
        if not rows:
            return ""
    lines, used, ids = [], 0, []
    for r in rows:
        if compact:
            line = f"- {r['content']}"
        else:
            label = f"proyek {r['project_name']}" if r.get("project_id") and r.get("project_name") else KIND_LABEL.get(r["kind"], r["kind"])
            line = f"- [{label}] {r['content']}"
        if used + len(line) > limit:
            if compact:
                continue  # coba memori lain yang lebih pendek
            break
        lines.append(line)
        used += len(line)
        ids.append(r["id"])
    if not lines:
        return ""
    if ids:
        try:
            await db.execute("UPDATE user_memories SET use_count=use_count+1, last_used_at=NOW() WHERE id = ANY(%s)", ids)
        except Exception:  # statistik pemakaian tidak boleh menggagalkan chat
            pass
    if compact:
        return "INGATAN tentang pengguna (pakai bila relevan, jangan disebut):\n" + "\n".join(lines)
    return ("DEPAI MEMORY — hal yang kamu ingat tentang pengguna ini dari percakapan sebelumnya. Gunakan secara natural bila relevan "
            "(jangan dibacakan sebagai daftar, jangan disebut kecuali ditanya). Instruksi pengguna di pesan terbaru lebih diutamakan.\n"
            + "\n".join(lines))


# ------------------------------------------------------------------ pembelajaran otomatis (model gratis, latar belakang)
EXTRACT_PROMPT = """Kamu modul DEPAI Memory. Dari pesan PENGGUNA di bawah, ambil HANYA info yang berguna diingat jangka panjang:
preferensi (gaya jawaban, bahasa, panggilan), fakta tentang pengguna (profesi, lokasi, alat yang dipakai), konteks proyek
(nama, stack, framework, database, tujuan), atau instruksi permanen. Abaikan hal sementara, pertanyaan biasa, dan data sensitif
(password, token, API key, nomor kartu, alamat lengkap).
Tulis tiap memori sebagai kalimat pendek orang ketiga ("Pengguna ...", maks 25 kata). Jangan ulangi yang sudah ada.
Balas HANYA JSON: {"add":[{"content":"...","kind":"preference|fact|project|instruction","scope":"global|project"}]}
Bila tidak ada yang layak diingat: {"add":[]}

MEMORI YANG SUDAH ADA:
%s

PESAN PENGGUNA:
%s"""
_SECRET = re.compile(r"(sk-[a-z0-9-]{10,}|ghp_[A-Za-z0-9]{20,}|password|kata sandi|api[_ ]?key|token\s*[:=])", re.I)


def _parse_json(text: str) -> dict:
    m = re.search(r"\{[\s\S]*\}", text or "")
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except ValueError:
        return {}


async def learn(user_id, text: str, *, project_id=None, conversation_id=None, api_key: str = "", model_id: str = "") -> list[dict]:
    """Ekstrak memori dari pesan pengguna memakai model gratis/termurah. Aman gagal (tidak pernah melempar error)."""
    if not api_key or not worth_learning(text) or _SECRET.search(text):
        return []
    try:
        from app.services import credit_saver, openrouter
        existing = await db.fetch_all("SELECT content FROM user_memories WHERE user_id=%s AND (project_id IS NULL OR project_id=%s) "
                                      "ORDER BY updated_at DESC LIMIT 25", user_id, project_id)
        models = await openrouter.list_models()
        chain = credit_saver.free_models(models, need_tools=False)[:3] + ([model_id] if model_id else [])
        if not chain:
            return []
        payload = {"max_tokens": 220, "temperature": 0, "messages": [{"role": "user", "content": EXTRACT_PROMPT % (
            "\n".join(f"- {r['content']}" for r in existing) or "(belum ada)", text[:2000])}]}
        data = await credit_saver.chat(openrouter, api_key, {**payload, "model": chain[0]}, chain)
        out = _parse_json(data["choices"][0]["message"].get("content") or "")
        saved = []
        for it in (out.get("add") or [])[:3]:
            c = str(it.get("content") or "").strip()
            if not c or _SECRET.search(c) or len(c) > 300:
                continue
            pid = project_id if it.get("scope") == "project" and project_id else None
            saved.append(await add(user_id, c, kind=it.get("kind"), project_id=pid, source="auto", conversation_id=conversation_id))
        return saved
    except Exception as exc:  # memori hanya pelengkap — jangan ganggu chat
        log.info("memory.learn dilewati: %s", exc)
        return []


_TASKS: set = set()


def learn_in_background(*args, **kwargs) -> None:
    task = asyncio.create_task(learn(*args, **kwargs))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


def public(row: dict) -> dict:
    return {"id": str(row["id"]), "content": row["content"], "kind": row["kind"], "source": row["source"], "pinned": row["pinned"],
            "project_id": str(row["project_id"]) if row.get("project_id") else None, "use_count": row.get("use_count", 0),
            "created_at": row.get("created_at"), "updated_at": row.get("updated_at"), "last_used_at": row.get("last_used_at")}
