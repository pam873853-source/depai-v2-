"""DEPAI Memory, terminal PTY real-time, dan gambar gratis tanpa kredit."""
import json
import time

from app.services import memory as memory_svc
from tests.conftest import stream_events


# ------------------------------------------------------------------ memory: unit
def test_parse_memory_commands():
    assert memory_svc.parse_command("ingat bahwa aku pakai Laravel 11") == ("remember", "Aku pakai Laravel 11")
    assert memory_svc.parse_command("Tolong catat: jawab selalu pakai bahasa santai")[0] == "remember"
    assert memory_svc.parse_command("lupakan soal Laravel") == ("forget", "Laravel")
    assert memory_svc.parse_command("apa itu ingatan jangka panjang?") is None
    assert memory_svc.parse_command("buatkan fungsi python") is None


def test_worth_learning_heuristic():
    assert memory_svc.worth_learning("aku lebih suka jawaban singkat")
    assert memory_svc.worth_learning("project aku pakai Next.js dan Supabase")
    assert not memory_svc.worth_learning("berapa 2+2?")


# ------------------------------------------------------------------ memory: API + chat
def test_memory_api_crud(client, user):
    r = client.post("/api/memory", json={"content": "Pengguna suka jawaban singkat"})
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    # duplikat sangat mirip → diperbarui, bukan dobel
    client.post("/api/memory", json={"content": "Pengguna suka jawaban singkat."})
    items = client.get("/api/memory").json()
    assert items["enabled"] is True and len(items["items"]) == 1
    r = client.patch(f"/api/memory/{mid}", json={"pinned": True, "content": "Pengguna suka jawaban singkat & padat"})
    assert r.json()["pinned"] is True
    assert client.put("/api/memory/settings", json={"enabled": False}).json() == {"enabled": False}
    assert client.get("/api/memory").json()["enabled"] is False
    client.put("/api/memory/settings", json={"enabled": True})
    assert client.delete(f"/api/memory/{mid}").json()["ok"]
    assert client.get("/api/memory").json()["items"] == []


def test_chat_remember_command_costs_nothing_and_is_used(client, with_key):
    evs = stream_events(client, {"message": "ingat bahwa aku pakai PostgreSQL untuk semua project", "model": "depai-v2"})
    mem = [e for e in evs if e["type"] == "memory"]
    assert mem and mem[0]["action"] == "saved"
    done = evs[-1]
    assert done["type"] == "done" and done["usage"]["prompt_tokens"] == 0  # dijawab tanpa panggilan AI
    items = client.get("/api/memory").json()["items"]
    assert any("PostgreSQL" in i["content"] for i in items)
    block = client.portal.call(memory_svc.context_block, client.get("/api/auth/me").json()["user"]["id"], None)
    assert "DEPAI MEMORY" in block and "PostgreSQL" in block
    # chat berikutnya: memori masuk ke system prompt
    evs = stream_events(client, {"message": "halo", "model": "depai-v2"})
    assert evs[-1]["status"] == "complete"
    evs = stream_events(client, {"message": "lupakan PostgreSQL", "model": "depai-v2"})
    assert [e for e in evs if e["type"] == "memory"][0]["action"] == "forgotten"
    assert not any("PostgreSQL" in i["content"] for i in client.get("/api/memory").json()["items"])


def test_chat_auto_learns_in_background(client, with_key):
    evs = stream_events(client, {"message": "aku biasanya pakai Laravel untuk backend", "model": "depai-v2"})
    assert evs[-1]["status"] == "complete"
    for _ in range(40):
        items = client.get("/api/memory").json()["items"]
        if items:
            break
        time.sleep(0.1)
    assert any(i["source"] == "auto" and "Laravel" in i["content"] for i in items)


# ------------------------------------------------------------------ terminal real-time
def _read_stream(client, sid, until="exit", limit=10.0):
    out, events = "", []
    with client.stream("GET", f"/api/terminal/sessions/{sid}/stream") as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            ev = json.loads(line[6:])
            events.append(ev)
            if ev["type"] == "out":
                out += ev["data"]
            if ev["type"] == until:
                break
    return out, events


def test_terminal_real_shell_session(client, user):
    r = client.post("/api/terminal/sessions", json={"rows": 24, "cols": 80})
    assert r.status_code == 200, r.text
    sid = r.json()["session"]["id"]
    assert r.json()["project"]["name"] == "Terminal DEPAI"
    # perintah dari command bar & ketikan keyboard dijalankan oleh bash sungguhan
    assert client.post(f"/api/terminal/sessions/{sid}/run", json={"command": "mkdir -p sub && cd sub && export X=ok"}).json()["ok"]
    assert client.post(f"/api/terminal/sessions/{sid}/input", json={"data": "echo HASIL_$((40+2))_${X}_$(basename $PWD)\r"}).json()["ok"]
    # kebijakan keamanan tetap berlaku
    blocked = client.post(f"/api/terminal/sessions/{sid}/run", json={"command": "sudo ls"}).json()
    assert blocked["ok"] is False and blocked["action"] == "block"
    need = client.post(f"/api/terminal/sessions/{sid}/input", json={"data": "rm -rf build\r"}).json()
    assert need["ok"] is False and need["action"] == "approve"
    assert client.post(f"/api/terminal/sessions/{sid}/resize", json={"rows": 40, "cols": 120}).json()["ok"]
    client.post(f"/api/terminal/sessions/{sid}/input", json={"data": "exit 3\r"})
    out, events = _read_stream(client, sid)
    assert "HASIL_42_ok_sub" in out
    assert events[-1]["type"] == "exit" and events[-1]["code"] == 3
    assert client.delete(f"/api/terminal/sessions/{sid}").json()["closed"]


def test_terminal_ai_suggests_command(client, with_key):
    sid = client.post("/api/terminal/sessions", json={}).json()["session"]["id"]
    r = client.post("/api/terminal/ai", json={"session_id": sid, "prompt": "tampilkan semua file"})
    assert r.status_code == 200, r.text
    assert r.json()["command"] == "ls -la" and r.json()["policy"]["action"] == "allow"
    client.delete(f"/api/terminal/sessions/{sid}")


# ------------------------------------------------------------------ gambar tanpa kredit
def test_image_falls_back_to_free_engine_when_no_credit(client, user, monkeypatch):
    # tanpa API key / kredit OpenRouter → tetap jadi gambar lewat mesin gratis
    evs = stream_events(client, {"message": "buatkan gambar kucing oranye di pantai", "model": "depai-v2"})
    tok = "".join(e.get("content", "") for e in evs if e["type"] == "token")
    assert "/api/images/" in tok, evs
    assert evs[-1]["status"] == "complete"


def test_chat_super_hemat_small_prompt_keeps_memory(client, with_key):
    from tests import fake_openrouter as fake
    from app.services import token_saver as ts
    stream_events(client, {"message": "ingat bahwa aku pakai PostgreSQL untuk semua project", "model": "depai-v2"})
    stream_events(client, {"message": "catat: panggil aku Bos", "model": "depai-v2"})
    evs = stream_events(client, {"message": "halo apa kabar", "model": "depai-v2"})
    assert evs[-1]["status"] == "complete"
    body = fake.LAST_STREAM
    system = body["messages"][0]["content"]
    system = system if isinstance(system, str) else system[0]["text"]
    assert ts.est_tokens(system) <= 200, system
    assert "DEPAI V2" in system and "Bos" in system  # instruksi/preferensi selalu ikut
    assert body["max_tokens"] <= 140  # obrolan ringan → jawaban pendek
    evs = stream_events(client, {"message": "database apa yang cocok untuk project ini", "model": "depai-v2"})
    system = fake.LAST_STREAM["messages"][0]["content"]
    system = system if isinstance(system, str) else system[0]["text"]
    assert "PostgreSQL" in system  # memori relevan ikut dikirim
    evs = stream_events(client, {"message": "buatkan kode login php lengkap", "model": "depai-v2"})
    assert fake.LAST_STREAM["max_tokens"] > 140  # tugas panjang tetap dapat jatah jawaban penuh
