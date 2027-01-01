"""What has to hold for the four survey tools whatever an export looks like.

Each case is a made up export with everything that can go wrong in one: blank columns, records taken back, knocks rolled
back or never loaded, one person answering in two offices and two weeks, one canvasser with two accounts, a canvasser with
no office, two questions with one name, names VAN wouldn't give. No number here is worked out by hand: they're the ones
that have to agree with each other, and the records are counted a second time from the rows themselves.
"""

from __future__ import annotations

import random
import re
from collections import Counter, defaultdict
from types import SimpleNamespace

import pytest

from ngpvan_mcp import answer_tools as at
from ngpvan_mcp.answer_tools import activist_codes_applied, compare_canvassers, conversations_without_answers, survey_results
from ngpvan_mcp.answers import FEW, SURE, beyond_chance, far_apart
from ngpvan_mcp.config import Config
from ngpvan_mcp.names import whom
from ngpvan_mcp.programs import Program, Survey
from ngpvan_mcp.store import CODES, SURVEY, Store
from ngpvan_mcp.tools import Toolbox

DATES = ("2026-10-05", "2026-10-16")
QUESTIONS = [{"surveyQuestionId": 9, "name": "Mayor", "responses": [
                 {"surveyResponseId": 1, "name": "1 - Yes"}, {"surveyResponseId": 2, "name": "2 - Undecided"}, {"surveyResponseId": 3, "name": "3 - No"}]},
             {"surveyQuestionId": 8, "name": "Age", "responses": [
                 {"surveyResponseId": 4, "name": "18 - 34"}, {"surveyResponseId": 5, "name": "35 - 49"}, {"surveyResponseId": 6, "name": "Other"},
                 {"surveyResponseId": 7, "name": "Other"}]},
             {"surveyQuestionId": 10, "name": "Mayor", "responses": [{"surveyResponseId": 1, "name": "Yes"}]}]
GIVEN = {9: (1, 2, 3, 99), 8: (4, 5, 6, 7), 10: (1,)}


def _export(path, seed: int) -> Toolbox:
    r = random.Random(seed)
    store = Store(path)
    store.set_lookups("contact_type", [(2, "Walk"), (1, "Phone")])
    store.set_lookups("input_type", [(14, "MiniVAN"), (2, "Manual")])
    store.set_lookups("result", [(14, "Canvassed"), (1, "Not Home")])
    offices = r.choice([("North",), ("North", "South"), ("North", "South")])
    people = [("Ana", 1, "North"), ("Bo", 2, "North"), ("Cy", 3, offices[-1]), ("Di", 4, offices[-1]), ("Ed", 5, r.choice([None, "North"])),
              ("Flo", 6, r.choice(["East", "North"])), ("Ana", 11, "North")]
    store.import_roster([{"program": "P", "person": who.lower(), "first_name": who, "last_name": "Ruiz", "office": office, "van_user_id": uid,
                          "role": "canvasser"} for who, uid, office in people], "x", "test")
    often = lambda value, other, odds=0.9: value if r.random() < odds else other  # noqa: E731
    days = [f"2026-10-{d:02}" for d in (5, 6, 12, 13)]
    accounts = [uid for _, uid, _ in people] + [77]
    size = r.choice([0, 3, 300, 2500, 2500])            # the biggest have enough people for each canvasser to be compared
    voters = range(100, 100 + (2000 if size == 2500 else r.choice([12, 250])))
    usual = r.choice([0.2, 0.5])
    yes = {uid: often(usual, 0.95, 0.8) for uid in accounts}

    def when():
        return often(f"{r.choice(days)}T1{r.randrange(8)}:{r.randrange(60):02}:00", "2026-09-30T10:00:00", 0.97)

    knocks = [{"contact_id": i, "van_id": r.choice(voters), "result_id": often(14, 1, 0.7), "canvassed_by": r.choice(accounts),
               "committee_id": often(5, 6, 0.95), "date_canvassed": when(), "input_type_id": 14, "contact_type_id": often(2, 1),
               "deleted": r.random() < 0.05} for i in range(1, r.choice([2, 40, 300]))]
    n = store.start_pull("ContactHistory", "a", "b")
    store.upsert_contacts(knocks, n, "t")
    store.finish_pull(n, status="ok")

    def record(i, question=None):
        k = r.choice([None, *knocks])
        by = (k or {}).get("canvassed_by") or r.choice(accounts)
        out = {"record_id": i, "contact_id": k["contact_id"] if k and r.random() < 0.8 else often(None, 9999, 0.95),
               "van_id": often(k["van_id"] if k else r.choice(voters), None, 0.95), "recorded_by": often(by, None, 0.9),
               "committee_id": often(5, r.choice([None, 6]), 0.95), "date_canvassed": often((k or {}).get("date_canvassed") or when(), None, 0.95),
               "input_type_id": often(14, r.choice([None, 2]), 0.95), "contact_type_id": often(2, r.choice([None, 1]), 0.95),
               "deleted": r.random() < 0.05}
        if question is None:
            return out | {"code_id": often(r.choice([4, 5]), None, 0.95)}
        told = 1 if question == 9 and r.random() < yes[by] else r.choice(GIVEN[question])
        return out | {"question_id": often(question, None, 0.97), "answer_id": often(told, None, 0.97)}

    for resource, rows in ((SURVEY, [record(i, often(9, r.choice([8, 10]), 0.7)) for i in range(1, size + 1)]),
                           (CODES, [record(i) for i in range(1, size // 3 + 1)])):
        n = store.start_pull(resource, "a", "b")
        store.finish_pull(n, status="ok", resource=resource)
        store.upsert_answers(resource, rows, n, "t")
    if r.random() < 0.8:
        store.set_questions(QUESTIONS)
        store.set_codes([{"activistCodeId": 4, "name": "Renter"}, {"activistCodeId": 5, "name": "Renter"}])
    lists = r.choice([{}, {"North": ("1",), "South": ("2",)}]) if len(offices) > 1 else {}
    store.set_precincts([(v, r.choice(["1", "1", "2", "2", "3", None])) for v in voters if r.random() < 0.9], "t")
    survey = r.choice([Survey("Mayor", support=("Yes", "1"), undecided=("Undecided", "2")), Survey("9", support=("1",), undecided=("2",)),
                       Survey("9", undecided=("2",), second_ask="Age"), Survey()])
    return Toolbox(store, [Program("P", 5, offices, survey=survey, precincts=lists)], Config(audit_log=None))


SEEDS = range(31)


@pytest.fixture(params=SEEDS)
def tb(request, tmp_path):
    box = _export(tmp_path / "s.sqlite", request.param)
    yield box
    box.store.close()


def _said_right(x) -> None:
    """Every share in the lines is the one its two numbers give, and no blank is read out."""
    for line in x.get("answer_lines", []):
        assert "None" not in line and "  " not in line and ".." not in line, line
        for share, k, n in re.findall(r"(under 1|\d+)% \(([\d,]+) of (?:the )?([\d,]+)", line):
            k, n = int(k.replace(",", "")), int(n.replace(",", ""))
            want = (200 * k + n) // (2 * n)
            assert k <= n and share == ("under 1" if k and not want else str(want)), line
        assert not re.search(r"\b1 (people|answers|codes|canvassers|conversations)\b", line), line


async def _each_question(tb):
    """The questions in the data by their own IDs, so two with one name are two."""
    return [q["i"] for q in tb.store.rows("SELECT DISTINCT question_id AS i FROM survey_responses WHERE question_id IS NOT NULL ORDER BY 1")]


async def _ask(tool, tb, **kw):
    x = await tool(tb, *DATES, **kw)
    _said_right(x)
    return x


def _everywhere(tb) -> list[str]:
    return list(tb.programs[0].offices)


async def test_answers_split_up_add_to_the_total_and_an_office_alone_says_the_same(tb):
    for q in await _each_question(tb):
        whole = await _ask(survey_results, tb, question=str(q))
        if "can_not_say" in whole:
            continue
        c = whole["counted"]
        n = c["people_who_answered"]
        assert sum(a["people"] for a in c["answers"]) == n and (n == 0 or n >= FEW or "too few" in "\n".join(whole["answer_lines"]))
        answers = {a["answer"]: a["people"] for a in c["answers"]}
        assert len(answers) == len(c["answers"])                    # no two answers under one name
        split = {}
        for by in ("office", "person", "precinct"):
            groups = (await _ask(survey_results, tb, question=str(q), group_by=by)).get("groups", [])
            assert sum(g["people_who_answered"] for g in groups) == n
            assert all(g.get(by) for g in groups) and len({(g[by], g.get("office"), g.get("person_id")) for g in groups}) == len(groups)
            split[by] = groups
        together = Counter()
        for g in split["office"]:
            together.update(g["answers"])
        assert +together == Counter(answers)
        for office in _everywhere(tb):
            alone = (await _ask(survey_results, tb, question=str(q), office=office))["counted"]
            assert {a["answer"]: a["people"] for a in alone["answers"]} == next((g["answers"] for g in split["office"] if g["office"] == office), {})
        weeks = await _ask(survey_results, tb, question=str(q), group_by="week")
        for move in weeks["weeks"]:
            first, *rest = move["series"]
            for k in ("people", "people_who_answered"):
                assert not rest or [sum(x) for x in zip(*(s[k] for s in rest), strict=True)] == first[k]


async def test_people_by_another_answer_split_the_same_way(tb):
    if 9 not in await _each_question(tb) or 8 not in await _each_question(tb):
        return
    kw = {"question": "8", "among_question": "9", "among_answer": "2"}
    try:
        whole = await _ask(survey_results, tb, group_by="office", **kw)
    except at.ToolInputError:                # nobody gave it, and VAN gave no names
        return
    if "can_not_say" in whole:
        return
    a = whole["counted"]["among"]
    assert a["with_an_answer"] + a["with_no_answer"] == a["people"]
    groups = {g["office"]: g for g in whole.get("groups", [])}
    if groups:
        assert sum(g["people_who_answered"] for g in groups.values()) == a["with_an_answer"]
        assert sum(g.get("people_without_an_answer", 0) for g in groups.values()) == a["with_no_answer"]
    alone = [(await _ask(survey_results, tb, office=o, group_by="office", **kw)) for o in _everywhere(tb)]
    for x in alone:
        mine = groups.get(x["office"], {"people_who_answered": 0})
        assert x["counted"]["among"]["with_an_answer"] == mine["people_who_answered"]
        assert [g["office"] for g in x.get("groups", [])] in ([], [x["office"]])


async def test_codes_split_up_add_to_the_total_and_an_office_alone_says_the_same(tb):
    for kw in ({}, {"code": "4"}):
        if kw and not tb.store.one("SELECT 1 AS x FROM codes_applied WHERE code_id = 4"):
            continue
        whole = await _ask(activist_codes_applied, tb, **kw)
        if "can_not_say" in whole:
            return
        for by in ("office", "person", "precinct"):
            groups = (await _ask(activist_codes_applied, tb, group_by=by, **kw)).get("groups", [])
            for k in ("people", "codes_applied"):
                assert sum(g[k] for g in groups) == whole["counted"][k]
            if by == "office":
                for o in _everywhere(tb):
                    alone = (await _ask(activist_codes_applied, tb, office=o, **kw))["counted"]
                    mine = next((g for g in groups if g["office"] == o), {"people": 0, "codes_applied": 0})
                    assert all(alone[k] == mine[k] for k in ("people", "codes_applied"))


@pytest.mark.parametrize("tool,resource,word", [(survey_results, SURVEY, "answers"), (activist_codes_applied, CODES, "codes")])
async def test_every_record_is_counted_or_said_to_be_left_out(tb, tool, resource, word):
    """Counted again from the rows: each live record of the committee, or of none, is in the count or in `left_out`."""
    x = await _ask(tool, tb)
    if "can_not_say" in x:
        return
    left = sum(v.get(word, v.get(f"{word}_in_the_whole_committee", 0)) for v in x["left_out"].values() if isinstance(v, dict))
    table = "survey_responses" if resource == SURVEY else "codes_applied"
    rows = tb.store.rows(f"SELECT s.*, k.committee_id AS kc, k.canvass_date AS kd, k.deleted AS gone FROM {table} s "
                         "LEFT JOIN contacts k ON k.contact_id = s.contact_id")
    live = 0
    for r in rows:
        committee, day = r["committee_id"] or r["kc"], r["canvass_date"] or r["kd"]
        taken_back = r["deleted"] or r["gone"]
        live += committee in (5, None) and (DATES[0] <= day <= DATES[1] if day else not r["deleted"]) and not taken_back
    heard = at._Ask(tb, "x", *DATES, None, None)
    heard.cannot(resource)
    said = heard.hear(resource)
    back = sum(x["left_out"].get(k, {}).get(word, 0) for k in ("removed", "rolled_back"))
    assert len(said.counted()) + left - back == live


async def test_canvassers_are_placed_by_the_same_rule_everywhere(tb):
    for q in await _each_question(tb):
        try:
            x = await _ask(compare_canvassers, tb, question=str(q))
        except at.ToolInputError:
            continue
        if "can_not_say" in x:
            continue
        rows = x["stand_apart"] + x["everyone_else"]
        assert sum(p["people_who_answered"] for p in rows) == x["counted"]["people_who_answered"]          # nobody dropped
        groups = (await _ask(survey_results, tb, question=str(q), group_by="office")).get("groups", [])
        split = {g["office"]: g["people_who_answered"] for g in groups}
        offices = defaultdict(list)
        for p in rows:
            offices[p["office"]].append(p)
        assert {o: sum(p["people_who_answered"] for p in of) for o, of in offices.items()} == {o: n for o, n in split.items() if n}
        measures = x["counted"]["compared"]
        for o, of in offices.items():
            _one_office(of, measures, o)
            if o in _everywhere(tb):
                alone = await _ask(compare_canvassers, tb, question=str(q), office=o)
                assert alone["counted"]["compared"] == measures
                key = lambda p: p["person_id"]  # noqa: E731
                assert sorted(alone["stand_apart"] + alone["everyone_else"], key=key) == sorted(of, key=key)
        lines = "\n".join(x["answer_lines"])
        apart = {p["person_id"] for p in x["stand_apart"]}
        if apart:
            assert f"{len(apart)} canvasser{'s have' if len(apart) > 1 else ' has'} answers that stand apart" in lines
        usual = {p["person_id"] for p in rows if p["standing"] == at.USUAL} - apart
        assert ("within the usual range" in lines) == bool(usual)


def _one_office(people, measures, office) -> None:
    """Who stands apart, worked out again from the shares alone."""
    stand = {p["person_id"]: p["standing"] for p in people}
    for p in people:
        n = p["people_who_answered"]
        assert (stand[p["person_id"]] in (at.SMALL,)) == (n < FEW) or office == at.NO_OFFICE
        assert office != at.NO_OFFICE or stand[p["person_id"]] == at.NOBODY
    apart = [p for p in people if p["standing"] == at.APART]
    rest = [p for p in people if p["standing"] != at.APART]
    for p in apart:
        others = sum(x["people_who_answered"] for x in rest)
        assert p["rest_who_answered"] == others >= FEW and p["people_who_answered"] >= FEW        # beside those who don't stand apart
        assert any(p[w]["stands_apart"] and abs(p[w]["people"] * others - p[w]["rest_people"] * p["people_who_answered"]) * 100
                   >= 15 * others * p["people_who_answered"] for w in measures)
        for w in measures:
            assert p[w]["rest_people"] == sum(x[w]["people"] for x in rest)
    usual, small = [p for p in rest if p["standing"] == at.USUAL], [p for p in rest if p["standing"] == at.SMALL]
    assert not apart or len(apart) < len(usual) + len(small)
    assert not (apart and any(p["standing"] == at.DIFFERS for p in people))


def test_an_office_reads_the_same_whoever_comes_first():
    """Thousands of small offices: who stands apart is settled by the shares alone, each of them far from the rest and nobody in
    the rest far from the others, and it doesn't turn on the order the canvassers come in."""
    r, seen = random.Random(1), Counter()
    for _ in range(3000):
        usual = r.choice([0.1, 0.4, 0.5])
        given = {pid: (r.choice([5, 20, 30, 60, 60, 200, 1000]), r.choice([usual, usual, usual, 0.9])) for pid in range(r.randrange(1, 9))}
        mine = {pid: [SimpleNamespace(row={"answer_id": 1 if i < round(n * share) else 2}) for i in range(n)] for pid, (n, share) in given.items()}
        measures = [("support", {1}), ("undecided", {2})][:r.choice([1, 2])]
        got = at._side_by_side(mine, measures)
        for turned in (sorted(mine, reverse=True), r.sample(sorted(mine), len(mine))):
            assert at._side_by_side({pid: mine[pid] for pid in turned}, measures) == got
        rows = [x | {"person_id": pid} for pid, x in got.items()]
        _one_office(rows, [w for w, _ in measures], "North")
        apart = {x["person_id"] for x in rows if x["standing"] == at.APART}
        for x in rows:
            if x["standing"] not in (at.USUAL, at.APART):
                continue
            others = [p for p in mine if p != x["person_id"] and p not in apart]
            n, of = len(mine[x["person_id"]]), sum(len(mine[p]) for p in others)
            far = [w for w, ids in measures if far_apart(a := at._count(mine[x["person_id"]], ids), n, b := sum(at._count(mine[p], ids) for p in others), of)
                   and beyond_chance(a, n, b, of, SURE)]
            assert bool(far) == (x["standing"] == at.APART)
        seen.update({x["standing"] for x in rows})
    assert min(seen[s] for s in (at.USUAL, at.APART, at.DIFFERS, at.SMALL, at.ALONE)) > 100


async def test_conversations_with_answers_add_up(tb):
    whole = await _ask(conversations_without_answers, tb)
    if "can_not_say" in whole:
        return
    c, rows = whole["counted"], whole["people"]
    assert c["with_an_answer"] + c["with_no_answer"] == c["conversations"] == sum(p["conversations"] for p in rows)
    assert all(p["person"] for p in rows)
    for o in _everywhere(tb):
        alone = await _ask(conversations_without_answers, tb, office=o)
        assert alone["counted"]["conversations"] <= c["conversations"]
    nobody = [p for p in rows if not p["with_an_answer"]]
    lines = "\n".join(whole["answer_lines"])
    for p in nobody[:3]:
        if p["conversations"] < FEW and len(nobody) <= 8:
            assert f"- {whom(p)}: " in lines and "too few to read much into" in lines
