"""The precinct a door is in decides the office it counts for, whoever knocked it. A precinct on no office's list is out
of target: those doors are in no count, and are warned about once a list a day, with no reason guessed."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest

from ngpvan_mcp import precincts as pc
from ngpvan_mcp import roster as r
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.rules import list_parts
from ngpvan_mcp.store import Store

DAY, TODAY, LENA, THEO, WREN = "2026-10-15", "2026-10-16", 40204, 40307, 40308
DO = "or speak with the organizers to make sure only target precincts are knocked."
CAUSE = re.compile(r"wrong list|cut wrong|badly cut|bad turf|covering|wander|stray(?:ed)? over|mistake", re.IGNORECASE)


@pytest.fixture
def store():
    s = Store(demo_store_path("standard"))
    yield s
    s.close()


# -- the warnings -------------------------------------------------------------------


@pytest.fixture
def warned(tmp_path):
    """The words of each warning on made up data: `lists` is {number: who it was sent to}, `doors` is (who, how many, precinct),
    where 101 is the office's own and None is a voter with no precinct in VAN."""
    s = Store(tmp_path / "small.sqlite")
    people = {1: "Ana", 2: "Bo", 3: "Cy"}

    def run(lists, *doors):
        with s.tx() as db:
            db.executemany("INSERT INTO minivan_exports VALUES (?, ?, ?, 9)", [(e, f"List {n}", f"{DAY}T14:00:00Z") for e, n in enumerate(lists)])
            db.executemany("INSERT INTO minivan_canvassers (export_id, van_user_id) VALUES (?, ?)",
                           [(e, u) for e, to in enumerate(lists.values()) for u in to])
        attrs = [r.Attributed({"canvassed_by": u, "canvass_date": DAY}, "roster" if pct in ("101", None) else pc.OUT_BUCKET,
                              {"first_name": people[u]}, account_office="A", precinct=pct) for u, k, pct in doors for _ in range(k)]
        return pc.warnings(s, attrs, lambda x: x["first_name"])

    yield run
    s.close()


A, B, C = "10000001-10001", "10000002-10002", "10000003-10003"


@pytest.mark.parametrize("lists,doors,words", [
    ({A: [1]}, [(1, 9, "900")], f"All 9 doors on list {A} are in precinct 900, out of target. Oct 15, walked by Ana. They don't count."),
    ({A: [1, 2]}, [(1, 3, "900"), (2, 5, "901")],
     f"All 8 doors on list {A} are in precincts 900 and 901, out of target. Oct 15, walked by Bo 5 and Ana 3. They don't count."),
    ({A: [1]}, [(1, 1, "900")], f"The only door on list {A} is in precinct 900, out of target. Oct 15, walked by Ana. It doesn't count."),
    ({A: [1, 2]}, [(1, 4, "900"), (1, 2, "101"), (2, 6, "101")],
     f"4 of 12 doors on list {A} are in precinct 900, out of target. Oct 15, walked by Ana. They don't count."),
    ({A: [1, 2]}, [(1, 4, "900"), (2, 6, "900"), (2, 1, "101")],                     # most of a list is still part of it
     f"10 of 11 doors on list {A} are in precinct 900, out of target. Oct 15, walked by Bo 6 and Ana 4. They don't count."),
    ({A: [1]}, [(1, 8, "900"), (1, 1, None)],                                        # one can't be placed: never called all
     f"8 of 9 doors on list {A} are in precinct 900, out of target. Oct 15, walked by Ana. They don't count."),
    ({A: [1]}, [(1, 1, "900"), (1, 6, "101")],
     f"1 of 7 doors on list {A} is in precinct 900, out of target. Oct 15, walked by Ana. It doesn't count."),
    ({A: [1], B: [1]}, [(1, 2, "900"), (1, 6, "101")],
     f"On list {A} or list {B}, 2 doors are in precinct 900, out of target. Oct 15, walked by Ana, who was sent both lists. "
     "They don't count."),
    ({A: [1], B: [1], C: [1]}, [(1, 1, "900")],
     f"On list {A}, list {B} or list {C}, 1 door is in precinct 900, out of target. Oct 15, walked by Ana, who was sent all 3 lists. "
     "It doesn't count."),
    ({}, [(1, 2, "900")], "2 doors are in precinct 900, out of target. Oct 15, walked by Ana. They don't count.")])
def test_a_warning_leads_with_the_list_and_the_precinct(warned, lists, doors, words):
    (w,) = warned(lists, *doors)
    assert w["what"] == words and not CAUSE.search(words)
    assert w["do"] == f"Update the tracker to include {'these precincts' if len(w['precincts']) > 1 else 'this precinct'}, {DO}"


def test_each_list_has_its_own_warning(warned):
    got = warned({A: [1], B: [2], C: [3]}, (1, 3, "900"), (2, 5, "900"), (2, 5, "101"), (3, 7, "101"))
    assert [(w["lists"], w["doors"], w["whole_list"]) for w in got] == [([f"list {B}"], 5, False), ([f"list {A}"], 3, True)]


@pytest.mark.parametrize("name,words", [
    ("List 35536745-88712 (Eastside turf 11)", "list 35536745-88712 (Eastside turf 11)"),
    ("List 35536745-88712", "list 35536745-88712"), ("Eastside turf 11 35536745-88712", "list 35536745-88712 (Eastside turf 11)"),
    ("Eastside turf 11", "list Eastside turf 11"), ("Turf 10-12", "list Turf 10-12"), (None, "a list with no name")])
def test_a_list_is_its_number_and_name_and_never_the_exports_own_id(name, words):
    assert pc.list_words(name) == words


def test_every_demo_list_has_its_own_number_in_vans_form():
    names = [e["name"] for e in rb.committee_data()["minivanExports"]]
    assert all(re.fullmatch(r"List \d{8}-\d{5} \(.+\)", x) for x in names) and len({x.split()[1] for x in names}) == len(names)


# -- what stays with the account's office ---------------------------------------------


def test_the_demos_tracker_is_its_target_precincts(programs):
    assert {o: list(ps) for o, ps in programs[0].precincts.items()} == rb.TARGET
    folder = Path(rb.__file__).with_name("tracker")
    heads = {f.read_text().splitlines()[0] for f in folder.glob("*.csv")}
    assert heads == {"County,Precinct,Target people,Target doors,Rank,Knockable?,Cut By,Planned Week,Cut,Packets Cut,Knocked,Date Cut,Notes"}


def test_each_list_belongs_to_the_office_its_doors_are_in(store, programs):
    own = {e: (list_parts(n)[1], o) for e, (n, o) in pc.list_offices(store, programs[0], DAY).items()}
    assert {n: o for n, o in own.values() if "turf" in n and o} == {
        f"{o} turf {10 + i}": o for o, k in (("Northside", 2), ("Eastside", 2), ("Harbor", 2)) for i in range(k)}
    assert "Harbor turf 12" in {n for n, o in own.values() if o is None}       # on no office's list
    others = [o for n, o in own.values() if n.startswith(("Lakeline", "RCF"))]
    assert len(others) > 3 and not any(others)


def test_the_import_guesses_an_office_from_where_the_doors_are(store, programs):
    from ngpvan_mcp.facts import Facts

    with store.tx() as db:
        db.execute("UPDATE minivan_exports SET name = 'Harbor list'")
    fx = Facts(store, programs[0], programs, lambda f, la: f"{f} {la}")
    assert (fx.office_guess([40201]), fx.office_guess([40101]), fx.office_guess([40210])) == (
        "Eastside", "Northside", "Eastside")                 # the last one only made lists


# -- the pages --------------------------------------------------------------------


def test_every_list_in_the_demo_is_a_size_people_really_walk(store):
    knocked = Counter((x["u"], x["d"]) for x in store.rows(
        "SELECT canvassed_by AS u, canvass_date AS d FROM contacts WHERE deleted = 0"))
    walked: dict[int, list[tuple[int, str]]] = {}
    for x in store.rows("SELECT e.export_id AS e, substr(e.date_created, 1, 10) AS d, c.van_user_id AS u FROM minivan_exports e "
                        "JOIN minivan_canvassers c ON c.export_id = e.export_id"):
        walked.setdefault(x["e"], []).append((x["u"], x["d"]))
    assert max(len(x) for x in walked.values()) <= 4
    assert max(sum(knocked[k] for k in x) for x in walked.values()) <= 450
