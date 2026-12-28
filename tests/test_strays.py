"""Who gets asked about: only accounts not made here that plainly walk with the program's people."""

from __future__ import annotations


import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp import strays
from ngpvan_mcp import tools as t
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.demo.fake_van import FakeVan
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.export import Puller, PullSettings, parse_precinct
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox

from .conftest import make_download, make_van, no_sleep

DANA, JAMIE = 48802, 48801


@pytest.fixture
def store():
    s = Store(demo_store_path("standard"))
    yield s
    s.close()


def _find(store, p):
    return strays.find(store, p, r.Roster(store, p.name))


@pytest.mark.parametrize("state", ["standard", "initial", "curated"])
def test_the_people_asked_about_are_ours_by_the_labels_and_nobody_else(state, programs):
    s = Store(demo_store_path(state), read_only=True)
    assert set(_find(s, programs[0])) == tr.to_ask_about(state)
    assert _find(s, programs[1]) == {}                        # Lakeline's own roster covers its people


def test_two_days_beside_the_team_isnt_enough_to_ask_about(programs):
    s = Store(demo_store_path("initial"), read_only=True)     # Theo's and Wren's middle day was out of target, by themselves
    found = _find(s, programs[0])
    assert 40306 in found and not {40307, 40308} & set(found)


def test_accounts_with_nothing_in_the_name_to_say_whose_stay_undecided_and_are_never_asked_about(store, programs):
    others = {u for u in rb.BY_UID if rb.true_owner(u) == rb.UNKNOWN}
    ro = r.Roster(store, rb.NS)
    assert len(others) == 5 and not others & set(_find(store, programs[0])) and {ro.status(u) for u in others} == {None}
    assert not [a for a in r.Counter(store, programs).classify(rb.NS, "2026-09-01", "2026-10-31")
                if a.row["canvassed_by"] in others and a.counted]


def test_the_sentences(store, programs):
    f = _find(store, programs[0])
    assert f[DANA].sentence() == "Walked the same lists as your people on 4 days."
    assert f[JAMIE].sentence() == "Started within 20 minutes of your people, in the same precinct, on 7 days."
    assert (f[DANA].probably(), f[JAMIE].probably()) == ("Probably Eastside, from who they walk with",
                                                         "Probably Northside, from who they walk with")
    assert all(r.Roster(store, rb.NS).status(m) == "ours" for x in f.values() for m in x.mates)


def test_a_list_name_alone_says_nothing(store, programs):
    with store.tx() as db:
        db.execute("DELETE FROM voter_precincts")
        db.execute("UPDATE minivan_exports SET name = 'Eastside Turf 9'")
        db.execute("DELETE FROM minivan_canvassers WHERE van_user_id = ? AND export_id NOT IN (SELECT export_id FROM "
                   "minivan_canvassers WHERE van_user_id = ? LIMIT 2)", (DANA, DANA))
    assert _find(store, programs[0]) == {}                    # two days on the same lists isn't enough


def test_the_same_list_at_other_hours_is_not_walking_together(store, programs):
    with store.tx() as db:
        db.execute("DELETE FROM voter_precincts")
        db.execute("UPDATE contacts SET date_canvassed = canvass_date || 'T05:00:00' WHERE canvassed_by = ?", (DANA,))
    assert DANA not in _find(store, programs[0])


def test_an_answer_ends_the_question(store, programs):
    p = programs[0]
    r.apply_decision(store, r.plan_decision(store, p, "not_ours", [DANA]), "another group's", "Gil M.", via="test")
    r.apply_decision(store, r.plan_decision(store, p, "ours", [JAMIE], office="Northside"), "ours", "Gil M.", via="t")
    assert _find(store, p) == {}


def test_signs_come_only_through_the_roster(store, programs):
    """With Eastside's people off the roster, nobody vouches for Dana, though Lena's mates still walk with her."""
    p = programs[0]
    ro = r.Roster(store, p.name)
    east = [u for u in ro.ours() if (ro.person(u) or {}).get("office") == "Eastside"]
    with store.tx() as db:
        db.executemany("DELETE FROM roster WHERE van_user_id = ?", [(u,) for u in east])
    assert DANA not in _find(store, p)


def test_another_groups_prefix_and_generic_logins_are_never_asked_about(store, programs):
    for name in ("CRS_Dana", "RCF Canvass 0412", "ipad 7"):
        with store.tx() as db:
            db.execute("UPDATE van_users SET first_name = ?, last_name = '' WHERE van_user_id = ?", (name, DANA))
        assert DANA not in _find(store, programs[0]), name


async def test_results_name_the_person_for_the_office_and_days_asked(store, programs):
    tb = Toolbox(store=store, programs=programs, config=Config(audit_log=None, names="initial"))
    got = await t.program_results(tb, "2026-10-15", office="Eastside")
    ask = got["roster_review"]["ask_about"]
    assert [a["name"] for a in ask] == ["dana r."] or [a["van_user_id"] for a in ask] == [DANA]
    assert ask[0]["ask"] == "Is Dana yours?" and 0 < ask[0]["doors_in_these_dates"] < ask[0]["doors"]
    away = await t.program_results(tb, "2026-10-14", office="Eastside")          # Dana was off
    assert "ask_about" not in away["roster_review"] and away["roster_review"]["not_yet_reviewed"] == 2


# -- what the pull brings in for it -----------------------------------------------


async def _pull(fake: FakeVan, store: Store, **kw) -> object:
    return await Puller(make_van(fake), store, PullSettings(poll_seconds=0, precincts=True, **kw),
                        download=make_download(fake), sleep=no_sleep, clock=fake.clock).run()


def _fake(**kw) -> FakeVan:
    return FakeVan(rb.committee_data(), now="2026-10-07T18:00:00Z", **kw)


async def test_the_pull_keeps_only_the_precinct_and_asks_once(tmp_path):
    store, fake = Store(tmp_path / "a.sqlite"), _fake()
    first = await _pull(fake, store, precincts_per_pull=40)
    assert first.precincts == 40 and first.precincts_stopped is None
    assert {c["name"] for c in store.rows("PRAGMA table_info(voter_precincts)")} == {"van_id", "precinct", "fetched_at"}
    got = store.precincts()
    assert got and all(p == rb.precinct_name(v) for v, p in got.items())
    assert "Voter" not in (tmp_path / "a.sqlite").read_bytes().decode("latin1")       # no name from the response
    await _pull(fake, store, precincts_per_pull=40)
    assert store.one("SELECT count(*) AS n FROM voter_precincts")["n"] == 80           # the next 40, none twice


async def test_a_key_that_cant_read_people_still_pulls_the_counts(tmp_path):
    store = Store(tmp_path / "a.sqlite")
    got = await _pull(_fake(no_districts=True), store)
    assert got.rows > 0 and got.precincts == 0 and "403" in got.precincts_stopped and store.precincts() == {}


async def test_a_van_with_no_precinct_field_says_so(tmp_path):
    store = Store(tmp_path / "a.sqlite")
    got = await _pull(_fake(), store, precinct_field="Voting District", precincts_per_pull=5)
    assert got.precincts_stopped == "VAN lists no district field named Voting District"


@pytest.mark.parametrize("districts,want", [
    ([{"districtFieldId": 907, "name": "Precinct", "districtFieldValues": [{"id": "9", "name": "204"}]}], "204"),
    ([{"name": "precinct", "value": "204"}], "204"),
    ([{"districtFieldId": 907, "districtFieldValue": {"id": 204}}], "204"),
    ([{"name": "State House", "value": "4"}], None), (None, None), ([{"name": "Precinct", "value": ""}], None),
])
def test_a_precinct_is_read_from_any_shape_it_may_come_in(districts, want):
    assert parse_precinct({"districts": districts}, 907, "Precinct") == want


async def test_a_list_made_later_on_the_day_of_a_pull_is_fetched_by_the_next(tmp_path):
    store = Store(tmp_path / "a.sqlite")
    fake = FakeVan(rb.committee_data(), now="2026-10-06T15:00:00Z")
    made = [e["minivanExportId"] for e in rb.committee_data()["minivanExports"] if e["dateCreated"][:10] == "2026-10-06"]
    for _ in range(2):
        await Puller(make_van(fake), store, PullSettings(poll_seconds=0), download=make_download(fake), sleep=no_sleep,
                     clock=fake.clock).run()
        fake.now = "2026-10-07T15:00:00Z"
    have = {e["export_id"] for e in store.rows("SELECT export_id FROM minivan_exports")}
    assert made and set(made) <= have
