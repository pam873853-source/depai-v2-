"""Tes Computer Mode / Agent Mode — tidak butuh database maupun internet.

Menjalankan loop agent penuh dengan LLM tiruan (scripted) terhadap remote git lokal (bare repo),
menguji keamanan run_shell/path, redaksi token, serta endpoint /api/agent/run & /api/agent/status.
"""
import asyncio
import json
import subprocess
from pathlib import Path

import pytest

from app import agent as agent_mod
from app.agent import Agent, AgentError, find_repo_in_prompt, parse_repo_url, redact

TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"


def scripted_llm(steps):
    """LLM tiruan: setiap panggilan mengembalikan pesan berikutnya dari daftar."""
    it = iter(steps)
    seen = []

    async def llm(messages, tools):
        seen.append(json.dumps(messages))
        return next(it)
    llm.seen = seen
    return llm


def call(name, **args):
    return {"id": f"c_{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def make_local_repo(tmp_path: Path) -> tuple[Path, Path]:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    work = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(remote), str(work)], check=True)
    (work / "README.md").write_text("# demo\n")
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"}
    subprocess.run(["git", "-C", str(work), "add", "."], check=True)
    subprocess.run(["git", "-C", str(work), "commit", "-qm", "init"], check=True, env=env)
    subprocess.run(["git", "-C", str(work), "push", "-q", "origin", "HEAD:main"], check=True)
    return remote, work


# ------------------------------------------------------------------ validasi & keamanan
def test_parse_repo_url():
    assert parse_repo_url("https://github.com/pam873853-source/depai-v2-") == ("pam873853-source", "depai-v2-")
    assert parse_repo_url("https://github.com/a/b.git") == ("a", "b")
    for bad in ("http://github.com/a/b", "https://gitlab.com/a/b", "git@github.com:a/b.git", "https://github.com/a", "https://github.com/a/b/../c"):
        with pytest.raises(AgentError):
            parse_repo_url(bad)


def test_find_repo_in_prompt():
    p = "update repo ini https://github.com/gabriel-chiang-111/DEPAI-AI tambahin dark mode"
    assert find_repo_in_prompt(p) == "https://github.com/gabriel-chiang-111/DEPAI-AI"
    assert find_repo_in_prompt("buatkan file test-agent.txt") is None


def test_redact_token():
    s = f"remote: https://x-access-token:{TOKEN}@github.com/a/b Authorization: Bearer {TOKEN}"
    out = redact(s, [TOKEN])
    assert TOKEN not in out and "***" in out
    assert TOKEN not in redact("github_pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz")


@pytest.mark.parametrize("cmd", [
    "rm -rf /", "rm -rf / --no-preserve-root", "sudo apt install x", "mkfs.ext4 /dev/sda", "shutdown -h now",
    "cat /etc/passwd", "ls /", "cd / && ls", "cat ../../etc/hosts", "cd ~ && ls", "printenv", "env",
    "git push origin main", "git remote set-url origin https://evil", ":(){ :|:& };:", "echo $HOME", "rm -rf *",
])
def test_run_shell_blocked(tmp_path, cmd):
    ag = Agent(llm=None, workspace=tmp_path)
    with pytest.raises(AgentError):
        asyncio.run(ag.run_shell(cmd))


def test_run_shell_allowed_and_env_clean(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    monkeypatch.setenv("DATABASE_URL", "postgresql://secret")
    ag = Agent(llm=None, workspace=tmp_path)
    (tmp_path / "a.txt").write_text("hai")
    out = asyncio.run(ag.run_shell("ls && cat a.txt && echo TOKEN=${GITHUB_TOKEN:-kosong} DB=${DATABASE_URL:-kosong}"))
    assert "a.txt" in out and "hai" in out and "TOKEN=kosong" in out and "DB=kosong" in out and "[exit 0]" in out


def test_run_shell_timeout(tmp_path, monkeypatch):
    ag = Agent(llm=None, workspace=tmp_path)

    async def go():
        return await ag._exec("sleep 5", shell=True, timeout=1)
    code, out = asyncio.run(go())
    assert code == 124 and "Timeout" in out


def test_path_guard(tmp_path):
    ag = Agent(llm=None, workspace=tmp_path)
    for p in ("../x.txt", "/etc/passwd", ".git/config", "a/../../b"):
        with pytest.raises(AgentError):
            asyncio.run(ag.write_file(p, "x"))
    assert "Dibuat" in asyncio.run(ag.write_file("src/a.txt", "x"))
    assert asyncio.run(ag.read_file("src/a.txt")) == "x"
    assert "src/a.txt" in asyncio.run(ag.list_files("."))


# ------------------------------------------------------------------ loop agent penuh + git push
def test_agent_loop_clone_write_push(tmp_path, monkeypatch):
    remote, _ = make_local_repo(tmp_path)
    monkeypatch.setattr(agent_mod, "WORKSPACE_ROOT", tmp_path / "ws")

    # arahkan https://github.com/demo/proj ke bare repo lokal (tanpa internet)
    real_git = Agent._git

    async def fake_git(self, *args, **kw):
        args = tuple(str(remote) if a == "https://github.com/demo/proj.git" else a for a in args)
        return await real_git(self, *args, **kw)
    monkeypatch.setattr(Agent, "_git", fake_git)

    llm = scripted_llm([
        {"content": "", "tool_calls": [call("list_files", path=".")]},
        {"content": "Membuat file", "tool_calls": [call("write_file", path="test-agent.txt", content="hello depai\n"),
                                                    call("run_shell", command="cat test-agent.txt")]},
        {"content": "", "tool_calls": [call("git_commit_push", message="test: tambah test-agent.txt")]},
        {"content": "Selesai: test-agent.txt dibuat dan di-push."},
    ])
    logs = []
    ag = Agent(llm=llm, github_token=TOKEN, on_log=logs.append)
    res = asyncio.run(ag.run("buatkan file test-agent.txt berisi hello depai di https://github.com/demo/proj"))

    assert res["files_changed"] == ["test-agent.txt"]
    assert res["commit_url"].startswith("https://github.com/demo/proj/commit/")
    assert "Selesai" in res["summary"]
    assert any(l.startswith("[TOOL] write_file test-agent.txt") for l in logs)
    assert any(l.startswith("[TOOL] git_clone https://github.com/demo/proj") for l in logs)
    # file benar-benar ada di remote
    show = subprocess.run(["git", "--git-dir", str(remote), "show", "main:test-agent.txt"], capture_output=True, text=True)
    assert show.stdout == "hello depai\n"
    # token tidak bocor ke log, ke LLM, maupun ke .git/config
    assert TOKEN not in "\n".join(logs)
    assert all(TOKEN not in s for s in llm.seen)
    assert TOKEN not in (agent_mod.WORKSPACE_ROOT / "proj" / ".git" / "config").read_text()


def test_agent_auto_push_when_llm_forgets(tmp_path, monkeypatch):
    remote, _ = make_local_repo(tmp_path)
    monkeypatch.setattr(agent_mod, "WORKSPACE_ROOT", tmp_path / "ws")
    real_git = Agent._git

    async def fake_git(self, *args, **kw):
        args = tuple(str(remote) if a == "https://github.com/demo/proj.git" else a for a in args)
        return await real_git(self, *args, **kw)
    monkeypatch.setattr(Agent, "_git", fake_git)
    llm = scripted_llm([
        {"content": "", "tool_calls": [call("write_file", path="b.txt", content="b")]},
        {"content": "Beres."},
    ])
    res = asyncio.run(Agent(llm=llm).run("tambah b.txt", repo_url="https://github.com/demo/proj"))
    assert res["commit_url"] and res["files_changed"] == ["b.txt"]
    assert subprocess.run(["git", "--git-dir", str(remote), "show", "main:b.txt"], capture_output=True, text=True).stdout == "b"


def test_max_steps(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_mod, "WORKSPACE_ROOT", tmp_path)

    async def llm(messages, tools):
        return {"content": "", "tool_calls": [call("list_files", path=".")]}
    res = asyncio.run(Agent(llm=llm, workspace=tmp_path / "w", max_steps=3).run("loop terus"))
    assert "Batas 3 langkah" in res["summary"]


# ------------------------------------------------------------------ endpoint
def test_agent_endpoints(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.api.deps import get_user
    from app.main import app, get_agent_llm

    monkeypatch.setattr(agent_mod, "WORKSPACE_ROOT", tmp_path)
    monkeypatch.setattr(agent_mod, "DEFAULT_REPO_URL", "")

    def factory():
        async def f(user, model):
            return scripted_llm([{"content": "", "tool_calls": [call("write_file", path="test-agent.txt", content="hello depai")]},
                                 {"content": "File dibuat."}])
        return f
    app.dependency_overrides[get_user] = lambda: {"id": "u1", "email": "a@b.c"}
    app.dependency_overrides[get_agent_llm] = factory
    try:
        c = TestClient(app)  # tanpa context manager → lifespan (DB) tidak dijalankan
        h = {"X-DEPAI-Client": "web"}
        bad = c.post("/api/agent/run", json={"prompt": "x", "repo_url": "https://evil.com/a/b", "mode": "computer"}, headers=h)
        assert bad.status_code == 422 and "https://github.com/" in bad.json()["error"]["message"]

        body = {"prompt": "buatkan file test-agent.txt berisi hello depai", "mode": "computer", "github_token": TOKEN,
                "workspace_path": str(tmp_path / "local")}
        r = c.post("/api/agent/run", json=body, headers=h)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["status"] == "done" and d["files_changed"] == ["test-agent.txt"] and d["summary"] == "File dibuat."
        assert "[TOOL] write_file test-agent.txt (11 karakter)" in d["logs"]
        assert (tmp_path / "local" / "test-agent.txt").read_text() == "hello depai"
        assert TOKEN not in r.text

        with c.stream("POST", "/api/agent/run", json={**body, "stream": True}, headers=h) as s:
            events = [json.loads(l[5:]) for l in s.iter_lines() if l.startswith("data:")]
        kinds = [e["type"] for e in events]
        assert kinds[0] == "start" and "log" in kinds and kinds[-2:] == ["result", "done"]
        assert TOKEN not in json.dumps(events)

        st = c.get("/api/agent/status").json()
        assert st["status"] == "idle" and len(st["recent"]) == 2 and "git_mode" in st
    finally:
        app.dependency_overrides.clear()


def test_github_api_mode_without_git(tmp_path, monkeypatch):
    """Runtime tanpa binary git (Vercel): clone via tarball + push via Git Data API."""
    import io
    import tarfile

    import httpx
    import respx

    monkeypatch.setattr(agent_mod, "WORKSPACE_ROOT", tmp_path)
    monkeypatch.setattr(agent_mod, "git_available", lambda: False)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in (("demo-proj-abc/README.md", b"# demo\n"), ("demo-proj-abc/src/app.js", b"x")):
            ti = tarfile.TarInfo(name); ti.size = len(data); tar.addfile(ti, io.BytesIO(data))
    api = "https://api.github.com/repos/demo/proj"
    with respx.mock(assert_all_called=True) as m:
        m.get(api).respond(json={"default_branch": "main"})
        m.get(f"{api}/commits/main").respond(json={"sha": "base123"})
        m.get(f"{api}/tarball/base123").respond(content=buf.getvalue())
        m.get(f"{api}/git/commits/base123").respond(json={"tree": {"sha": "tree0"}})
        blob = m.post(f"{api}/git/blobs").respond(201, json={"sha": "blob1"})
        tree = m.post(f"{api}/git/trees").respond(201, json={"sha": "tree1"})
        commit = m.post(f"{api}/git/commits").respond(201, json={"sha": "new456"})
        ref = m.patch(f"{api}/git/refs/heads/main").respond(json={"object": {"sha": "new456"}})
        llm = scripted_llm([
            {"content": "", "tool_calls": [call("write_file", path="test-agent.txt", content="hello depai")]},
            {"content": "", "tool_calls": [call("git_commit_push", message="add test-agent.txt")]},
            {"content": "Selesai."},
        ])
        res = asyncio.run(Agent(llm=llm, github_token=TOKEN).run("buatkan file https://github.com/demo/proj"))
        assert res["commit_url"] == "https://github.com/demo/proj/commit/new456"
        assert res["files_changed"] == ["test-agent.txt"]
        sent_tree = json.loads(tree.calls[0].request.content)
        assert sent_tree["base_tree"] == "tree0" and sent_tree["tree"][0]["path"] == "test-agent.txt"
        assert blob.calls[0].request.headers["authorization"] == f"Bearer {TOKEN}"
        assert json.loads(commit.calls[0].request.content)["parents"] == ["base123"]
        assert ref.called and commit.call_count == 1  # tidak ada auto-push ganda
        assert TOKEN not in "\n".join(res["logs"])


def test_push_failure_reported_honestly(tmp_path, monkeypatch):
    remote, _ = make_local_repo(tmp_path)
    monkeypatch.setattr(agent_mod, "WORKSPACE_ROOT", tmp_path / "ws")
    real_git = Agent._git

    async def fake_git(self, *args, **kw):
        if args and args[0] == "push":
            return 128, "fatal: Authentication failed"
        args = tuple(str(remote) if a == "https://github.com/demo/proj.git" else a for a in args)
        return await real_git(self, *args, **kw)
    monkeypatch.setattr(Agent, "_git", fake_git)
    llm = scripted_llm([
        {"content": "", "tool_calls": [call("write_file", path="c.txt", content="c"), call("git_commit_push", message="c")]},
        {"content": "Sudah di-push."},
    ])
    res = asyncio.run(Agent(llm=llm).run("tambah c.txt", repo_url="https://github.com/demo/proj"))
    assert res["commit_url"] is None and "BELUM ter-push" in res["summary"]
    assert "[ERROR] Perubahan belum ter-push ke GitHub" in res["logs"]
