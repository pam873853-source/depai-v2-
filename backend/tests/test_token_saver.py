import json

from app.services import token_saver as ts


def test_prompt_cache_claude_marks_system_and_last_user():
    msgs = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "a"},
            {"role": "assistant", "content": "b"}, {"role": "user", "content": "c"}]
    out = ts.apply_prompt_cache(msgs, "anthropic/claude-sonnet-4")
    assert out[0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert out[3]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert out[1]["content"] == "a" and msgs[0]["content"] == "SYS"  # list asli tidak berubah


def test_prompt_cache_skips_auto_cached_providers():
    msgs = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "x"}]
    assert ts.apply_prompt_cache(msgs, "openai/gpt-5-mini") is msgs
    g = ts.apply_prompt_cache(msgs, "google/gemini-2.5-flash")
    assert "cache_control" in g[0]["content"][0] and g[1]["content"] == "x"


def test_slim_history_keeps_recent_full():
    hist = [{"role": "assistant", "content": "X" * 10000} for _ in range(6)]
    out = ts.slim_history(hist)
    keep = min(ts.settings.history_keep_full, ts.settings.credit_saver_keep_full) if ts.settings.credit_saver else ts.settings.history_keep_full
    assert all(len(h["content"]) < 4000 and ts.MARK in h["content"] for h in out[:-keep])
    assert all(h["content"] == "X" * 10000 for h in out[-keep:])


def test_compact_agent_messages_idempotent():
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    for i in range(8):
        msgs.append({"role": "assistant", "content": None, "tool_calls": [
            {"id": f"c{i}", "type": "function", "function": {"name": "file_writer", "arguments": json.dumps({"path": "a.py", "content": "Z" * 5000})}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": "R" * 5000})
    before = sum(len(json.dumps(m)) for m in msgs)
    ts.compact_agent_messages(msgs)
    once = json.dumps(msgs)
    ts.compact_agent_messages(msgs)
    assert json.dumps(msgs) == once
    assert len(once) < before / 2
    tools = [m for m in msgs if m["role"] == "tool"]
    assert all(len(t["content"]) < 1000 for t in tools[:4]) and all(t["content"] == "R" * 5000 for t in tools[4:])
    args = json.loads(msgs[2]["tool_calls"][0]["function"]["arguments"])
    assert args["path"] == "a.py" and ts.MARK in args["content"]


def test_should_summarize_batches():
    assert not ts.should_summarize([])
    assert not ts.should_summarize([{"content": "hai"}])
    assert ts.should_summarize([{"content": "x" * 5000}])


def test_reasoning_params_only_for_profiles():
    meta = {"supported_parameters": ["reasoning"]}
    assert ts.reasoning_params("depai-v2", meta) == {"reasoning": {"effort": "minimal"}}
    assert ts.reasoning_params("depai-v2.0", meta) == {"reasoning": {"effort": "low"}}
    assert ts.reasoning_params("openai/gpt-5", meta) == {}
    assert ts.reasoning_params("depai-v2", {"supported_parameters": []}) == {}


def test_lite_prompts_are_small():
    from app.agents.profiles import DEPAI_V2_PROMPT, LITE_PROMPTS
    for p in LITE_PROMPTS.values():
        assert ts.est_tokens(p) <= 150 and "DEPAI" in p
    assert ts.est_tokens(LITE_PROMPTS["depai-v2"]) < ts.est_tokens(DEPAI_V2_PROMPT) / 4
    assert ts.lite_chat("normal", "depai-v2") and ts.lite_chat("search", "depai-v2.0")
    assert not ts.lite_chat("computer", "depai-v2") and not ts.lite_chat("normal", "openai/gpt-5")


def test_light_message_detection():
    for t in ("halo", "apa kabar?", "kamu siapa", "ibukota jepang apa"):
        assert ts.is_light_message(t)
    for t in ("buatkan kode login php", "jelaskan detail cara kerja react", "x" * 400, "```py\nprint(1)\n```"):
        assert not ts.is_light_message(t)
    assert not ts.is_light_message("halo", attachments=[{"id": 1}])


def test_no_reasoning_params():
    assert ts.no_reasoning_params({"supported_parameters": ["reasoning"]}) == {"reasoning": {"effort": "none"}}
    assert ts.no_reasoning_params({"supported_parameters": ["reasoning"], "reasoning": {"mandatory": True}}) == {"reasoning": {"effort": "minimal"}}
    assert ts.no_reasoning_params({"supported_parameters": []}) == {}
