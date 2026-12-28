"""Picking a roster: the rule parts from the data, the roster's precedence, joining accounts by hand, and the
Roster tab over HTTP."""

from __future__ import annotations

import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp import rules as rl
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.evals import engine
from ngpvan_mcp.store import Store

NS_ACCOUNTS = {a["van_user_id"] for a in rb.ACCOUNTS if a["owner"] == rb.NS}


def test_list_names_lose_their_days_and_numbers():
    assert rl.list_pattern("Northside turf 3") == "Northside turf #"
    assert rl.list_pattern("Lakeline Oct 5") == "Lakeline #"


def test_a_prefix_matches_any_case_with_or_without_its_separator():
    for prefix in ("NSF_", "nsf_", "NSF", " nsf "):
        assert rl.prefix_matches(prefix, "NSF_Gil Moreno") and rl.prefix_matches(prefix, "nsf gil")
        assert rl.prefix_matches(prefix, "NSF-Gil") and not rl.prefix_matches(prefix, "NSFX Lee")
        assert not rl.prefix_matches(prefix, "Gil NSF_Moreno")
    assert rl.normalize({"prefix": " NSF_ "}) == {"prefix": "NSF_"}
    old = {"maker": [40100], "name": {"prefix": ["NSF_"], "contains": ["(RCF)"]}, "team": [3101], "combine": "any"}
    assert rl.normalize(old) == {"prefix": "NSF_"}             # a rule saved before: its prefix alone
    assert not rl.is_set(rl.normalize({"maker": [40100]}))     # organizers only: no rule now
    with pytest.raises(rl.RuleError):
        rl.normalize({"prefix": "__"})


def test_the_prefixes_found_and_the_suggestion(programs):
    store = Store(demo_store_path("fresh"))
    found = rl.prefixes_found(store, rb.COMMITTEE_ID, programs[0].door_contact_types)
    assert {"NSF_", "LLC_", "CRS_"} <= {x["prefix"] for x in found}
    assert found == sorted(found, key=lambda x: (-x["accounts"], -x["doors"], x["prefix"]))
    assert rl.suggest(store, rb.COMMITTEE_ID, programs[0].door_contact_types, ("NSF_",)) == "NSF_"   # configured
    assert rl.suggest(store, rb.COMMITTEE_ID, programs[0].door_contact_types) == found[0]["prefix"]  # most common


def test_the_prefix_picks_the_prefixed_and_everyone_else_waits_for_a_person(programs):
    """Every Northstar canvasser carries the prefix but Dana and Jamie, who are left for a person."""
    store = Store(demo_store_path("fresh"))
    picked = set(rl.match(store, rl.normalize(rb.NS_RULE), rb.COMMITTEE_ID))
    assert picked and all(rb.true_owner(u) == rb.NS for u in picked)
    assert {40206, 40101, 40205, 40210} <= picked and not {48801, 48802} & picked
    knocked = {u for u in NS_ACCOUNTS if store.one("SELECT 1 AS x FROM contacts WHERE canvassed_by = ? AND "
                                                   "created_by = canvassed_by AND input_type_id = 14", u)}
    assert knocked - picked == {48801, 48802}


def test_the_engine_scores_the_rule_against_the_labels():
    q = engine.rule_quality()
    assert q["rule"] == "program prefix NSF_" and q["precision"] == 1.0 and q["picked_not_northstar"] == []
    assert q["missed"] == [48801, 48802]                       # Dana and Jamie have no prefix
    assert (q["accounts_picked"], q["recall"], q["door_recall"]) == (16, 0.889, 0.94)


def test_precedence_decided_beats_rule_and_two_rules_count_for_neither(programs):
    store = Store(demo_store_path("rule"))   # Northstar: NSF_; Lakeline: LLC_
    ns = r.Roster(store, rb.NS)
    assert ns.claim(40101) == "rule" and ns.person(40101)["by_rule"]
    assert ns.claim(48802) is None                             # Dana has no prefix
    assert ns.is_new(40206) and not ns.is_new(40101)           # Nia first knocked after the rule was saved
    ll = r.Roster(store, rb.LL)
    assert ll.claim(60101) == "rule" and 60101 in ns.elsewhere
    plan = r.plan_decision(store, programs[0], "not_ours", [40101])
    r.apply_decision(store, plan, "test", "Gil M.", via="mcp")
    assert r.Roster(store, rb.NS).claim(40101) is None and r.Roster(store, rb.NS).status(40101) == "not_ours"
    held = r.Roster(store, rb.NS, rule=rb.NS_RULE, new_accounts="hold")
    assert held.claim(40206) == "held_new" and held.claim(40102) == "rule"
