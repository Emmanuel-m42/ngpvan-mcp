from __future__ import annotations

from mcp import Client

from ngpvan_mcp.config import Config

from .conftest import read_audit


async def test_one_line_per_call_and_no_van_requests(server_factory, audit_path):
    async with Client(server_factory()) as c:
        await c.call_tool("program_results", {"start_date": "2026-10-15", "office": "Eastside"})
        await c.call_tool("data_status", {})
    lines = read_audit(audit_path)
    assert [line["tool"] for line in lines] == ["program_results", "data_status"]
    first = lines[0]
    assert first["status"] == "ok" and first["duration_ms"] >= 0
    assert first["van_requests"] == 0  # answers come from the database, never a live VAN call
    assert first["args"] == {"start_date": "2026-10-15", "end_date": None, "program": None, "office": "Eastside",
                             "group_by": "none", "person": "[none]"}
    assert {"ts", "tool", "args", "status", "duration_ms", "van_requests", "retries"} <= set(first)


async def test_errors_and_denials_are_logged_with_a_kind(server_factory, audit_path):
    async with Client(server_factory()) as c:
        await c.call_tool("program_results", {"start_date": "2026-10-15"})
        await c.call_tool("goal_progress", {"start_date": "next saturday", "office": "Harbor"})
    statuses = [(line["status"], line.get("error_kind")) for line in read_audit(audit_path)]
    assert statuses == [("error", "bad_input"), ("error", "bad_input")]


async def test_denied_write_is_logged(tb, audit_path):
    from ngpvan_mcp import tools as t
    from ngpvan_mcp.audit import AuditLog
    from ngpvan_mcp.server import Guard

    guard = Guard(tb, AuditLog(audit_path))
    try:
        await guard("record_roster_decision", {"program": "Northstar", "action": "ours", "reason": "x",
                                               "reviewer": "y", "van_user_ids": [1], "dry_run": False},
                    t.record_roster_decision)
    except Exception:
        pass
    assert read_audit(audit_path)[0]["status"] == "denied"


async def test_contact_details_in_a_decision_reason_are_masked(server_factory, audit_path):
    cfg = Config(audit_log=None, writes={"record_roster_decision": True})
    async with Client(server_factory(cfg)) as c:
        await c.call_tool("record_roster_decision", {
            "program": "Northstar", "action": "ours", "van_user_ids": [48802], "office": "Eastside",
            "reason": "new hire, reach her at 970-555-0188", "reviewer": "Gil M."})
    text = audit_path.read_text()
    assert "555-0188" not in text
    line = read_audit(audit_path)[0]
    assert line["args"]["van_user_ids"] == [48802] and line["args"]["reviewer"] == "Gil M."


async def test_results_are_not_copied_into_the_log(server_factory, audit_path):
    async with Client(server_factory()) as c:
        await c.call_tool("program_results", {"start_date": "2026-10-12", "end_date": "2026-10-16",
                                              "program": "Northstar", "group_by": "person"})
    text = audit_path.read_text()
    assert "Alex M." not in text and "doors" not in text
