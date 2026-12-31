"""The counting layer by itself: which doors are a program's and which office each is for, by `roster.Counter`, with the
fixture's labels (evals/truth.py) as the answer key."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from collections import Counter as Tally
from dataclasses import replace

import pytest

from ngpvan_mcp import precincts as pc
from ngpvan_mcp import roster as r
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import apply_rule, demo_store_path
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.facts import plan_setup
from ngpvan_mcp.programs import ProgramConfigError, load_programs
from ngpvan_mcp.store import Store

ALL, DAY = ("2026-09-01", "2026-10-31"), ("2026-10-15", "2026-10-15")
THEO, WREN, MAYA = 40307, 40308, 40101


@pytest.fixture
def standard():
    s = Store(demo_store_path("standard"))
    yield s
    s.close()


@pytest.fixture
def ruled():
    s = Store(demo_store_path("rule"))           # Northstar's prefix NSF_ and Lakeline's LLC_ are saved, nothing else
    yield s
    s.close()


def _classify(store, programs, program=rb.NS, days=ALL):
    return r.Counter(store, programs).classify(program, *days)


# -- which office a door is for ----------------------------------------------------


@pytest.mark.parametrize("state", ["standard", "initial", "curated"])
@pytest.mark.parametrize("program", [rb.NS, rb.LL])
def test_every_door_counts_for_the_office_the_labels_say(state, program, programs):
    store = Store(demo_store_path(state), read_only=True)
    ok = tr.confirmed(state, program)
    want = {x["ContactsContactID"]: tr.place(x, ok[x["CanvassedBy"]], program)
            for x in tr.ours(state, start=ALL[0], end=ALL[1], program=program)}
    out = _classify(store, programs, program)
    assert {a.row["contact_id"]: a.office for a in out if a.counted} == {i: o for i, o in want.items() if o != tr.OUT}
    assert {a.row["contact_id"] for a in out if a.bucket == pc.OUT_BUCKET} == {i for i, o in want.items() if o == tr.OUT}
    store.close()


@pytest.mark.parametrize("program", [rb.NS, rb.LL])
def test_every_contact_row_gets_one_bucket_and_none_is_dropped(standard, program, programs):
    out = _classify(standard, programs, program)
    rows = [x["contact_id"] for x in standard.rows(
        "SELECT contact_id FROM contacts WHERE canvass_date BETWEEN ? AND ? ORDER BY contact_id", *ALL)]
    assert rows and [a.row["contact_id"] for a in out] == rows
    kinds = (r.COUNTED, r.NOT_COUNTED, r.LEFT_OUT, r.OUTSIDE)
    assert all(sum(a.bucket in k for k in kinds) == 1 for a in out)


def test_doors_on_no_offices_list_are_in_no_count_and_kept_apart(standard, programs):
    theirs = [a for a in _classify(standard, programs, days=DAY) if a.row["canvassed_by"] in (THEO, WREN) and a.door]
    assert {a.row["canvassed_by"] for a in theirs} == {THEO, WREN}
    assert {(a.bucket, a.placement, a.counted, a.office, a.account_office) for a in theirs} == {
        (pc.OUT_BUCKET, pc.OUT, False, None, "Harbor")}


def test_a_door_with_no_precinct_in_van_stays_with_the_accounts_office(standard, programs):
    none = [a for a in _classify(standard, programs) if a.counted and rb.precinct_name(a.row["van_id"]) is None]
    assert none and all(a.placement == pc.UNPLACED and a.precinct is None and a.office == a.account_office for a in none)


def test_a_program_with_no_precinct_lists_counts_by_the_accounts_office(standard, programs):
    for name, given in ((rb.LL, programs), (rb.NS, [replace(p, precincts={}) for p in programs])):
        out = [a for a in _classify(standard, given, name) if a.counted or a.bucket == pc.OUT_BUCKET]
        assert out and all(a.counted and a.placement is None and a.office == a.account_office for a in out)


# -- a precinct that hasn't been looked up yet ---------------------------------------


def test_a_precinct_not_looked_up_yet_isnt_taken_for_none_in_van(standard, programs):
    before = {a.row["contact_id"]: a for a in _classify(standard, programs, days=DAY)}
    theos = {a.row["van_id"] for a in before.values() if a.row["canvassed_by"] == THEO}
    known = standard.precincts()
    with standard.tx() as db:
        db.executemany("DELETE FROM voter_precincts WHERE van_id = ?", [(v,) for v in theos])

    out = _classify(standard, programs, days=DAY)
    waiting = [a for a in out if a.placement == pc.NOT_LOOKED_UP]
    assert {a.row["van_id"] for a in waiting if a.row["canvassed_by"] == THEO} == theos
    assert all(a.counted and a.precinct is None and a.office == a.account_office for a in waiting)      # for now
    gone = {a.row["contact_id"] for a in waiting}
    assert [a.placement for a in out if a.row["contact_id"] not in gone] == [
        a.placement for i, a in before.items() if i not in gone]          # VAN has none for these: still unplaced

    said = pc.summary(standard, programs[0], out, None, lambda x: "someone")
    assert said[pc.NOT_LOOKED_UP] == len(waiting) and said["unplaced"] == sum(
        a.counted and a.placement == pc.UNPLACED for a in out)
    assert said["in_words"].endswith(f" {len(waiting)} doors count for the account's office for now: the voter's precinct "
                                     "hasn't been looked up yet, so a later pull may change that.")

    standard.set_precincts([(v, known[v]) for v in theos], "2026-10-16T12:00:00Z")                       # the later pull
    after = _classify(standard, programs, days=DAY)
    assert [(a.bucket, a.office, a.placement) for a in after] == [(a.bucket, a.office, a.placement) for a in before.values()]
    assert pc.NOT_LOOKED_UP not in pc.summary(standard, programs[0], after, None, lambda x: "someone")


def test_adding_someone_says_which_of_their_doors_are_waiting_for_a_precinct(standard, programs):
    voters = [x["van_id"] for x in standard.rows("SELECT DISTINCT van_id FROM contacts WHERE canvassed_by = 48802 LIMIT 30")]
    with standard.tx() as db:
        db.executemany("DELETE FROM voter_precincts WHERE van_id = ?", [(v,) for v in voters])
    by = r.doors_by_place(standard, programs[0], 48802, "Eastside")
    k = by[pc.NOT_LOOKED_UP]
    assert k >= 30 and by["Eastside"] == 373 - k
    (words,) = r.plan_decision(standard, programs[0], "ours", [48802], office="Eastside")["would_change"]
    assert words.endswith(f"Its {373 - k} doors so far count for Eastside. {pc.waiting_words(k)}")
    assert pc.waiting_words(1).startswith("1 door counts for the account's office for now")


# -- a prefix two programs both match ------------------------------------------------


def test_an_account_two_prefixes_match_counts_for_neither_until_a_person_decides(ruled, programs):
    apply_rule(ruled, programs, rb.LL, {"prefix": "NSF_Maya"})             # Lakeline's now matches Northstar's Maya too
    counter = r.Counter(ruled, programs)
    for name in (rb.NS, rb.LL):
        assert r.Roster(ruled, name).claim(MAYA) == "contested"
        assert {a.bucket for a in counter.classify(name, *ALL) if a.row["canvassed_by"] == MAYA and a.door} == {"contested"}
    assert any(a.counted for a in counter.classify(rb.NS, *ALL))           # the accounts only one matches still count

    plan = r.plan_decision(ruled, programs[0], "ours", [MAYA], office="Northside")
    r.apply_decision(ruled, plan, "Maya is with Northstar", "Gil M.", via="test")
    maya = {name: {a.bucket for a in r.Counter(ruled, programs).classify(name, *ALL) if a.row["canvassed_by"] == MAYA
                   and a.door} for name in (rb.NS, rb.LL)}
    assert maya == {rb.NS: {"roster"}, rb.LL: {"other_program"}}


# -- a plan writes nothing -------------------------------------------------------------


def _everything(store) -> list[str]:
    db = sqlite3.connect(store.path)
    try:
        return list(db.iterdump())
    finally:
        db.close()


def test_no_plan_writes_anything(ruled, programs):
    store, ns = ruled, programs[0]
    plan = r.plan_decision(store, ns, "ours", [48802], office="Eastside")
    r.apply_decision(store, plan, "walks with Eastside", "Gil M.", via="test")             # so there is one to undo
    before = _everything(store)
    plans = {
        "rule": r.plan_rule(store, ns, rb.NS_RULE),
        "no rule": r.plan_rule(store, ns, None),
        "roster": r.plan_roster(store, ns, {MAYA: MAYA, 40102: 40102}, offices={MAYA: "Northside"}, rule=rb.NS_RULE),
        "setup": plan_setup(store, ns, programs, rb.NS_RULE),
        "reset": r.plan_reset(store, ns),
        "undo": r.plan_decision(store, ns, "undo"),
        "not ours": r.plan_decision(store, ns, "not_ours", [48802]),
        "merge": r.plan_decision(store, ns, "merge", [48802], into_van_user_id=MAYA),
        "dates": r.plan_decision(store, ns, "dates", [48802], effective_to="2026-10-09"),
    }
    assert all(p["would_change"] for p in plans.values()) and _everything(store) == before
    r.apply_decision(store, plans["reset"], "start over", "Gil M.", via="test")            # the check sees a real change
    assert _everything(store) != before


# -- where the precinct lists come from -------------------------------------------------


def _load(folder=".", **kw):
    return load_programs([{"name": "P", "committee_id": 1, "offices": ["A", "B"]} | kw], folder)[0]


def test_precincts_from_the_settings():
    p = _load(precincts={"A": [101, "0102"], "B": ["201"]})
    assert p.precincts == {"A": ("101", "0102"), "B": ("201",)}
    assert p.office_of_precinct == {"101": "A", "0102": "A", "201": "B"}
    assert _load().precincts == {} and _load().office_of_precinct == {}


def test_precincts_from_a_tracker_csv(tmp_path):
    """The heading can have title rows above it, any case, and be any column. 0101 keeps its zero; repeats, blank rows,
    a heading said again and total rows are skipped."""
    (tmp_path / "a.csv").write_text("\ufeffFall tracker,,\n,,\nCounty, PRECINCT ,Target doors\nOak,0101,300\nOak,,\n,,\n"
                                    "County,Precinct,Target doors\nOak,0102A,200\nOak,0101,50\nTotal,3,500\n"
                                    "Oak,Grand Total,500\n", encoding="utf-8")
    assert _load(tmp_path, tracker_files={"A": "a.csv"}).precincts == {"A": ("0101", "0102A")}
    assert _load(tmp_path, precincts={"A": ["0103"]}, tracker_files={"A": "a.csv"}).precincts == {"A": ("0103", "0101", "0102A")}


@pytest.mark.parametrize("kw,why", [
    ({"tracker_files": {"A": "none.csv"}}, "none.csv has no column headed Precinct"),
    ({"tracker_files": {"A": "empty.csv"}}, "lists no precincts"),
    ({"tracker_files": {"A": "gone.csv"}}, "can't read the tracker file"),
    ({"tracker_files": {"C": "a.csv"}}, "isn't an office of P"),
    ({"tracker_files": {"A": "a.csv", "B": "a.csv"}}, "precinct 101 is under both A and B"),
    ({"precincts": {"A": ["7"], "B": [7]}}, "precinct 7 is under both A and B"),
    ({"precincts": {"B": ["101"]}, "tracker_files": {"A": "a.csv"}}, "precinct 101 is under both"),
])
def test_a_precinct_list_that_cant_be_used_is_refused_and_says_why(tmp_path, kw, why):
    for name, text in {"none": "County,Pct\nOak,101\n", "empty": "County,Precinct\nTotal,\n", "a": "Precinct\n101\n"}.items():
        (tmp_path / f"{name}.csv").write_text(text)
    with pytest.raises(ProgramConfigError, match=why):
        _load(tmp_path, **kw)


# -- the answer key is its own --------------------------------------------------------------


def _loaded_by(*modules: str) -> set[str]:
    """Everything a fresh Python loads for these modules of ours."""
    code = "import sys\n" + "".join(f"import ngpvan_mcp.{m}\n" for m in modules) + "print(*sys.modules)"
    return set(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split())


def test_the_counting_layer_loads_no_server_and_only_the_puller_needs_httpx():
    plain = _loaded_by("store", "rules", "roster", "accounts", "precincts", "programs", "strays", "facts", "demo.riverbend")
    assert "ngpvan_mcp.roster" in plain and not plain & {"httpx", "mcp"}
    every = plain | _loaded_by("export", "demo.build", "demo.fake_van")
    assert "httpx" in every and not every & {f"ngpvan_mcp.{m}" for m in ("tools", "server", "config", "cli")}


def test_the_answer_key_loads_none_of_the_counting_code():
    got = [m for m in _loaded_by("evals.truth") if m.startswith("ngpvan_mcp.")]
    assert not Tally(got) - Tally(["ngpvan_mcp.demo", "ngpvan_mcp.demo.riverbend", "ngpvan_mcp.demo.riverbend_answers",
                                   "ngpvan_mcp.evals", "ngpvan_mcp.evals.truth"])
