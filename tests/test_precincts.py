"""The precinct a door is in decides the office it counts for, whoever knocked it. A precinct on no office's list is out
of target: those doors are in no count, and are warned about once a list a day, with no reason guessed."""

from __future__ import annotations

import html as h
import json
import re
import threading
from collections import Counter
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from ngpvan_mcp import precincts as pc
from ngpvan_mcp import roster as r
from ngpvan_mcp import tools as t
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.chat import _md
from ngpvan_mcp.config import Config, ConfigError
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path, with_tracker
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.flow import page_link
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.rules import list_parts
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox

DAY, TODAY, LENA, THEO, WREN = "2026-10-15", "2026-10-16", 40204, 40307, 40308
DO = "or speak with the organizers to make sure only target precincts are knocked."
TRACKER = f'target=_blank rel=noopener href="{rb.TRACKER_LINK}">tracker'
CAUSE = re.compile(r"wrong list|cut wrong|badly cut|bad turf|covering|wander|stray(?:ed)? over|mistake", re.IGNORECASE)


@pytest.fixture
def store():
    s = Store(demo_store_path("standard"))
    yield s
    s.close()


@pytest.fixture
def tb(store, programs):
    return Toolbox(store=store, programs=programs, config=Config(audit_log=None, names="initial",
                                                                 writes={"record_roster_decision": True}))


async def _results(tb, office=None, day=DAY, **kw):
    return await t.program_results(tb, day, program=rb.NS, office=office, **kw)


async def _doors(tb, office=None, day=DAY) -> int:
    return (await _results(tb, office, day))["counted"]["doors"]


async def test_a_door_counts_for_the_office_whose_precinct_its_in_whoever_knocked_it(tb, programs):
    got = {o: await _results(tb, o) for o in (None, *programs[0].offices)}
    for o, x in got.items():
        assert x["counted"]["doors"] == tr.doors("standard", start=DAY, office=o)
        assert x["counted"]["contacts"] == tr.contacts("standard", start=DAY, office=o)
    assert (got["Eastside"]["counted"], got["Harbor"]["counted"]["doors"], got[None]["counted"]["doors"]) == (
        {"doors": 391, "contacts": 46, "contact_rate": 0.118, "people": 5}, 477, 1121)
    assert sum(got[o]["counted"]["doors"] for o in programs[0].offices) == 1121       # each door once
    # the people are the ones who knocked in that office's precincts, whichever office their account is with
    assert got["Harbor"]["counted"]["people"] == 7 and got["Harbor"]["counted_because"]["made_on_account_pages"] == {
        "Harbor": 5, "Eastside": 2}
    assert got["Harbor"]["precincts"]["knocked_here_by_people_of_other_offices"] == {"Eastside": 43}


async def test_work_in_another_offices_precincts_asks_nothing_and_flags_nothing(tb):
    for office in (None, "Eastside", "Harbor"):
        x = await _results(tb, office)
        said = json.dumps([x["precincts"]["warnings"], x["answer_lines"], x["precincts"]["in_words"]])
        assert "Lena" not in said and "Alex" not in said and "ask" not in x["precincts"]


async def test_a_person_keeps_credit_for_every_door_that_counts(tb):
    east = {g["person"]: g for g in (await _results(tb, "Eastside", group_by="person"))["groups"]}
    assert east["Lena V."]["doors"] == 83 and east["Lena V."]["counted_for_another_office"] == {"Harbor": 40}
    harbor = {g["person"]: g for g in (await _results(tb, "Harbor", group_by="person"))["groups"]}
    assert harbor["Lena V."] == {"person": "Lena V.", "person_id": east["Lena V."]["person_id"], "knocked_here_from": "Eastside",
                                 "doors": 40, "contacts": harbor["Lena V."]["contacts"],
                                 "contact_rate": harbor["Lena V."]["contact_rate"]}
    pace = await t.canvasser_pace(tb, DAY, office="Eastside")
    assert next(x for x in pace["on_pace"] if x["person"] == "Lena V.")["doors"] == 83
    assert "Lena V." not in json.dumps(await t.canvasser_pace(tb, DAY, office="Harbor"))


async def test_out_of_target_doors_are_in_no_count_goal_or_pace_and_are_shown_apart(tb, programs):
    off = tr.out_of_target("standard", start=DAY)
    assert Counter(x["CanvassedBy"] for x in off) == {THEO: 62, WREN: 58}
    whole = await _results(tb)
    assert whole["counted"]["doors"] == 1241 - len(off) and whole["not_counted"]["out_of_target_precinct"] == 120
    assert "120 out of target precinct" in whole["how_counted"]
    assert sum(g["doors"] for g in (await _results(tb, group_by="office"))["groups"]) == 1121
    assert sum(g["doors"] for g in (await _results(tb, group_by="person"))["groups"]) == 1121
    assert sum(g["doors"] for g in (await _results(tb, group_by="day"))["groups"]) == 1121
    goal = await t.goal_progress(tb, DAY, office="Harbor")
    assert goal["totals"][0]["doors"] == 477 and goal["precincts"]["warnings"] == (await _results(tb, "Harbor"))["precincts"]["warnings"]
    assert (await _results(tb, "Northside"))["not_counted"]["out_of_target_precinct"] == 0      # other offices' people


async def test_someone_with_only_out_of_target_doors_isnt_called_idle(tb):
    none = (await t.canvasser_pace(tb, DAY, office="Harbor"))["roster_people_with_no_knocks"]
    assert next(x for x in none if x["person"] == "Theo B.")["out_of_target_precinct"] == 62


async def test_someone_partly_out_of_target_has_both_numbers(store, tb):
    with store.tx() as db:                                                     # 5 of Theo's doors are in Harbor's precincts
        db.execute("UPDATE voter_precincts SET precinct = '301' WHERE van_id IN (SELECT van_id FROM contacts WHERE canvassed_by = ? "
                   "AND canvass_date = ? LIMIT 5)", (THEO, DAY))
    theo = next(x for x in (await t.canvasser_pace(tb, DAY, office="Harbor"))["behind_pace"] if x["person"] == "Theo B.")
    assert (theo["doors"], theo["out_of_target_precinct"]) == (5, 57)
    (w,) = (await _results(tb, "Harbor"))["precincts"]["warnings"]
    assert w["what"].startswith("115 of 120 doors on list 35536745-88712 (Harbor turf 12) are in precinct 510, out of target.")


# -- the tracker is updated -----------------------------------------------------------


async def test_a_precinct_added_to_the_list_counts_from_then_on_past_doors_included(store, tb, programs):
    raw = [tuple(x) for x in store.db.execute("SELECT * FROM contacts ORDER BY contact_id")]
    n = store.one("SELECT count(*) AS n FROM decisions")["n"]
    before = {o: await _doors(tb, o) for o in ("Northside", "Eastside", "Harbor")}
    tb.programs = with_tracker(programs, tr.ADDS)
    assert await _doors(tb, "Harbor") == before["Harbor"] + 120 == tr.doors("standard", start=DAY, office="Harbor", adds=tr.ADDS)
    assert [await _doors(tb, o) for o in ("Northside", "Eastside")] == [before["Northside"], before["Eastside"]]
    x = await _results(tb)
    assert x["counted"]["doors"] == 1241 and x["precincts"]["warnings"] == [] and "No doors were out of target precinct" in x["how_counted"]
    assert len(x["answer_lines"]) == 2                                             # the count and the strays
    assert [tuple(x) for x in store.db.execute("SELECT * FROM contacts ORDER BY contact_id")] == raw
    assert store.one("SELECT count(*) AS n FROM decisions")["n"] == n              # nothing to decide or record


# -- the warnings -------------------------------------------------------------------


async def test_the_demo_has_one_and_its_a_whole_list_in_one_precinct(store, tb, programs):
    (w,) = (await _results(tb, "Harbor"))["precincts"]["warnings"]
    assert w["what"] == ("All 120 doors on list 35536745-88712 (Harbor turf 12) are in precinct 510, out of target. Oct 15, walked by "
                         "Theo B. 62 and Wren O. 58. They don't count.")
    assert w["do"] == f"Update the tracker to include this precinct, {DO}" and not CAUSE.search(w["what"] + w["do"])
    got = pc.warnings(store, r.Counter(store, programs).classify(rb.NS, "2026-09-01", "2026-10-31"), lambda x: x["first_name"])
    assert [(x["day"], x["doors"], x["whole_list"]) for x in got] == [(DAY, 120, True)]
    for office in ("Northside", "Eastside"):
        x = (await _results(tb, office, "2026-09-28", end_date=TODAY))["precincts"]
        assert x["warnings"] == [] and x["out_of_target_precinct"]["doors"] == 0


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


async def test_a_door_with_no_precinct_stays_with_the_accounts_office_and_is_shown(tb):
    x = await _results(tb, "Eastside")
    k = sum(rb.precinct_name(v["VanID"]) is None for v in tr.counted("standard", start=DAY, office="Eastside"))
    assert x["precincts"]["unplaced"] == k == 5 and "5 counted doors with no precinct in VAN, so not placed" in x["how_counted"]
    assert x["counted_because"]["no_precinct_so_left_with_the_accounts_office"] == 5


async def test_with_no_precinct_list_a_program_counts_by_the_accounts_office_as_before(tb, programs):
    tb.programs = [replace(programs[0], precincts={}), programs[1]]
    east = await _results(tb, "Eastside")
    assert east["counted"]["doors"] == 434 and await _doors(tb, "Harbor") == 554 and await _doors(tb) == 1241
    assert "precincts" not in east and "target" not in json.dumps(east["answer_lines"]) and "precinct" not in east["counted_because"]
    assert "precincts" not in await t.program_results(tb, DAY, program=rb.LL)


async def test_there_is_no_way_to_move_or_keep_doors(tb):
    for action in ("move_doors", "keep_doors"):
        with pytest.raises(t.ToolInputError, match="action must be one of"):
            await t.record_roster_decision(tb, rb.NS, action, "x", "y", van_user_ids=[LENA], office="Harbor")


async def test_adding_someone_says_where_their_doors_would_count(store, tb):
    ask = dict(program=rb.NS, action="ours", reason="x", reviewer="y", van_user_ids=[48802], office="Eastside")
    assert "Its 373 doors so far count for Eastside." in (await t.record_roster_decision(tb, **ask))["would_change"][0]
    some = [x["van_id"] for x in store.rows("SELECT van_id FROM contacts WHERE canvassed_by = 48802 ORDER BY contact_id LIMIT 30")]
    with store.tx() as db:
        db.executemany("UPDATE voter_precincts SET precinct = ? WHERE van_id = ?", [("510" if i < 10 else "301", v)
                                                                                    for i, v in enumerate(some)])
    by = r.doors_by_place(store, tb.programs[0], 48802, "Eastside")
    assert by["Harbor"] >= 20 and by[pc.OUT_BUCKET] >= 10 and sum(by.values()) == 373      # some were knocked twice
    (words,) = (await t.record_roster_decision(tb, **ask))["would_change"]
    assert words.endswith(f"Its {373 - by[pc.OUT_BUCKET]} doors so far count where they are: {by['Eastside']} for Eastside and "
                          f"{by['Harbor']} for Harbor. {by[pc.OUT_BUCKET]} doors out of target precinct don't count.")


async def test_no_tool_gives_a_voter_with_a_precinct(tb):
    out = json.dumps([await _results(tb, "Eastside", group_by="person"), await t.data_status(tb)])
    assert not [v for v in tr.pii_values() if v in out]


def test_the_tracker_in_the_settings():
    prog = {"name": "P", "committee_id": 1, "offices": ["A", "B"], "precincts": {"A": [101, "102"], "B": ["201"]}}
    cfg = Config.from_mapping({"programs": [prog]})
    assert cfg.pull.precincts and cfg.programs[0].office_of_precinct == {"101": "A", "102": "A", "201": "B"}
    assert not Config.from_mapping({"programs": [{k: v for k, v in prog.items() if k != "precincts"}]}).pull.precincts
    for bad, why in (({"precincts": {"A": ["101"], "B": ["101"]}}, "both A and B"),
                     ({"precincts": {"C": ["101"]}}, "isn't an office")):
        with pytest.raises(ConfigError, match=why):
            Config.from_mapping({"programs": [prog | bad]})


def _program(**kw):
    return {"programs": [{"name": "P", "committee_id": 1, "offices": ["A", "B"]} | kw]}


def test_the_precincts_come_from_the_tracker_files(tmp_path):
    (tmp_path / "a.csv").write_text("\ufeffFall tracker,,\n,,\nCounty, PRECINCT ,Target doors\nOak,0101,300\nOak,,\n,,\nOak,0102A,200\n"
                                    "Oak,0101,50\nTotal,3,500\nOak,Grand Total,500\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text("Precinct\n201\n")
    (tmp_path / "s.toml").write_text('''[[programs]]
name = "P"
committee_id = 1
offices = ["A", "B"]
tracker_link = "https://sheets.example.org/t"
[programs.precincts]
A = ["0103"]
[programs.tracker_files]
A = "a.csv"
B = "b.csv"
''')
    cfg = Config.load(tmp_path / "s.toml")                                # the paths start at the settings file
    assert cfg.programs[0].precincts == {"A": ("0103", "0101", "0102A"), "B": ("201",)} and cfg.pull.precincts
    assert cfg.programs[0].tracker_link == "https://sheets.example.org/t"


def test_a_tracker_that_cant_be_used_says_why(tmp_path):
    for name, text in {"none": "County,Pct\nOak,101\n", "empty": "County,Precinct\nTotal,\n", "a": "Precinct\n101\n", "b": "Precinct\n101\n"}.items():
        (tmp_path / f"{name}.csv").write_text(text)
    for files, why in (({"A": "none.csv"}, "none.csv has no column headed Precinct"), ({"A": "empty.csv"}, "lists no precincts"),
                       ({"A": "gone.csv"}, "can't read the tracker file"), ({"C": "a.csv"}, "isn't an office"),
                       ({"A": "a.csv", "B": "b.csv"}, "precinct 101 is under both A and B")):
        with pytest.raises(ConfigError, match=why):
            Config.from_mapping(_program(tracker_files=files), tmp_path)
    for url in ("http://sheets.example.org", "javascript:alert(1)", 'https://x.org/"onclick=1'):
        with pytest.raises(ConfigError, match="tracker_link for P"):
            Config.from_mapping(_program(tracker_link=url))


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


@pytest.fixture
def web(store, programs, audit_path):
    review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", follow_redirects=True) as c:
        c.get("/p/0")
        yield c, review
    httpd.shutdown()
    httpd.server_close()


def _text(page: str) -> str:
    page = re.sub(r"<b class=ofc[^>]*>([^<]*)</b>", r"\1", page)         # an office's name in its colour is still its name
    return h.unescape(re.sub(r"(?s)<script.*?</script>|<style.*?</style>", "", page))


def test_results_opens_with_the_warnings_and_they_have_nothing_to_tap(web):
    c, _ = web
    page = _text(c.get("/p/0/results").text)
    order = [page.index(x) for x in ("Out of target precinct <small>120 doors", "All 120 doors on list 35536745-88712 (Harbor turf 12)",
                                     "walked by Theo Brandt 62 and Wren Oduya 58", "Needs your answer <small>2<",
                                     "Is Dana yours?", "doors by 16 people", "By day")]
    assert order == sorted(order) and page.count("rvrow outof") == 1
    top = page[order[0]:page.index("Needs your answer")]
    assert "<form" not in top and "<button" not in top and top.count(TRACKER) == 1
    assert "<b>120</b> out of target precinct, not counted: Theo Brandt 62, Wren Oduya 58<" in page
    assert "Lena" not in top and not CAUSE.search(page)
    totals = re.findall(r"<td><b>(\d+)</b></td>", page[page.index("<b>All</b></td>"):])
    want = [tr.doors("standard", start="2026-09-01", end="2026-10-31", office=o) for o in (*rb.PROGRAMS[0]["offices"], None)]
    assert [int(x) for x in totals[:4]] == want


def test_the_chat_prints_the_warning_under_the_answer(web):
    c, review = web

    def ask(q):
        return _text(c.post("/p/0/chat/ask", data={"csrf": review.csrf, "q": q}, headers={"X-Chat": "1"}).json()["html"])

    out = ask("How did Eastside do yesterday?")
    said, because = re.search(r'<div class="msg bot">(.*?)<p class=because>(.*?)</p>', out, re.S).groups()
    assert said == ("<p>Eastside on Oct 15: 391 doors of a 420 goal (93%), 46 contacts (11.8%), from 5 people.</p>"
                    "<p>1 person walking with Eastside isn't reviewed yet.</p>")
    assert re.sub(r"<[^>]+>|\s?\u2197\ufe0e", "", because) == (
        "Counted because their accounts were made on Eastside's account page, and the doors are in Eastside's precincts, except 5 "
        "with no precinct in VAN, which count for the account's office")
    assert "rvrow outof" not in out and "rvrow stray" in out
    out = ask("How did Harbor do yesterday?")
    card = re.search(r'<div class="msg bot review"><p class=tag>Out of target precinct.*?</div></div></div>', out, re.S).group(0)
    assert "<form" not in card and TRACKER in card and "walked by Theo Brandt 62 and Wren Oduya 58." in card
    assert "Harbor on Oct 15: 477 doors" in out
    assert "the account pages for" in out and "the doors are in Harbor's precincts" in out and not CAUSE.search(out)


def test_the_accounts_tab_says_which_office_a_door_counts_for(web):
    page = _text(web[0].get("/p/0/roster").text)
    assert "Its doors in your target precincts count, for the office that has the precinct." in page
    assert ">NSF_June Okafor</a>, Sep 24<" in page and ">NSF_Ben Corliss</a>, by June Okafor, Sep 25<" in page
    assert "doors<br>62 out of target" in page and "doors<br>58 out of target" in page and page.count(" out of target<") == 2 and "counts for that office" not in page


def test_the_tracker_is_a_spreadsheet_and_not_a_page_here(web, programs):
    c, review = web
    old = c.get("/p/0/roster?part=precincts")
    assert old.status_code == 200 and old.url.path == "/p/0/roster" and not old.url.query and "account page" in old.text
    for path in ("roster", "results", "decisions"):
        assert "Precincts</a>" not in c.get(f"/p/0/{path}").text and "part=precincts" not in c.get(f"/p/0/{path}").text
    assert "with no precinct in VAN, so not placed" in c.get("/p/0/results").text
    review.programs[0] = replace(programs[0], tracker_link="")                 # no address: a plain word
    page = c.get("/p/0/results").text
    assert page.count("Update the tracker to include") == 1 and ">tracker" not in page


def test_the_tracker_is_a_link_in_an_answer_too():
    link = page_link("https://sheets.example.org/a?b=1&c=2", "tracker")
    said = _md("They don't count. Update the tracker to include it. [The tracker](https://evil.example/x)",
               tracker="https://sheets.example.org/a?b=1&c=2")
    assert f"Update the {link} to include it" in said and 'href="https://evil' not in said
    assert "<a" not in _md("Update the tracker to include it.")


def test_every_list_in_the_demo_is_a_size_people_really_walk(store):
    knocked = Counter((x["u"], x["d"]) for x in store.rows(
        "SELECT canvassed_by AS u, canvass_date AS d FROM contacts WHERE deleted = 0"))
    walked: dict[int, list[tuple[int, str]]] = {}
    for x in store.rows("SELECT e.export_id AS e, substr(e.date_created, 1, 10) AS d, c.van_user_id AS u FROM minivan_exports e "
                        "JOIN minivan_canvassers c ON c.export_id = e.export_id"):
        walked.setdefault(x["e"], []).append((x["u"], x["d"]))
    assert max(len(x) for x in walked.values()) <= 4
    assert max(sum(knocked[k] for k in x) for x in walked.values()) <= 450
