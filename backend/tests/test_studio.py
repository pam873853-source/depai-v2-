"""AI Playground, AI Code Studio, run kode, usage statistics, docs endpoints."""
import json

from app.api.studio_api import parse_files, parse_result, unified_diff


def _sse(client, path, payload):
    evs = []
    with client.stream("POST", path, json=payload) as r:
        assert r.status_code == 200, r.read()
        for line in r.iter_lines():
            if line.startswith("data: "):
                evs.append(json.loads(line[6:]))
    return evs


def test_parse_helpers():
    t = 'ok\n<file path="index.html">\n<h1>a</h1>\n</file>\n<file path="js/app.js">\nconsole.log(1)\n</file>'
    assert parse_files(t) == {"index.html": "<h1>a</h1>\n", "js/app.js": "console.log(1)\n"}
    assert parse_files("```html\n<p>x</p>\n```")["index.html"].strip() == "<p>x</p>"
    code, lang = parse_result('x <result lang="go">\npackage main\n</result>')
    assert lang == "go" and code.strip() == "package main"
    assert "+b" in unified_diff("a\n", "b\n")


def test_playground_generate_and_crud(client, with_key):
    evs = _sse(client, "/api/studio/playground", {"instruction": "Buat landing page kopi", "files": {"script.js": "1"}})
    files = [e for e in evs if e["type"] == "files"]
    assert files and evs[-1]["type"] == "done", evs
    f = files[0]
    assert "Kopi" in f["files"]["index.html"] and f["merged"]["script.js"] == "1" and "style.css" in f["merged"]
    r = client.post("/api/playgrounds", json={"title": "Kopi", "files": f["merged"]})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert client.put(f"/api/playgrounds/{pid}", json={"title": "Kopi 2", "files": {"index.html": "x"}}).status_code == 200
    got = client.get(f"/api/playgrounds/{pid}").json()
    assert got["title"] == "Kopi 2" and got["files"] == {"index.html": "x"}
    assert any(p["id"] == pid for p in client.get("/api/playgrounds").json()["items"])
    assert client.delete(f"/api/playgrounds/{pid}").status_code == 200
    assert client.get(f"/api/playgrounds/{pid}").status_code == 404
    usage = client.get("/api/settings/usage?days=7").json()
    assert usage["days"] == 7 and any(p["purpose"] == "playground" for p in usage["by_purpose"])
    assert usage["recent"] and "period" in usage


def test_code_studio_fix(client, with_key):
    evs = _sse(client, "/api/studio/code", {"action": "fix", "code": "def f(x):\n    return x\n", "language": "python"})
    res = [e for e in evs if e["type"] == "result"]
    assert res, evs
    assert res[0]["code"].startswith("def f(x):") and res[0]["language"] == "python" and res[0]["diff"]
    bad = client.post("/api/studio/code", json={"action": "hack", "code": "x"})
    assert bad.status_code == 400


def test_run_python(client, user):
    r = client.post("/api/studio/run", json={"language": "python", "code": "print(input()*2)", "stdin": "ab\n"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["exit_code"] == 0 and d["stdout"].strip() == "abab"
    r = client.post("/api/studio/run", json={"language": "python", "code": "raise SystemExit(3)"})
    assert r.json()["exit_code"] == 3
    assert client.post("/api/studio/run", json={"language": "cobol", "code": "x"}).status_code == 400


def test_docs_endpoints(client):
    d = client.get("/api/docs/endpoints").json()
    tags = {g["tag"] for g in d["groups"]}
    assert {"studio", "github", "chat"} <= tags
    paths = [e["path"] for g in d["groups"] for e in g["endpoints"]]
    assert "/api/studio/playground" in paths and "/api/github/repo/{owner}/{repo}/analyze" in paths


def test_github_requires_token_for_repos(client, user):
    r = client.get("/api/github/repos")
    assert r.status_code == 400 and r.json()["error"]["code"] == "github_not_connected"
    assert client.get("/api/github/repo/bad name/x").status_code in (400, 404)


def test_usage_live_from_openrouter(client, with_key):
    from tests.conftest import stream_events
    stream_events(client, {"message": "halo live", "model": "depai-v2"})
    d = client.get("/api/settings/usage/live").json()
    assert d["connected"] and not d["shared_server_key"]
    assert d["key"]["usage_daily"] == 0.25 and d["credits"]["remaining"] == 8.5
    assert d["activity"]["available"] is False and d["activity"]["reason"] == "needs_provisioning_key"
    g = d["generations"][0]
    assert g["generation_id"] == "gen-1" and g["openrouter"]["total_cost"] == 0.00042
    # simpan provisioning key → Activity tersedia
    assert client.put("/api/settings/api-keys/openrouter_provisioning", json={"api_key": "sk-or-v1-wrong"}).status_code == 400
    assert client.put("/api/settings/api-keys/openrouter_provisioning", json={"api_key": "sk-or-v1-test-prov-key"}).status_code == 200
    from app.api import settings_api
    settings_api._ACT_CACHE.clear()
    a = client.get("/api/settings/usage/live").json()["activity"]
    assert a["available"] and a["totals"]["requests"] == 6 and a["totals"]["usage"] == 1.5
    assert a["by_model"][0]["model"] == "anthropic/claude-sonnet-test" and a["daily"][0]["date"] == "2026-12-01"


def test_depai_studio_build_and_iterate(client, with_key):
    assert {k["kind"] for k in client.get("/api/studio/stacks").json()["kinds"]} == {"website", "telegram", "whatsapp", "api", "app"}
    evs = _sse(client, "/api/studio/build", {"kind": "telegram", "stack": "python", "description": "Bot Telegram pengingat"})
    proj = next(e for e in evs if e["type"] == "project")
    built = next(e for e in evs if e["type"] == "built")
    pid = built["project_id"]
    assert proj["project_id"] == pid and {f["path"] for f in built["files"]} == {"bot.py", ".env.example", "README.md"}
    assert built["run"] == {"install": "pip install -r requirements.txt", "start": "python3 bot.py"}
    assert "bot jalan" in client.get(f"/api/projects/{pid}/file?path=bot.py").json()["content"]
    assert any(b["id"] == pid and b["studio_kind"] == "telegram" for b in client.get("/api/studio/builds").json()["items"])
    # iterasi: ubah + hapus file
    evs = _sse(client, "/api/studio/build", {"project_id": pid, "instruction": "ganti versi"})
    built = next(e for e in evs if e["type"] == "built")
    assert {(f["path"], f["action"]) for f in built["files"]} == {("bot.py", "modify"), ("README.md", "delete")}
    paths = [f["path"] for f in client.get(f"/api/projects/{pid}").json()["files"]]
    assert "README.md" not in paths and "bot.py" in paths
    r = client.post(f"/api/projects/{pid}/terminal", json={"command": "python3 bot.py"})
    assert r.json()["stdout"].strip() == "v2"
