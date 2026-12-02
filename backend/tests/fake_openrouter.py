"""Server OpenRouter tiruan KHUSUS untuk automated tests (tidak dipakai di runtime).

Meniru format API OpenRouter: /key, /models, /credits, /chat/completions (stream & non-stream, tool calls).
"""
import json

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, StreamingResponse

app = FastAPI()
VALID = "sk-or-v1-test-valid-key"
MODELS = [
    {"id": "anthropic/claude-sonnet-test", "name": "Claude Sonnet Test", "context_length": 200000,
     "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
     "pricing": {"prompt": "0.000003", "completion": "0.000015"}, "top_provider": {"max_completion_tokens": 8000},
     "supported_parameters": ["tools", "tool_choice", "temperature", "max_tokens"]},
    {"id": "openai/gpt-test-mini", "name": "GPT Test Mini", "context_length": 128000,
     "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
     "pricing": {"prompt": "0", "completion": "0"}, "top_provider": {"max_completion_tokens": 4000},
     "supported_parameters": ["tools", "temperature", "max_tokens"]},
    {"id": "meta-llama/llama-notools", "name": "Llama No Tools", "context_length": 8000,
     "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
     "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["max_tokens"]},
]


def _auth(authorization: str | None):
    if authorization != f"Bearer {VALID}":
        return JSONResponse({"error": {"code": 401, "message": "No auth credentials found"}}, status_code=401)
    return None


@app.get("/api/v1/key")
async def key(authorization: str | None = Header(None)):
    return _auth(authorization) or {"data": {"label": "test", "limit": None, "usage": 1.5, "is_free_tier": False}}


@app.get("/api/v1/credits")
async def credits(authorization: str | None = Header(None)):
    return _auth(authorization) or {"data": {"total_credits": 10, "total_usage": 1.5}}


@app.get("/api/v1/models")
async def models():
    return {"data": MODELS}


def _chunk(delta: dict, finish=None, usage=None):
    c = {"id": "gen-1", "model": "fake", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
    if usage:
        c["usage"] = usage
    return f"data: {json.dumps(c)}\n\n"


def _last_user(messages):
    for m in reversed(messages):
        if m["role"] == "user":
            c = m["content"]
            return c if isinstance(c, str) else " ".join(p.get("text", "") for p in c if p.get("type") == "text")
    return ""


@app.post("/api/v1/chat/completions")
async def completions(request: Request, authorization: str | None = Header(None)):
    if (err := _auth(authorization)):
        return err
    body = await request.json()
    msgs = body["messages"]
    user = _last_user(msgs)
    if body.get("model") == "missing/model":
        return JSONResponse({"error": {"code": 404, "message": "No endpoints found"}}, status_code=404)
    if not body.get("stream"):
        if body.get("plugins"):
            return {"choices": [{"message": {"role": "assistant", "content": "ringkasan", "annotations": [
                {"type": "url_citation", "url_citation": {"url": "https://example.com/docs", "title": "Example Docs", "content": "FastAPI streaming docs"}}]}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}}
        return {"choices": [{"message": {"role": "assistant", "content": "RINGKASAN: pengguna sedang membangun project."}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18, "cost": 0.0001}}

    tool_msgs = [m for m in msgs if m["role"] == "tool"]
    system = msgs[0]["content"] if msgs and msgs[0]["role"] == "system" else ""

    async def gen():
        yield ": OPENROUTER PROCESSING\n\n"
        if body.get("tools") and "AGENT_WRITE" in user and len(tool_msgs) == 0:
            yield _chunk({"content": "Rencana: scan lalu tulis file."})
            yield _chunk({"tool_calls": [{"index": 0, "id": "c1", "type": "function", "function": {"name": "project_scanner", "arguments": ""}}]})
            yield _chunk({"tool_calls": [{"index": 0, "function": {"arguments": "{}"}}]})
            args = json.dumps({"path": "hello.py", "content": "print('halo dari DEPAI')\n"})
            yield _chunk({"tool_calls": [{"index": 1, "id": "c2", "type": "function", "function": {"name": "file_writer", "arguments": args[:10]}}]})
            yield _chunk({"tool_calls": [{"index": 1, "function": {"arguments": args[10:]}}]}, finish="tool_calls")
        elif body.get("tools") and "AGENT_WRITE" in user and len(tool_msgs) == 2:
            yield _chunk({"tool_calls": [{"index": 0, "id": "c3", "type": "function", "function": {"name": "terminal_executor", "arguments": json.dumps({"command": "python3 hello.py"})}}]}, finish="tool_calls")
        elif body.get("tools") and "AGENT_RM" in user and len(tool_msgs) == 0:
            yield _chunk({"tool_calls": [{"index": 0, "id": "r1", "type": "function", "function": {"name": "terminal_executor", "arguments": json.dumps({"command": "rm -f target.txt"})}}]}, finish="tool_calls")
        else:
            last_tool = tool_msgs[-1]["content"] if tool_msgs else ""
            text = f"Jawaban DEPAI untuk: {user[:60]}"
            if "PERMINTAAN PENGGUNA" in user:
                text = 'Halaman dibuat.\n<file path="index.html">\n<!DOCTYPE html><html><body><h1>Kopi</h1></body></html>\n</file>\n<file path="style.css">\nh1{color:brown}\n</file>'
            if user.startswith("TUGAS:"):
                text = 'Bug: pembagian nol.\n<result lang="python">\ndef f(x):\n    return x or 0\n</result>'
            if "CODE_DEMO" in user:
                text = "Berikut contoh **kode**:\n\n```python\ndef halo(nama):\n    return f'Halo {nama}'\n```\n\n| Kolom | Nilai |\n|---|---|\n| a | 1 |\n"
            if "HASIL PENCARIAN WEB" in system:
                text += " — berdasarkan sumber [1]."
            if last_tool:
                text += f"\nHasil tool terakhir: {last_tool[:80]}"
            for i in range(0, len(text), 12):
                yield _chunk({"content": text[i:i + 12]})
            yield _chunk({}, finish="stop", usage={"prompt_tokens": 42, "completion_tokens": 17, "total_tokens": 59, "cost": 0.00042})
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")
