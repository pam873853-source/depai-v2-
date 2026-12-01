"""Integrasi API: auth, settings & API key, models, conversations, files, projects, terminal."""
import io
import zipfile

from tests.fake_openrouter import VALID


def _zip_bytes(entries):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for k, v in entries.items():
            z.writestr(k, v)
    return b.getvalue()


def test_health(client):
    r = client.get("/api/health")
    assert r.json()["database"] is True


def test_auth_flow(client, user):
    assert client.get("/api/auth/me").json()["user"]["email"] == user["email"]
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login", json={"email": user["email"], "password": "salah12345"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": user["email"].upper(), "password": "rahasia123"})
    assert r.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_register_validation(client):
    client.cookies.clear()
    assert client.post("/api/auth/register", json={"email": "bad", "password": "rahasia123"}).status_code == 400
    assert client.post("/api/auth/register", json={"email": "x@y.zz", "password": "short"}).status_code == 422
    assert client.post("/api/auth/register", json={"email": "x@y.zz", "password": "onlyletters"}).status_code == 400


def test_login_rate_limit(client, user):
    client.post("/api/auth/logout")
    for _ in range(5):
        client.post("/api/auth/login", json={"email": user["email"], "password": "wrongpass1"})
    r = client.post("/api/auth/login", json={"email": user["email"], "password": "rahasia123"})
    assert r.status_code == 429


def test_csrf_header_required(client, user):
    r = client.post("/api/auth/logout", headers={"X-DEPAI-Client": ""})
    assert r.status_code == 403


def test_api_key_lifecycle(client, user):
    r = client.put("/api/settings/api-keys/openrouter", json={"api_key": "sk-or-v1-wrong-key-123"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "invalid_api_key"
    r = client.put("/api/settings/api-keys/openrouter", json={"api_key": VALID})
    assert r.status_code == 200
    data = client.get("/api/settings").json()
    k = data["api_keys"]["openrouter"]
    assert k["status"] == "valid" and VALID not in str(data) and k["key_hint"].endswith(VALID[-4:])
    assert client.post("/api/settings/api-keys/openrouter/test").json()["ok"] is True
    from app.database import db  # noqa
    assert client.delete("/api/settings/api-keys/openrouter").status_code == 200
    assert "openrouter" not in client.get("/api/settings").json()["api_keys"]


def test_settings_patch(client, user):
    r = client.patch("/api/settings", json={"theme": "dark", "default_model": "depai-v2.0", "temperature": 0.4})
    s = r.json()["settings"]
    assert s["theme"] == "dark" and s["default_model"] == "depai-v2.0"
    assert client.patch("/api/settings", json={"temperature": 5}).status_code == 422


def test_models_and_preferences(client, with_key):
    d = client.get("/api/models?refresh=true").json()
    keys = {m["key"]: m for m in d["depai"]}
    assert keys["depai-v2.0"]["base_model_id"] == "anthropic/claude-sonnet-test"
    assert any(m["id"] == "openai/gpt-test-mini" and m["is_free"] for m in d["models"])
    r = client.put("/api/models/preferences/depai-v2", json={"base_model_id": "openai/gpt-test-mini"})
    assert r.status_code == 200
    d = client.get("/api/models").json()
    v2 = [m for m in d["depai"] if m["key"] == "depai-v2"][0]
    assert v2["base_model_id"] == "openai/gpt-test-mini" and v2["base_model_source"] == "user"
    assert client.put("/api/models/preferences/depai-v2", json={"base_model_id": "nope/none"}).status_code == 400


def test_file_upload_and_text_extraction(client, user):
    r = client.post("/api/files", files=[("files", ("app.py", b"print('hi')\n", "text/x-python")),
                                         ("files", ("notes.md", b"# Catatan", "text/markdown"))])
    files = r.json()["files"]
    assert [f["category"] for f in files] == ["code", "text"]
    prev = client.get(f"/api/files/{files[0]['id']}").json()
    assert "print('hi')" in prev["preview"]
    dl = client.get(f"/api/files/{files[0]['id']}/download")
    assert dl.content == b"print('hi')\n"


def test_fake_extension_rejected(client, user):
    r = client.post("/api/files", files=[("files", ("evil.zip", b"MZ\x90\x00not a zip", "application/zip"))])
    assert r.status_code == 400


def test_zip_project_full_cycle(client, user):
    data = _zip_bytes({"web/index.html": "<html><body>Hi</body></html>", "web/app.js": "console.log(1)\n"})
    up = client.post("/api/files", files=[("files", ("web.zip", data, "application/zip"))]).json()["files"][0]
    assert up["category"] == "archive" and up["analysis"]["entries"] == 2
    imp = client.post(f"/api/files/{up['id']}/import", json={}).json()
    pid = imp["project_id"]
    proj = client.get(f"/api/projects/{pid}").json()
    assert {f["path"] for f in proj["files"]} == {"index.html", "app.js"} and proj["has_original"]
    # edit -> diff -> revert
    assert client.put(f"/api/projects/{pid}/file", json={"path": "app.js", "content": "console.log(2)\n"}).json()["changed"]
    diff = client.get(f"/api/projects/{pid}/diff", params={"path": "app.js"}).json()["diff"]
    assert "-console.log(1)" in diff and "+console.log(2)" in diff
    ch = client.get(f"/api/projects/{pid}/changes").json()["items"][0]
    assert client.post(f"/api/projects/{pid}/changes/{ch['id']}/revert").status_code == 200
    assert client.get(f"/api/projects/{pid}/file", params={"path": "app.js"}).json()["content"] == "console.log(1)\n"
    # manual review mode -> pending -> apply
    client.patch(f"/api/projects/{pid}", json={"review_mode": "manual"})
    # (user edits always apply; pending tested via agent tool in test_chat)
    # folder, rename, delete
    client.post(f"/api/projects/{pid}/folder", json={"path": "src/lib"})
    client.put(f"/api/projects/{pid}/file", json={"path": "src/lib/util.js", "content": "export const a=1\n"})
    assert client.post(f"/api/projects/{pid}/rename", json={"path": "src/lib/util.js", "new_path": "src/util.js"}).status_code == 200
    assert client.post(f"/api/projects/{pid}/delete", json={"path": "src/util.js"}).status_code == 200
    # path traversal
    assert client.get(f"/api/projects/{pid}/file", params={"path": "../../../etc/passwd"}).status_code == 400
    # export
    ex = client.post(f"/api/projects/{pid}/export").json()
    z = zipfile.ZipFile(io.BytesIO(client.get(ex["url"]).content))
    assert "index.html" in z.namelist() and "app.js" in z.namelist()
    # reset to original
    client.put(f"/api/projects/{pid}/file", json={"path": "index.html", "content": "changed"})
    client.post(f"/api/projects/{pid}/reset")
    assert "Hi" in client.get(f"/api/projects/{pid}/file", params={"path": "index.html"}).json()["content"]


def test_terminal_sandbox(client, user):
    pid = client.post("/api/projects", json={"name": "Term"}).json()["project"]["id"]
    r = client.post(f"/api/projects/{pid}/terminal", json={"command": "echo hello > a.txt && cat a.txt && pwd"}).json()
    assert r["exit_code"] == 0 and "hello" in r["stdout"] and pid in r["stdout"]
    assert client.post(f"/api/projects/{pid}/terminal", json={"command": "rm a.txt"}).json()["requires_confirmation"]
    assert client.post(f"/api/projects/{pid}/terminal", json={"command": "rm a.txt", "confirmed": True}).json()["exit_code"] == 0
    assert client.post(f"/api/projects/{pid}/terminal", json={"command": "sudo whoami"}).status_code == 400
    r = client.post(f"/api/projects/{pid}/terminal", json={"command": "sleep 5", "timeout": 1}).json()
    assert r["timed_out"] is True
    bg = client.post(f"/api/projects/{pid}/terminal", json={"command": "python3 -m http.server 8799", "background": True}).json()
    assert bg["background"] and bg["running"]
    assert len(client.get(f"/api/projects/{pid}/processes").json()["items"]) == 1
    assert client.post(f"/api/projects/{pid}/processes/stop").json()["stopped"] == 1


def test_projects_isolated_between_users(client, user):
    pid = client.post("/api/projects", json={"name": "Private"}).json()["project"]["id"]
    client.post("/api/auth/logout")
    client.post("/api/auth/register", json={"email": f"other{pid[:6]}@test.dev", "password": "rahasia123"})
    assert client.get(f"/api/projects/{pid}").status_code == 404
