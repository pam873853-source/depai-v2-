"""Alur chat → generate gambar (DB & OpenRouter di-mock)."""
import asyncio
import types

from app.agents import runner


def test_run_chat_image_flow(monkeypatch):
    executed = []

    async def fetch_one(sql, *a):
        if "user_settings" in sql:
            return {"default_model": "depai-v2", "search_results_count": 5, "max_context_tokens": 8000, "auto_summarize": False}
        if "INSERT INTO conversations" in sql:
            return {"id": "c1", "title": a[1], "model_key": "depai-v2", "project_id": None, "summary": None}
        if "INSERT INTO messages" in sql and "'user'" in sql:
            return {"id": "u1", "created_at": None}
        if "INSERT INTO messages" in sql:
            return {"id": "a1"}
        return None

    async def execute(sql, *a):
        executed.append((sql, a))
        return 1

    monkeypatch.setattr(runner.db, "fetch_one", fetch_one)
    monkeypatch.setattr(runner.db, "execute", execute)
    resolved = types.SimpleNamespace(model_key="depai-v2", model_id="x/y", meta={"name": "Y"})

    async def resolve(*a, **k): return resolved
    async def key(*a): return "sk"
    async def pick(mk): return {"id": "google/gemini-2.5-flash-image", "name": "Gemini Image"}
    async def gen(api_key, model, prompt, aspect_ratio=None): return "", [("image/png", b"PNG")], {"cost": 0.03}
    async def save(*a): return "img1"

    monkeypatch.setattr(runner.model_svc, "resolve", resolve)
    monkeypatch.setattr(runner.openrouter, "get_user_key", key)
    monkeypatch.setattr(runner.images_svc, "pick_model", pick)
    monkeypatch.setattr(runner.images_svc, "generate", gen)
    monkeypatch.setattr(runner.images_svc, "save", save)

    async def go():
        return [ev async for ev in runner.run_chat({"id": "user"}, {"message": "buatkan gambar kucing lucu", "mode": "normal"})]

    evs = asyncio.run(go())
    types_ = [e["type"] for e in evs]
    assert "tool_start" in types_ and "tool_end" in types_
    tok = "".join(e["content"] for e in evs if e["type"] == "token")
    assert "](/api/images/img1)" in tok
    assert evs[-1]["type"] == "done" and evs[-1]["status"] == "complete"
    upd = [a for s, a in executed if s.startswith("UPDATE messages SET content")]
    assert upd and "/api/images/img1" in upd[0][0] and upd[0][1] == "complete"
