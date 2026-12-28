"""Picking a roster: the rule parts from the data, the roster's precedence, joining accounts by hand, and the
Roster tab over HTTP."""

from __future__ import annotations

import re
import threading

import httpx
import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp import rules as rl
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.evals import engine
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Store

NS_ACCOUNTS = {a["van_user_id"] for a in rb.ACCOUNTS if a["owner"] == rb.NS}


@pytest.fixture
def fresh(programs, audit_path):
    store = Store(demo_store_path("fresh"))
    review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", follow_redirects=False) as c:
        yield c, review, store
    httpd.shutdown()
    httpd.server_close()
    store.close()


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


def test_a_saved_role_that_is_gone_reads_as_an_ordinary_account(programs):
    store = Store(demo_store_path("standard"))
    count = lambda: sum(a.counted for a in r.Counter(store, programs).classify(rb.NS, "2026-09-01", "2026-10-31"))  # noqa: E731
    before = count()
    with store.tx() as db:
        db.execute("UPDATE people SET role = 'data_entry' WHERE person_id = "
                   "(SELECT person_id FROM roster WHERE program = ? AND van_user_id = 40101)", (rb.NS,))
    assert r.Roster(store, rb.NS).person(40101)["role"] == "canvasser" and count() == before
    httpd = make_server(Review(store, programs, Config(audit_log=None), AuditLog(None), "Gil M.", True), port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", timeout=60) as c:
        for path in ("roster", "roster?part=pick", "roster?part=save", "results"):
            page = c.get(f"/p/0/{path}")
            assert page.status_code == 200 and not re.search("data.entry", page.text, re.IGNORECASE), path
    httpd.shutdown()
    httpd.server_close()
    store.close()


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


def _rule(c, token, **extra):
    c.post("/p/0/flow/rule", data={"csrf": token, "prefix": "NSF_", "back": "/p/0/roster?part=pick"} | extra)


def test_same_person_joins_two_or_more_accounts_and_not_the_same_splits_one(fresh):
    c, review, _ = fresh
    token = review.csrf
    _rule(c, token)
    d = review.flow.draft(review.programs[0])
    assert d.selected[40202] != d.selected[40205]              # nothing is joined on its own
    one = c.post("/p/0/flow/join", data={"csrf": token, "join": ["40205"], "back": "/p/0/roster?part=pick"})
    assert one.status_code == 400 and "two or more" in one.text
    done = c.post("/p/0/flow/join", data={"csrf": token, "join": ["40202", "40205", "40206"],
                                          "back": "/p/0/roster?part=pick"})
    assert done.status_code == 303 and "Joined%203%20accounts" in done.headers["location"]
    assert d.selected[40202] == d.selected[40205] == d.selected[40206]
    page = c.get("/p/0/roster?part=pick").text
    assert "same person as" in page and 'form=split name=uid value=40205' in page
    c.post("/p/0/flow/split", data={"csrf": token, "uid": "40205", "back": "/p/0/roster?part=pick"})
    assert d.selected[40205] == 40205 and d.selected[40202] == d.selected[40206] != 40205
    assert 40205 in d.selected                                 # split off, still picked
    c.post("/p/0/flow/split", data={"csrf": token, "uid": str(min(40202, 40206)), "back": "/p/0/roster"})
    assert d.selected[40202] == 40202 and d.selected[40206] == 40206


def test_the_roster_tab_end_to_end(fresh):
    c, review, store = fresh
    page = c.get("/p/0/roster?part=pick").text
    assert "Program prefix" in page and "Suggested: <b>NSF_</b>" in page and "1. Pick" in page
    for gone in ("might be yours", "look like a second account", "id=hint", "Slip ups", "Who are your organizers?",
                 "More ways to pick", "name=maker", "uffix"):
        assert gone not in page, gone
    token = review.csrf
    c.post("/p/0/flow/rule", data={"csrf": token, "prefix": ["", "NSF_"], "back": "/p/0/roster"})   # Use NSF_
    page = c.get("/p/0/roster?part=pick").text
    picked = {int(u) for u in re.findall(r"name=pick value=(\d+) checked", page)}
    assert {40206, 40101} <= picked and 48802 not in picked and "Suggested:" not in page
    # untick one, then change how the prefix is typed: the untick holds
    shown = [str(u) for u in sorted(picked)]
    c.post("/p/0/flow/select", headers={"X-Flow": "1"},
           data={"csrf": token, "op": "set_shown", "shown": shown, "pick": [u for u in shown if u != "40305"]})
    _rule(c, token, prefix="nsf", back="/p/0/roster")
    page = c.get("/p/0/roster?part=pick").text
    assert not re.search(r"name=pick value=40305 checked", page) and "unticked" in page
    # tick Dana by hand, and join Tess's replacement login to her
    c.post("/p/0/flow/select", data={"csrf": token, "op": "add", "uid": "48802", "back": "/p/0/roster"})
    c.post("/p/0/flow/join", data={"csrf": token, "join": ["40202", "40205"], "back": "/p/0/roster"})
    save = c.get("/p/0/roster?part=save").text
    assert "Keep picking accounts that show up later by this rule" in save
    pv = c.post("/p/0/flow/settings", data={"csrf": token, "next": "preview", "rest": "1", "rule": "1",
                                            "new_accounts": "count", "reason": "our roster"}).text
    assert "Not VAN." in pv
    fields = dict(re.findall(r'<input type=hidden name="?(\w+)"? value="([^"]*)">', pv[pv.index('action="/p/0/apply"'):]))
    done = c.post("/p/0/apply", data=fields)
    assert done.status_code == 303 and done.headers["location"].startswith("/p/0/results")
    ro = r.Roster(store, rb.NS)
    ours = ro.ours()
    assert {48802, 40101} <= ours and 40305 not in ours
    assert ro.person(40205)["person_id"] == ro.person(40202)["person_id"]
    assert len({ro.person(u)["person_id"] for u in ours}) == len(ours) - 1     # only the join made one person
    assert all(rb.true_owner(u) == rb.NS for u in ours)
    assert ro.rule == {"prefix": "nsf"}
    assert "doors by" in c.get("/p/0/results").text
    last = store.one("SELECT max(decision_id) AS d FROM decisions")["d"]
    plan = r.plan_decision(store, review.programs[0], "undo", decision_id=last)
    r.apply_decision(store, plan, "undo the test", "Gil M.", via="mcp")
    assert not r.Roster(store, rb.NS).ours()                      # one undo puts it all back
