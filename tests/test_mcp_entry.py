"""Through the real MCP entry points: an in-process client, the stdio command and the HTTP app."""

from __future__ import annotations

import json
import os
import sys

import httpx
import pytest
from mcp import Client, StdioServerParameters

from ngpvan_mcp.cli import BearerAuth
from ngpvan_mcp.config import Config, Limits
from ngpvan_mcp.server import _cap

EXPECTED_TOOLS = {"data_status", "program_results", "goal_progress", "canvasser_pace", "roster", "find_accounts", "accounts_to_review",
                  "account_card", "survey_results", "activist_codes_applied", "conversations_without_answers", "compare_canvassers"}


async def test_lists_the_tools_with_schemas(server_factory):
    async with Client(server_factory()) as c:
        tools = {tool.name: tool for tool in (await c.list_tools()).tools}
    assert set(tools) == EXPECTED_TOOLS
    assert tools["program_results"].input_schema["required"] == ["start_date"]
    assert all(tool.annotations.read_only_hint for tool in tools.values())


async def test_parameter_descriptions_have_no_bare_examples(server_factory):
    """A bare example ("e.g. Volunteer") was once copied by a model as the literal value.
    Examples must read as examples: "such as ...", never "e.g." or a trailing list."""
    cfg = Config(audit_log=None, writes={"record_roster_decision": True})
    async with Client(server_factory(cfg)) as c:
        for tool in (await c.list_tools()).tools:
            for name, prop in tool.input_schema.get("properties", {}).items():
                text = prop.get("description", "")
                assert "e.g." not in text and "..." not in text, f"{tool.name}.{name}: {text}"


async def test_call_returns_structured_and_text_content(server_factory):
    async with Client(server_factory()) as c:
        result = await c.call_tool("program_results", {"start_date": "2026-10-15", "office": "Eastside"})
    assert not result.is_error
    assert result.structured_content["program"] == "Northstar Field"
    assert json.loads(result.content[0].text) == result.structured_content


async def test_bad_input_comes_back_as_a_tool_error_the_model_can_act_on(server_factory):
    async with Client(server_factory()) as c:
        result = await c.call_tool("program_results", {"start_date": "2026-10-15"})
    assert result.is_error
    assert "Northstar Field, Lakeline Canvass" in result.content[0].text


def test_cap_trims_lists_and_flags_it():
    big = {"rows": list(range(100)), "nested": {"more": [{"x": "y" * 50}] * 30}}
    out, truncated = _cap(big, max_items=10, max_chars=10_000)
    assert truncated and out["truncated"] is True
    assert len(out["rows"]) == 10 and len(out["nested"]["more"]) == 10
    out, truncated = _cap({"rows": ["z" * 100] * 10}, max_items=25, max_chars=400)
    assert truncated and out["rows"] and len(json.dumps(out)) < 900


async def test_small_result_cap_keeps_totals(server_factory):
    cfg = Config(audit_log=None, limits=Limits(max_items=2))
    async with Client(server_factory(cfg)) as c:
        result = await c.call_tool("program_results", {"start_date": "2026-10-12", "end_date": "2026-10-16",
                                                       "program": "Northstar", "group_by": "canvasser"})
    data = result.structured_content
    assert data["truncated"] is True and len(data["groups"]) == 2
    # Totals are computed before trimming.
    assert data["counted"]["doors"] > sum(g["doors"] for g in data["groups"])


async def test_stdio_command_end_to_end(tmp_path):
    """Launch `ngpvan-mcp --demo` as a subprocess, the way Claude Desktop does: it runs the puller
    against the fake VAN into a temporary database, then serves from it."""
    config = tmp_path / "cfg.toml"
    config.write_text(f'[audit]\npath = "{tmp_path / "audit.jsonl"}"\n')
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "ngpvan_mcp.cli", "--demo", "--config", str(config)],
        env={**os.environ, "VAN_API_KEY": ""},
        cwd=str(tmp_path),
    )
    async with Client(params) as c:
        names = {t.name for t in (await c.list_tools()).tools}
        result = await c.call_tool("data_status", {})
    assert names == EXPECTED_TOOLS
    assert result.structured_content["committee"] == {"51001": "Riverbend Coalition (demo)"}
    assert (tmp_path / "audit.jsonl").read_text().count("\n") == 1


async def _asgi_echo(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


@pytest.mark.parametrize("header,status", [(None, 401), ("Bearer wrong", 401), ("Bearer s3cret", 200)])
async def test_http_transport_requires_the_bearer_token(header, status):
    app = BearerAuth(_asgi_echo, "s3cret")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        headers = {"authorization": header} if header else {}
        resp = await http.post("/mcp", headers=headers)
    assert resp.status_code == status


def test_http_refuses_to_start_without_a_token(monkeypatch, capsys, tmp_path):
    from ngpvan_mcp.cli import main

    config = tmp_path / "cfg.toml"
    config.write_text(f'[audit]\npath = "{tmp_path / "audit.jsonl"}"\n')
    monkeypatch.delenv("NGPVAN_MCP_HTTP_TOKEN", raising=False)
    assert main(["--demo", "--config", str(config), "--transport", "http"]) == 2
    assert "NGPVAN_MCP_HTTP_TOKEN" in capsys.readouterr().err


def test_refuses_to_start_without_a_writable_audit_log(capsys, tmp_path):
    from ngpvan_mcp.cli import main

    blocker = tmp_path / "not-a-dir"
    blocker.write_text("")
    config = tmp_path / "cfg.toml"
    config.write_text(f'[audit]\npath = "{blocker / "audit.jsonl"}"\n')
    assert main(["--demo", "--config", str(config)]) == 2
    assert "audit log" in capsys.readouterr().err


def test_refuses_to_start_without_a_database(capsys, tmp_path):
    from ngpvan_mcp.cli import main

    config = tmp_path / "cfg.toml"
    config.write_text(f'[store]\npath = "{tmp_path / "missing.sqlite"}"\n[audit]\npath = "{tmp_path / "a.jsonl"}"\n'
                      '[[programs]]\nname = "P"\ncommittee_id = 1\noffices = ["A"]\n')
    assert main(["--config", str(config)]) == 2
    assert "ngpvan-mcp-pull" in capsys.readouterr().err
