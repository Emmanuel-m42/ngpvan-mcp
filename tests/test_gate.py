"""The one write: a roster decision in the local database. Off by default, dry run first, token bound."""

from __future__ import annotations

import pytest
from mcp import Client

from ngpvan_mcp import tools as t
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox

ON = Config(audit_log=None, writes={"record_roster_decision": True})


@pytest.fixture
def wtb(demo_db, programs) -> Toolbox:
    return Toolbox(store=Store(demo_db), programs=programs, config=ON)


OURS = {"program": rb.NS, "action": "ours", "van_user_ids": [48802], "office": "Eastside",
        "reason": "Organizer confirmed the account is a new Eastside hire", "reviewer": "Gil M."}


async def test_not_listed_by_default(server_factory):
    async with Client(server_factory()) as c:
        names = {tool.name for tool in (await c.list_tools()).tools}
    assert "record_roster_decision" not in names


async def test_refused_when_called_with_writes_off(tb):
    with pytest.raises(t.WriteDisabledError):
        await t.record_roster_decision(tb, **OURS)


def test_server_store_is_read_only_when_writes_are_off(store):
    import sqlite3

    with pytest.raises(sqlite3.OperationalError):
        store.db.execute("DELETE FROM roster")


async def test_dry_run_then_apply_changes_the_count(wtb):
    before = await t.program_results(wtb, "2026-10-12", "2026-10-16", office="Eastside")
    dry = await t.record_roster_decision(wtb, **OURS)
    assert dry["dry_run"] and "becomes ours" in dry["would_change"][0]
    assert (await t.program_results(wtb, "2026-10-12", "2026-10-16", office="Eastside"))["counted"] == before["counted"]
    done = await t.record_roster_decision(wtb, **OURS, dry_run=False, confirm_token=dry["confirm_token"])
    assert done["applied"]
    after = await t.program_results(wtb, "2026-10-12", "2026-10-16", office="Eastside")
    dana = sum(1 for a in wtb.counter().classify(rb.NS, "2026-10-12", "2026-10-16")
               if a.row["canvassed_by"] == 48802 and a.counted)
    assert dana and after["counted"]["doors"] == before["counted"]["doors"] + dana
    assert after["roster_review"]["not_yet_reviewed"] == before["roster_review"]["not_yet_reviewed"] - 1
    row = wtb.store.one("SELECT * FROM decisions WHERE decision_id = ?", done["decision_id"])
    assert row["reviewer"] == "Gil M." and row["reason"].startswith("Organizer") and row["via"] == "mcp"


async def test_token_is_tied_to_the_exact_decision(wtb):
    dry = await t.record_roster_decision(wtb, **OURS)
    with pytest.raises(t.ToolInputError, match="dry_run=true first"):
        await t.record_roster_decision(wtb, **(OURS | {"office": "Harbor"}), dry_run=False,
                                       confirm_token=dry["confirm_token"])
    with pytest.raises(t.ToolInputError):
        await t.record_roster_decision(wtb, **OURS, dry_run=False)


async def test_dates_and_undo(wtb):
    async def maya():
        r = await t.program_results(wtb, "2026-10-05", "2026-10-16", program=rb.NS, group_by="person")
        return next(g["doors"] for g in r["groups"] if g["person"] == "Maya K.")

    start = await maya()
    end = {"program": rb.NS, "action": "dates", "van_user_ids": [40101], "effective_to": "2026-10-12",
           "reason": "moved offices", "reviewer": "Dee W."}
    dry = await t.record_roster_decision(wtb, **end)
    await t.record_roster_decision(wtb, **end, dry_run=False, confirm_token=dry["confirm_token"])
    assert await maya() < start
    undo = {"program": rb.NS, "action": "undo", "reason": "ended by mistake", "reviewer": "Dee W."}
    dry = await t.record_roster_decision(wtb, **undo)
    assert "Undo decision" in dry["would_change"][0] and "days it counts" in dry["would_change"][0]
    await t.record_roster_decision(wtb, **undo, dry_run=False, confirm_token=dry["confirm_token"])
    assert await maya() == start


async def test_every_decision_needs_a_reviewer_and_reason(wtb):
    with pytest.raises(t.ToolInputError, match="reviewer and a reason"):
        await t.record_roster_decision(wtb, **(OURS | {"reason": " "}))


async def test_cannot_confirm_an_account_twice(wtb):
    with pytest.raises(t.ToolInputError, match="already ours"):
        await t.record_roster_decision(wtb, **(OURS | {"van_user_ids": [40101]}))


async def test_listed_and_works_through_the_server_when_on(server_factory):
    async with Client(server_factory(ON)) as c:
        names = {tool.name for tool in (await c.list_tools()).tools}
        dry = await c.call_tool("record_roster_decision", OURS)
    assert "record_roster_decision" in names
    assert dry.structured_content["dry_run"] is True
