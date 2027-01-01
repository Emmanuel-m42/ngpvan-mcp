"""The charts: every number on one is in the tool's own result, and nothing the chart leaves out goes missing."""

from __future__ import annotations

import json
import math
import re
from dataclasses import replace
from html import unescape

import pytest
from mcp import Client

from ngpvan_mcp import chart_app, charts
from ngpvan_mcp.answers import FEW, percent_words
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.charts import HUES, _highest, card, chart
from ngpvan_mcp.chat import Chat, Item, _charted
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_programs, demo_store_path
from ngpvan_mcp.names import plural
from ngpvan_mcp.precincts import day_words
from ngpvan_mcp.programs import MEANS
from ngpvan_mcp.server import _cap, build_server
from ngpvan_mcp.store import Store

ALL = {"start_date": "2026-09-28", "end_date": "2026-10-16", "program": rb.NS}
WEEK = ALL | {"start_date": "2026-10-12"}
SURVEY, CODES = "survey_results", "activist_codes_applied"
CHARTED = {
    "overview": (SURVEY, ALL),
    "support": (SURVEY, ALL | {"question": "Mayor support"}),
    "issue": (SURVEY, ALL | {"question": "Most important issue"}),
    "yes or no": (SURVEY, ALL | {"question": "Yard sign"}),
    "one answer": (SURVEY, ALL | {"question": "Vote plan", "answer": "Will vote but no plan"}),
    "opposition": (SURVEY, ALL | {"answer": "opposition"}),
    "opposition by office": (SURVEY, ALL | {"answer": "opposition", "group_by": "office"}),
    "among": (SURVEY, ALL | {"question": "Most important issue", "among_answer": "undecided"}),
    "weeks": (SURVEY, ALL | {"question": "Mayor support", "group_by": "week"}),
    "offices": (SURVEY, ALL | {"question": "Mayor support", "group_by": "office"}),
    "precincts": (SURVEY, ALL | {"question": "Mayor support", "group_by": "precinct"}),
    "canvassers": (SURVEY, ALL | {"question": "Yard sign", "group_by": "person"}),
    "codes": (CODES, ALL),
    "codes by week": (CODES, ALL | {"group": "Follow up", "group_by": "week"}),
    "codes by precinct": (CODES, ALL | {"group": "Follow up", "group_by": "precinct"}),
    "codes by canvasser": (CODES, ALL | {"group": "Follow up", "group_by": "person"}),
    "no answers": ("conversations_without_answers", ALL),
    "stand apart": ("compare_canvassers", ALL),
    "doors by office": ("program_results", WEEK | {"group_by": "office"}),
    "doors by canvasser": ("program_results", WEEK | {"group_by": "person"}),
    "doors by day": ("program_results", WEEK | {"group_by": "day"}),
    "goal": ("goal_progress", WEEK),
    "pace": ("canvasser_pace", WEEK),
}
PLAIN = {       # one number, or nobody to compare: the sentence says it
    "one code": (CODES, ALL | {"code": "Renter"}),
    "nobody apart": ("compare_canvassers", ALL | {"question": "Yard sign"}),
    "total doors": ("program_results", WEEK),
    "one office's goal": ("goal_progress", WEEK | {"office": "Eastside"}),
}


@pytest.fixture(scope="module")
def server():
    store = Store(demo_store_path("standard"), read_only=True)
    yield build_server(Config(audit_log=None), store, demo_programs(), AuditLog(None))
    store.close()


async def call(server, tool, args):
    async with Client(server) as c:
        got = await c.call_tool(tool, args)
    assert not got.is_error, got.content[0].text
    return got, json.loads(got.content[0].text)


def words(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def numbers(value) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", json.dumps(value).replace(",", "")))


@pytest.mark.parametrize("name", CHARTED)
async def test_a_chart_shows_only_counts_from_the_result(server, name):
    """Counts, days and changes in points. The shares are checked against their counts in the tests below."""
    tool, args = CHARTED[name]
    _, x = await call(server, tool, args)
    drawn = chart(tool, x)
    counts = re.sub(r"[\d.]+%", "", words(drawn.html).replace(",", ""))
    # What the chart adds up itself: how many rows are folded, who is under pace and the rest, and the offices' goals together.
    counts = re.sub(r"\b\d+ more\b|^\d+ of \d+ canvassers|The other \d+|The rest \d+|\d+ a day|\d+ of \d+ doors\.", "", counts)
    assert numbers(counts) <= numbers(x) | {str(FEW)}
    assert all(0 < float(w) <= 100 for w in re.findall(r"width:([\d.]+)%", drawn.html))


@pytest.mark.parametrize("name", ["precincts", "canvassers"])
async def test_each_groups_share_is_of_its_own_people(server, name):
    _, x = await call(server, *CHARTED[name])
    text = words(chart(SURVEY, x).html)
    for g in x["groups"]:
        word = next(k for k, v in g.items() if isinstance(v, dict))
        both = rf" (?:under )?{g['oppose']['percent']}%" if "oppose" in g else ""
        of = f"of {g['people_who_answered']:,}" if both else f"{g[word]['people']:,} of {g['people_who_answered']:,}"
        assert re.search(rf"{re.escape(g['office'])} {of} (?:under )?{g[word]['percent']}%{both}", text), g


async def test_people_with_no_precinct_are_a_row_in_each_office_and_never_the_headline(server):
    _, x = await call(server, *CHARTED["precincts"])
    nowhere = [g for g in x["groups"] if g["precinct"] == "no precinct in VAN"]
    assert len({g["office"] for g in nowhere}) == len(nowhere) > 1
    first = words(chart(SURVEY, x).html)
    assert all(f"No precinct in VAN, {g['office']} of {g['people_who_answered']}" in first for g in nowhere)
    for g in nowhere:           # plenty of them, and all in support: still no place to send anyone
        g |= {"people_who_answered": 900, "support": {"people": 900, "percent": 100}, "oppose": {"people": 0, "percent": 0},
              "undecided": {"people": 0, "percent": 0}}
        g.pop("too_few_to_read_much_into", None)
    x["counted"]["people_who_answered"] = sum(g["people_who_answered"] for g in x["groups"])
    head = re.search(r"<p class=ch>(.*?)</p>", chart(SURVEY, x).html, re.S)[1]
    assert "100%" not in head and "in VAN" not in head and "Precinct" in head
    _, y = await call(server, CODES, ALL | {"group": "Follow up", "group_by": "precinct"})
    got = words(chart(CODES, y).html)
    assert all(((f"Precinct {g['precinct']}" if g["precinct"].isdigit() else "No precinct in VAN") + f", {g['office']}") in got for g in y["groups"])


@pytest.mark.parametrize("answer", [None, "oppose"])
async def test_an_offices_card_has_support_undecided_opposition_and_the_rest(server, answer):
    _, x = await call(server, SURVEY, CHARTED["offices"][1] | ({"answer": answer} if answer else {}))
    cards = {words(c).split()[0]: words(c) for c in chart(SURVEY, x).html.split("<section class=pc>")[1:]}
    assert set(cards) == {g["office"] for g in x["groups"]} and len(cards) == 3
    for g in x["groups"]:
        text, n, left = cards[g["office"]], g["people_who_answered"], g["people_who_answered"]
        assert f"{g['office']} {n:,} people" in text
        for word in MEANS:
            assert f" {word.capitalize()} {g[word]['people']:,} {g[word]['percent']}%" in text
            left -= g[word]["people"]
        assert f" The rest {left} " in text


def turns(html: str) -> list[float]:
    """Each slice's share of the circle, from the two ends of its outer edge."""
    out = []
    for x1, y1, x2, y2 in re.findall(r'd="M([\d.]+) ([\d.]+)A84 84 0 [01] 1 ([\d.]+) ([\d.]+)L', html):
        a, b = (math.atan2(float(x) - 90, 90 - float(y)) / (2 * math.pi) for x, y in ((x1, y1), (x2, y2)))
        out.append((b - a) % 1)
    return out


@pytest.mark.parametrize("name", ["support", "issue", "yes or no", "one answer", "among"])
async def test_a_slice_is_as_big_as_its_share(server, name):
    _, x = await call(server, *CHARTED[name])
    html, n = chart(SURVEY, x).html, x["counted"]["people_who_answered"]
    shares = [int(k.replace(",", "")) / n for k in re.findall(r"<td>([\d,]+)</td><td>", html.split("<details>")[0])]
    drawn = turns(html)
    folded = [1 - sum(shares)] if "<details>" in html else []
    assert len(drawn) == len(shares + folded) and sum(drawn) == pytest.approx(1, abs=0.06)
    assert all(d == pytest.approx(s, abs=0.006) for d, s in zip(drawn, shares + folded, strict=True))


async def test_red_is_only_ever_opposition(server):
    _, x = await call(server, *CHARTED["overview"])
    red = {}
    for c in chart(SURVEY, x).html.split("<section class=pc>")[1:]:
        for color, answer in re.findall(r'<th scope=row><i style="background:(#\w+)"></i><span>([^<]+)', c):
            if color in HUES["oppose"]:
                red.setdefault(answer, []).append(color)
    # Nobody chose Strong oppose on the second ask, and Lean oppose is still the lighter red there.
    assert red == {"Lean oppose": [HUES["oppose"][1]] * 2, "Strong oppose": [HUES["oppose"][0]]}


async def test_asking_for_support_alone_still_shows_the_opposition(server):
    _, x = await call(server, SURVEY, ALL | {"answer": "support"})
    c, html = x["counted"], chart(SURVEY, x).html
    assert words(html).startswith(f"Support: {c['support']['percent']}% ") and "class=dim" not in html
    assert " ".join(f"{c[w]['percent']}% {w.capitalize()} {c[w]['people']:,}" for w in MEANS) in words(html)
    _, x = await call(server, SURVEY, ALL | {"question": "Mayor support", "answer": "Lean support"})
    assert chart(SURVEY, x).html.count("<tr class=dim>") == len(x["counted"]["answers"]) - 1      # one answer by name stands out


async def test_nothing_is_called_opposition_until_the_settings_say_so(server):
    _, x = await call(server, *CHARTED["support"])
    del x["counted"]["oppose"]
    for a in x["counted"]["answers"]:
        if a.get("means") == "oppose":
            del a["means"]
    html = chart(SURVEY, x).html
    assert "<span>Oppose</span>" not in html and not any(red in html for red in HUES["oppose"]) and "Lean oppose" in html


@pytest.mark.parametrize("of,says", [
    ([("North", 70, 100), ("South", 57, 100), ("East", 64, 100)], "Highest support: North, 70%"),
    ([("North", 70, 100), ("South", 57, 100), ("East", 20, 22)], "Highest support: North, 70%"),
    ([("North", 70, 100), ("South", 57, 100), ("East", 68, 100)], "Highest support: North and East"),
    ([("Precinct 1", 70, 100), ("Precinct 2", 57, 100), ("Precinct 3", 70, 100)], "Highest support: Precincts 1 and 3"),
    ([("North", 70, 100), ("South", 57, 100), ("East", 68, 100), ("West", 69, 100)], "Highest support: 3 offices, 68% to 70%"),
    ([("North", 8, 100), ("South", 7, 100), ("East", 8, 100)], "Support: 7% to 8% everywhere"),
    ([("North", 8, 100), ("South", 8, 100)], "Support: 8% everywhere"),
    ([("North", 8, 100), ("South", 7, 100), ("East", 6, 20)], f"Support: 7% to 8% where {FEW} or more answered"),
    ([("North", 1, 401), ("South", 1, 401)], "Support: under 1% everywhere"),        # somebody isn't nobody
    ([("North", 1, 401), ("South", 0, 401)], "Support: under 1% everywhere"),
    ([("North", 8, 401), ("South", 0, 401)], "Support: 0% to 2% everywhere"),
    ([("North", 0, 400), ("South", 0, 400)], "Support: 0% everywhere"),
])
def test_a_near_tie_has_no_winner(of, says):
    assert _highest("support", of, "offices") == says


def test_an_answer_only_called_oppose_gets_no_headline_about_opposition():
    of = [("North", 70, 100), ("South", 57, 100)]
    assert _highest("oppose", of, "offices") == "Most opposed: North, 70%"
    assert _highest("oppose", of, "offices", meant=False) == "oppose: highest in North, 70%"


@pytest.mark.parametrize("name", PLAIN)
async def test_nothing_to_compare_gets_no_chart(server, name):
    tool, args = PLAIN[name]
    _, x = await call(server, tool, args)
    assert chart(tool, x) is None
    assert unescape(re.sub("<[^>]+>", "", card(tool, x))) == x["answer_lines"][0]


async def test_a_support_chart_has_every_answer_in_the_scripts_order_with_its_share(server):
    _, x = await call(server, *CHARTED["support"])
    c, text = x["counted"], words(chart(SURVEY, x).html)
    assert " ".join(f"{c[w]['percent']}% {w.capitalize()} {c[w]['people']:,}" for w in MEANS) in text
    at = -1
    for a in c["answers"]:
        row = f" {a['answer']} {a['people']:,} {a['percent']}%"
        assert text.find(row) > at, row
        at = text.find(row)


async def test_doors_and_goals_match_their_rows(server):
    _, x = await call(server, *CHARTED["doors by office"])
    text = words(chart("program_results", x).html)
    assert text.startswith(f"{x['counted']['doors']:,} doors, ")
    for g in x["groups"]:
        assert re.search(rf"{g['office']} {g['contacts']:,} contacts, \d+% {g['doors']:,}", text)
    _, x = await call(server, *CHARTED["goal"])
    text = words(chart("goal_progress", x).html)
    done, goal = (sum(g[k] for g in x["totals"]) for k in ("doors_on_days_with_a_goal", "door_goal"))
    assert f"{done:,} of {goal:,} doors" in text and text.startswith(f"{100 * done / goal:.0f}% of the door goal")


async def test_pace_shows_who_is_under_it_and_the_rest_as_one(server):
    _, x = await call(server, *CHARTED["pace"])
    text = words(chart("canvasser_pace", x).html)
    slow, rest = x["behind_pace"], x["on_pace"]
    assert text.startswith(f"{len(slow)} of {len(slow) + len(rest)} canvassers under {x['pace_target_doors_per_day_worked']} doors a day")
    assert all(p["person"] in text for p in slow) and not any(p["person"] in text for p in rest)
    average = re.search(r"averaged (\d+) a day", "\n".join(x["answer_lines"]))[1]
    assert f"The other {len(rest)} {average} a day" in text


async def test_canvassers_are_not_ranked_by_their_answers(server):
    _, x = await call(server, *CHARTED["canvassers"])
    for x in (x, (await call(server, SURVEY, ALL | {"question": "Mayor support", "group_by": "person"}))[1]):
        text = words(chart(SURVEY, x).html)
        most = sorted(x["groups"], key=lambda g: -g["people_who_answered"])
        at = [text.index(f"{g['person']}, {g['office']}") for g in most]
        assert at == sorted(at) and "ighest" not in text and "Most people first." in text
    assert most == x["groups"]        # the tool lists them the same way


async def test_weeks_only_call_a_change_when_the_tool_does(server):
    _, x = await call(server, *CHARTED["weeks"])
    html = chart(SURVEY, x).html
    lines = {(s["of"], m["answer"]): s.get("first_to_last", "").startswith("more than chance") for m in x["weeks"] for s in m["series"]
             if m["answer"] != "undecided"}
    shown = {(unescape(re.search("<b>([^<]+)</b>", part)[1]), word): not faint
             for part in html.split("<div class=wk>")[1:] for word, faint in re.findall(r'<g class="(\w+)( chance)?">', part)}
    assert shown == lines and {k for k, sure in lines.items() if sure} == {("Harbor", "support")}
    head = [unescape(h) for h in re.findall("<span>([^<]+)</span>", html.split("</p>")[0])]
    by = next(s for s in x["weeks"][0]["series"] if s["of"] == "Harbor")["change_in_points_first_to_last"]
    assert head == [f"Support: up {by} points in Harbor", "Opposition: no clear change"]


async def test_the_programs_own_clear_change_is_the_headline(server):
    """Found in review: two offices moved too little to be sure of and the program clearly did, and the headline said "no clear
    change" over a line that says it is one."""
    _, x = await call(server, *CHARTED["weeks"])
    whole, *offices = x["weeks"][0]["series"]
    sure, unsure = (next(s["first_to_last"] for s in offices if s["first_to_last"].startswith(w)) for w in ("more", "no more"))
    assert whole["of"] == rb.NS and whole["change_in_points_first_to_last"] == 6
    whole["first_to_last"] = sure
    headline = lambda: unescape(re.search("<span>([^<]+)</span>", chart(SURVEY, x).html)[1])  # noqa: E731
    assert headline() == "Support: up 6 points, up 18 points in Harbor"
    for s in offices:
        s["first_to_last"] = unsure
    assert headline() == "Support: up 6 points"
    whole["first_to_last"] = unsure
    assert headline() == "Support: no clear change"


async def test_a_share_somebody_gave_is_never_0_percent(server):
    """Found in review: one person of 300 was "0%" on a week's dot and beside a canvasser who stands apart."""
    _, x = await call(server, *CHARTED["weeks"])
    one = x["weeks"][0]["series"][0]
    one["people"][0], one["people_who_answered"][0], one["percent"][0] = 1, 300, 0
    assert ">under 1%</text>" in chart(SURVEY, x).html and ">0%<" not in chart(SURVEY, x).html
    one["people"][0] = 0
    assert ">0%</text>" in chart(SURVEY, x).html
    tool, args = CHARTED["stand apart"]
    _, x = await call(server, tool, args)
    p = x["stand_apart"][0]
    word = next(w for w, v in p.items() if isinstance(v, dict) and v.get("stands_apart"))
    p[word] |= {"rest_people": 1, "rest_percent": 0}
    p["rest_who_answered"] = 300
    assert "<b>under 1%</b>" in chart(tool, x).html and "<b>0%</b>" not in chart(tool, x).html


async def test_a_week_with_a_few_people_is_an_open_dot(server):
    _, whole = await call(server, *CHARTED["weeks"])
    assert "class=few" not in chart(SURVEY, whole).html and "open dot" not in chart(SURVEY, whole).html
    _, x = await call(server, SURVEY, ALL | {"question": "Mayor support", "group_by": "week", "office": "Harbor",
                                             "start_date": "2026-10-07", "end_date": "2026-10-12"})
    html = chart(SURVEY, x).html
    few = [0 < n < FEW for m in x["weeks"] if m["answer"] != "undecided" for s in m["series"] for n in s["people_who_answered"] if n]
    assert any(few) and [bool(m) for m in re.findall(r"<circle( class=few)? cx", html)] == few
    assert set(few) == {True, False} and f"An open dot is a week with under {FEW} people" in html
    # Answers in only one of the weeks: a lone dot compares nothing, so the sentence says it.
    _, one = await call(server, SURVEY, ALL | {"question": "Mayor support", "group_by": "week", "office": "Harbor",
                                               "start_date": "2026-10-11", "end_date": "2026-10-12"})
    assert chart(SURVEY, one) is None and one["answer_lines"]


async def test_an_answer_nobody_gave_still_has_a_chart(server):
    """Found in review: asked about an answer with no people, the chart broke and took the sentence with it."""
    for day, says in (("2026-10-16", "Parks: 0%"), ("2026-10-15", "Only 28 people answered")):
        args = {"start_date": day, "program": rb.NS, "office": "Harbor", "question": "Most important issue", "answer": "Parks"}
        result, x = await call(server, SURVEY, args)
        assert x["counted"]["asked_about"]["people"] == 0 and x["answer_lines"]
        drawn = chart(SURVEY, x).html
        assert words(drawn).startswith(says) and "class=dim" not in drawn and drawn == result.meta[chart_app.KEY]


@pytest.mark.parametrize("name", CHARTED)
async def test_a_chart_that_breaks_never_costs_the_answer(server, name, monkeypatch, caplog):
    tool, args = CHARTED[name]
    drawing = {SURVEY: "_survey", CODES: "_codes", "conversations_without_answers": "_no_answers", "compare_canvassers": "_compare",
               "program_results": "_doors", "goal_progress": "_goal", "canvasser_pace": "_pace"}[tool]
    monkeypatch.setattr(charts, drawing, lambda x: {}["Priya S."])
    result, x = await call(server, tool, args)
    assert not result.is_error and x["answer_lines"] and words(result.meta[chart_app.KEY]) == " ".join(x["answer_lines"][0].split())
    it = Item("answer", "\n".join(x["answer_lines"]), [{"name": tool, "arguments": args, "is_error": False, "result": json.dumps(x)}])
    assert _charted(it) == ([], it.text, "")
    assert f"No chart for {tool}: KeyError" in caplog.text and "Priya" not in caplog.text       # the log has nothing from the data


async def test_a_fault_in_folding_never_costs_the_answer_either(server, monkeypatch, caplog):
    _, x = await call(server, *CHARTED["doors by office"])
    it = answer(x, *x["answer_lines"])
    assert _charted(it)[0]
    monkeypatch.setattr("ngpvan_mcp.chat._only_a_title", lambda *a: 1 / 0)
    it.text += "\nBy office:"
    assert _charted(it) == ([], it.text, "")
    assert "ZeroDivisionError" in caplog.text and "Northside" not in caplog.text


@pytest.mark.parametrize("name", CHARTED)
async def test_a_result_the_server_cut_short_never_gets_a_headline_about_the_rest(server, name):
    """Found in review: with long lists cut, a headline was worked out from what was left: "40% everywhere" over 60 precincts
    of which 20 were missing and higher, and "40 of 70 canvassers" where the sentence said 60 of 90."""
    tool, args = CHARTED[name]
    _, x = await call(server, tool, args)
    full, cuts = chart(tool, x), 0
    for most, chars in ((1, 10**6), (2, 10**6), (3, 10**6), (5, 10**6), (40, 6000), (40, 3000), (40, 1500)):
        y, cut = _cap(json.loads(json.dumps(x)), most, chars)
        if not cut or not y.get("answer_lines"):
            continue
        drawn = chart(tool, y)
        if drawn is None:
            continue
        cuts += 1
        assert set(drawn.covers) <= set(full.covers)
        head = lambda c: words(re.search(r"<p class=ch>(.*?)</p>", c.html, re.S)[1])  # noqa: E731
        groups = y.get("groups") or []
        if groups and len(groups) < len(x["groups"]):
            assert "Some rows were left out" in drawn.html and not re.search("ighest|everywhere|Most opposed|or more answered", head(drawn))
            assert not any(line.startswith("- ") for line in drawn.covers)
        elif name != "stand apart" and "questions" not in y["counted" if "counted" in y else "dates"]:
            assert head(drawn) == head(full)
    assert cuts or name in ("weeks", "pace", "support", "issue", "yes or no", "one answer", "opposition", "among", "goal")


async def test_pace_says_the_doors_it_doesnt_count(server):
    """Found in review: doors out of target precinct were only in the words, and those fold away."""
    _, x = await call(server, *CHARTED["pace"])
    p = x["behind_pace"][0]
    p["out_of_target_precinct"] = 10
    html = chart("canvasser_pace", x).html
    note = f"Not counted, because they were out of target precinct: {p['person']}, {p['office']} (10 doors)."
    assert note in words(html) and note not in words("".join(re.findall("<details>.*?</details>", html, re.S)))


async def test_pace_is_rounded_to_the_side_of_the_goal_its_on(server):
    _, x = await call(server, *CHARTED["pace"])
    x["behind_pace"][0] |= {"doors": 398, "days_worked": 5, "doors_per_day_worked": 79.6}
    text = words(chart("canvasser_pace", x).html)
    assert "79.6 a day" in text or "79.5 a day" in text
    assert " 80 a day" not in text


async def test_one_slow_canvasser_leaves_no_loose_line(server):
    _, x = await call(server, *CHARTED["pace"])
    slow, rest = x["behind_pace"], x["on_pace"]
    rest += slow[1:]
    del slow[1:]
    x["answer_lines"][0] = x["answer_lines"][0].replace(f"3 of the {len(rest) + 1} people who knocked were", f"1 of the {len(rest) + 1} people who knocked was")
    assert " 1 of the 16 people who knocked was under it:" in x["answer_lines"][0]
    assert x["answer_lines"][0] in chart("canvasser_pace", x).covers


def answer(x, *lines: str, tool: str = "program_results") -> Item:
    return Item("answer", "\n".join(lines), [{"name": tool, "arguments": {}, "is_error": False, "result": json.dumps(x)}])


def rows_of(x) -> list[str]:
    """The tool's own line for each office."""
    rows = [line for line in x["answer_lines"] if line.startswith("- ")]
    assert len(rows) == 3
    return rows


@pytest.mark.parametrize("head", [
    "Out of target precinct:", "These don't count:", "**Not counted**:", "## Outside your turf:", "Doors in nobody's precincts:", "Left out of that:",
    "These doors were on a training list.", "None of these count yet.", "- **Off target:**", "**Wrong lists**", "Somebody else's turf",
    "These doors were on the wrong lists.", "Theo sent these in. Those below were thrown away.", "By office, Oct 1 to 5:", "Northside: 135 undecided",
    "By office, 382 people:"])
async def test_rows_under_a_heading_that_says_more_stay_with_it(server, head):
    """Found in review: two rows with the chart's own numbers folded away under "Not counted:", and the heading with them."""
    _, x = await call(server, *CHARTED["offices"])
    rows = rows_of(x)
    _, beside, folded = _charted(answer(x, x["answer_lines"][0], head, *rows, tool=SURVEY))
    assert beside.splitlines()[-len(rows) - 1:] == [head, *rows] and not set(folded.splitlines()) & {head, *rows}
    # The next heading is about its own rows.
    _, beside, folded = _charted(answer(x, head, *rows, "Support by office:", *rows, tool=SURVEY))
    assert beside.splitlines() == [head, *rows] and folded.splitlines() == ["Support by office:", *rows]
    # So is an office's name as a heading, when it's under that one.
    assert _charted(answer(x, head, "**Northside:**", *rows, tool=SURVEY))[1].splitlines() == [head, "**Northside:**", *rows] or head.endswith(".")


async def test_rows_another_line_says_dont_count_stay_in_sight(server):
    _, x = await call(server, *CHARTED["offices"])
    rows, told = rows_of(x), x["answer_lines"][-1]
    for after in ("Those don't count.", "None of these are in the total.", "They were left out.", "Those were thrown away.", "- None of these count",
                  "The above don't count.", "We shouldn't use any of these."):
        assert _charted(answer(x, "By office:", *rows, after, tool=SURVEY))[2] == "", after
    assert "aren't in" in told or "no program's count" in told
    for after in ("The above don't count.", "We shouldn't use any of these."):      # with the tool's own line in between, too
        assert _charted(answer(x, "By office:", *rows, told, after, tool=SURVEY))[2] == "", after
    # Nor do rows set in under a bullet that says so, with no colon.
    under = ["- On the wrong list", *("  " + r for r in rows)]
    assert _charted(answer(x, *under, tool=SURVEY))[1:] == ("\n".join(under), "")
    # A sentence about something else doesn't hold them.
    for after in ("40 more doors were out of target precinct, so they don't count.", told,
                  "These counts cover the roster's accounts only, and 2 accounts are not reviewed yet.", "Both counts cover the roster's accounts only."):
        _, beside, folded = _charted(answer(x, "By office:", *rows, after, tool=SURVEY))
        assert beside == after and folded.splitlines() == ["By office:", *rows]


@pytest.mark.parametrize("name", ["offices", "lean support by office", "doors by office", "doors by canvasser", "doors by day"])
async def test_a_line_in_the_models_own_words_never_folds(server, name):
    """Found in review, three times in new ways: a list of words and numbers a row may have always let a wrong line fold, such as
    "Northside: 135 undecided" on a chart of doors, where 135 is the contacts."""
    tool, args = CHARTED[name] if name in CHARTED else (SURVEY, ALL | {"question": "Mayor support", "answer": "Lean support", "group_by": "office"})
    _, x = await call(server, tool, args)
    who = [g.get("person") or (day_words(g["date"]) if "date" in g else g["office"]) for g in x["groups"]]
    own = [line for g, w in zip(x["groups"], who, strict=True) for n in [g.get("doors", g.get("people_who_answered"))]
           for line in (f"- {w}: {n:,}", f"- {w}: {n:,} undecided", f"{w}, {n:,} people.", f"- **{w}**: {n:,} doors, {g.get('contacts', 0)} contacts")]
    charts, beside, folded = _charted(answer(x, x["answer_lines"][0], *own, tool=tool))
    assert len(charts) == 1 and folded in ("", x["answer_lines"][0]) and [line for line in beside.splitlines() if line in own] == own


@pytest.mark.parametrize("head", ["By office:", "**Support by office, Sep 28 to Oct 16** (survey_results):", "Here's how each office did:",
                                  "### Northstar Field's offices", "Mayor support, September 28 \u2013 October 16, 2026:"])
async def test_an_ordinary_heading_folds_with_its_rows(server, head):
    _, x = await call(server, *CHARTED["offices"])
    rows = rows_of(x)
    assert _charted(answer(x, "The week so far.", head, *rows, tool=SURVEY))[1:] == ("The week so far.", "\n".join([head, *rows]))


@pytest.mark.parametrize("name", ["support", "offices", "doors by office"])
async def test_an_answer_the_chart_shows_whole_has_nothing_under_it(server, name):
    """Found in review: the page said "(no answer)" under a chart that had all of it."""
    tool, args = CHARTED[name]
    _, x = await call(server, tool, args)
    shown = chart(tool, x).covers
    store = Store(demo_store_path("standard"), read_only=True)
    try:
        chat = Chat(store, demo_programs(), "Gil M.")
        html = chat.render(0, [answer(x, *shown, tool=tool)])
        assert shown and "no answer" not in html and "class=chart" in html and "The same numbers in words" in html
        assert "(no answer)" in chat.render(0, [Item("answer", "")])       # and a model that said nothing is still told of
    finally:
        store.close()


@pytest.mark.parametrize("name", ["precincts", "weeks", "canvassers", "offices"])
async def test_the_whole_programs_shares_are_on_the_chart_or_beside_it(server, name):
    """Found in review: the line with everyone's support, undecided and opposition folded away, and the chart had only the parts."""
    tool, args = CHARTED[name]
    _, x = await call(server, tool, args)
    drawn, line = chart(tool, x), x["answer_lines"][0]
    shares = re.findall(r"under 1%|\d+%", line)
    top = words(drawn.html.split("</p>")[0]) + " " + words(drawn.html.split("</p>")[1])
    assert shares and (line not in drawn.covers or all(s in top for s in shares))


async def test_a_question_with_a_percent_sign_keeps_its_dates_in_sight(server):
    _, x = await call(server, *CHARTED["yes or no"])
    x = json.loads(json.dumps(x).replace("Yard sign", "1% sales tax"))
    dates = "1% sales tax: first answer Oct 13."
    assert ", 1% sales tax, of the " in x["answer_lines"][0] or ", 1% sales tax" in x["answer_lines"][0]
    x["answer_lines"].append(dates)
    drawn = chart(SURVEY, x)
    assert dates not in drawn.covers and x["answer_lines"][0] in drawn.covers


async def test_offices_keep_their_whole_name_in_the_headline(server):
    _, x = await call(server, *CHARTED["offices"])
    x = json.loads(json.dumps(x).replace("Northside", "Town, North"))
    assert words(chart(SURVEY, x).html).startswith("Highest support: Town, North, ")


async def test_one_office_that_can_be_read_isnt_called_the_highest(server):
    _, x = await call(server, *CHARTED["offices"])
    for g in x["groups"][1:]:
        keep = g["people_who_answered"] * 9 // 10
        g["people_who_answered"] -= keep
        x["groups"][0]["people_who_answered"] += keep
        for w in MEANS:
            g[w]["people"] = g[w]["people"] // 20
            g[w]["percent"] = 100 * g[w]["people"] // g["people_who_answered"]
        assert g["people_who_answered"] >= FEW
        g["people_who_answered"], x["groups"][0]["people_who_answered"] = FEW - 1, x["groups"][0]["people_who_answered"] + g["people_who_answered"] - FEW + 1
    assert words(chart(SURVEY, x).html).startswith(f"Support: {x['counted']['support']['percent']}% overall Opposition: ")


@pytest.mark.parametrize(("question", "answer_", "by"), [
    ("Mayor support", "Lean support", "office"), ("Mayor support", "Not voting", "office"), ("Mayor support, second ask", "Strong oppose", "office"),
    ("Most important issue", "Transit", "office"), ("Mayor support", "Lean support", "precinct"), ("Yard sign", "Yes", "office")])
async def test_the_one_answer_asked_about_is_in_sight_for_each_office(server, question, answer_, by):
    """Found in review: asked for Lean support by office, every card had Support, Undecided and Oppose, and no Lean support."""
    _, x = await call(server, SURVEY, ALL | {"question": question, "answer": answer_, "group_by": by})
    html = re.sub(r"<details.*?</details>", "", chart(SURVEY, x).html, flags=re.S)
    assert answer_ in words(html) and "class=pc" not in html and "Undecided" not in words(html)
    shown = [words(row) for row in re.findall(r"<li.*?</li>", html, re.S)]
    groups = [g for g in x["groups"] if g["people_who_answered"]]
    for g in groups if by == "office" else groups[:0]:
        share = percent_words(g[answer_]["people"], g["people_who_answered"])
        assert f"{g['office']} {g[answer_]['people']:,} of {g['people_who_answered']:,} {share}" in shown
    assert len(shown) == len(groups) if by == "office" else len(shown) >= 6


def in_sight(drawn) -> str:
    return words(re.sub(r"<details.*?</details>", " ", drawn.html, flags=re.S))


@pytest.mark.parametrize(("answer_", "kind"), [
    ("Strong support", "support"), ("Lean support", "support"), ("Undecided", "undecided"), ("Strong oppose", "oppose"),
    ("Lean oppose", "oppose"), ("Not voting", "plain"), ("oppose", "oppose")])
@pytest.mark.parametrize("by", ["office", "precinct", "person", "week"])
async def test_one_answer_has_the_colour_of_what_it_means(server, answer_, kind, by):
    """Found in review: Strong oppose by office or by week was in support's blue, and so was Not voting."""
    _, x = await call(server, SURVEY, ALL | {"question": "Mayor support", "answer": answer_, "group_by": by})
    html = chart(SURVEY, x).html
    colours = set(re.findall(r"<[ig] class=[\"']?(support|undecided|oppose|plain|one)\b", html))
    if answer_ in ("oppose", "Undecided") and by != "week":        # asked about one side, a chart has all three
        assert colours == ({"support", "undecided", "oppose"} if by != "office" else set())
    else:
        assert colours == {kind}


@pytest.mark.parametrize("by", ["office", "precinct", "person", "week"])
async def test_an_answer_to_any_other_question_has_one_colour(server, by):
    _, x = await call(server, SURVEY, ALL | {"question": "Yard sign", "answer": "Yes", "group_by": by})
    assert set(re.findall(r"<[ig] class=[\"']?(support|undecided|oppose|plain|one)\b", chart(SURVEY, x).html)) == {"one"}


@pytest.mark.parametrize("answer_", ["Strong support", "Lean support", "Strong oppose", "Not voting"])
async def test_one_answer_by_week_has_its_own_share_of_everyone_in_sight(server, answer_):
    """Found in review: Overall had support, undecided and oppose, and not the answer asked about."""
    _, x = await call(server, SURVEY, ALL | {"question": "Mayor support", "answer": answer_, "group_by": "week"})
    c, drawn = x["counted"], chart(SURVEY, x)
    share = percent_words(c[answer_]["people"] if answer_ in c else next(a["people"] for a in c["answers"] if a["answer"] == answer_), c["people_who_answered"])
    assert f"Overall: {answer_} {share}, support " in in_sight(drawn)


@pytest.mark.parametrize(("without", "shares"), [
    ("oppose", ("support", "undecided")), ("undecided", ("support", "oppose")), ("support", ("undecided", "oppose"))])
@pytest.mark.parametrize("by", ["precinct", "person", "office"])
async def test_settings_with_two_of_the_three_lists_have_both_shares_on_every_bar(without, shares, by):
    """Found in review: with no oppose list, as settings from before there was one have none, the lines folded away with the
    undecided share, and no bar had it."""
    programs = [replace(p, survey=replace(p.survey, **{without: ()})) if p.survey else p for p in demo_programs()]
    other = build_server(Config(audit_log=None), Store(demo_store_path("standard"), read_only=True), programs, AuditLog(None))
    _, x = await call(other, SURVEY, ALL | {"question": "Mayor support", "group_by": by})
    drawn = chart(SURVEY, x)
    if by == "office":
        for w in shares:
            assert in_sight(drawn).count(f"{w.capitalize()}: ") >= 3
        return
    rows = [words(row) for row in re.findall(r"<li.*?</li>", drawn.html, re.S)]
    for g in x["groups"]:
        both = " ".join(percent_words(g[w]["people"], g["people_who_answered"]) for w in shares)
        assert any(row.endswith(f"of {g['people_who_answered']:,} {both}") for row in rows)
    assert all(f"<b class={w}>" in drawn.html for w in shares) and without not in in_sight(drawn).casefold().replace("mayor support", "")
    if by == "precinct" and without == "support":       # sorted by what the headline is about
        sure = [g for g in x["groups"] if g["people_who_answered"] >= FEW and g["precinct"][:1].isdigit()]
        most = max(sure, key=lambda g: g["oppose"]["people"] / g["people_who_answered"])
        assert "Most opposed" in in_sight(drawn) and rows[0].startswith(f"Precinct {most['precinct']}")


async def test_a_group_with_nobody_in_it_that_was_cut_is_said(server):
    """Found in review: cut to two offices, the chart lost the one where nobody answered and didn't say so."""
    _, x = await call(server, SURVEY, {"program": rb.NS, "start_date": "2026-10-10", "question": "Mayor support", "group_by": "office"})
    empty = [g for g in x["groups"] if not g["people_who_answered"]]
    assert empty and "missing here" not in in_sight(chart(SURVEY, x))
    y, cut = _cap(json.loads(json.dumps(x)), 2, 10**6)
    drawn = chart(SURVEY, y)
    assert cut and len(y["groups"]) == 2 and "Any office missing here had nobody who answered." in in_sight(drawn)
    assert not any("nobody answered" in line for line in drawn.covers)


async def test_a_yes_nobody_said_is_in_sight():
    """Found in review: with every answer No, "yes 0% (0 of 655)" folded away and the card had only No."""
    q = {"question": "Yard sign", "people_who_answered": 655, "asked_of": "supporters"}
    line = "Yard sign: yes 0% (0 of 655 supporters asked)."
    for answers, folds in (({"No": 655}, False), ({"Yes": 1, "No": 654}, True)):
        drawn = charts._overview({"people": 655, "questions": [q | {"answers": answers}]})
        assert drawn.covers(line) is folds
    c = {"question": "Yard sign", "people_who_answered": 80, "answers": [{"answer": "No", "people": 80}]}
    groups = [{"office": o, "people_who_answered": 40, "Yes": {"people": 0, "percent": 0}, "answers": {"No": 40}} for o in ("North", "South")]
    body = words(charts._groups(c, groups, False).body)
    assert body.count("Yes 0 0%") == 2 and body.count("No 40 100%") == 2


async def test_a_yes_nobody_said_makes_no_claim_about_a_change(server):
    """Found in review: with everyone saying No and nobody in the first week asked about, it was "Yes: no clear change"."""
    _, x = await call(server, SURVEY, {"program": rb.NS, "start_date": "2026-08-31", "end_date": "2026-10-16", "question": "Yard sign", "group_by": "week"})
    c, (m,) = x["counted"], x["weeks"]
    assert m["answer"] == "Yes" and "change_in_points_first_to_last" not in m["series"][0]
    yes, no = c["answers"]
    for s in m["series"]:
        s["people"], s["percent"] = [0] * len(s["people"]), [None if p is None else 0 for p in s["percent"]]
    for answers, says in (([no | {"people": c["people_who_answered"]}], "Yes: 0% overall "),
                          ([no], "Yes by week ")):          # the list was cut, so there's no telling how many said yes
        c["answers"] = answers
        text = in_sight(chart(SURVEY, x))
        assert text.startswith(says) and "change" not in text.split("Northside")[0], text[:200]
    # The same by canvasser, where the headline is always the total.
    groups = [{"person": p, "office": "North", "people_who_answered": 40, "Yes": {"people": 0, "percent": 0}} for p in ("Ann B.", "Cy D.")]
    c |= {"people_who_answered": 80}
    for answers, says in (([no | {"people": 80}], ["Yes: 0% overall"]), ([no | {"people": 50}], "80 people answered")):
        assert charts._groups(c | {"answers": answers}, groups, False).head == says


async def test_an_answer_with_no_words_logs_nothing(server, caplog):
    """Found in review: sorting out no lines at all failed each time the page was drawn, and was caught and logged."""
    _, x = await call(server, *CHARTED["offices"])
    for text in ("", " \n "):
        assert _charted(replace(answer(x, tool=SURVEY), text=text)) == ([], text, "")
    assert not caplog.records


async def test_the_contact_rate_is_the_results_own(server):
    _, x = await call(server, *CHARTED["doors by office"])
    x["counted"]["contact_rate"] = 0.123
    assert "(12.3% of doors)" in in_sight(chart("program_results", x))


async def test_canvassers_who_stand_apart_go_by_how_many_people_they_talked_to(server):
    """Found in review: they were in the order of how far apart they stand, which ranks them by what people told them."""
    _, x = await call(server, "compare_canvassers", ALL | {"end_date": "2026-10-10"})
    apart = sorted(x["stand_apart"], key=lambda p: -p["people_who_answered"])
    assert [p["person"] for p in apart] != [p["person"] for p in x["stand_apart"]]
    text = in_sight(chart("compare_canvassers", x))
    at = [text.index(f"{p['person']}, {p['office']}") for p in apart]
    assert at == sorted(at) and text.startswith(", ".join(p["person"] for p in apart[:2]))


async def test_the_share_of_a_goal_is_the_results_own(server):
    """Found in review: 1,479 of 2,040 is 72.5%, which the line rounds to 72% and the chart had as 73%."""
    _, x = await call(server, "program_results", {
        "program": rb.NS, "office": "Harbor", "start_date": "2026-10-05", "end_date": "2026-10-11", "group_by": "day"})
    assert "1,479 doors of a 2,040 goal (72%)" in x["answer_lines"][0] and "1,479 doors, 72% of the 2,040 goal" in in_sight(chart("program_results", x))


async def test_a_change_with_too_few_people_to_say_isnt_called_unclear(server):
    """Found in review: "no clear change" is for one chance could give. This one has too few people to say."""
    _, x = await call(server, SURVEY, ALL | {"question": "Mayor support", "answer": "Strong oppose", "office": "Harbor", "group_by": "week"})
    assert "too few people to say" in x["answer_lines"][1]
    assert in_sight(chart(SURVEY, x)).startswith("Strong oppose: too few people to say if it changed ")


async def test_no_change_among_too_few_people_says_so(server):
    """Found in review: a change of 0 points from a handful of people read "no change", which sounds sure."""
    _, x = await call(server, *CHARTED["weeks"])
    for m in x["weeks"]:
        for s in m["series"]:
            s["change_in_points_first_to_last"], s["first_to_last"] = 0, "too few people to say"
    support = lambda: re.findall(r"Support no change(?: \([^)]*\))?", in_sight(chart(SURVEY, x)))  # noqa: E731
    assert support() == ["Support no change (too few people to say)"] * len(x["weeks"][0]["series"])
    for m in x["weeks"]:
        for s in m["series"]:
            s["first_to_last"] = "no more than chance alone could give"
    assert support() == ["Support no change"] * len(x["weeks"][0]["series"])


@pytest.mark.parametrize("by", ["office", "precinct", "week"])
async def test_answers_level_at_the_top_are_named_together_when_split(server, by):
    """Found in review: split by office, one of two answers level at 20% was the only one in the headline."""
    _, x = await call(server, SURVEY, {"program": rb.NS, "start_date": "2026-10-14" if by != "week" else "2026-09-28", "end_date": "2026-10-14",
                                       "question": "Most important issue", "group_by": by})
    if by == "week":        # level on purpose: the second has as many people as the first
        top, other = sorted(x["counted"]["answers"], key=lambda a: -a["people"])[:2]
        other["people"] = top["people"]
        share = percent_words(top["people"], x["counted"]["people_who_answered"])
        assert f"Overall: {top['answer']} {share}, {other['answer']} {share}." in in_sight(chart(SURVEY, x))
        return
    text = in_sight(chart(SURVEY, x))
    assert text.startswith("Health care and Cost of housing come up most: 20% each ")
    assert ("The bars are for Health care." in text) is (by == "precinct")


async def test_a_line_folds_only_when_the_same_answer_has_that_share_on_the_chart():
    """Found in review: a line with Lean support's 20% folded away because undecided was 20% too."""
    shown = ["Support: 64% overall", "Mayor support by week. Overall: support 64%, undecided 20%, oppose 8%."]
    line = "Northstar Field, Sep 28 to Oct 16, Mayor support: "
    assert charts._in(line + "support 64% (690 of 1,081 people who answered), undecided 20% (220).", "Mayor support", shown)
    assert not charts._in(line + "Lean support 20% (216 of 1,081 people who answered).", "Mayor support", shown)
    assert not charts._in(line + "1,081 people answered.", "Mayor support", shown)


async def test_a_faded_question_in_the_list_of_all_of_them_has_a_note(server):
    """Found in review: a question with under 30 people was a faded pie, and the line with the reason was folded."""
    _, x = await call(server, SURVEY, {"program": rb.NS, "start_date": "2026-10-01"})
    asked = [q["people_who_answered"] for q in x["counted"]["questions"]]
    assert any(0 < n < FEW for n in asked) and "Faded ones have under 30 people" in in_sight(chart(SURVEY, x))
    _, x = await call(server, SURVEY, ALL)
    assert all(q["people_who_answered"] >= FEW for q in x["counted"]["questions"]) and "Faded" not in chart(SURVEY, x).html


async def test_a_question_whose_answers_dont_add_up_is_not_drawn(server):
    """Found in review: with an answer missing from one question's list, its ring would have a gap."""
    _, x = await call(server, SURVEY, ALL)
    q = next(q for q in x["counted"]["questions"] if q["question"] == "Most important issue")
    assert chart(SURVEY, x) and sum(q["answers"].values()) == q["people_who_answered"]
    q["answers"].popitem()
    assert chart(SURVEY, x) is None


async def test_weeks_when_nobody_answered_are_said_and_make_no_claim_about_a_change(server):
    """Found before review: asked from August, with the first answers Sep 28, the headline was "Support: no clear change"."""
    args = {"program": rb.NS, "start_date": "2026-08-31", "end_date": "2026-10-20", "question": "Mayor support", "group_by": "week"}
    _, x = await call(server, SURVEY, args)
    drawn = chart(SURVEY, x)
    text = in_sight(drawn)
    assert text.startswith("Support: 64% overall Opposition: 8% overall") and "change" not in text and "chance" not in text
    assert "Not drawn: the first 4 weeks and the last week, when nobody answered." in text
    assert "Aug 31 to Sep 6" not in text and "Sep 28 to Oct 4" in text and " chance" not in drawn.html
    _, short = await call(server, SURVEY, ALL | {"question": "Mayor support", "group_by": "week"})
    dots = lambda y: re.findall(r"<(?:circle|text class=v)[^>]*>(?:[^<]+<)?", chart(SURVEY, y).html)  # noqa: E731
    assert len(dots(x)) > 20 and dots(x) == dots(short)


async def test_every_share_by_week_is_on_the_chart_up_to_eight_weeks(server):
    _, x = await call(server, SURVEY, ALL | {"question": "Mayor support", "group_by": "week"})
    for m in x["weeks"]:        # the same three weeks, twice and a bit
        m["weeks"] = [f"Week {i}" for i in range(8)]
        for s in m["series"]:
            for k in ("people", "people_who_answered", "percent"):
                s[k] = (s[k] * 3)[:8]
    html = chart(SURVEY, x).html
    for m in x["weeks"]:
        if m["answer"] != "undecided":
            for s in m["series"]:
                assert ", ".join(f"{p}%" for p in s["percent"]) in ", ".join(re.findall(r"<text class=v[^>]*>([^<]+)<", html))
    assert "Week 0" in html and "Week 7" in html and "Week 3" not in html


@pytest.mark.parametrize(("day", "args", "said"), [
    ("10-01", {"question": "Mayor support, second ask", "answer": "Lean oppose"}, "Lean oppose: 0%."),
    ("10-01", {"question": "Mayor support, second ask", "answer": "oppose", "group_by": "office"}, "Oppose 0 0%"),
    ("10-10", {"question": "Mayor support", "group_by": "office"}, "Harbor nobody answered"),
    ("10-10", {"question": "Mayor support", "answer": "Lean support", "group_by": "office"}, "Harbor nobody answered"),
    ("10-01", {"question": "Mayor support, second ask", "among_answer": "support", "group_by": "person"}, "Alex M., Eastside nobody answered"),
    ("10-14", {"question": "Most important issue"}, "Cost of housing and Health care come up most: 20% each"),
    ("10-10", {"question": "Most important issue"}, "Cost of housing, Schools and Jobs and wages come up most: 17% each")])
async def test_a_thin_day_says_what_was_asked_and_who_wasnt_reached(server, day, args, said):
    """Found before review. An answer nobody gave was left out, an office nobody answered in had no card, a canvasser with no
    answers had 0%, and of two answers level at the top only one was named."""
    _, x = await call(server, SURVEY, {"program": rb.NS, "start_date": f"2026-{day}"} | args)
    text = in_sight(chart(SURVEY, x))
    assert said in text and " of 0 " not in text and "everywhere" not in text


@pytest.mark.parametrize("by", ["none", "office", "precinct", "person"])
async def test_a_chart_of_some_people_says_which(server, by):
    _, x = await call(server, SURVEY, ALL | {"question": "Most important issue", "among_answer": "undecided", "group_by": by})
    a = x["counted"]["among"]
    drawn = chart(SURVEY, x)
    assert (f"{a['with_an_answer']} of the {a['people']} people who said undecided on Mayor support have an answer from the same day, "
            f"{a['with_no_answer']} don't.") in in_sight(drawn)
    assert x["answer_lines"][0] in drawn.covers


async def test_one_persons_doors_by_day_are_drawn_under_their_name(server, caplog):
    args = {"program": rb.NS, "start_date": "2026-10-12", "end_date": "2026-10-16", "person": "Kofi"}
    _, x = await call(server, "program_results", args | {"group_by": "day"})
    text = in_sight(chart("program_results", x))
    assert f"Kofi A., Oct 12 to 16. {x['counted']['contacts']} contacts" in text and "Northstar" not in text and not caplog.text
    assert [f"{g['doors']}" for g in x["groups"]] == re.findall(r"<b>(\d+)</b>", chart("program_results", x).html)
    _, x = await call(server, "program_results", args | {"group_by": "office"})     # all for one office: nothing to compare
    assert chart("program_results", x) is None


async def test_a_code_in_the_group_that_nobody_has_is_on_the_chart(server):
    _, x = await call(server, CODES, {"program": rb.NS, "start_date": "2026-10-01", "group": "Follow up"})
    drawn = chart(CODES, x)
    assert "Ride to vote 0." in x["answer_lines"][1] and x["answer_lines"][1] in drawn.covers and "Ride to vote 0" in in_sight(drawn)


@pytest.mark.parametrize(("name", "said"), [
    ("codes", lambda x: [f"{g['group']} {g['people']} people, {g['codes_applied']} codes" for g in x["counted"]["groups"]]),
    ("codes by week", lambda x: [f"{g['codes_applied']} codes {g['people']}" for g in x["groups"]]),
    ("pace", lambda x: [f"{p['doors']} doors, {plural(p['days_worked'], 'day')}" for p in x["behind_pace"]])])
async def test_the_counts_in_a_folded_line_are_on_the_chart(server, name, said):
    tool, args = CHARTED[name]
    _, x = await call(server, tool, args)
    assert said(x) and all(one in in_sight(chart(tool, x)) for one in said(x))


async def test_two_shares_that_round_the_same_still_go_highest_first(server):
    _, x = await call(server, SURVEY, ALL | {"question": "Mayor support", "answer": "Lean support", "group_by": "precinct"})
    widths = [float(w) for w in re.findall(r"<i[^>]*width:([\d.]+)%", re.sub(r"<p class=cn>.*", "", chart(SURVEY, x).html, flags=re.S))][:6]
    assert len(widths) == 6 and widths == sorted(widths, reverse=True)


@pytest.mark.parametrize("name", ["offices", "opposition by office", "overview", "support"])
async def test_a_cut_list_of_what_means_support_never_changes_a_share(server, name):
    """Found in review: an office's support was added up from the list of answers that mean it, which can be cut short."""
    tool, args = CHARTED[name]
    _, x = await call(server, tool, args)
    full = words(chart(tool, x).html)
    for q in x["counted"].get("questions") or [x["counted"]]:
        for w in MEANS:
            if w in q:
                q[w]["answers"] = q[w]["answers"][:1]
    drawn = chart(tool, x | {"truncated": True})
    assert (drawn is None) == (name in ("overview", "support"))         # their colours come from the lists, so there's no chart
    if drawn:
        drew = words(drawn.html)
        for said in (" Some rows were left out to keep the result small, so not all of them are here.",
                     " The result was cut short to keep it small. Any office missing here had nobody who answered."):
            drew = drew.replace(said, "")
        assert drew == full


@pytest.mark.parametrize(("name", "start"), [("no answers", "The other "), ("stand apart", f"{rb.NS}, ")])
async def test_a_line_about_everyone_stays_when_the_list_was_cut(server, name, start):
    tool, args = CHARTED[name]
    _, x = await call(server, tool, args)
    line = next(line for line in x["answer_lines"] if line.startswith(start) and ("apart" in line or name == "no answers"))
    assert line in chart(tool, x).covers and line not in chart(tool, x | {"truncated": True}).covers


async def test_a_code_nobody_has_in_these_dates_still_gets_an_answer(server):
    _, x = await call(server, CODES, {"program": rb.NS, "start_date": "2026-08-01", "end_date": "2026-08-02", "code": "Renter"})
    assert x["counted"]["asked_for"] == {"code": "Renter"} and "nobody has it from these dates" in x["answer_lines"][0]
    assert chart(CODES, x) is None


async def test_a_cut_list_of_codes_never_names_one_group_over_everyones_total(server):
    """Found in review: with the list cut to codes of one group, the headline was "Follow up: 686 people", everyone with any code."""
    _, x = await call(server, CODES, ALL | {"group_by": "office"})
    total = f"{x['counted']['people']:,} people with a code"
    for keep in ([c for c in x["counted"]["codes"] if c["group"] == "Follow up"], x["counted"]["codes"][:1]):
        y = json.loads(json.dumps(x)) | {"truncated": True}
        y["counted"]["codes"] = keep
        assert words(chart(CODES, y).html).startswith(total)
    _, x = await call(server, CODES, ALL | {"group": "Follow up", "group_by": "office"})
    x["counted"]["codes"] = x["counted"]["codes"][:1]
    assert x["counted"]["asked_for"] == {"group": "Follow up"} and words(chart(CODES, x).html).startswith("Follow up: 367 people")


async def test_codes_say_which_group_or_code_was_asked_for(server):
    for args, says in (({"group": "Follow up"}, "Follow up: 367 people"), ({"code": "Renter"}, "Renter: "), ({}, "")):
        _, x = await call(server, CODES, ALL | args | {"group_by": "office"})
        text = words(chart(CODES, x).html)
        assert text.startswith(says or f"{x['counted']['people']:,} people with a code")
        assert "times_applied" in x["counted"] or f"{x['counted']['codes_applied']:,} codes applied" in text


async def test_too_few_conversations_is_never_folded_away(server):
    _, x = await call(server, "conversations_without_answers", ALL | {"office": "Harbor", "start_date": "2026-10-07", "end_date": "2026-10-07"})
    assert 0 < x["counted"]["conversations"] < FEW and len(x["people"]) > 1
    charts, beside, _ = _charted(Item("answer", "\n".join(x["answer_lines"]), [
        {"name": "conversations_without_answers", "arguments": {}, "is_error": False, "result": json.dumps(x)}]))
    assert len(charts) == 1 and "That's too few conversations to read much into." in beside


async def test_an_office_whose_canvassers_just_differ_keeps_its_line_beside_the_chart(server):
    """The chart draws who stands apart. An office where nobody can be singled out isn't drawn, so its line can't be folded."""
    tool, args = CHARTED["stand apart"]
    _, x = await call(server, tool, args)
    differ = "- Northside: support, Bo R. 80% (32 of 40) and Cy R. 40% (16 of 40). They differ, so nothing shows whose answers are unusual."
    x["answer_lines"].insert(1, differ)
    charts, beside, folded = _charted(Item("answer", "\n".join(x["answer_lines"]), [
        {"name": tool, "arguments": args, "is_error": False, "result": json.dumps(x)}]))
    assert len(charts) == 1 and differ in beside and differ not in folded
    assert all(f"- {p['person']}, {p['office']}: " in folded for p in x["stand_apart"])


@pytest.mark.parametrize("name", CHARTED)
async def test_every_line_is_beside_the_chart_or_folded_under_it(server, name):
    tool, args = CHARTED[name]
    _, x = await call(server, tool, args)
    it = Item("answer", "\n".join(x["answer_lines"]), [{"name": tool, "arguments": args, "is_error": False, "result": json.dumps(x)}])
    charts, beside, folded = _charted(it)
    assert len(charts) == 1
    assert sorted(beside.splitlines() + folded.splitlines()) == sorted(x["answer_lines"])
    for line in x["answer_lines"]:      # what isn't counted, and what not to read into it, is never folded away
        if re.search(r"aren't in this|isn't in this|no program's count|not a finding|too few conv|whatever dates are asked|don't count|aren't reviewed|why it changed", line):
            assert line in beside


async def test_an_answer_about_something_else_gets_no_chart(server):
    _, x = await call(server, *CHARTED["support"])
    calls = [{"name": SURVEY, "arguments": {}, "is_error": False, "result": json.dumps(x)},
             {"name": "find_accounts", "arguments": {}, "is_error": False, "result": "{}"}]
    assert _charted(Item("answer", "Nobody named Pat turned up.", calls)) == ([], "Nobody named Pat turned up.", "")
    failed = [{"name": SURVEY, "arguments": {}, "is_error": True, "result": "No question is called that"}]
    assert _charted(Item("answer", "There's no question called that.", failed))[0] == []


async def test_names_from_the_data_are_text_on_the_chart(server):
    _, x = await call(server, *CHARTED["issue"])
    x["counted"]["answers"][0]["answer"] = x["counted"]["question"] = "<img src=x onerror=alert(1)>"
    html = chart(SURVEY, x).html
    assert "<img" not in html and "&lt;img src=x onerror=alert(1)&gt;" in html


async def test_a_client_that_shows_apps_gets_the_chart_and_the_model_doesnt(server):
    async with Client(server) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        page = (await c.read_resource(chart_app.URI)).contents[0]
    assert {n for n, t in tools.items() if (t.meta or {}).get("ui") == {"resourceUri": chart_app.URI}} == chart_app.TOOLS
    assert page.mime_type == "text/html;profile=mcp-app"
    assert not re.search(r"(?:src|href)=|https?://|@import|fetch\(", page.text), "the page loads nothing from anywhere"
    got, x = await call(server, *CHARTED["support"])
    assert got.meta[chart_app.KEY] == chart(SURVEY, x).html
    assert "class=chart" not in got.content[0].text and "class=chart" not in json.dumps(got.structured_content)
    got, _ = await call(server, "roster", {"program": rb.NS})
    assert chart_app.KEY not in (got.meta or {})
