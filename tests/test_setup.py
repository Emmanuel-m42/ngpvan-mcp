"""With no roster there is no count: the tools say so and offer the standard setup, the chat leads with that,
and Start over brings a program back to it."""

from __future__ import annotations

import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.store import Store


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
