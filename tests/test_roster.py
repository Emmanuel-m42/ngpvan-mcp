"""The counting rule and roster decisions, checked against the fixture's labels (evals/truth.py)."""

from __future__ import annotations

import json

import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.store import Store

ALL = ("2026-09-01", "2026-10-31")


def _ns(programs):
    return next(p for p in programs if p.name == rb.NS)


@pytest.mark.parametrize("state", ["initial", "curated"])
@pytest.mark.parametrize("program", [rb.NS, rb.LL])
def test_counted_doors_are_exactly_the_confirmed_roster(state, program, demo_db, curated_db, programs):
    s = Store(curated_db if state == "curated" else demo_db, read_only=True)
    counted = {a.row["contact_id"] for a in r.Counter(s, programs).classify(program, *ALL) if a.counted}
    expected = {x["ContactsContactID"] for x in tr.counted(state, start=ALL[0], end=ALL[1], program=program)}
    assert counted == expected and counted


def test_nothing_counts_before_a_person_confirms_it(store, programs):
    """True Northstar canvassers the import didn't cover are unreviewed, so none of their doors count."""
    out = r.Counter(store, programs).classify(rb.NS, *ALL)
    waiting = {uid for uid in (48801, 48802, 40206, 40205, 40306)}
    mine = [a for a in out if a.row["canvassed_by"] in waiting and a.door]
    assert mine and {a.bucket for a in mine} == {"unreviewed"}


def test_a_row_is_counted_by_at_most_one_program(curated_db, programs):
    s = Store(curated_db, read_only=True)
    c = r.Counter(s, programs)
    ns = {a.row["contact_id"] for a in c.classify(rb.NS, *ALL) if a.counted}
    ll = {a.row["contact_id"] for a in c.classify(rb.LL, *ALL) if a.counted}
    assert ns and ll and not ns & ll


def test_buckets_for_the_field_breaks(curated_db, programs):
    s = Store(curated_db, read_only=True)
    out = r.Counter(s, programs).classify(rb.NS, *ALL)
    by = {}
    for a in out:
        by.setdefault(a.row["canvassed_by"], set()).add(a.bucket)
    assert by[60101] == {"other_program"}                 # Lakeline's roster
    assert by[71412] == {"not_ours"}                      # a client login, marked not ours
    assert by[62002] == {"not_on_roster"}                 # Crestline: somebody else's, never asked about
    assert by[48801] == {"unreviewed"}                    # Jamie walks with Northside: a person is asked
    assert "retracted" in by[40203]                       # the rolled back commit
    assert {a.bucket for a in out if a.row["canvass_date"] == "2026-10-10" and a.office == "Harbor"} == {
        "excluded_training_day"}
    late = [a for a in out if a.row["canvassed_by"] == 40302 and a.row["canvass_date"] == "2026-10-07"]
    assert late and all(a.counted and a.row["created_date"] == "2026-10-09" for a in late)  # knock date, not sync


def test_dates_limit_when_an_account_counts(demo_db, programs):
    s = Store(demo_db)
    ns = _ns(programs)
    plan = r.plan_decision(s, ns, "dates", [40101], effective_to="2026-10-09")
    r.apply_decision(s, plan, "moved to another office", "June O.", via="test")
    out = r.Counter(s, programs).classify(rb.NS, "2026-10-08", "2026-10-12")
    maya = {a.row["canvass_date"]: a.bucket for a in out if a.row["canvassed_by"] == 40101}
    assert maya["2026-10-09"] == "roster" and maya["2026-10-12"] == "outside_dates"


def test_shared_list_exclusion(demo_db, programs):
    s = Store(demo_db)
    day = "2026-10-13"
    voters = [x["van_id"] for x in s.rows("SELECT van_id FROM contacts WHERE canvass_date = ? AND canvassed_by = 40201",
                                          day)]
    s.add_exclusion({"program": rb.NS, "kind": "shared_list", "date": day, "date_to": day, "van_ids": voters,
                     "reason": "list shared with another group"})
    out = r.Counter(s, programs).classify(rb.NS, day, day)
    excluded = [a for a in out if a.bucket == "excluded_shared_list"]
    assert excluded and all(a.row["van_id"] in set(voters) for a in excluded)


# -- decisions ---------------------------------------------------------------


def test_a_plan_writes_nothing(demo_db, programs):
    s = Store(demo_db)
    before = s.one("SELECT count(*) AS n FROM roster")["n"], s.one("SELECT count(*) AS n FROM decisions")["n"]
    plan = r.plan_decision(s, _ns(programs), "ours", [48802], office="Eastside")
    assert plan["would_change"] == ["VAN user 48802 (dana ruiz) becomes ours as a new person, Dana Ruiz, in Eastside "
                                    "(canvasser). Its 373 doors so far count for Eastside."]
    assert (s.one("SELECT count(*) AS n FROM roster")["n"], s.one("SELECT count(*) AS n FROM decisions")["n"]) == before


def test_merge_counts_a_second_account_for_the_person_and_undo_puts_it_back(demo_db, programs):
    s = Store(demo_db)
    ns = _ns(programs)
    week = ("2026-10-13", "2026-10-16")

    def tess_doors() -> int:
        return sum(1 for a in r.Counter(s, programs).classify(rb.NS, *week)
                   if a.counted and a.person["first_name"] == "Tess")

    assert tess_doors() == 0
    plan = r.plan_decision(s, ns, "merge", [40205], into_van_user_id=40202)
    did = r.apply_decision(s, plan, "a replacement after a lost password", "Dee W.", via="test")
    assert tess_doors() == sum(1 for x in tr._rows() if x["CanvassedBy"] == 40205 and x["_kind"] == "door")
    row = s.one("SELECT * FROM decisions WHERE decision_id = ?", did)
    assert row["reviewer"] == "Dee W." and json.loads(row["accounts"]) == [40205]
    undo = r.plan_decision(s, ns, "undo")
    assert "Undo decision" in undo["would_change"][0]
    r.apply_decision(s, undo, "merged the wrong account", "Dee W.", via="test")
    assert tess_doors() == 0
    assert s.one("SELECT undone_by FROM decisions WHERE decision_id = ?", did)["undone_by"] is not None


def test_moving_a_persons_only_account_retires_that_person(demo_db, programs):
    s = Store(demo_db)
    ns = _ns(programs)
    r.apply_decision(s, r.plan_decision(s, ns, "ours", [48802], office="Eastside"), "new hire", "Gil M.", via="test")
    dana = s.one("SELECT person_id FROM roster WHERE van_user_id = 48802")["person_id"]
    plan = r.plan_decision(s, ns, "merge", [48802], into_van_user_id=40201)
    assert any("comes off the roster" in w for w in plan["would_change"])
    r.apply_decision(s, plan, "test", "Gil M.", via="test")
    assert s.one("SELECT active FROM people WHERE person_id = ?", dana)["active"] == 0
    r.apply_decision(s, r.plan_decision(s, ns, "undo"), "back", "Gil M.", via="test")
    assert s.one("SELECT active FROM people WHERE person_id = ?", dana)["active"] == 1
    assert s.one("SELECT person_id FROM roster WHERE van_user_id = 48802")["person_id"] == dana


def test_unmerge_makes_the_account_its_own_person(curated_db, programs):
    s = Store(curated_db)
    ns = _ns(programs)
    tess = s.one("SELECT person_id FROM roster WHERE van_user_id = 40202")["person_id"]
    assert s.one("SELECT person_id FROM roster WHERE van_user_id = 40205")["person_id"] == tess
    r.apply_decision(s, r.plan_decision(s, ns, "unmerge", [40205]), "two different people after all", "Gil M.",
                     via="test")
    new = s.one("SELECT * FROM roster WHERE van_user_id = 40205")
    assert new["status"] == "ours" and new["person_id"] != tess
    assert s.one("SELECT first_name FROM people WHERE person_id = ?", new["person_id"])["first_name"] == "Tess"


def test_not_ours_takes_an_account_out_of_the_count(demo_db, programs):
    s = Store(demo_db)
    before = sum(1 for a in r.Counter(s, programs).classify(rb.NS, "2026-10-12", "2026-10-12") if a.counted)
    r.apply_decision(s, r.plan_decision(s, _ns(programs), "not_ours", [40201]), "test login", "Gil M.", via="test")
    after = [a for a in r.Counter(s, programs).classify(rb.NS, "2026-10-12", "2026-10-12")]
    assert sum(1 for a in after if a.counted) < before
    assert {a.bucket for a in after if a.row["canvassed_by"] == 40201} == {"not_ours"}


def test_undo_refuses_when_a_later_decision_touched_the_same_account(demo_db, programs):
    s = Store(demo_db)
    ns = _ns(programs)
    first = r.apply_decision(s, r.plan_decision(s, ns, "maybe", [48802]), "unsure", "Gil M.", via="test")
    r.apply_decision(s, r.plan_decision(s, ns, "ours", [48802], office="Eastside"), "confirmed", "Gil M.", via="test")
    with pytest.raises(r.DecisionError, match="undo it first"):
        r.plan_decision(s, ns, "undo", decision_id=first)


def _doors(s, programs, uid) -> int:
    return sum(1 for a in r.Counter(s, programs).classify(rb.NS, *ALL) if a.counted and a.row["canvassed_by"] == uid)


def test_undo_refuses_while_another_account_is_merged_into_the_person_it_made(demo_db, programs):
    s = Store(demo_db)
    ns = _ns(programs)

    def do(action, uids, **kw) -> int:
        return r.apply_decision(s, r.plan_decision(s, ns, action, uids, **kw), "test", "Gil M.", via="test")

    added = do("ours", [48802], office="Eastside")
    merged = do("merge", [48801], into_van_user_id=48802)
    doors = _doors(s, programs, 48801)
    assert doors > 0
    with pytest.raises(r.DecisionError, match=rf"^Jamie \w+ was merged into Dana Ruiz after this\. Undo that merge first "
                                              rf"\(decision {merged}\), then undo this$"):
        r.plan_decision(s, ns, "undo", decision_id=added)
    assert _doors(s, programs, 48801) == doors
    do("undo", None, decision_id=merged)                      # in that order both go back
    do("undo", None, decision_id=added)
    assert r.Roster(s, rb.NS).status(48801) is None and r.Roster(s, rb.NS).status(48802) is None


def test_undo_refuses_when_the_person_an_account_goes_back_to_has_come_off_the_roster(demo_db, programs):
    s = Store(demo_db)
    ns = _ns(programs)

    def do(action, uids, **kw) -> int:
        return r.apply_decision(s, r.plan_decision(s, ns, action, uids, **kw), "test", "Gil M.", via="test")

    do("ours", [48802], office="Eastside")
    do("merge", [48801], into_van_user_id=48802)
    doors = _doors(s, programs, 48801)
    split = do("not_ours", [48801])                           # Dana keeps an account, so Dana stays
    gone = do("not_ours", [48802])                            # now Dana has none
    with pytest.raises(r.DecisionError, match=rf"^Dana Ruiz came off the roster after this\. Undo that first "
                                              rf"\(decision {gone}\), then undo this$"):
        r.plan_decision(s, ns, "undo", decision_id=split)
    do("undo", None, decision_id=gone)
    do("undo", None, decision_id=split)
    assert _doors(s, programs, 48801) == doors > 0


def test_the_roster_import_is_a_logged_decision_that_can_be_undone(demo_db, programs):
    s = Store(demo_db)
    imports = s.rows("SELECT * FROM decisions WHERE action = 'import' ORDER BY decision_id")
    assert [d["program"] for d in imports] == [rb.NS, rb.LL]
    r.apply_decision(s, r.plan_decision(s, next(p for p in programs if p.name == rb.LL), "undo"), "wrong file",
                     "Rae H.", via="test")
    assert s.rows("SELECT * FROM roster WHERE program = ?", rb.LL) == []
    assert not [a for a in r.Counter(s, programs).classify(rb.LL, *ALL) if a.counted]


@pytest.mark.parametrize("action,kw,match", [
    ("ours", {"van_user_ids": [40101], "office": "Northside"}, "already ours"),
    ("merge", {"van_user_ids": [48802]}, "merge needs"),
    ("merge", {"van_user_ids": [48802], "into_van_user_id": 48801}, "isn't ours"),
    ("unmerge", {"van_user_ids": [40101]}, "only account"),
    ("ours", {"van_user_ids": [99999], "office": "Eastside"}, "isn't in this committee"),
    ("ours", {"van_user_ids": [48802], "office": "Westside"}, "isn't an office"),
    ("bogus", {"van_user_ids": [48802]}, "action must be"),
])
def test_bad_decisions_say_why(store, programs, action, kw, match):
    with pytest.raises(r.DecisionError, match=match):
        r.plan_decision(store, _ns(programs), action, **kw)


def test_apply_needs_a_reviewer_and_reason(demo_db, programs):
    s = Store(demo_db)
    plan = r.plan_decision(s, _ns(programs), "maybe", [48802])
    with pytest.raises(r.DecisionError, match="reviewer and a reason"):
        r.apply_decision(s, plan, " ", "Gil M.", via="test")


def test_coverage_counts_match_the_labels(store, ctb, programs):
    ns = _ns(programs)
    assert r.coverage(store, ns)["not_yet_reviewed"] == tr.unreviewed("initial")
    assert r.coverage(ctb.store, ns)["not_yet_reviewed"] == tr.unreviewed("curated")
    assert r.coverage(store, ns)["people_with_no_account_yet"] == ["Rosa Fenwick"]


def test_a_confirm_token_always_comes_through_the_privacy_scrub_whole():
    from ngpvan_mcp.privacy import scrub

    plan = {"ops": [], "program": rb.NS}
    made = {r.token(str(i).encode(), plan, "x", "y") for i in range(5000)}      # 1 in 70 hex tokens looked like a phone number
    assert len(made) == 5000 and all(scrub(x) == x and x.isalpha() for x in made)
