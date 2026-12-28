"""With no roster there is no count: the tools say so and offer the standard setup, the chat leads with that,
and Start over brings a program back to it."""

from __future__ import annotations

import anyio
import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp import tools as t
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox

DAY = "2026-10-15"


def _tb(state: str, programs, writes: bool = False) -> Toolbox:
    cfg = Config(audit_log=None, writes={"record_roster_decision": writes}, names="initial")
    return Toolbox(store=Store(demo_store_path(state), read_only=not writes), programs=programs, config=cfg)


def test_with_no_roster_the_results_tools_give_the_state_and_no_count(programs):
    tb = _tb("fresh", programs)

    async def run():
        return (await t.program_results(tb, DAY, office="Eastside"),
                await t.goal_progress(tb, DAY, office="Eastside"),
                await t.canvasser_pace(tb, "2026-10-12", DAY, program=rb.NS))

    for res in anyio.run(run):
        assert "counted" not in res and "totals" not in res and "behind_pace" not in res
        state = res["roster_not_set_up"]
        assert state["say_first"].startswith("Northstar Field's roster isn't set up yet")
        offer = state["standard_setup"]
        assert offer["prefix"] == "NSF_" and offer["accounts_it_picks"] == 20 and "organizers" not in offer
        assert "Your accounts look like they use the prefix NSF_. Want me to pick those?" in state["next_step"]
        assert "lists" not in state["next_step"]


def test_a_say_first_line_only_when_unreviewed_doors_change_the_picture(programs):
    async def first(state: str):
        return (await t.program_results(_tb(state, programs), DAY, office="Eastside")).get("say_first")

    assert "not reviewed yet" in anyio.run(first, "initial")    # imported roster, new hires waiting
    assert anyio.run(first, "curated") is None                         # after a review pass
    assert anyio.run(first, "standard") is None                        # the accounts were made in the system


def test_setting_up_by_rule_saves_people_with_offices_and_counts(programs):
    tb = _tb("fresh", programs, writes=True)

    async def run():
        offer = (await t.program_results(tb, DAY, office="Eastside"))["roster_not_set_up"]["standard_setup"]
        args = {"prefix": offer["prefix"]}
        dry = await t.record_roster_decision(tb, rb.NS, "rule", "standard setup", "Gil M.", **args)
        assert r.Roster(tb.store, rb.NS).rule is None                  # the dry run saved nothing
        await t.record_roster_decision(tb, rb.NS, "rule", "standard setup", "Gil M.", **args, dry_run=False,
                                       confirm_token=dry["confirm_token"])
        return dry, await t.program_results(tb, DAY, office="Eastside")

    dry, after = anyio.run(run)
    assert "20 people on 20 accounts" in dry["would_change"][0] and "NSF_" in dry["would_change"][1]
    assert after["counted"]["doors"] > 0 and "roster_not_set_up" not in after
    ros = r.Roster(tb.store, rb.NS)
    assert ros.rule is not None and all(rb.true_owner(u) == rb.NS for u in ros.ours())
    assert {p["office"] for p in ros.people.values()} == {"Northside", "Eastside", "Harbor"}
    prefix = r.Roster(Store(demo_store_path("prefix"), read_only=True), rb.NS)
    assert ros.ours() == prefix.ours()                                  # the demo state made the same way


def test_a_rule_needs_the_program_prefix(programs):
    tb = _tb("fresh", programs, writes=True)
    with pytest.raises(t.ToolInputError, match="needs the program prefix"):
        anyio.run(lambda: t.record_roster_decision(tb, rb.NS, "rule", "x", "Gil M."))
    with pytest.raises(t.ToolInputError, match="letter or digit"):
        anyio.run(lambda: t.record_roster_decision(tb, rb.NS, "rule", "x", "Gil M.", prefix="__"))


def test_start_over_is_one_decision_and_one_undo(programs):
    store = Store(demo_store_path("prefix"))
    p = programs[0]
    before = r.Roster(store, rb.NS).ours()
    plan = r.plan_reset(store, p)
    assert plan["would_change"][0].startswith("Start over: Northstar Field's roster is cleared")
    did = r.apply_decision(store, plan, "start over", "Gil M.", via="review_page")
    ro = r.Roster(store, rb.NS)
    assert not ro.ours() and ro.rule is None and not ro.rows
    assert r.Roster(store, rb.LL).ours()                                # another program's roster is untouched
    with pytest.raises(r.DecisionError, match="already empty"):
        r.plan_reset(store, p)
    r.apply_decision(store, r.plan_decision(store, p, "undo", decision_id=did), "undo", "Gil M.", via="review_page")
    assert r.Roster(store, rb.NS).ours() == before
