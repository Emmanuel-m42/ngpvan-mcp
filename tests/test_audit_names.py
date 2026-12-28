"""The audit log says who decided and which accounts, and no other name, for tools, the chat and the page alike."""

from __future__ import annotations

import os
import re
import sys

import pytest
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from ngpvan_mcp import roster
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.review import Review
from ngpvan_mcp.roster import DecisionError
from ngpvan_mcp.store import Store

from .conftest import read_audit

WRITE = "record_roster_decision"
SAY = {"program": rb.NS, "reason": "Maya Kessler said she started Monday", "reviewer": "Gil Moreno"}


async def test_a_refusal_is_logged_without_the_names_in_it(server_factory, audit_path):
    async with Client(server_factory(Config(audit_log=None, writes={WRITE: True}))) as c:
        for tool, args in (
                ("program_results", {"start_date": "2026-10-15", "program": rb.NS, "person": "Maria Gonzalez-Smith"}),
                ("program_results", {"start_date": "2026-10-15", "program": rb.NS, "person": "a"}),
                (WRITE, SAY | {"action": "ours", "van_user_ids": [40101]}),
                (WRITE, SAY | {"action": "unmerge", "van_user_ids": [40101]}),
                (WRITE, SAY | {"action": "dates", "van_user_ids": [48802], "effective_from": "2026-10-02"})):
            assert (await c.call_tool(tool, args)).is_error
    lines = read_audit(audit_path)
    assert len(lines) == 5 and all(x["error_kind"] == "bad_input" and x["error"] for x in lines)
    text = audit_path.read_text()
    assert not re.search(r"Gonzalez|Kessler|Maya|Dana|dana|ruiz|Priya", text), text
    assert "40101" in text and "Gil Moreno" in text            # which account, and who decided


async def test_a_name_typed_where_it_doesnt_belong_isnt_logged(server_factory, audit_path):
    day, name = {"start_date": "2026-10-15"}, "Dana Ruiz"
    calls = [("program_results", day | {"program": name}), ("program_results", day | {"program": rb.NS, "office": name}),
             ("program_results", {"program": rb.NS, "start_date": name}),
             ("program_results", day | {"program": rb.NS, "group_by": name}),
             (WRITE, SAY | {"action": "ours", "van_user_ids": [48802], "office": name}),
             (WRITE, SAY | {"action": name, "van_user_ids": [48802]}),
             (WRITE, SAY | {"action": "ours", "van_user_ids": [48802], "role": name}),
             (WRITE, SAY | {"action": "dates", "van_user_ids": [48802], "effective_from": name}),
             (WRITE, SAY | {"action": "rule", "prefix": f"{name} who started on Monday with her sister"}),    # a rule error
             (WRITE, SAY | {"action": "account", "office": name})]
    async with Client(server_factory(Config(audit_log=None, writes={WRITE: True}))) as c:
        for tool, args in calls:
            assert (await c.call_tool(tool, args)).is_error, args
    lines, text = read_audit(audit_path), audit_path.read_text()
    assert len(lines) == len(calls) and all(x["status"] == "error" for x in lines)
    assert not re.search("dana|ruiz|kessler|sister", text, re.IGNORECASE), text
    kept = lines[1]["args"]
    assert (kept["start_date"], kept["program"], kept["office"]) == ("2026-10-15", rb.NS, "[redacted, 9 chars]")
    assert lines[1]["error"] == "no office with that name" and lines[8]["error"] == "the rule can't be set as asked"
    assert lines[9]["error"] == "this server doesn't make accounts"


async def test_a_decision_refused_as_its_saved_is_logged_without_the_name(server_factory, audit_path, monkeypatch):
    def changed(*args, **kw):
        raise DecisionError("Dana Ruiz changed since the preview")

    ask = SAY | {"action": "not_ours", "van_user_ids": [48802]}
    async with Client(server_factory(Config(audit_log=None, writes={WRITE: True}))) as c:
        got = (await c.call_tool(WRITE, ask)).structured_content
        monkeypatch.setattr(roster, "apply_decision", changed)
        said = await c.call_tool(WRITE, ask | {"dry_run": False, "confirm_token": got["confirm_token"]})
    assert said.is_error and "Dana Ruiz changed" in said.content[0].text              # the person is told who
    assert read_audit(audit_path)[-1]["error"] == "the decision couldn't be saved as planned"
    assert "Dana" not in audit_path.read_text()


async def test_an_error_is_masked_like_any_result(server_factory):
    async with Client(server_factory()) as c:
        got = await c.call_tool("program_results", {"start_date": "2026-10-15", "program": "call 970-555-0188"})
    assert got.is_error and "no single program matches" in got.content[0].text and "555-0188" not in got.content[0].text


@pytest.mark.parametrize("tool,args,says", [
    ("account_card", {"program": rb.NS, "van_user_id": "970-555-0188"}, "should be a valid integer"),
    ("program_results", {"start_date": "2026-10-15", "group_by": ["dana@example.org"]}, "should be a valid string"),
    ("look up 970-555-0188", {}, "Unknown tool"),
])
async def test_an_error_in_the_frameworks_words_is_masked_too(server_factory, tool, args, says):
    async with Client(server_factory()) as c:
        got = await c.call_tool(tool, args)
    said = got.content[0].text
    assert got.is_error and says in said and "removed]" in said and "555-0188" not in said and "example.org" not in said


async def test_another_programs_office_is_logged_without_what_was_typed(server_factory, audit_path):
    async with Client(server_factory()) as c:
        got = await c.call_tool("program_results", {"start_date": "2026-10-15", "program": "lakel", "office": "Harbor"})
    assert got.is_error and f"Harbor is an office of {rb.NS}, not lakel" in got.content[0].text
    (line,) = read_audit(audit_path)
    assert line["error"] == "that office is another program's" and "lakel" not in audit_path.read_text()


async def test_the_command_writes_no_refusal_to_stderr(tmp_path):
    """With `[audit] path = "stderr"` the log and the framework's own lines come out in the same place."""
    (tmp_path / "c.toml").write_text('[audit]\npath = "stderr"\n')
    params = StdioServerParameters(command=sys.executable, args=["-m", "ngpvan_mcp.cli", "--demo", "--config", "c.toml"],
                                   env={**os.environ, "VAN_API_KEY": ""}, cwd=str(tmp_path))
    day = {"start_date": "2026-10-15", "program": rb.NS}
    with (tmp_path / "err.txt").open("w") as err:
        async with Client(stdio_client(params, errlog=err)) as c:
            assert (await c.call_tool("program_results", day | {"person": "Maria Gonzalez-Smith"})).is_error
            assert (await c.call_tool("program_results", day | {"group_by": ["Maria Gonzalez-Smith"]})).is_error
            assert (await c.call_tool("Maria Gonzalez-Smith", {})).is_error
    said = (tmp_path / "err.txt").read_text()
    assert said.count('"status": "error"') == 3 and "Gonzalez" not in said, said


async def test_a_saved_decision_is_logged_by_its_number(server_factory, audit_path):
    async with Client(server_factory(Config(audit_log=None, writes={WRITE: True}))) as c:
        ask = SAY | {"action": "not_ours", "van_user_ids": [48802]}
        got = (await c.call_tool(WRITE, ask)).structured_content
        saved = (await c.call_tool(WRITE, ask | {"dry_run": False, "confirm_token": got["confirm_token"]})).structured_content
    first, last = read_audit(audit_path)
    assert "saved_decision" not in first and last["saved_decision"] == saved["decision_id"]
    assert last["args"]["reviewer"] == "Gil Moreno" and last["args"]["reason"] == f"[redacted, {len(SAY['reason'])} chars]"


@pytest.fixture
def review(demo_db, programs, audit_path):
    store = Store(demo_db)
    yield Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil Moreno", True)
    store.close()


def test_the_chats_calls_are_logged_like_any_others(review, audit_path):
    p, chat = review.programs[0], review.chat
    sid, s = chat.session(None)
    chat.ask(sid, p, "How did Eastside do yesterday?")
    (card,) = chat.review(sid, p, 48802, "ours", "Eastside")
    chat.confirm(sid, s.items.index(card), True)
    lines = read_audit(audit_path)
    assert [x["tool"] for x in lines] == ["review_chat:program_results", f"review_chat:{WRITE}", f"review_chat:{WRITE}"]
    assert lines[-1]["saved_decision"] and lines[-1]["args"]["reviewer"] == "Gil Moreno"


def test_a_page_decision_says_who_decided(review, audit_path):
    form = {"action": ["not_ours"], "uid": ["48802"], "reason": ["Dana left"]}
    tok = re.search(r'name="token" value="(\w+)"', review.preview(0, review.programs[0], form)).group(1)
    assert review.apply(0, review.programs[0], form | {"token": [tok]})[0]
    (line,) = read_audit(audit_path)
    assert line["args"]["reviewer"] == "Gil Moreno" and line["saved_decision"] and "Dana" not in audit_path.read_text()


def test_the_review_page_can_log_to_stderr_too(monkeypatch, tmp_path):
    from ngpvan_mcp import cli
    from ngpvan_mcp import review as page

    got = {}
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(page, "serve", lambda *a, **k: got.update(audit=a[3]))
    (tmp_path / "c.toml").write_text('[audit]\npath = "stderr"\n')
    assert cli.review_main(["--demo", "--config", "c.toml"]) == 0
    assert got["audit"].stream is not None and not (tmp_path / "stderr").exists()
