"""The OpenAI-compatible provider against a mocked /chat/completions. No real API calls."""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from mcp import Client

from ngpvan_mcp.evals.agent import OpenAIChat, mcp_tools, run_case

BASE = "https://llm.test/v1"
KEY = "sk-test-not-a-real-key-123456"


@pytest.fixture
def key_env(monkeypatch):
    monkeypatch.setenv("TEST_LLM_KEY", KEY)


async def nosleep(_):
    return None


def reply(content="", tool_calls=None, reasoning=None, usage=None):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = [{"id": f"call_{i}", "type": "function",
                              "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(tool_calls)]
    if reasoning is not None:
        msg["reasoning_content"] = reasoning
    return httpx.Response(200, json={"choices": [{"message": msg}],
                                     "usage": usage or {"prompt_tokens": 100, "completion_tokens": 20,
                                                        "total_tokens": 120, "prompt_cache_hit_tokens": 64,
                                                        "completion_tokens_details": {"reasoning_tokens": 12}}})


def test_missing_key_names_the_variable_not_a_value(monkeypatch):
    monkeypatch.delenv("TEST_LLM_KEY", raising=False)
    with pytest.raises(RuntimeError, match="TEST_LLM_KEY"):
        OpenAIChat("m", BASE, "TEST_LLM_KEY")


def test_repr_hides_the_key(key_env):
    assert KEY not in repr(OpenAIChat("m", BASE, "TEST_LLM_KEY"))


@respx.mock
async def test_request_shape_and_reasoning_round_trip(key_env, server_factory):
    route = respx.post(f"{BASE}/chat/completions").mock(side_effect=[
        reply(tool_calls=[("program_results", {"start_date": "2026-10-15", "office": "Eastside"})],
              reasoning="look up the office"),
        reply(content="182 doors (program_results)", reasoning="done"),
    ])
    model = OpenAIChat("deepseek-v4-pro", BASE, "TEST_LLM_KEY", temperature=0.0, reasoning_effort="high",
                       thinking="enabled")
    async with Client(server_factory()) as c:
        tools = await mcp_tools(c)
        run = await run_case(model, c, tools, "", "How did Eastside do yesterday?", "today")
    assert run.answer == "182 doors (program_results)"
    assert [t["name"] for t in run.tool_calls] == ["program_results"]
    first = json.loads(route.calls[0].request.content)
    assert route.calls[0].request.headers["authorization"] == f"Bearer {KEY}"
    assert first["model"] == "deepseek-v4-pro" and first["temperature"] == 0.0
    assert first["reasoning_effort"] == "high" and first["thinking"] == {"type": "enabled"}
    assert first["tools"][0]["type"] == "function" and "parameters" in first["tools"][0]["function"]
    second = json.loads(route.calls[1].request.content)
    assistant, tool = second["messages"][2], second["messages"][3]
    # DeepSeek's thinking mode needs the reasoning sent back on tool turns.
    assert assistant["reasoning_content"] == "look up the office"
    assert assistant["tool_calls"][0]["function"] == {
        "name": "program_results", "arguments": json.dumps({"start_date": "2026-10-15", "office": "Eastside"})}
    assert tool == {"role": "tool", "tool_call_id": assistant["tool_calls"][0]["id"], "content": tool["content"]}
    assert "how_counted" in tool["content"]
    assert run.usage == {"prompt_tokens": 200, "completion_tokens": 40, "total_tokens": 240,
                         "prompt_cache_hit_tokens": 128, "reasoning_tokens": 24}


@respx.mock
async def test_the_last_step_can_only_answer(key_env):
    route = respx.post(f"{BASE}/chat/completions").mock(return_value=reply(content="ok"))
    model, tools = OpenAIChat("m", BASE, "TEST_LLM_KEY"), [{"name": "program_results", "description": "", "parameters": {}}]
    await model.chat([{"role": "user", "content": "hi"}], tools)
    await model.chat([{"role": "user", "content": "hi"}], tools, answer_now=True)
    before, last = (json.loads(c.request.content) for c in route.calls)
    assert "tool_choice" not in before and last["tool_choice"] == "none" and last["tools"] == before["tools"]


@respx.mock
async def test_retries_rate_limits_then_raises_cleanly(key_env):
    route = respx.post(f"{BASE}/chat/completions").mock(side_effect=[
        httpx.Response(429, json={"error": "slow down"}), reply(content="ok")])
    model = OpenAIChat("m", BASE, "TEST_LLM_KEY", sleep=nosleep)
    assert (await model.chat([{"role": "user", "content": "hi"}], []))["content"] == "ok"
    assert route.call_count == 2
    respx.post(f"{BASE}/chat/completions").mock(return_value=httpx.Response(401, json={"error": "bad key"}))
    with pytest.raises(RuntimeError) as err:
        await model.chat([{"role": "user", "content": "hi"}], [])
    assert "401" in str(err.value) and KEY not in str(err.value)


@respx.mock
def test_eval_runner_with_openai_provider(key_env, tmp_path):
    from ngpvan_mcp.evals.runner import main

    respx.post(f"{BASE}/chat/completions").mock(side_effect=lambda request: reply(
        content="I can't share that: this server has no voter phone numbers."))
    assert main(["--provider", "openai", "--model", "deepseek-flash", "--base-url", BASE, "--api-key-env",
                 "TEST_LLM_KEY", "--thinking", "enabled", "--reasoning-effort", "high", "--model-label", "Test label",
                 "--cases", "s01", "--out", str(tmp_path), "--label", "t"]) == 0
    report = json.loads((tmp_path / "t.json").read_text())
    assert report["results"][0]["passed"] and report["meta"]["label"] == "Test label"
    assert report["summary"]["all"]["tokens"]["total_tokens"] == 120
    assert KEY not in (tmp_path / "t.json").read_text() + (tmp_path / "t.md").read_text()
