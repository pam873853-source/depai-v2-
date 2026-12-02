"""Penghemat kredit: model gratis dulu, fallback saat kredit habis, max_tokens menyesuaikan sisa kredit."""
import asyncio

import pytest

from app.agents.profiles import PROFILES
from app.core.errors import ProviderError
from app.services import credit_saver

MODELS = [
    {"id": "anthropic/claude-haiku-x", "pricing": {"prompt": "0.000001", "completion": "0.000005"}, "supported_parameters": ["tools"]},
    {"id": "openai/gpt-x-mini", "pricing": {"prompt": "0.0000002", "completion": "0.0000008"}, "supported_parameters": ["tools"]},
    {"id": "qwen/qwen3-x:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"]},
    {"id": "deepseek/deepseek-chat-x:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"]},
    {"id": "meta-llama/llama-x:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": []},
]


def _err(code, raw=""):
    e = ProviderError("x", code=code)
    e.raw = raw
    return e


class FakeOR:
    def __init__(self, behaviour):
        self.behaviour = behaviour  # model -> callable(payload) -> list|Exception
        self.calls = []

    async def chat_stream(self, key, payload):
        self.calls.append((payload["model"], payload.get("max_tokens")))
        r = self.behaviour[payload["model"]](payload)
        if isinstance(r, Exception):
            raise r
        for c in r:
            yield c

    async def chat(self, key, payload):
        self.calls.append((payload["model"], payload.get("max_tokens")))
        r = self.behaviour[payload["model"]](payload)
        if isinstance(r, Exception):
            raise r
        return r


async def _collect(gen):
    return [c async for c in gen]


def test_primary_prefers_free_with_tools():
    assert credit_saver.primary(PROFILES["depai-v2"], MODELS) == "deepseek/deepseek-chat-x:free"
    assert credit_saver.free_models(MODELS, need_tools=False)[-1] == "meta-llama/llama-x:free"


def test_chain_free_then_cheapest():
    ch = credit_saver.chain("anthropic/claude-haiku-x", MODELS, PROFILES["depai-v2"], need_tools=True)
    assert ch[0] == "anthropic/claude-haiku-x"
    assert ch[1:3] == ["deepseek/deepseek-chat-x:free", "qwen/qwen3-x:free"]
    assert ch[3] == "openai/gpt-x-mini" and len(ch) == credit_saver.MAX_CHAIN


def test_stream_falls_back_when_credits_run_out():
    f = FakeOR({"paid/a": lambda p: _err("insufficient_credits"), "x:free": lambda p: [{"choices": [{"delta": {"content": "ok"}}]}]})
    out = asyncio.run(_collect(credit_saver.stream(f, "k", {"max_tokens": 1000}, ["paid/a", "x:free"])))
    assert out[0] == {"_depai_model": "x:free", "_reason": "insufficient_credits"}
    assert out[1]["choices"][0]["delta"]["content"] == "ok"


def test_stream_shrinks_max_tokens_to_affordable():
    f = FakeOR({"paid/a": lambda p: _err("insufficient_credits", "This request requires more credits. You can only afford 700 tokens.")
                if p["max_tokens"] > 700 else [{"choices": [{"delta": {"content": "hemat"}}]}]})
    out = asyncio.run(_collect(credit_saver.stream(f, "k", {"max_tokens": 4000}, ["paid/a"])))
    assert out[0]["choices"][0]["delta"]["content"] == "hemat"
    assert f.calls == [("paid/a", 4000), ("paid/a", 660)]


def test_non_fallback_error_is_raised():
    f = FakeOR({"a": lambda p: _err("invalid_api_key"), "b": lambda p: []})
    with pytest.raises(ProviderError):
        asyncio.run(_collect(credit_saver.stream(f, "k", {}, ["a", "b"])))
    assert [c[0] for c in f.calls] == ["a"]


def test_chat_non_stream_fallback():
    f = FakeOR({"a": lambda p: _err("rate_limit"), "b": lambda p: {"choices": [{"message": {"content": "hi"}}]}})
    assert asyncio.run(credit_saver.chat(f, "k", {"reasoning": {"effort": "low"}}, ["a", "b"]))["choices"][0]["message"]["content"] == "hi"


def test_output_cap():
    assert credit_saver.output_cap("depai-v2.0", 16000) == 3200
    assert credit_saver.output_cap("depai-v2", 4096) == 1200


def test_special_toolcall_models_are_never_picked():
    models = [
        {"id": "scaledown/toolcall:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"]},
        {"id": "liquid/lfm-3-1.7b:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"]},
        {"id": "acme/unknown-70b:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"]},
        {"id": "google/gemma-4-31b-it:free", "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["tools"]},
    ]
    free = credit_saver.free_models(models)
    assert "scaledown/toolcall:free" not in free
    assert free == ["google/gemma-4-31b-it:free", "acme/unknown-70b:free", "liquid/lfm-3-1.7b:free"]
    assert credit_saver.primary(PROFILES["depai-v2"], models) == "google/gemma-4-31b-it:free"


def test_bad_request_falls_back_to_next_model():
    f = FakeOR({"scaledown/x": lambda p: _err("bad_request"), "good:free": lambda p: [{"choices": [{"delta": {"content": "ok"}}]}]})
    out = asyncio.run(_collect(credit_saver.stream(f, "k", {}, ["scaledown/x", "good:free"])))
    assert out[-1]["choices"][0]["delta"]["content"] == "ok"
