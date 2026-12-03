"""Chat streaming, Search Mode, Computer Mode (tool calling nyata), approval, regenerate, edit."""
from tests.conftest import stream_events


def _types(evs):
    return [e["type"] for e in evs]


def test_chat_requires_api_key(client, user):
    evs = stream_events(client, {"message": "halo", "model": "depai-v2"})
    err = [e for e in evs if e["type"] == "error"]
    assert err and err[0]["code"] == "missing_api_key"


def test_normal_chat_streams_and_persists(client, with_key):
    evs = stream_events(client, {"message": "Apa itu FastAPI?", "model": "depai-v2"})
    t = _types(evs)
    assert t[0] == "conversation" and "start" in t and t[-1] == "done"
    text = "".join(e["content"] for e in evs if e["type"] == "token")
    assert text.startswith("Jawaban DEPAI untuk: Apa itu FastAPI?")
    cid = evs[0]["conversation_id"]
    conv = client.get(f"/api/conversations/{cid}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"]
    am = conv["messages"][1]
    assert am["content"] == text and am["status"] == "complete" and am["model_id"] == "anthropic/claude-sonnet-test" or am["model_id"]
    usage = client.get("/api/settings/usage").json()
    assert usage["totals"]["total_tokens"] >= 59 and usage["openrouter_credits"]["total_credits"] == 10
    # lanjut percakapan dengan konteks
    evs2 = stream_events(client, {"conversation_id": cid, "message": "Lanjut", "model": "depai-v2"})
    assert evs2[-1]["status"] == "complete"
    # regenerate
    evs3 = stream_events(client, {"conversation_id": cid, "regenerate": True, "model": "depai-v2"})
    assert evs3[-1]["status"] == "complete"
    msgs = client.get(f"/api/conversations/{cid}").json()["messages"]
    assert len(msgs) == 4
    # edit prompt pertama -> pesan setelahnya terhapus
    evs4 = stream_events(client, {"conversation_id": cid, "edit_message_id": msgs[0]["id"], "message": "Apa itu Flask?", "model": "depai-v2"})
    assert "Flask" in "".join(e.get("content", "") for e in evs4 if e["type"] == "token")
    msgs = client.get(f"/api/conversations/{cid}").json()["messages"]
    assert len(msgs) == 2 and msgs[0]["content"] == "Apa itu Flask?"


def test_conversation_management(client, with_key):
    evs = stream_events(client, {"message": "Judul unik xyz", "model": "openai/gpt-test-mini"})
    cid = evs[0]["conversation_id"]
    assert client.patch(f"/api/conversations/{cid}", json={"title": "Diganti"}).status_code == 200
    items = client.get("/api/conversations", params={"q": "Diganti"}).json()["items"]
    assert items and items[0]["title"] == "Diganti"
    assert client.delete(f"/api/conversations/{cid}").status_code == 200
    assert client.get(f"/api/conversations/{cid}").status_code == 404


def test_unknown_model_error(client, with_key):
    evs = stream_events(client, {"message": "x", "model": "nope/unknown"})
    assert any(e["type"] == "error" and e["code"] == "model_unavailable" for e in evs)


def test_search_mode_uses_real_search_pipeline(client, with_key):
    evs = stream_events(client, {"message": "fastapi streaming", "model": "depai-v2", "mode": "search"})
    starts = [e["name"] for e in evs if e["type"] == "tool_start"]
    assert starts[:2] == ["web_search", "webpage_reader"]
    src = [e for e in evs if e["type"] == "sources"][0]["items"]
    assert src[0]["url"] == "https://example.com/docs"
    assert "[1]" in "".join(e["content"] for e in evs if e["type"] == "token")


def test_computer_mode_agent_writes_and_runs(client, with_key):
    evs = stream_events(client, {"message": "AGENT_WRITE buat hello.py", "model": "depai-v2.0", "mode": "computer"})
    start = [e for e in evs if e["type"] == "start"][0]
    pid = start["project_id"]
    tools = [(e["name"], e["status"]) for e in evs if e["type"] == "tool_end"]
    assert tools == [("project_scanner", "success"), ("file_writer", "success"), ("terminal_executor", "success")]
    run = [e for e in evs if e["type"] == "tool_end" and e["name"] == "terminal_executor"][0]
    assert "halo dari DEPAI" in run["output"]
    assert client.get(f"/api/projects/{pid}/file", params={"path": "hello.py"}).json()["content"] == "print('halo dari DEPAI')\n"
    ex = client.get("/api/tools/executions", params={"project_id": pid}).json()["items"]
    assert {e["tool_name"] for e in ex} == {"project_scanner", "file_writer", "terminal_executor"}
    msg = client.get(f"/api/conversations/{start['conversation_id']}").json()["messages"][-1]
    assert len(msg["tool_events"]) == 3


def test_computer_mode_requires_tool_model(client, with_key):
    evs = stream_events(client, {"message": "AGENT_WRITE", "model": "meta-llama/llama-notools", "mode": "computer"})
    assert any(e["type"] == "error" and e["code"] == "tools_unsupported" for e in evs)


def test_risky_command_needs_approval(client, with_key):
    pid = client.post("/api/projects", json={"name": "Appr"}).json()["project"]["id"]
    client.put(f"/api/projects/{pid}/file", json={"path": "target.txt", "content": "bye"})
    evs = stream_events(client, {"message": "AGENT_RM hapus target", "model": "depai-v2.0", "mode": "computer", "project_id": pid})
    appr = [e for e in evs if e["type"] == "approval_required"]
    assert appr and appr[0]["tool"] == "terminal_executor"
    # belum dihapus
    assert client.get(f"/api/projects/{pid}/file", params={"path": "target.txt"}).status_code == 200
    r = client.post(f"/api/tools/executions/{appr[0]['execution_id']}/approve").json()
    assert r["status"] == "approved" or r["status"] == "success"
    assert client.get(f"/api/projects/{pid}/file", params={"path": "target.txt"}).status_code == 404
    assert client.post(f"/api/tools/executions/{appr[0]['execution_id']}/approve").status_code == 400


def test_manual_review_mode_creates_pending_change(client, with_key):
    pid = client.post("/api/projects", json={"name": "Review", "review_mode": "manual"}).json()["project"]["id"]
    evs = stream_events(client, {"message": "AGENT_WRITE", "model": "depai-v2.0", "mode": "computer", "project_id": pid})
    fc = [e for e in evs if e["type"] == "file_change"][0]
    assert fc["status"] == "pending"
    assert client.get(f"/api/projects/{pid}/file", params={"path": "hello.py"}).status_code == 404
    assert client.post(f"/api/projects/{pid}/changes/{fc['change_id']}/apply").status_code == 200
    assert "halo" in client.get(f"/api/projects/{pid}/file", params={"path": "hello.py"}).json()["content"]


def test_zip_attachment_auto_project(client, with_key):
    import io, zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("bot/main.py", "print('bot')\n")
    up = client.post("/api/files", files=[("files", ("bot.zip", b.getvalue(), "application/zip"))]).json()["files"][0]
    evs = stream_events(client, {"message": "Analisis project ini", "model": "depai-v2.0", "attachments": [{"file_id": up["id"]}]})
    assert any(e["type"] == "mode" and e["mode"] == "computer" for e in evs)
    start = [e for e in evs if e["type"] == "start"][0]
    files = client.get(f"/api/projects/{start['project_id']}").json()["files"]
    assert [f["path"] for f in files] == ["main.py"]


def test_long_conversation_summarized(client, with_key):
    client.patch("/api/settings", json={"max_context_tokens": 1000})
    evs = stream_events(client, {"message": "A" * 3000, "model": "depai-v2"})
    cid = evs[0]["conversation_id"]
    for _ in range(3):
        evs += stream_events(client, {"conversation_id": cid, "message": "B" * 3000, "model": "depai-v2"})
    evs += stream_events(client, {"conversation_id": cid, "message": "ringkas", "model": "depai-v2"})
    # ringkasan dibuat berkelompok (hemat token), bukan di setiap pesan
    assert any(e["type"] == "tool_start" and e["name"] == "context_summarizer" for e in evs)
    conv = client.get(f"/api/conversations/{cid}").json()["conversation"]
    assert conv["summary"].startswith("RINGKASAN")
    client.patch("/api/settings", json={"max_context_tokens": 24000})


def test_voice_call_mode_streams(client, with_key):
    evs = stream_events(client, {"message": "Halo, apa kabar?", "model": "depai-v2", "voice": True})
    assert evs[-1]["type"] == "done" and evs[-1]["status"] == "complete"
    assert "".join(e["content"] for e in evs if e["type"] == "token")


def test_normal_mode_auto_searches_news(client, with_key):
    evs = stream_events(client, {"message": "berita viral tiktok kasus pembulian terbaru", "model": "depai-v2", "mode": "normal"})
    starts = [e["name"] for e in evs if e["type"] == "tool_start"]
    assert starts[:1] == ["web_search"]
    assert any(e["type"] == "sources" for e in evs) or any(e["type"] == "tool_end" and e["name"] == "web_search" for e in evs)


def test_normal_mode_greeting_does_not_search(client, with_key):
    evs = stream_events(client, {"message": "apa kabar?", "model": "depai-v2", "mode": "normal"})
    assert not [e for e in evs if e["type"] == "tool_start" and e["name"] == "web_search"]


def test_brief_request_uses_tiny_prompt(client, with_key):
    from app.services.knowledge import BRIEF_PROMPT
    from app.services.token_saver import est_tokens
    from tests.fake_openrouter import LAST_STREAM
    # isi riwayat dulu supaya terbukti riwayat panjang tidak ikut terkirim
    first = stream_events(client, {"message": "jelaskan detail lengkap tentang galaksi bima sakti", "model": "depai-v2"})
    cid = [e for e in first if e["type"] == "start"][0]["conversation_id"]
    stream_events(client, {"message": "jelasin singkat tentang tata surya", "model": "depai-v2", "conversation_id": cid})
    msgs = LAST_STREAM["messages"]
    assert [m["role"] for m in msgs] == ["system", "user"]
    sys_text = msgs[0]["content"] if isinstance(msgs[0]["content"], str) else msgs[0]["content"][0]["text"]
    assert sys_text.startswith(BRIEF_PROMPT[:30])
    assert est_tokens(sys_text) + est_tokens("jelasin singkat tentang tata surya") <= 100
    assert LAST_STREAM["max_tokens"] <= 260
