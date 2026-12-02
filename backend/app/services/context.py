"""Context management: token budgeting, ringkasan percakapan, lampiran, dan konteks project."""
from __future__ import annotations

from app.core.config import settings
from app.core.logging import log
from app.database import db
from app.services import files as files_svc
from app.services import openrouter, workspace


def est_tokens(text: str) -> int:
    # Estimasi konservatif (~3.5 karakter per token untuk campuran kode/Indonesia)
    return int(len(text or "") / 3.5) + 4


async def attachment_blocks(user_id, attachments: list[dict], allow_images: bool, budget_chars: int = 60000) -> tuple[str, list[dict]]:
    """Kembalikan (teks lampiran, daftar image_url parts)."""
    texts, images, used = [], [], 0
    for a in attachments or []:
        try:
            f = await files_svc.get_file(user_id, a["file_id"])
        except Exception:
            continue
        if f["category"] == "image":
            url = files_svc.image_data_url(f) if allow_images else None
            if url:
                images.append({"type": "image_url", "image_url": {"url": url}})
            else:
                texts.append(f"[Lampiran gambar: {f['original_name']} — model saat ini tidak mendukung input gambar]")
            continue
        if f["category"] == "archive":
            an = f.get("analysis") or {}
            texts.append(f"[Lampiran arsip: {f['original_name']} — diimpor ke workspace project {an.get('project_id', '')}; "
                         f"{an.get('extracted_files', an.get('entries', '?'))} file]")
            continue
        body = f.get("extracted_text") or ""
        room = max(0, budget_chars - used)
        if not body:
            texts.append(f"[Lampiran: {f['original_name']} — isi tidak dapat diekstrak sebagai teks]")
            continue
        snippet = body[:room]
        used += len(snippet)
        cut = "" if len(snippet) == len(body) else f"\n…[dipotong, total {len(body)} karakter]"
        texts.append(f"=== Lampiran: {f['original_name']} ===\n{snippet}{cut}")
    return "\n\n".join(texts), images


async def project_context(project_id) -> str:
    proj = await db.fetch_one("SELECT name, description, languages, file_count, source FROM projects WHERE id=%s", project_id)
    if not proj:
        return ""
    return (f"KONTEKS PROJECT AKTIF: {proj['name']} ({proj['file_count']} file, sumber: {proj['source']})\n"
            f"Deskripsi: {proj['description']}\nBahasa: {proj['languages']}\nStruktur (working copy):\n"
            f"{workspace.tree_text(project_id, settings.project_tree_entries)}")


async def history_messages(conv: dict, budget_tokens: int, exclude_id=None) -> tuple[list[dict], list[dict]]:
    """Ambil pesan terbaru yang muat dalam budget. Return (dipakai, terlewat_belum_dirangkum)."""
    rows = await db.fetch_all(
        "SELECT id, role, content, created_at FROM messages WHERE conversation_id=%s AND role IN ('user','assistant') "
        "AND status <> 'error' ORDER BY created_at", conv["id"])
    if exclude_id:
        rows = [r for r in rows if r["id"] != exclude_id]
    kept, used = [], 0
    for r in reversed(rows):
        t = est_tokens(r["content"])
        if used + t > budget_tokens and kept:
            break
        kept.append(r)
        used += t
    kept.reverse()
    dropped = rows[: len(rows) - len(kept)]
    upto = conv.get("summary_upto_message_id")
    if upto:
        ids = [r["id"] for r in dropped]
        if upto in ids:
            dropped = dropped[ids.index(upto) + 1:]
    return kept, dropped


async def summarize(user_id, conv: dict, dropped: list[dict], api_key: str, model_id: str) -> str | None:
    if not dropped:
        return conv.get("summary")
    transcript = "\n".join(f"{r['role'].upper()}: {r['content'][:1500]}" for r in dropped)[-24000:]
    prev = conv.get("summary") or ""
    words = settings.credit_saver_summary_words if settings.credit_saver else 250
    prompt = ("Perbarui ringkasan percakapan berikut. Pertahankan: tujuan pengguna, keputusan, instruksi penting, "
              f"nama file/project, teknologi, dan pekerjaan yang belum selesai. Tulis padat dalam poin-poin, maksimal {words} kata.\n\n"
              f"RINGKASAN SEBELUMNYA:\n{prev or '(belum ada)'}\n\nPESAN BARU UNTUK DIRANGKUM:\n{transcript}")
    try:
        data = await openrouter.chat(api_key, {"model": model_id, "max_tokens": 600 if words > 120 else 260, "temperature": 0.2,
                                               "messages": [{"role": "user", "content": prompt}]})
        summary = data["choices"][0]["message"]["content"].strip()
        u = data.get("usage") or {}
        await db.execute(
            "INSERT INTO usage_logs (user_id, conversation_id, model_id, purpose, prompt_tokens, completion_tokens, total_tokens, cost_usd, generation_id) "
            "VALUES (%s,%s,%s,'summary',%s,%s,%s,%s,%s)", user_id, conv["id"], model_id, u.get("prompt_tokens", 0),
            u.get("completion_tokens", 0), u.get("total_tokens", 0), u.get("cost"), data.get("id"))
    except Exception as exc:
        log.warning("summarize failed: %s", exc)
        return prev or None
    await db.execute("UPDATE conversations SET summary=%s, summary_upto_message_id=%s WHERE id=%s",
                     summary, dropped[-1]["id"], conv["id"])
    return summary
