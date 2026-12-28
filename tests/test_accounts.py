"""The record of accounts organizers made is the roster: the account alone decides whose a door is, from the day it was made."""

from __future__ import annotations

import html
import re
import sqlite3
import threading
from dataclasses import replace

import httpx
import pytest

from ngpvan_mcp import accounts
from ngpvan_mcp import roster as r
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.cli import pull_main
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.programs import Program, ProgramConfigError
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Store

ALL = ("2026-09-01", "2026-10-31")


@pytest.fixture
def made():
    s = Store(demo_store_path("standard"))
    yield s
    s.close()


def _counted(store, programs, *days) -> dict[int, str]:
    out = r.Counter(store, programs).classify(rb.NS, *(days or ALL))
    return {a.row["contact_id"]: a.office for a in out if a.counted}


def test_the_account_record_is_the_roster_and_nobody_picked_anything(made, programs):
    ro = r.Roster(made, rb.NS)
    assert ro.rule is None and ro.ours() == {m["van_user_id"] for m in rb.MADE}
    assert set(_counted(made, programs)) == {x["ContactsContactID"] for x in
                                             tr.counted("standard", start=ALL[0], end=ALL[1])}
    assert {d["action"] for d in made.rows("SELECT action FROM decisions WHERE program = ?", rb.NS)} == {"accounts"}
    row = next(a for a in made.accounts(rb.NS) if a["van_user_id"] == 40201)
    assert (row["van_name"], row["office"], row["made_by"], row["made_on"]) == (
        "NSF_Alex Marsh", "Eastside", "Gil Moreno", "2026-09-25")


@pytest.mark.parametrize("slip", [
    "UPDATE contacts SET script_id = 9004",                                              # the wrong script
    "UPDATE contacts SET contact_type_id = 102 WHERE input_type_id = 14",                # the wrong walk type
    "UPDATE minivan_exports SET name = 'RCF canvass 7', created_by = 70001",             # the wrong list name
    "DELETE FROM minivan_canvassers",                                                    # no list at all
    "UPDATE contacts SET team_id = 3301, minivan_campaign_id = 5401",
])
def test_a_wrong_script_walk_type_or_list_name_changes_nothing(made, programs, slip):
    before = _counted(made, programs)
    with made.tx() as db:
        assert db.execute(slip).rowcount > 0
    assert _counted(made, programs) == before and before


def test_the_data_already_has_those_slips_and_they_count(made, programs):
    rows = r.Counter(made, programs).classify(rb.NS, "2026-10-13", "2026-10-15")
    lit = [a for a in rows if a.row["contact_type_id"] == rb.LIT_DROP]
    assert lit and all(a.counted and a.office == "Northside" for a in lit)
    lena = [a for a in rows if a.row["canvassed_by"] == 40204 and a.row["script_id"] == rb.CLIENT_SCRIPT]
    assert lena and all(a.counted for a in lena)


def test_a_call_logged_on_a_walking_app_is_not_a_door(programs):
    p = programs[0]
    assert p.is_door("Lit Drop", "MiniVAN") and p.is_door("Walk", "Bulk") and p.is_door(None, "MiniVAN")
    assert not p.is_door("Phone", "MiniVAN") and not p.is_door("SMS Text", "MiniVAN")
    assert not p.is_door("Lit Drop", "Manual")


def test_doors_count_from_the_day_the_account_was_made(made, programs):
    with made.tx() as db:
        db.execute("UPDATE roster SET effective_from = '2026-10-01' WHERE van_user_id = 40201")
    rows = [a for a in r.Counter(made, programs).classify(rb.NS, *ALL) if a.row["canvassed_by"] == 40201]
    assert {a.bucket for a in rows if a.row["canvass_date"] < "2026-10-01"} == {"outside_dates"}
    assert {a.bucket for a in rows if a.row["canvass_date"] >= "2026-10-01"} == {"roster"}


def test_joining_a_replacement_account_keeps_the_days_it_counts(made, programs):
    r.apply_decision(made, r.plan_decision(made, programs[0], "merge", [40205], into_van_user_id=40202),
                     "lost password", "Gil M.", via="test")
    ro = r.Roster(made, rb.NS)
    assert ro.rows[40205]["effective_from"] == "2026-10-13" and ro.person(40205) == ro.person(40202)


ROW = {"van_user_id": "55555", "van_name": "NSF_Rosa Lind", "office": "Harbor", "made_on": "2026-10-16", "made_by": "June O."}


def test_a_new_account_on_the_record_counts_from_the_day_it_was_made_where_the_door_is(made, programs):
    p = programs[0]
    with made.tx() as db:       # Rosa has knocked one of Alex's doors a day before the account was made, and one after
        ids = [r["contact_id"] for r in made.rows(
            "SELECT min(contact_id) AS contact_id FROM contacts WHERE canvassed_by = 40201 AND canvass_date IN "
            "('2026-10-15', '2026-10-16') GROUP BY canvass_date ORDER BY canvass_date")]
        db.executemany("UPDATE contacts SET canvassed_by = 55555 WHERE contact_id = ?", [(i,) for i in ids])
    assert not {55555} & r.Roster(made, rb.NS).ours()
    got = accounts.load(made, p, [*rb.MADE, ROW])
    assert (got["added"], got["already_loaded"], got["left_alone"]) == (1, len(rb.MADE), [])
    by = {a.row["contact_id"]: a for a in r.Counter(made, programs).classify(rb.NS, *ALL)}
    assert by[ids[0]].bucket == "outside_dates" and by[ids[1]].counted and by[ids[1]].account_office == "Harbor"
    assert (by[ids[1]].precinct, by[ids[1]].office) == ("202", "Eastside")       # a Harbor account in Eastside's precinct
    acct = next(a for a in made.accounts(rb.NS) if a["van_user_id"] == 55555)
    assert (acct["van_name"], acct["office"], acct["made_by"], acct["made_on"]) == (
        "NSF_Rosa Lind", "Harbor", "June O.", "2026-10-16")
    person = r.Roster(made, rb.NS).person(55555)
    assert (person["first_name"], person["last_name"], person["role"]) == ("Rosa", "Lind", "canvasser")


def test_reading_the_record_again_changes_nothing_and_never_overrules_a_person(made, programs):
    p = programs[0]
    n = made.one("SELECT count(*) AS n FROM decisions")["n"]
    moved = [m | {"office": "Harbor", "made_on": "2026-10-01"} for m in rb.MADE]          # an old row edited later
    before = _counted(made, programs)
    assert accounts.load(made, p, moved)["added"] == 0
    assert _counted(made, programs) == before and made.one("SELECT count(*) AS n FROM decisions")["n"] == n
    r.apply_decision(made, r.plan_decision(made, p, "not_ours", [48802]), "not ours", "Gil M.", via="test")
    got = accounts.load(made, p, [ROW | {"van_user_id": 48802}, ROW | {"van_user_id": 60101}])
    assert got["added"] == 0 and [x["why"] for x in got["left_alone"]] == [
        "a person already decided it", "on Lakeline Canvass's roster"]
    assert r.Roster(made, rb.NS).status(48802) == "not_ours"


@pytest.mark.parametrize("bad, why", [
    ({"van_name": ""}, "row 1 of the account record has no van_name"), ({"van_user_id": "x9"}, "van_user_id is a number"),
    ({"office": "Lakeline"}, "isn't an office of Northstar"), ({"made_on": "10/16/2026"}, "a date like"),
    ({"role": "boss"}, "role is one of")])
def test_a_row_that_cant_be_read_is_named_and_nothing_loads(made, programs, bad, why):
    with pytest.raises(accounts.AccountRecordError, match=why):
        accounts.load(made, programs[0], [ROW | bad])
    assert 55555 not in r.Roster(made, rb.NS).rows


def test_an_account_with_no_maker_noted_loads_and_shows_none(made, programs):
    assert accounts.load(made, programs[0], [ROW | {"made_by": ""}])["added"] == 1
    assert next(a for a in made.accounts(rb.NS) if a["van_user_id"] == 55555)["made_by"] == ""


def test_the_record_loads_from_a_file(tmp_path, capsys):
    (tmp_path / "c.toml").write_text(
        f'[store]\npath = "{tmp_path}/x.sqlite"\n[[programs]]\nname = "Yours"\ncommittee_id = 1\noffices = ["Harbor"]\n')
    (tmp_path / "a.csv").write_text("van_user_id,van_name,office,made_on,made_by\n7,NSF_Rosa Lind,Harbor,2026-10-16,June O.\n")
    args = ["--config", str(tmp_path / "c.toml"), "import", "accounts", str(tmp_path / "a.csv")]
    assert pull_main(args) == 0 and "Yours: 1 account added, 0 already loaded" in capsys.readouterr().out
    assert pull_main(args) == 0 and "0 accounts added, 1 already loaded" in capsys.readouterr().out
    (tmp_path / "a.csv").write_text("van_user_id,van_name,office\n8,NSF_A B,Harbor\n")
    assert pull_main(args) == 2 and "has no made_on, made_by" in capsys.readouterr().err


LAKE = {"program": rb.LL, "van_user_id": "55556", "van_name": "LLC_Otis Pell", "office": "Lakeline", "made_on": "2026-10-16",
        "made_by": ""}


def _everything(store) -> list:
    return [store.rows(f"SELECT * FROM {t}") for t in ("roster", "people", "accounts", "van_users", "decisions")]


def test_one_file_can_hold_two_programs_records(made, programs):
    got = accounts.load_file(made, programs, [ROW | {"program": rb.NS}, LAKE])
    assert {name: x["added"] for name, x in got.items()} == {rb.NS: 1, rb.LL: 1}
    assert r.Roster(made, rb.NS).status(55555) == r.Roster(made, rb.LL).status(55556) == "ours"
    assert accounts.load_file(made, programs[:1], [ROW])[rb.NS]["already_loaded"] == 1        # one program needs no column


@pytest.mark.parametrize("bad, why", [
    ({"made_on": "10/16/2026"}, "row 2: made_on is a date like"), ({"office": "Harbor"}, "row 2: Harbor isn't an office of Lakeline"),
    ({"program": "Lakelin"}, "row 2: the program column must be one of Northstar Field, Lakeline Canvass, not 'Lakelin'"),
    ({"program": ""}, "row 2: the program column must be one of")])
def test_a_bad_row_for_the_second_program_loads_nothing_for_the_first(made, programs, bad, why):
    before = _everything(made)
    with pytest.raises(accounts.AccountRecordError, match=why):
        accounts.load_file(made, programs, [ROW | {"program": rb.NS}, LAKE | bad])
    assert _everything(made) == before


def test_a_file_the_database_stops_partway_loads_nothing(made, programs, monkeypatch):
    before, load = _everything(made), accounts.load

    def full(store, program, rows):
        if program.name == rb.LL:
            raise sqlite3.OperationalError("database or disk is full")
        return load(store, program, rows)

    monkeypatch.setattr(accounts, "load", full)
    with pytest.raises(sqlite3.OperationalError):
        accounts.load_file(made, programs, [ROW | {"program": rb.NS}, LAKE])
    assert _everything(made) == before
    monkeypatch.undo()
    assert accounts.load_file(made, programs, [ROW | {"program": rb.NS}, LAKE])[rb.LL]["added"] == 1       # and it can go again


def test_a_save_inside_another_is_saved_only_with_it(made):
    goals = lambda: made.rows("SELECT * FROM goals WHERE date > '2027-01-01'")  # noqa: E731
    goal = {"program": rb.NS, "office": "Harbor", "date": "2027-01-04", "doors": 5}
    with pytest.raises(RuntimeError):
        with made.tx():
            made.add_goal(goal)
            raise RuntimeError
    assert goals() == [] and not made.db.in_transaction
    with made.tx():
        made.add_goal(goal)
        assert made.db.in_transaction
    assert len(goals()) == 1 and not made.db.in_transaction


def test_the_record_is_in_the_log_but_isnt_a_decision_to_undo(made, programs):
    did = made.one("SELECT decision_id FROM decisions WHERE program = ? AND action = 'accounts'", rb.NS)["decision_id"]
    with pytest.raises(r.DecisionError, match="the account record being read"):
        r.plan_decision(made, programs[0], "undo", decision_id=did)
    with pytest.raises(r.DecisionError, match="no decision to undo"):
        r.plan_decision(made, programs[0], "undo")


def test_start_over_leaves_the_account_record(made, programs):
    p = programs[0]
    with pytest.raises(r.DecisionError, match="every account is from the account record"):
        r.plan_reset(made, p)
    r.apply_decision(made, r.plan_decision(made, p, "ours", [48802], office="Eastside"), "ours", "Gil M.", via="test")
    r.apply_decision(made, r.plan_reset(made, p), "start over", "Gil M.", via="test")
    assert r.Roster(made, rb.NS).ours() == {m["van_user_id"] for m in rb.MADE}


def test_nothing_under_a_later_read_of_the_record_can_be_undone(made, programs):
    p, dana = programs[0], 48802

    def decide(action, **kw):
        return r.apply_decision(made, r.plan_decision(made, p, action, **kw), "test", "Gil M.", via="test")

    added = decide("ours", van_user_ids=[dana], office="Eastside")
    cleared = r.apply_decision(made, r.plan_reset(made, p), "start over", "Gil M.", via="test")
    row = ROW | {"van_user_id": dana, "van_name": "NSF_Dana Ruiz", "made_on": "2026-10-14"}
    assert accounts.load(made, p, [*rb.MADE, row])["added"] == 1
    before, log = made.roster(rb.NS), made.one("SELECT count(*) AS n FROM decisions")["n"]
    for which in (cleared, added, None):
        with pytest.raises(r.DecisionError, match="the account record put Dana Ruiz on the roster after this, and reading it "
                                                  "can't be undone, so this can't be either"):
            r.plan_decision(made, p, "undo", decision_id=which)
    assert made.roster(rb.NS) == before and made.one("SELECT count(*) AS n FROM decisions")["n"] == log

    no = decide("not_ours", van_user_ids=[dana])                     # what the refusal says to do instead, and its undo
    assert r.Roster(made, rb.NS).status(dana) == "not_ours"
    decide("undo", decision_id=no)
    assert made.roster(rb.NS) == before and r.Roster(made, rb.NS).made[dana]["office"] == "Harbor"


def test_a_decision_about_other_accounts_can_be_undone_after_the_record_is_read(made, programs):
    p = programs[0]
    before = made.roster(rb.NS)
    r.apply_decision(made, r.plan_decision(made, p, "ours", [48802], office="Eastside"), "ours", "Gil M.", via="test")
    assert accounts.load(made, p, [ROW])["added"] == 1
    r.apply_decision(made, r.plan_decision(made, p, "undo"), "wrong office", "Gil M.", via="test")
    assert [x for x in made.roster(rb.NS) if x["van_user_id"] != 55555] == before
    assert r.Roster(made, rb.NS).status(55555) == "ours"


def test_reading_the_record_isnt_undone_even_by_a_plan_that_skips_the_check(made, programs):
    did = made.one("SELECT decision_id FROM decisions WHERE program = ? AND action = 'accounts'", rb.NS)["decision_id"]
    before = [made.rows(f"SELECT * FROM {t}") for t in ("roster", "people", "accounts", "van_users", "decisions")]
    plan = {"action": "undo", "program": rb.NS, "van_user_ids": [], "ops": [{"op": "undo", "decision_id": did}],
            "would_change": [], "warnings": []}
    with pytest.raises(r.DecisionError, match="can't be undone"):
        r.apply_decision(made, plan, "test", "Gil M.", via="test")
    assert [made.rows(f"SELECT * FROM {t}") for t in ("roster", "people", "accounts", "van_users", "decisions")] == before


def test_an_older_database_gains_the_log_detail_and_opens_read_only(tmp_path):
    path = tmp_path / "old.sqlite"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE decisions (decision_id INTEGER PRIMARY KEY, decided_at TEXT, reviewer TEXT, action TEXT, "
               "program TEXT, accounts TEXT, changes TEXT, reason TEXT, via TEXT, undone_by INTEGER)")
    db.close()
    old = Store(path, read_only=True)
    assert old.accounts(rb.NS) == [] and old.demo_today is None
    old.close()
    assert "detail" in {x["name"] for x in Store(path).rows("PRAGMA table_info(decisions)")}


@pytest.fixture
def web(made, programs, audit_path):
    review = Review(made, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", follow_redirects=True) as c:
        yield c, review
    httpd.shutdown()
    httpd.server_close()


PAGE = rb.ACCOUNT_PAGE


def test_the_roster_tab_opens_on_each_offices_account_page(web):
    c, review = web
    page = html.unescape(c.get("/p/0/roster").text)
    top = page.index("Canvasser accounts are made on each office's page")
    assert top < page.index("1. Made") < page.index("2. On the roster") < page.index("3. Counted") < page.index("<b>Northside")
    for office, k, last in (("Northside", 4, "Sep 25"), ("Eastside", 8, "Oct 13"), ("Harbor", 9, "Oct 14")):
        assert f"<b>{office}</b><small>{k} accounts, last made {last}</small>" in page
        assert f'<a class=pg target=_blank rel=noopener href="{PAGE}">Open {office}\'s account page' in page
    assert "Click here to see a demo of a tool that creates canvasser accounts automatically" in page
    assert "It has its own made up program, so an account you make there won't show up here." in page
    img = re.search(r'<a target=_blank rel=noopener href="([^"]+)"><img src="([^"]+)"[^>]* alt="[^"]{20,}"', page)
    assert img.group(1) == PAGE and img.group(2) == "/static/accounts.webp"        # nothing loads from outside
    pic = c.get("/static/accounts.webp")
    assert pic.headers["content-type"] == "image/webp" and pic.content[:4] == b"RIFF"
    assert c.get("/static/../cli.py").status_code == 404 and c.get("/static/other.webp").status_code == 404
    log = html.unescape(c.get("/p/0/decisions").text)
    assert "Read the account record" in log and "21 accounts from the account record" in log


def test_only_an_account_from_the_record_says_it_was_made_on_a_page(web):
    c, review = web
    r.apply_decision(review.store, r.plan_decision(review.store, review.programs[0], "ours", [48802], office="Eastside"),
                     "walks with us", "Gil M.", via="test")
    page = html.unescape(c.get("/p/0/roster").text)
    rows = {m.group(1): m.group(0) for m in re.finditer(r"<div class=rvwho><b>([^<]+)</b>.*?</div>", page)}
    text = lambda k: re.sub(r"<[^>]+>", "", rows[k])  # noqa: E731
    assert text("Nia Talbot") == "Nia Talbot Made on Eastside's pageNSF_Nia Talbot, by Gil Moreno, Oct 12"
    assert text("Dana Ruiz") == "Dana Ruiz dana ruiz, added by Gil M., Oct 16" and "flag made" not in rows["Dana Ruiz"]
    assert page.count("flag made") == len(rb.MADE)


def test_nothing_here_makes_an_account(web):
    c, review = web
    assert "name=first_name" not in c.get("/p/0/roster").text
    form = {"csrf": review.csrf, "action": "account", "first_name": "Rosa", "last_name": "Lind", "office": "Harbor",
            "van_user_id": "55555", "reason": "new account"}
    n = len(review.store.accounts(rb.NS))
    assert "Can't do that" in html.unescape(c.post("/p/0/preview", data=form).text)
    c.post("/p/0/apply", data=form | {"token": "x"})
    assert len(review.store.accounts(rb.NS)) == n


def test_without_account_pages_the_rows_have_no_links(made, programs, audit_path):
    bare = [replace(programs[0], account_pages={}), *programs[1:]]
    page = Review(made, bare, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True).flow.accounts(0, bare[0], {})
    assert "8 accounts, last made Oct 13" in page and "Open Eastside" not in page and "Click here" not in page
    made.demo_today = None                     # a real program: its own links, and nothing about a demo
    page = Review(made, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True).flow.accounts(
        0, programs[0], {})
    assert "Open Eastside's account page" in html.unescape(page) and "<img" not in page and "Click here" not in page


def test_account_page_is_one_address_or_one_an_office():
    base = {"name": "Yours", "committee_id": 1, "offices": ["North", "South"]}
    of = lambda x: Program.from_mapping(base | {"account_page": x}).account_pages  # noqa: E731
    assert Program.from_mapping(base).account_pages == {}
    assert of("https://a.example/make") == {"North": "https://a.example/make", "South": "https://a.example/make"}
    assert of({"North": "https://a.example/n"}) == {"North": "https://a.example/n"}
    for bad in ({"East": "https://a.example"}, "javascript:alert(1)", {"North": 'https://a.example/"x'}):
        with pytest.raises(ProgramConfigError, match="account_page"):
            of(bad)
