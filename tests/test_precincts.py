"""The precinct a door is in decides the office it counts for, whoever knocked it. A precinct on no office's list is out
of target: those doors are in no count, and are warned about once a list a day, with no reason guessed."""

from __future__ import annotations

import html as h
import json
import re
import threading
from collections import Counter
from dataclasses import replace

import httpx
import pytest

from ngpvan_mcp import precincts as pc
from ngpvan_mcp import roster as r
from ngpvan_mcp import tools as t
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config, ConfigError
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path, with_tracker
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.rules import list_parts
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox

DAY, TODAY, LENA, OMAR, THEO, WREN = "2026-10-15", "2026-10-16", 40204, 40203, 40307, 40308
DO = "or speak with the organizers to make sure only target precincts are knocked."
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
        {"doors": 385, "contacts": 45, "contact_rate": 0.117, "people": 5}, 544, 1182)
    assert sum(got[o]["counted"]["doors"] for o in programs[0].offices) == 1182       # each door once
    # the people are the ones who knocked in that office's precincts, whichever office their account is with
    assert got["Harbor"]["counted"]["people"] == 9 and got["Harbor"]["counted_because"]["made_on_account_pages"] == {
        "Harbor": 7, "Eastside": 2}
    assert got["Harbor"]["precincts"]["knocked_here_by_people_of_other_offices"] == {"Eastside": 43}


async def test_work_in_another_offices_precincts_asks_nothing_and_flags_nothing(tb):
    for office in (None, "Eastside", "Harbor"):
        x = await _results(tb, office)
        said = json.dumps([x["precincts"]["warnings"], x["answer_lines"], x["precincts"]["in_words"]])
        assert "Lena" not in said and "Alex" not in said and "ask" not in x["precincts"]


async def test_a_person_keeps_credit_for_every_door_that_counts(tb):
    east = {g["person"]: g for g in (await _results(tb, "Eastside", group_by="person"))["groups"]}
    assert east["Lena V."]["doors"] == 83 and east["Lena V."]["counted_for_another_office"] == {"Harbor": 40}
    assert east["Omar H."]["out_of_target_precinct"] == 6                      # beside the person, not in their doors
    assert east["Omar H."]["doors"] == sum(x["CanvassedBy"] == OMAR for x in tr.counted("standard", start=DAY))
    harbor = {g["person"]: g for g in (await _results(tb, "Harbor", group_by="person"))["groups"]}
    assert harbor["Lena V."] == {"person": "Lena V.", "person_id": east["Lena V."]["person_id"], "knocked_here_from": "Eastside",
                                 "doors": 40, "contacts": harbor["Lena V."]["contacts"],
                                 "contact_rate": harbor["Lena V."]["contact_rate"]}
    pace = await t.canvasser_pace(tb, DAY, office="Eastside")
    assert next(x for x in pace["on_pace"] if x["person"] == "Lena V.")["doors"] == 83
    assert "Lena V." not in json.dumps(await t.canvasser_pace(tb, DAY, office="Harbor"))


async def test_out_of_target_doors_are_in_no_count_goal_or_pace_and_are_shown_apart(tb, programs):
    off = tr.out_of_target("standard", start=DAY)
    assert Counter(x["CanvassedBy"] for x in off) == {THEO: 62, WREN: 58, OMAR: 6}
    whole = await _results(tb)
    assert whole["counted"]["doors"] == 1308 - len(off) and whole["not_counted"]["out_of_target_precinct"] == 126
    assert "126 out of target precinct" in whole["how_counted"]
    assert sum(g["doors"] for g in (await _results(tb, group_by="office"))["groups"]) == 1182
    assert sum(g["doors"] for g in (await _results(tb, group_by="person"))["groups"]) == 1182
    assert sum(g["doors"] for g in (await _results(tb, group_by="day"))["groups"]) == 1182
    goal = await t.goal_progress(tb, DAY, office="Harbor")
    assert goal["totals"][0]["doors"] == 544 and goal["precincts"]["warnings"] == (await _results(tb, "Harbor"))["precincts"]["warnings"]
    theo = next(x for x in (await t.canvasser_pace(tb, DAY, office="Harbor"))["behind_pace"] if x["person"] == "Theo B.")
    assert (theo["doors"], theo["out_of_target_precinct"]) == (18, 62)
    assert (await _results(tb, "Northside"))["not_counted"]["out_of_target_precinct"] == 0      # other offices' people


async def test_someone_with_only_out_of_target_doors_isnt_called_idle(store, tb):
    with store.tx() as db:
        db.execute("UPDATE voter_precincts SET precinct = '511' WHERE van_id IN (SELECT van_id FROM contacts WHERE canvassed_by = ? "
                   "AND canvass_date = ?)", (THEO, DAY))
    none = (await t.canvasser_pace(tb, DAY, office="Harbor"))["roster_people_with_no_knocks"]
    assert next(x for x in none if x["person"] == "Theo B.")["out_of_target_precinct"] >= 80


# -- the tracker is updated -----------------------------------------------------------


async def test_a_precinct_added_to_the_list_counts_from_then_on_past_doors_included(store, tb, programs):
    raw = [tuple(x) for x in store.db.execute("SELECT * FROM contacts ORDER BY contact_id")]
    n = store.one("SELECT count(*) AS n FROM decisions")["n"]
    before = {o: await _doors(tb, o) for o in (None, "Eastside", "Harbor")}
    tb.programs = with_tracker(programs, {"Harbor": ["511"]})                     # Theo's and Omar's, not Wren's
    x = await _results(tb, "Harbor")
    assert x["counted"]["doors"] == before["Harbor"] + 62 + 6                      # Omar's are Harbor's now too
    assert x["precincts"]["out_of_target_precinct"]["doors"] == 58 and x["precincts"]["warnings"][0]["precincts"] == ["510"]
    assert (await _results(tb, "Eastside"))["precincts"]["warnings"] == [] and await _doors(tb, "Eastside") == before["Eastside"]
    tb.programs = with_tracker(programs, tr.ADDS)
    x = await _results(tb)
    assert x["counted"]["doors"] == 1308 and x["precincts"]["warnings"] == [] and "No doors were out of target precinct" in x["how_counted"]
    assert len(x["answer_lines"]) == 2                                             # the count and the strays
    assert await _doors(tb, "Northside", "2026-10-14") == tr.doors("standard", start="2026-10-14", office="Northside")
    assert await _doors(tb, "Harbor", "2026-10-14") == tr.doors("standard", start="2026-10-14", office="Harbor", adds=tr.ADDS)
    assert [tuple(x) for x in store.db.execute("SELECT * FROM contacts ORDER BY contact_id")] == raw
    assert store.one("SELECT count(*) AS n FROM decisions")["n"] == n              # nothing to decide or record


# -- the warnings -------------------------------------------------------------------


async def test_one_person_on_a_list(tb):
    (w,) = (await _results(tb, "Eastside"))["precincts"]["warnings"]
    assert re.fullmatch(r"6 doors out of target precinct, knocked by Omar H\. on list \d{8}-\d{5} \(Eastside turf 11\), Oct 15, in "
                        r"precinct 511\. They don't count\.", w["what"])
    assert w["do"] == f"Update the tracker to include this precinct, {DO}"


async def test_several_people_on_one_list_are_named_with_their_numbers_once(tb):
    (w,) = (await _results(tb, "Harbor", TODAY))["precincts"]["warnings"]
    assert re.match(r"40 doors out of target precinct on list \d{8}-\d{5} \(Harbor turf 1\), Oct 16", w["what"])
    assert w["what"].endswith("Oct 16, in precincts 510 and 511. Knocked by Chris D. 16, Ben C. 14 and Kofi A. 10. They don't count.")
    assert w["do"] == f"Update the tracker to include these precincts, {DO}"


async def test_a_list_mostly_out_of_target_leads_with_the_list_by_the_number_van_shows(tb):
    (w,) = (await _results(tb, "Harbor"))["precincts"]["warnings"]
    assert w["what"] == ("Most of list 35536745-88712 (Harbor turf 12) is out of target precinct: 120 of 187 doors, Oct 15, in precincts 510 and 511. "
                         "Knocked by Theo B. 62 and Wren O. 58. They don't count.")


async def test_no_warning_says_why_and_most_lists_have_none(store, programs):
    p = programs[0]
    attrs = r.Counter(store, programs).classify(p.name, "2026-09-01", "2026-10-31")
    got = pc.warnings(store, attrs, lambda x: x["first_name"])
    assert [(w["day"], w["doors"]) for w in got] == [(TODAY, 40), (DAY, 120), (DAY, 6), ("2026-10-14", 12)]
    assert not [w for w in got if CAUSE.search(w["what"] + w["do"])]


def _warn(**kw):
    return pc.warning_words({"day": DAY, "doors": 2, "of_doors_knocked_on_it": 80, "most_of_the_list": False, "lists": ["list 1-2"],
                             "people": [{"person": "Omar", "doors": 2}], "precincts": ["511"]} | kw)


def test_the_words_fit_one_door_no_list_and_several_lists():
    assert _warn(doors=1, lists=[]) == "1 door out of target precinct, knocked by Omar, Oct 15, in precinct 511. It doesn't count."
    assert _warn(lists=["list 1-2", "list 3-4"]) == (
        "2 doors out of target precinct, knocked by Omar, who was sent 2 lists that day (list 1-2 and list 3-4), Oct 15, in precinct "
        "511. They don't count.")
    assert _warn(doors=61, of_doors_knocked_on_it=84, most_of_the_list=True) == (
        "Most of list 1-2 is out of target precinct: 61 of 84 doors, Oct 15, in precinct 511. Knocked by Omar. They don't count.")


@pytest.mark.parametrize("name,words", [
    ("List 35536745-88712 (Eastside turf 11)", "list 35536745-88712 (Eastside turf 11)"),
    ("List 35536745-88712", "list 35536745-88712"), ("Eastside turf 11 35536745-88712", "list 35536745-88712 (Eastside turf 11)"),
    ("Eastside turf 11", "list Eastside turf 11"), ("Turf 10-12", "list Turf 10-12"), (None, "a list with no name")])
def test_a_list_is_its_number_and_name_and_never_the_exports_own_id(name, words):
    assert pc.list_words(name) == words


def test_every_demo_list_has_its_own_number_in_vans_form():
    names = [e["name"] for e in rb.committee_data()["minivanExports"]]
    assert all(re.fullmatch(r"List \d{8}-\d{5} \(.+\)", x) for x in names) and len({x.split()[1] for x in names}) == len(names)


async def test_someone_sent_two_lists_isnt_laid_to_either(store, tb):
    with store.tx() as db:
        db.execute("INSERT INTO minivan_canvassers (export_id, van_user_id) SELECT max(export_id), ? FROM minivan_exports WHERE "
                   "name LIKE '%(Eastside turf 10)' AND substr(date_created, 1, 10) = ?", (OMAR, DAY))
    (w,) = (await _results(tb, "Eastside"))["precincts"]["warnings"]
    assert w["list_id"] is None and "who was sent 2 lists that day" in w["what"]


# -- what stays with the account's office ---------------------------------------------


async def test_a_door_with_no_precinct_stays_with_the_accounts_office_and_is_shown(tb):
    x = await _results(tb, "Eastside")
    k = sum(rb.precinct_name(v["VanID"]) is None for v in tr.counted("standard", start=DAY, office="Eastside"))
    assert x["precincts"]["unplaced"] == k == 5 and "5 counted doors with no precinct in VAN, so not placed" in x["how_counted"]
    assert x["counted_because"]["no_precinct_so_left_with_the_accounts_office"] == 5


async def test_with_no_precinct_list_a_program_counts_by_the_accounts_office_as_before(tb, programs):
    tb.programs = [replace(programs[0], precincts={}), programs[1]]
    east = await _results(tb, "Eastside")
    assert east["counted"]["doors"] == 434 and await _doors(tb, "Harbor") == 621 and await _doors(tb) == 1308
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
        db.executemany("UPDATE voter_precincts SET precinct = ? WHERE van_id = ?", [("511" if i < 10 else "301", v)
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


def test_each_list_belongs_to_the_office_its_doors_are_in(store, programs):
    own = {e: (list_parts(n)[1], o) for e, (n, o) in pc.list_offices(store, programs[0], DAY).items()}
    assert {n: o for n, o in own.values() if "turf" in n and o} == {
        f"{o} turf {10 + i}": o for o, k in (("Northside", 2), ("Eastside", 2), ("Harbor", 2)) for i in range(k)}
    assert "Harbor turf 12" in {n for n, o in own.values() if o is None}       # mostly on no office's list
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
    return h.unescape(re.sub(r"(?s)<script.*?</script>|<style.*?</style>", "", page))


def test_results_opens_with_the_warnings_and_they_have_nothing_to_tap(web):
    c, _ = web
    page = _text(c.get("/p/0/results").text)
    order = [page.index(x) for x in ("Out of target precinct <small>178 doors", "(Harbor turf 1), Oct 16", "Most of list 35536745-88712 (Harbor turf 12)",
                                     "knocked by Omar Haddad", "knocked by Priya Sandoval", "Needs your answer <small>2<",
                                     "Is Dana yours?", "doors by 16 people", "By day")]
    assert order == sorted(order) and page.count("rvrow outof") == 4
    top = page[order[0]:page.index("Needs your answer")]
    assert "<form" not in top and "<button" not in top and top.count('href="/p/0/roster?part=precincts">tracker</a>') == 4
    assert "Lena" not in top and not CAUSE.search(page)
    totals = re.findall(r"<td><b>(\d+)</b></td>", page[page.index("<b>All</b></td>"):])
    want = [tr.doors("standard", start="2026-09-01", end="2026-10-31", office=o) for o in (*rb.PROGRAMS[0]["offices"], None)]
    assert [int(x) for x in totals[:4]] == want


def test_the_chat_prints_the_warning_under_the_answer(web):
    c, review = web

    def ask(q):
        return h.unescape(c.post("/p/0/chat/ask", data={"csrf": review.csrf, "q": q}, headers={"X-Chat": "1"}).json()["html"])

    out = ask("How did Eastside do yesterday?")
    said, because = re.search(r'<div class="msg bot">(.*?)<p class=because>(.*?)</p>', out, re.S).groups()
    assert said == ("<p>Eastside on Oct 15: 385 doors, 45 contacts (11.7%), from 5 people.</p><p>6 doors by Eastside's people were out "
                    "of target precinct, so they don't count.</p><p>1 person walking with Eastside isn't reviewed yet.</p>")
    assert re.sub(r"<[^>]+>|\s?\u2197\ufe0e", "", because) == (
        "Counted because their accounts were made on Eastside's account page, and the doors are in Eastside's precincts, except 5 "
        "with no precinct in VAN, which count for the account's office")
    assert out.index("rvrow outof") < out.index("rvrow stray") and re.search(
        r"knocked by Omar Haddad on list \d{8}-\d{5} \(Eastside turf 11\), Oct 15", out)
    card = re.search(r'<div class="msg bot review"><p class=tag>Out of target precinct.*?</div></div></div>', out, re.S).group(0)
    assert "<form" not in card and 'part=precincts">tracker</a>' in card
    out = ask("How did Harbor do yesterday?")
    assert "Harbor on Oct 15: 544 doors" in out and "Knocked by Theo Brandt 62 and Wren Oduya 58." in out
    assert "the account pages for" in out and "the doors are in Harbor's precincts" in out and not CAUSE.search(out)


def test_the_accounts_tab_says_which_office_a_door_counts_for(web):
    page = _text(web[0].get("/p/0/roster").text)
    assert "Its doors in your target precincts count, for the office that has the precinct." in page
    assert "doors<br>58 out of target" in page and "counts for that office" not in page


def test_the_precincts_page_shows_the_tracker(web, programs):
    c, _ = web
    page = c.get("/p/0/roster?part=precincts").text
    counts = Counter(rb.precinct_name(x["VanID"]) for x in tr.counted("standard", start="2026-09-01", end="2026-10-31"))
    for ps in programs[0].precincts.values():
        for x in ps:
            assert f"<b>{x}</b><small>{counts[x]:,}</small>" in page
    assert "Out of target precinct <small>178 doors" in page and "Precinct <b>511</b>: 12 doors by Priya Sandoval" in page
    assert "so they don't count" in h.unescape(page)
    assert "No precinct tracker" in c.get("/p/1/roster?part=precincts").text


def test_every_list_in_the_demo_is_a_size_people_really_walk(store):
    knocked = Counter((x["u"], x["d"]) for x in store.rows(
        "SELECT canvassed_by AS u, canvass_date AS d FROM contacts WHERE deleted = 0"))
    walked: dict[int, list[tuple[int, str]]] = {}
    for x in store.rows("SELECT e.export_id AS e, substr(e.date_created, 1, 10) AS d, c.van_user_id AS u FROM minivan_exports e "
                        "JOIN minivan_canvassers c ON c.export_id = e.export_id"):
        walked.setdefault(x["e"], []).append((x["u"], x["d"]))
    assert max(len(x) for x in walked.values()) <= 4
    assert max(sum(knocked[k] for k in x) for x in walked.values()) <= 450
