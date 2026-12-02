"""DEPAI Public API v1 (/api/v1) — key provider apa pun, gaya panel (key+action) & REST."""
import json
import os
import socket
import threading
import time

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

PORT = 8777
up = FastAPI()
SEEN: list[dict] = []
GOOD = {"sk-proj-good", "sk-ant-good", "AIzaGood", "sk-0123456789abcdef0123456789abcdef", "gsk_good"}


def _key(req: Request) -> str:
    a = req.headers.get("authorization", "")
    return req.headers.get("x-api-key") or req.headers.get("x-goog-api-key") or (a[7:] if a.startswith("Bearer ") else "")


def _deny():
    return JSONResponse({"error": {"message": "Incorrect API key provided"}}, status_code=401)


def _sse(events):
    async def gen():
        for e in events:
            yield f"data: {json.dumps(e)}\n\n"
        yield "data: [DONE]\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")


@up.post("/oa/chat/completions")
async def oa(req: Request):
    body = await req.json()
    SEEN.append({"fmt": "openai", "body": body, "key": _key(req)})
    if _key(req) not in GOOD:
        return _deny()
    if body["model"] in ("nope", "gpt-6-luna"):
        return JSONResponse({"error": {"message": f"The model `{body['model']}` does not exist"}}, status_code=404)
    if body["model"] == "notemp" and "temperature" in body:
        return JSONResponse({"error": {"message": "Unsupported value: 'temperature' does not support 0.2"}}, status_code=400)
    last = body["messages"][-1]["content"]
    if body.get("stream"):
        return _sse([{"choices": [{"delta": {"content": "Ha"}}]}, {"choices": [{"delta": {"content": "lo"}}]},
                     {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 2}}])
    return {"choices": [{"message": {"content": f"OA:{body['model']}:{last}"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 4}}


@up.get("/oa/models")
async def oa_models(req: Request):
    if _key(req) not in GOOD:
        return _deny()
    return {"data": [{"id": "gpt-4o-mini"}, {"id": "gpt-4o"}]}


@up.post("/an/messages")
async def an(req: Request):
    body = await req.json()
    SEEN.append({"fmt": "anthropic", "body": body, "key": _key(req), "ver": req.headers.get("anthropic-version")})
    if _key(req) not in GOOD:
        return _deny()
    if body.get("stream"):
        return _sse([{"type": "message_start", "message": {"usage": {"input_tokens": 7}}},
                     {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hai "}},
                     {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Bos"}},
                     {"type": "message_delta", "usage": {"output_tokens": 3}}])
    return {"content": [{"type": "text", "text": "AN:" + body["messages"][-1]["content"]}], "usage": {"input_tokens": 12, "output_tokens": 5}}


@up.get("/an/models")
async def an_models(req: Request):
    if _key(req) not in GOOD:
        return _deny()
    return {"data": [{"id": "claude-haiku-5-5"}, {"id": "claude-sonnet-5-5"}]}


@up.post("/ge/models/{rest:path}")
async def ge(rest: str, req: Request):
    body = await req.json()
    SEEN.append({"fmt": "gemini", "body": body, "key": _key(req), "path": rest})
    if _key(req) not in GOOD:
        return JSONResponse({"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}, status_code=400)
    if "stream" in rest:
        return _sse([{"candidates": [{"content": {"parts": [{"text": "Sa"}]}}]},
                     {"candidates": [{"content": {"parts": [{"text": "lam"}]}}], "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2}}])
    return {"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}, {"text": "GE:" + body["contents"][-1]["parts"][0]["text"]}]}}],
            "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 3}}


@up.get("/ge/models")
async def ge_models(req: Request):
    return {"models": [{"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                       {"name": "models/embedding-001", "supportedGenerationMethods": ["embedContent"]}]}


@pytest.fixture(scope="module", autouse=True)
def upstream():
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(up, host="127.0.0.1", port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", PORT), 0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    base = f"http://127.0.0.1:{PORT}"
    env = {"OPENAI": "/oa", "DEEPSEEK": "/oa", "GROQ": "/oa", "ANTHROPIC": "/an", "GEMINI": "/ge"}
    for k, v in env.items():
        os.environ[f"DEPAI_UPSTREAM_{k}"] = base + v
    yield
    for k in env:
        os.environ.pop(f"DEPAI_UPSTREAM_{k}", None)
    server.should_exit = True


@pytest.fixture
def api(client):
    client.cookies.clear()
    return client


def nocsrf(api, path, **kw):
    # klien eksternal (PHP/cURL) tidak mengirim X-DEPAI-Client
    return api.post(path, headers={"X-DEPAI-Client": ""}, **kw)


def test_info_and_providers(api):
    r = api.get("/api/v1")
    assert r.status_code == 200 and r.json()["name"] == "DEPAI API"
    ids = [p["id"] for p in api.get("/api/v1/providers").json()["providers"]]
    assert {"openai", "anthropic", "gemini", "deepseek", "openrouter", "groq", "mistral", "xai"} <= set(ids)


@pytest.mark.parametrize("key,prov", [("sk-ant-x", "anthropic"), ("AIzaX", "gemini"), ("sk-or-v1-x", "openrouter"),
                                      ("sk-proj-x", "openai"), ("sk-0123456789abcdef0123456789abcdef", "deepseek"),
                                      ("gsk_x", "groq"), ("xai-x", "xai")])
def test_detect(api, key, prov):
    r = nocsrf(api, "/api/v1", data={"key": key, "action": "detect"})
    assert r.status_code == 200 and r.json()["provider"] == prov


def test_panel_form_chat_openai(api):
    r = nocsrf(api, "/api/v1", data={"key": "sk-proj-good", "action": "chat", "message": "halo"})
    j = r.json()
    assert r.status_code == 200, j
    # model default (gpt-6-luna) "tidak ada" di provider tiruan → otomatis pindah ke model terbaru yang tersedia
    assert j["ok"] and j["provider"] == "openai" and j["reply"] == "OA:gpt-4o:halo" and j["model"] == "gpt-4o"
    assert j["usage"] == {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}
    assert SEEN[-1]["body"]["messages"][0]["role"] == "system"
    assert "max_completion_tokens" in SEEN[-1]["body"] and "temperature" not in SEEN[-1]["body"]


def test_temperature_retry(api):
    r = nocsrf(api, "/api/v1/chat", json={"key": "sk-proj-good", "model": "notemp", "message": "x", "temperature": 0.2})
    assert r.status_code == 200 and r.json()["reply"] == "OA:notemp:x"
    assert "temperature" not in SEEN[-1]["body"]


def test_rest_json_claude_session_memory(api):
    h = {"X-API-Key": "sk-ant-good", "X-DEPAI-Client": ""}
    r = api.post("/api/v1/chat", headers=h, json={"message": "ingat aku suka kopi", "session": "u1"})
    assert r.json()["reply"].startswith("Oke, sudah aku ingat") and r.json()["usage"]["total_tokens"] == 0
    r = api.post("/api/v1/chat", headers=h, json={"message": "halo", "session": "u1"})
    assert r.json()["reply"] == "AN:halo"
    r = api.post("/api/v1/chat", headers=h, json={"message": "lagi", "session": "u1"})
    body = SEEN[-1]["body"]
    assert SEEN[-1]["ver"] == "2023-06-01" and "aku suka kopi" in body["system"]
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    # sesi dipisah per API key
    r = api.post("/api/v1/memory", headers={"Authorization": "Bearer sk-proj-good", "X-DEPAI-Client": ""}, json={"session": "u1"})
    assert r.json()["memory"] == []
    r = api.post("/api/v1/memory", headers=h, json={"session": "u1"})
    assert r.json()["memory"] == ["aku suka kopi"]
    r = api.post("/api/v1/forget", headers=h, json={"session": "u1", "text": "kopi"})
    assert r.json()["removed"] == 1
    assert api.post("/api/v1/reset", headers=h, json={"session": "u1"}).json()["history"] == []
    assert api.post("/api/v1/history", headers=h, json={"session": "u1"}).json()["history"] == []


def test_x_depai_key_header(api):
    r = api.post("/api/v1/chat", headers={"X-DEPAI-Key": "AIzaGood", "X-DEPAI-Client": ""}, json={"message": "Halo DEPAI", "session": "user-123"})
    assert r.status_code == 200 and r.json()["reply"] == "GE:Halo DEPAI"


def test_gemini_skips_thought_and_models(api):
    r = nocsrf(api, "/api/v1/chat", json={"key": "AIzaGood", "message": "hai", "memory": ["nama Bos"]})
    j = r.json()
    assert j["reply"] == "GE:hai" and j["model"] == "gemini-3.8-flash"
    assert SEEN[-1]["key"] == "AIzaGood" and "nama Bos" in SEEN[-1]["body"]["systemInstruction"]["parts"][0]["text"]
    r = nocsrf(api, "/api/v1/models", json={"key": "AIzaGood"})
    assert r.json()["models"] == ["gemini-3.8-flash"]


def test_pick_model():
    from app.api.public_api import pick_model
    assert pick_model("openai", ["gpt-4o-mini", "gpt-6-luna", "gpt-realtime-2.1", "text-embedding-3"]) == "gpt-6-luna"
    assert pick_model("anthropic", ["claude-haiku-4-5-20251001", "claude-haiku-5-5", "claude-opus-5-5"]) == "claude-haiku-5-5"
    assert pick_model("gemini", ["gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.8-flash-tts", "gemini-embedding-001"]) == "gemini-3.8-flash"


@pytest.mark.parametrize("key,text", [("sk-proj-good", "Halo"), ("sk-ant-good", "Hai Bos"), ("AIzaGood", "Salam")])
def test_stream_all_formats(api, key, text):
    evs = []
    with api.stream("POST", "/api/v1/chat", headers={"X-DEPAI-Client": ""}, json={"key": key, "message": "x", "stream": True}) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data: ") and line != "data: [DONE]":
                evs.append(json.loads(line[6:]))
    assert evs[0]["type"] == "start" and evs[-1]["type"] == "done"
    assert "".join(e["delta"] for e in evs if e["type"] == "delta") == text == evs[-1]["reply"]
    assert evs[-1]["usage"]["total_tokens"] > 0


def test_errors(api):
    r = nocsrf(api, "/api/v1", data={"action": "chat", "message": "x"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "missing_key"
    r = nocsrf(api, "/api/v1/chat", json={"key": "sk-proj-bad", "message": "x"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_key" and "Incorrect" in r.json()["error"]["message"]
    r = nocsrf(api, "/api/v1/chat", json={"key": "AIzaBad", "message": "x"})
    assert r.status_code == 401
    r = nocsrf(api, "/api/v1/chat", json={"key": "sk-proj-good", "message": "x", "model": "nope"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "model_not_found"
    r = nocsrf(api, "/api/v1/chat", json={"key": "???", "message": "x"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "unknown_provider"
    r = nocsrf(api, "/api/v1/chat", json={"key": "sk-proj-good", "message": ""})
    assert r.status_code == 422
    r = nocsrf(api, "/api/v1", data={"key": "sk-proj-good", "action": "hapus"})
    assert r.json()["error"]["code"] == "unknown_action"
    # key lewat query string diabaikan
    r = api.post("/api/v1/chat?key=sk-proj-good", headers={"X-DEPAI-Client": ""}, json={"message": "x"})
    assert r.status_code == 401


def test_force_provider_and_messages(api):
    r = nocsrf(api, "/api/v1/chat", json={"key": "gsk_good", "provider": "groq", "model": "llama-x",
                                          "messages": [{"role": "system", "content": "Kamu bot kopi"}, {"role": "user", "content": "menu?"}]})
    j = r.json()
    assert j["provider"] == "groq" and j["reply"] == "OA:llama-x:menu?"
    assert SEEN[-1]["body"]["messages"][0] == {"role": "system", "content": "Kamu bot kopi"}
    r = nocsrf(api, "/api/v1/check", json={"key": "sk-proj-good"})
    assert r.json()["valid"] is True and r.json()["models_count"] == 2
