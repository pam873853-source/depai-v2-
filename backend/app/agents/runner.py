"""Orkestrasi chat & agent: User Request → Planning → Tool Selection → Execution → Analysis → Final Response.

Menghasilkan event SSE nyata. Tidak ada status palsu: event tool_start/tool_end dikirim tepat saat
backend memulai/menyelesaikan eksekusi tool.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import anyio

from app.agents.profiles import PROFILES, COMPUTER_ADDENDUM, LITE_PROMPTS, SEARCH_ADDENDUM, VOICE_ADDENDUM
from app.core.config import settings
from app.core.errors import DepaiError
from app.core.logging import log
from app.database import db
from app.database.db import J
from app.services import context as ctx_svc
from app.services import files as files_svc
from app.services import models as model_svc
from app.services import images as images_svc
from app.services import memory as memory_svc
from app.services import credit_saver, knowledge, openrouter, search, token_saver, workspace
from app.tools.registry import TOOLS, ToolContext, ToolResult, schemas

STOP_FLAGS: set[str] = set()


def _trim(v: Any, n: int = 600) -> Any:
    if isinstance(v, str):
        return v if len(v) <= n else v[:n] + "…"
    if isinstance(v, dict):
        return {k: _trim(x, n) for k, x in v.items()}
    if isinstance(v, list):
        return [_trim(x, n) for x in v[:30]]
    return v


async def ensure_settings(user_id) -> dict:
    row = await db.fetch_one("SELECT * FROM user_settings WHERE user_id=%s", user_id)
    if not row:
        row = await db.fetch_one("INSERT INTO user_settings (user_id) VALUES (%s) ON CONFLICT (user_id) DO UPDATE SET user_id=EXCLUDED.user_id RETURNING *", user_id)
    return row


# ------------------------------------------------------------------ tool execution (dipakai agent & endpoint approval)
async def execute_tool(user_id, name: str, args: dict, *, project_id, conversation_id=None, message_id=None,
                       approved: bool = False, execution_id=None) -> tuple[str, str, ToolResult | None, str | None]:
    """Return (execution_id, status, result, approval_reason)."""
    tool = TOOLS.get(name)
    if not tool:
        return "", "error", ToolResult(False, f"Tool tidak dikenal: {name}"), None
    if execution_id is None:
        row = await db.fetch_one(
            "INSERT INTO tool_executions (user_id, conversation_id, message_id, project_id, tool_name, arguments) "
            "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id", user_id, conversation_id, message_id, project_id, name, J(_trim(args, 20000)))
        execution_id = row["id"]
    t0 = time.monotonic()
    try:
        if tool.needs_project and not project_id:
            raise DepaiError("Tool ini membutuhkan workspace project. Aktifkan Computer Mode atau buka project.")
        reason = tool.approval(args) if (tool.approval and not approved) else None
        if reason:
            await db.execute("UPDATE tool_executions SET status='awaiting_approval', requires_approval=TRUE, approval_reason=%s WHERE id=%s",
                             reason, execution_id)
            return str(execution_id), "awaiting_approval", ToolResult(
                False, f"AWAITING_APPROVAL: '{reason}' membutuhkan persetujuan pengguna (execution_id={execution_id}). "
                       "Jangan ulangi perintah ini; minta pengguna menyetujui lewat tombol di UI."), reason
        res = await tool.handler(ToolContext(user_id, project_id, conversation_id, execution_id, approved), args)
        status = "success" if res.ok else "error"
    except DepaiError as exc:
        res, status = ToolResult(False, exc.message), "error"
    except (KeyError, TypeError, ValueError) as exc:
        res, status = ToolResult(False, f"Argumen tool tidak valid: {exc}"), "error"
    except Exception as exc:  # jangan crash agent; catat detail di log server
        log.exception("tool %s crashed", name)
        res, status = ToolResult(False, f"Tool gagal dijalankan ({exc.__class__.__name__})."), "error"
    await db.execute(
        "UPDATE tool_executions SET status=%s, output=%s, error_message=%s, exit_code=%s, duration_ms=%s, finished_at=NOW() WHERE id=%s",
        "approved" if approved and status == "success" else status, res.output[:50000], None if res.ok else res.output[:2000],
        res.exit_code, int((time.monotonic() - t0) * 1000), execution_id)
    return str(execution_id), status, res, None


# ------------------------------------------------------------------ image generation
class _ImageDone(Exception):
    """Penanda: jawaban berupa gambar sudah selesai (lewati alur chat teks)."""


async def _generate_images(user_id, conv, am_id, resolved, api_key, prompt):
    ev = {"id": uuid.uuid4().hex[:10], "name": "image_generator", "label": "Membuat gambar",
          "args": {"prompt": prompt[:200], "engine": "gratis dulu (hemat kredit)" if images_svc.free_first() else "OpenRouter"}, "status": "running"}
    yield {"type": "tool_start", **ev}
    t0 = time.monotonic()
    try:
        res = await images_svc.generate_smart(api_key, resolved.model_key, prompt, aspect_ratio=images_svc.aspect_from_text(prompt))
    except DepaiError as exc:
        ev.update(status="error", output=exc.message)
        yield {"type": "tool_end", **ev}
        raise
    caption, imgs, usage = res["caption"], res["images"], res["usage"]
    model = {"id": res["model_id"], "name": res["model_name"]}
    urls = []
    for mime, data in imgs[:4]:
        iid = await images_svc.save(user_id, conv["id"], am_id, prompt, model["id"], mime, data)
        urls.append(f"/api/images/{iid}")
    ev.update(status="success", output=f"{len(urls)} gambar dibuat dengan {model.get('name') or model['id']}",
              duration_ms=int((time.monotonic() - t0) * 1000), data={"images": urls})
    yield {"type": "tool_end", **ev}
    alt = re.sub(r"[\[\]\n]", " ", prompt)[:120]
    content = (caption + "\n\n" if caption else "") + "\n\n".join(f"![{alt}]({u})" for u in urls)
    yield {"type": "token", "content": content}
    try:
        await db.execute(
            "INSERT INTO usage_logs (user_id, conversation_id, message_id, model_key, model_id, mode, purpose, prompt_tokens, "
            "completion_tokens, total_tokens, cost_usd, latency_ms) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            user_id, conv["id"], am_id, resolved.model_key, model["id"], "normal", "image", usage.get("prompt_tokens") or 0,
            usage.get("completion_tokens") or 0, usage.get("total_tokens") or 0, usage.get("cost"), int((time.monotonic() - t0) * 1000))
    except Exception:  # log pemakaian tidak boleh menggagalkan hasil gambar
        log.warning("usage log image gagal", exc_info=True)
    yield {"type": "_result", "content": content, "events": [ev], "usage": usage}


# ------------------------------------------------------------------ main chat flow
class ChatRequest(dict):
    pass


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, default=str, ensure_ascii=False)}\n\n"


async def run_chat(user: dict, req: dict) -> AsyncIterator[dict]:
    user_id = user["id"]
    us = await ensure_settings(user_id)
    mode = req.get("mode") or "normal"
    image_mode = mode == "image"  # mode gambar disimpan sebagai 'normal' di DB
    if mode not in ("normal", "search", "computer"):
        mode = "normal"
    text = (req.get("message") or "").strip()
    attachments = req.get("attachments") or []

    # ---------- conversation
    conv_id = req.get("conversation_id")
    if conv_id:
        conv = await db.fetch_one("SELECT * FROM conversations WHERE id=%s AND user_id=%s", conv_id, user_id)
        if not conv:
            raise DepaiError("Percakapan tidak ditemukan", status_code=404)
    else:
        if not text and not attachments:
            raise DepaiError("Pesan kosong")
        conv = await db.fetch_one(
            "INSERT INTO conversations (user_id, title, model_key, mode, project_id) VALUES (%s,%s,%s,%s,%s) RETURNING *",
            user_id, (text or "Lampiran file")[:70], req.get("model") or us["default_model"], mode, req.get("project_id"))

    # ---------- user message (baru / edit / regenerate)
    if req.get("edit_message_id"):
        um = await db.fetch_one("SELECT * FROM messages WHERE id=%s AND conversation_id=%s AND role='user'", req["edit_message_id"], conv["id"])
        if not um:
            raise DepaiError("Pesan yang diedit tidak ditemukan")
        await db.execute("DELETE FROM messages WHERE conversation_id=%s AND created_at > %s", conv["id"], um["created_at"])
        await db.execute("UPDATE messages SET content=%s WHERE id=%s", text, um["id"])
        um["content"] = text
        attachments = um["attachments"] or []
    elif req.get("regenerate"):
        um = await db.fetch_one("SELECT * FROM messages WHERE conversation_id=%s AND role='user' ORDER BY created_at DESC LIMIT 1", conv["id"])
        if not um:
            raise DepaiError("Tidak ada pesan untuk di-regenerate")
        await db.execute("DELETE FROM messages WHERE conversation_id=%s AND created_at > %s", conv["id"], um["created_at"])
        text, attachments = um["content"], um["attachments"] or []
    else:
        clean_att = []
        for a in attachments[:10]:
            f = await files_svc.get_file(user_id, a["file_id"])
            clean_att.append({"file_id": str(f["id"]), "name": f["original_name"], "category": f["category"], "size": f["size_bytes"]})
        attachments = clean_att
        um = await db.fetch_one(
            "INSERT INTO messages (conversation_id, user_id, role, content, mode, attachments) VALUES (%s,%s,'user',%s,%s,%s) RETURNING *",
            conv["id"], user_id, text, mode, J(attachments))

    yield {"type": "conversation", "conversation_id": str(conv["id"]), "title": conv["title"], "user_message_id": str(um["id"])}

    # ---------- ZIP → project workspace otomatis
    project_id = conv.get("project_id") or req.get("project_id")
    events: list[dict] = []
    archives = [a for a in attachments if a.get("category") == "archive"]
    pre_events: list[dict] = []
    for a in archives:
        f = await files_svc.get_file(user_id, a["file_id"])
        if (f.get("analysis") or {}).get("project_id"):
            project_id = project_id or f["analysis"]["project_id"]
            continue
        ev = {"id": uuid.uuid4().hex[:10], "name": "zip_extractor", "label": "Mengekstrak & memeriksa keamanan arsip",
              "args": {"file": f["original_name"]}, "status": "running"}
        pre_events.append({"type": "tool_start", **ev})
        try:
            imp = await files_svc.import_archive_as_project(user_id, f["id"], project_id=project_id)
            project_id = imp["project_id"]
            ev.update(status="success", output=f"{imp['report'].get('extracted_files')} file diekstrak ke workspace project")
        except DepaiError as exc:
            ev.update(status="error", output=exc.message)
        pre_events.append({"type": "tool_end", **ev})
        events.append(ev)
    if archives and project_id and mode != "computer":
        mode = "computer"
        pre_events.append({"type": "mode", "mode": "computer", "reason": "Arsip project terdeteksi — Computer Mode diaktifkan untuk mengedit ZIP."})
    if mode == "computer" and not project_id:
        p = await db.fetch_one("INSERT INTO projects (user_id, name, description, source) VALUES (%s,%s,%s,'agent') RETURNING id",
                               user_id, f"Workspace: {conv['title'][:60]}", "Dibuat otomatis oleh Computer Mode")
        project_id = p["id"]
        workspace.working_dir(project_id)
    if project_id and conv.get("project_id") != project_id:
        await db.execute("UPDATE conversations SET project_id=%s WHERE id=%s", project_id, conv["id"])
    await db.execute("UPDATE conversations SET mode=%s, model_key=%s, updated_at=NOW() WHERE id=%s",
                     mode, req.get("model") or conv["model_key"], conv["id"])

    # ---------- model
    resolved = await model_svc.resolve(user_id, req.get("model") or conv["model_key"], us)
    wants_image = bool(text) and (image_mode or (mode == "normal" and not attachments and images_svc.is_image_request(text)))
    mem_on = settings.memory_enabled and us.get("memory_enabled") is not False
    mem_cmd = memory_svc.parse_command(text) if mem_on and not attachments and not image_mode else None
    if mem_cmd:
        wants_image = False
    try:
        api_key = await openrouter.get_user_key(user_id)
    except DepaiError:
        if not (wants_image or mem_cmd):
            raise
        api_key = ""  # gambar gratis tetap bisa dibuat tanpa API key / kredit OpenRouter
    am = await db.fetch_one(
        "INSERT INTO messages (conversation_id, user_id, role, content, model_key, model_id, mode, status) "
        "VALUES (%s,%s,'assistant','',%s,%s,%s,'streaming') RETURNING id", conv["id"], user_id, resolved.model_key, resolved.model_id, mode)
    am_id = str(am["id"])
    yield {"type": "start", "conversation_id": str(conv["id"]), "user_message_id": str(um["id"]), "assistant_message_id": am_id,
           "model_key": resolved.model_key, "model_id": resolved.model_id, "model_name": (resolved.meta or {}).get("name"),
           "mode": mode, "project_id": str(project_id) if project_id else None, "title": conv["title"]}
    for e in pre_events:
        yield e

    content_parts: list[str] = []
    sources: list[dict] = []
    usage_tot = {"prompt_tokens": 0, "completion_tokens": 0, "cost": 0.0}
    status, error_msg = "complete", None

    try:
        # ---------- DEPAI MEMORY: perintah "ingat …"/"lupakan …" dijawab langsung tanpa panggilan AI (0 kredit)
        if mem_cmd:
            action, arg = mem_cmd
            if action == "remember":
                row = await memory_svc.add(user_id, arg, project_id=project_id if memory_svc.guess_kind(arg, None) == "project" else None,
                                           source="explicit", conversation_id=conv["id"])
                reply = f"Oke, sudah aku ingat: **{row['content']}**\n\nKamu bisa melihat, mengubah, atau menghapusnya di menu **Memory**."
                ev = {"type": "memory", "action": "saved", "items": [memory_svc.public(row)]}
            else:
                gone = await memory_svc.forget(user_id, arg, project_id)
                reply = ("Sudah aku lupakan:\n" + "\n".join(f"- ~~{r['content']}~~" for r in gone)) if gone else \
                    f"Hmm, aku tidak menemukan memori tentang \"{arg}\". Cek daftar lengkapnya di menu **Memory**."
                ev = {"type": "memory", "action": "forgotten", "items": [memory_svc.public(r) for r in gone]}
            events.append({k: v for k, v in ev.items() if k != "items"} | {"count": len(ev["items"])})
            content_parts.append(reply)
            yield ev
            yield {"type": "token", "content": reply}
            raise _ImageDone()

        # ---------- IMAGE GENERATION (DEPAI V2 / V2.0): mode gambar atau prompt "buat gambar …"
        if wants_image:
            async for ev in _generate_images(user_id, conv, am_id, resolved, api_key, text):
                if ev["type"] == "_result":
                    content_parts.append(ev["content"])
                    events.extend(ev["events"])
                    usage_tot["prompt_tokens"] += ev["usage"].get("prompt_tokens") or 0
                    usage_tot["completion_tokens"] += ev["usage"].get("completion_tokens") or 0
                    usage_tot["cost"] += float(ev["usage"].get("cost") or 0)
                else:
                    yield ev
            raise _ImageDone()

        # ---------- system prompt & konteks
        # Hanya tanggal (bukan jam/menit) agar awal prompt stabil & bisa di-cache provider (hemat token).
        now = datetime.now(timezone.utc).strftime("%A, %d %B %Y")
        voice = bool(req.get("voice")) and mode != "computer"
        # Chat super hemat: prompt sistem ringkas (±120 token) untuk chat biasa; Computer Mode tetap prompt lengkap.
        lite = token_saver.lite_chat(mode, resolved.model_key)
        # DEPAI tahu segalanya: berita/viral/kasus terkini → cari di web otomatis; sains & alam semesta → jawaban lengkap.
        auto_web = (mode == "normal" and not attachments and settings.auto_web_search
                    and knowledge.needs_web(text))
        deep = mode != "computer" and not voice and knowledge.needs_detail(text)
        # "jelaskan singkat …" → mode super hemat: prompt mini (±40 token) & jawaban ±200 token
        brief = (settings.brief_mode and mode in ("normal", "search") and not voice and not attachments and not project_id
                 and knowledge.wants_brief(text))
        short = lite and not voice and not auto_web and not deep and not brief and token_saver.is_light_message(text, attachments)
        if brief:
            sys_parts = [knowledge.BRIEF_PROMPT] + ([f"Tanggal: {datetime.now(timezone.utc):%Y-%m-%d}."] if (auto_web or mode == "search") else [])
        elif lite:
            sys_parts = [LITE_PROMPTS[resolved.model_key], f"Tanggal: {datetime.now(timezone.utc):%Y-%m-%d}."]
        else:
            sys_parts = [resolved.system_prompt, f"Tanggal hari ini (UTC): {now}."]
        if mode == "search":
            sys_parts.append(SEARCH_ADDENDUM)
        if auto_web or (mode == "search" and knowledge.needs_web(text)):
            sys_parts.append(knowledge.NEWS_ADDENDUM)
        if deep:
            sys_parts.append(knowledge.DETAIL_ADDENDUM)
        if mode == "computer":
            sys_parts.append(COMPUTER_ADDENDUM)
        if voice:
            sys_parts.append(VOICE_ADDENDUM)
        if settings.credit_saver and not voice and not lite:
            sys_parts.append("HEMAT KREDIT: jawab padat dan langsung ke inti, tanpa basa-basi, pengulangan, atau ringkasan penutup yang tidak perlu. "
                             "Tetap lengkap dan akurat bila pengguna meminta detail, kode, atau penjelasan panjang.")
        if mem_on and (not brief or knowledge.is_personal(text)):
            try:
                sys_parts.append(await memory_svc.context_block(user_id, project_id, query=text, compact=lite))
            except Exception:  # memori tidak boleh menggagalkan chat
                log.info("memory context dilewati", exc_info=True)
        if project_id:
            sys_parts.append(await ctx_svc.project_context(project_id))

        allow_img = openrouter.accepts_images(resolved.meta)
        att_text, att_images = await ctx_svc.attachment_blocks(user_id, [a for a in attachments if a.get("category") != "archive"] + archives, allow_img)

        # ---------- search mode: pencarian nyata sebelum menjawab
        if mode == "search" or auto_web:
            is_news = knowledge.needs_web(text)
            q = knowledge.news_query(text) if auto_web else text
            ev = {"id": uuid.uuid4().hex[:10], "name": "web_search", "label": "Mencari berita terkini di web" if is_news else "Mencari di web",
                  "args": {"query": q[:200]}, "status": "running"}
            yield {"type": "tool_start", **ev}
            try:
                sr = await search.web_search(user_id, q, max(int(us["search_results_count"]), 6 if is_news else 0), news=is_news)
                ev.update(status="success", output=f"{len(sr['results'])} hasil dari {sr['provider']}")
                yield {"type": "tool_end", **ev}
                events.append(ev)
                ev2 = {"id": uuid.uuid4().hex[:10], "name": "webpage_reader", "label": "Membaca halaman sumber",
                       "args": {"urls": [r["url"] for r in sr["results"][:3]]}, "status": "running"}
                yield {"type": "tool_start", **ev2}
                pages = await asyncio.gather(*[asyncio.wait_for(search.read_webpage(r["url"], settings.search_page_chars + 500), 20) for r in sr["results"][:3]],
                                             return_exceptions=True)
                read_ok = 0
                for i, r in enumerate(sr["results"]):
                    item = {"index": i + 1, "title": r["title"], "url": r["url"], "snippet": r["snippet"], "published": r.get("published")}
                    if i < len(pages) and isinstance(pages[i], dict):
                        item["published"] = item["published"] or pages[i].get("published")
                        item["excerpt"] = pages[i]["text"][:settings.search_page_chars]
                        read_ok += 1
                    sources.append(item)
                ev2.update(status="success", output=f"{read_ok} dari {min(3, len(sr['results']))} halaman berhasil dibaca")
                yield {"type": "tool_end", **ev2}
                events.append(ev2)
                yield {"type": "sources", "items": [{k: v for k, v in s.items() if k != "excerpt"} for s in sources]}
                blocks = [f"[{s['index']}] {s['title']}\nURL: {s['url']}\nTanggal: {s.get('published') or 'tidak diketahui'}\n"
                          f"Cuplikan: {s['snippet']}\n" + (f"Isi halaman:\n{s['excerpt']}" if s.get("excerpt") else "") for s in sources]
                sys_parts.append("HASIL PENCARIAN WEB (provider: %s, query: %s):\n\n%s" % (sr["provider"], sr["query"], "\n\n---\n\n".join(blocks)))
            except DepaiError as exc:
                ev.update(status="error", output=exc.message)
                yield {"type": "tool_end", **ev}
                events.append(ev)
                sys_parts.append(f"PENCARIAN WEB GAGAL: {exc.message}. Beri tahu pengguna dengan jujur bahwa pencarian gagal; "
                                 "jangan mengarang sumber. Jawab dari pengetahuan umum hanya jika diberi label jelas.")

        system = "\n\n".join(p for p in sys_parts if p)
        window = model_svc.context_window(resolved)
        out_tokens = model_svc.clamp_output_tokens(resolved)
        if voice:
            out_tokens = min(out_tokens, settings.voice_call_max_tokens)
        elif brief:  # diminta singkat → ±200 token jawaban
            out_tokens = min(out_tokens, settings.brief_max_output)
        elif short:  # obrolan/pertanyaan ringan → jawaban singkat (target ±90 token)
            out_tokens = min(out_tokens, settings.chat_short_max_output)
        elif deep or auto_web:  # penjelasan lengkap / rangkuman berita: beri ruang jawaban lebih panjang
            prof = PROFILES.get(resolved.model_key)
            top = ((resolved.meta or {}).get("top_provider") or {}).get("max_completion_tokens") or (prof.max_output_tokens if prof else out_tokens)
            out_tokens = max(out_tokens, min(settings.knowledge_max_output, int(top)))
        budget = min(int(us["max_context_tokens"]), int(window * 0.75) - out_tokens)
        hist_budget = max(0 if lite else 1500, budget - ctx_svc.est_tokens(system) - ctx_svc.est_tokens(att_text) - ctx_svc.est_tokens(text))
        hist_budget = token_saver.history_budget(hist_budget)
        if brief:  # cukup konteks pesan terakhir agar prompt tetap ±100 token
            hist_budget = min(hist_budget, settings.brief_history_tokens)
        if brief and hist_budget <= 0:
            history, dropped = [], []  # pertanyaan singkat berdiri sendiri: tanpa riwayat & tanpa ringkasan
        else:
            history, dropped = await ctx_svc.history_messages(conv, hist_budget, exclude_id=um["id"])
        history = token_saver.slim_history(history)
        summary = conv.get("summary")
        if token_saver.should_summarize(dropped) and us["auto_summarize"]:
            ev = {"id": uuid.uuid4().hex[:10], "name": "context_summarizer", "label": "Merangkum percakapan panjang",
                  "args": {"messages": len(dropped)}, "status": "running"}
            yield {"type": "tool_start", **ev}
            summary = await ctx_svc.summarize(user_id, conv, dropped, api_key, await token_saver.summary_model(resolved.model_id))
            ev.update(status="success" if summary else "error", output="Ringkasan diperbarui" if summary else "Gagal merangkum")
            yield {"type": "tool_end", **ev}
            events.append(ev)
        if summary and not brief:
            system += f"\n\nRINGKASAN PERCAKAPAN SEBELUMNYA:\n{summary}"

        msgs: list[dict] = [{"role": "system", "content": system}]
        msgs += [{"role": h["role"], "content": h["content"]} for h in history]
        user_text = text + (f"\n\n{att_text}" if att_text else "")
        msgs.append({"role": "user", "content": [{"type": "text", "text": user_text}, *att_images] if att_images else user_text})

        params: dict = {"model": resolved.model_id, "max_tokens": out_tokens}
        if openrouter.supports(resolved.meta, "temperature"):
            params["temperature"] = resolved.temperature
        if voice or short or brief:  # telepon & obrolan ringan: tanpa "berpikir" (token reasoning dihitung sebagai token jawaban)
            params.update(token_saver.no_reasoning_params(resolved.meta))
        else:
            params.update(token_saver.reasoning_params(resolved.model_key, resolved.meta))

        # ---------- loop (normal/search = 1 langkah; computer = multi-langkah dengan tools)
        use_tools = mode == "computer"
        if use_tools and not openrouter.supports(resolved.meta, "tools"):
            raise DepaiError(f"Model {resolved.model_id} tidak mendukung tool calling sehingga Computer Mode tidak bisa dijalankan. "
                             "Pilih DEPAI V2.0 atau model lain yang mendukung tools.", code="tools_unsupported")
        max_steps = resolved.agent_max_steps if use_tools else 1
        models_chain = await model_svc.fallback_chain(resolved, need_tools=use_tools)
        for step in range(max_steps):
            if am_id in STOP_FLAGS:
                status = "stopped"
                break
            if use_tools:
                token_saver.compact_agent_messages(msgs)
            payload = {**params, "messages": token_saver.apply_prompt_cache(msgs, resolved.model_id)}
            if use_tools:
                payload["tools"] = schemas()
                payload["tool_choice"] = "auto"
            tool_calls: dict[int, dict] = {}
            step_text: list[str] = []
            t0 = time.monotonic()
            finish = None
            async for chunk in credit_saver.stream(openrouter, api_key, payload, models_chain):
                if am_id in STOP_FLAGS:
                    status = "stopped"
                    break
                if "_depai_model" in chunk:  # hemat kredit: pindah ke model gratis/termurah
                    models_chain = models_chain[models_chain.index(chunk["_depai_model"]):]
                    params["model"] = chunk["_depai_model"]
                    params.pop("reasoning", None)
                    await db.execute("UPDATE messages SET model_id=%s WHERE id=%s", chunk["_depai_model"], am_id)
                    why = {"insufficient_credits": "kredit OpenRouter habis", "rate_limit": "batas rate limit",
                           }.get(chunk.get("_reason"), "model utama sedang tidak tersedia")
                    yield {"type": "notice", "message": f"Hemat kredit: {why}, otomatis pindah ke model {chunk['_depai_model']}."}
                    continue
                if chunk.get("usage"):
                    u = chunk["usage"]
                    usage_tot["prompt_tokens"] += u.get("prompt_tokens") or 0
                    usage_tot["completion_tokens"] += u.get("completion_tokens") or 0
                    usage_tot["cost"] += float(u.get("cost") or 0)
                    await db.execute(
                        "INSERT INTO usage_logs (user_id, conversation_id, message_id, model_key, model_id, mode, purpose, prompt_tokens, "
                        "completion_tokens, total_tokens, cost_usd, latency_ms, generation_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        user_id, conv["id"], am_id, resolved.model_key, chunk.get("model") or resolved.model_id, mode,
                        "agent_step" if use_tools else "chat", u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0,
                        u.get("total_tokens") or 0, u.get("cost"), int((time.monotonic() - t0) * 1000), chunk.get("id"))
                for ch in chunk.get("choices") or []:
                    delta = ch.get("delta") or {}
                    if delta.get("reasoning"):
                        yield {"type": "reasoning", "content": delta["reasoning"]}
                    if delta.get("content"):
                        step_text.append(delta["content"])
                        content_parts.append(delta["content"])
                        yield {"type": "token", "content": delta["content"]}
                    for tc in delta.get("tool_calls") or []:
                        slot = tool_calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                        if tc.get("id"):
                            slot["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            slot["name"] += fn["name"]
                        if fn.get("arguments"):
                            slot["arguments"] += fn["arguments"]
                    for a in (delta.get("annotations") or []):
                        uc = a.get("url_citation")
                        if uc and uc.get("url") not in {s["url"] for s in sources}:
                            sources.append({"index": len(sources) + 1, "title": uc.get("title") or uc["url"], "url": uc["url"], "snippet": ""})
                    finish = ch.get("finish_reason") or finish
            if status == "stopped" or not tool_calls:
                if finish == "length":
                    yield {"type": "notice", "message": "Jawaban terpotong karena batas token output. Ketik 'lanjutkan' untuk meneruskan."}
                break
            # ---------- eksekusi tool
            calls = [tool_calls[i] for i in sorted(tool_calls)]
            msgs.append({"role": "assistant", "content": "".join(step_text) or None,
                         "tool_calls": [{"id": c["id"] or f"call_{i}", "type": "function",
                                         "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}} for i, c in enumerate(calls)]})
            if content_parts and not content_parts[-1].endswith("\n"):
                content_parts.append("\n\n")
                yield {"type": "token", "content": "\n\n"}
            for i, c in enumerate(calls):
                try:
                    args = json.loads(c["arguments"] or "{}")
                except ValueError:
                    args = None
                tool = TOOLS.get(c["name"])
                ev = {"id": uuid.uuid4().hex[:10], "name": c["name"], "label": tool.label if tool else c["name"],
                      "args": _trim(args or {}, 300), "status": "running", "step": step + 1}
                yield {"type": "tool_start", **ev}
                t1 = time.monotonic()
                if args is None:
                    res, st, exec_id, reason = ToolResult(False, "Argumen JSON tidak valid"), "error", "", None
                else:
                    exec_id, st, res, reason = await execute_tool(user_id, c["name"], args, project_id=project_id,
                                                                  conversation_id=conv["id"], message_id=am_id)
                ev.update(status=st, output=_trim(res.output, 2500), execution_id=exec_id, duration_ms=int((time.monotonic() - t1) * 1000),
                          data=_trim(res.data, 300))
                if reason:
                    ev["approval_reason"] = reason
                yield {"type": "tool_end", **ev}
                if st == "awaiting_approval":
                    yield {"type": "approval_required", "execution_id": exec_id, "tool": c["name"], "reason": reason, "args": _trim(args, 2000)}
                if res.data.get("change_id"):
                    yield {"type": "file_change", **res.data}
                if res.data.get("download_url"):
                    yield {"type": "download", "url": res.data["download_url"], "name": res.data.get("name")}
                events.append(ev)
                msgs.append({"role": "tool", "tool_call_id": c["id"] or f"call_{i}", "content": res.for_model()})
        else:
            if use_tools:
                note = f"\n\n> Batas {max_steps} langkah agent tercapai. Ketik **lanjutkan** untuk meneruskan pekerjaan."
                content_parts.append(note)
                yield {"type": "token", "content": note}
    except _ImageDone:
        pass
    except DepaiError as exc:
        status, error_msg = "error", exc.message
        yield {"type": "error", "message": exc.message, "code": exc.code, "retryable": exc.retryable}
    except (asyncio.CancelledError, GeneratorExit):
        status = "stopped"
        raise
    except Exception as exc:
        log.exception("chat run failed")
        status, error_msg = "error", "Terjadi kesalahan internal. Detail tercatat di log server."
        yield {"type": "error", "message": error_msg, "code": "internal_error", "retryable": True}
    finally:
        STOP_FLAGS.discard(am_id)
        with anyio.CancelScope(shield=True):
            await db.execute(
                "UPDATE messages SET content=%s, status=%s, error_message=%s, sources=%s, tool_events=%s, prompt_tokens=%s, completion_tokens=%s "
                "WHERE id=%s", "".join(content_parts), status, error_msg, J(sources), J(events),
                usage_tot["prompt_tokens"], usage_tot["completion_tokens"], am_id)
            await db.execute("UPDATE conversations SET updated_at=NOW() WHERE id=%s", conv["id"])
    if mem_on and status == "complete" and not wants_image and not mem_cmd and api_key and memory_svc.worth_learning(text):
        memory_svc.learn_in_background(user_id, text, project_id=project_id, conversation_id=conv["id"], api_key=api_key,
                                       model_id=resolved.model_id)
    yield {"type": "done", "assistant_message_id": am_id, "status": status,
           "usage": {**usage_tot, "cost": round(usage_tot["cost"], 6)}}
