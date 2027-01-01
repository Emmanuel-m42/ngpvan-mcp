"""What people said at the doors: whose an answer is, what counts, and what each of the four tools says about it.

The expected numbers come from the fixture's labels (evals/truth.py), never from the code under test.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from dataclasses import replace

import pytest
from mcp import Client

from ngpvan_mcp import answer_tools as at
from ngpvan_mcp import answers as an
from ngpvan_mcp.answer_tools import activist_codes_applied, compare_canvassers, conversations_without_answers, survey_results
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo import riverbend_answers as ra
from ngpvan_mcp.demo.build import STATES, demo_programs, demo_store_path
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.programs import CodeLabel, Program, Survey
from ngpvan_mcp.server import build_server
from ngpvan_mcp.store import CODES, SURVEY, Store
from ngpvan_mcp.tools import Toolbox, ToolInputError, data_status

from .conftest import read_audit

ALL = {"start_date": "2026-09-28", "end_date": "2026-10-16"}
NS, LL = {"program": rb.NS}, {"program": rb.LL}


@pytest.fixture(scope="module")
def tb():
    store = Store(demo_store_path("standard"), read_only=True)
    yield Toolbox(store=store, programs=demo_programs(), config=Config(audit_log=None))
    store.close()


async def ask(tb, tool=survey_results, **kw):
    return await tool(tb, **(ALL | ({} if "office" in kw else NS) | kw))


def _lines(x) -> str:
    return "\n".join(x["answer_lines"])


# -- the fixture says what it was made to say -------------------------------------------------


def test_each_question_has_its_own_base():
    n = {q: len(tr.answers(q)) for q in (ra.ISSUE, ra.SUPPORT, ra.SECOND, ra.PLAN, ra.SIGN, ra.VOLUNTEER)}
    assert len(set(n.values())) == 6 and max(n.values()) < len(tr.talks())
    assert n[ra.SECOND] < n[ra.VOLUNTEER] < n[ra.PLAN] < n[ra.SIGN] < n[ra.ISSUE] < n[ra.SUPPORT]


def test_the_script_branches():
    """The pitch and second ask only after lean, undecided or not voting; the asks only of supporters; codes at the end."""
    by: dict[int, dict[str, str]] = {}
    codes: dict[int, set[str]] = {}
    for r in tr.said(ra.SURVEY):
        by.setdefault(r["_contact"], {})[r["_question"]] = r["_answer"]
    for r in tr.said(ra.CODES):
        codes.setdefault(r["_contact"], set()).add(r["_code"])
    for got in by.values():
        first, second = got.get(ra.SUPPORT), got.get(ra.SECOND)
        if first and second:
            assert first in (ra.LEAN, ra.UNDECIDED, ra.NOT_VOTING)
        if first and {ra.PLAN, ra.SIGN, ra.VOLUNTEER} & set(got):
            assert first == ra.STRONG or second in (ra.STRONG, ra.LEAN)
    assert not [c for c, x in codes.items() if ra.SPANISH in x and c in by]


# -- whose an answer is ---------------------------------------------------------------------


def _heard(tb, resource=SURVEY, program=rb.NS):
    p = next(p for p in tb.programs if p.name == program)
    return an.hear(tb.counter(), p, resource, ALL["start_date"], ALL["end_date"])


@pytest.mark.parametrize("resource,key", [(SURVEY, "ContactsSurveyResponseID"), (CODES, "ContactsActivistCodeID")])
@pytest.mark.parametrize("program", [rb.NS, rb.LL])
def test_exactly_the_records_the_labels_say_count(tb, resource, key, program):
    want = {r[key]: r["_office"] for r in tr.said(resource, program=program)}
    got = {s.row["record_id"]: s.office for s in _heard(tb, resource, program).counted()}
    assert got == want and len(want) > 4


def test_a_blank_recorder_with_a_knock_counts_for_the_knocks_account(tb):
    labels = {r["ContactsSurveyResponseID"]: r for r in ra.current(ra.SURVEY) if r["_kind"] == "no_recorder"}
    got = {s.row["record_id"]: s for s in _heard(tb).said if s.row["record_id"] in labels}
    assert len(got) == 8 and all(s.row["recorded_by"] is None and s.bucket == "counted" for s in got.values())
    person = {a["van_user_id"]: a["person_id"] for a in tb.store.roster(rb.NS)}
    assert all(s.person["person_id"] == person[labels[i]["_by"]] for i, s in got.items())


async def test_no_recorder_and_no_knock_is_in_no_count_and_said(tb):
    lost = [r for r in ra.current(ra.SURVEY) if r["_kind"] == "unknown"]
    assert {s.row["record_id"] for s in _heard(tb).said if s.bucket == an.UNKNOWN} == {r["ContactsSurveyResponseID"] for r in lost}
    for who in (NS, LL):
        x = await ask(tb, question="Mayor support", **who)
        assert x["left_out"]["unknown_recorder"]["answers_in_the_whole_committee"] == len(lost) == 11
        assert ("11 answers to Mayor support in the whole committee don't show who recorded them, so they are in no program's count."
                in _lines(x))
    # Found on the model run: the line didn't say which question the 11 were for, so an answer said they couldn't be split.
    issue = await ask(tb, question="Most important issue")
    assert "don't show who recorded" not in _lines(issue)


def test_every_trap_is_left_out_for_its_own_reason(tb):
    said = {s.row["record_id"]: s.bucket for s in _heard(tb).said}
    why = {}
    for r in ra.current(ra.SURVEY):
        why.setdefault((r["_kind"], rb.true_owner(r["_by"]) == rb.NS, r["_by"] in (48801, 48802)), set()).add(
            said[r["ContactsSurveyResponseID"]])
    assert why[("rolled_back", True, False)] == {"removed", "rolled_back"}
    assert why[("training", True, False)] == {"excluded_training_day"}
    assert why[("phone", True, False)] == {"away_from_door"}
    assert why[("door", True, True)] == {"unreviewed"}
    assert why[("door", True, False)] == {"counted", "out_of_target_precinct"}
    assert why[("door", False, False)] <= {"not_on_roster", "other_program"}
    codes = {s.row["record_id"]: s.bucket for s in _heard(tb, CODES).said}
    kinds = {r["ContactsActivistCodeID"]: r["_kind"] for r in ra.current(ra.CODES)}
    assert {codes[i] for i, k in kinds.items() if k == "removed"} == {"removed"}
    assert {codes[i] for i, k in kinds.items() if k == "hand"} == {"away_from_door"}
    assert {codes[i] for i, k in kinds.items() if k == "upload"} == {"not_on_roster"}


# -- survey_results ---------------------------------------------------------------------------


async def test_support_over_the_people_who_answered_that_question(tb):
    x = await ask(tb, question="mayor support")
    rows = tr.answers(ra.SUPPORT)
    k, u, o, n = tr.gave(rows, tr.SUPPORTS), tr.gave(rows, tr.UNSURE), tr.gave(rows, tr.AGAINST), len(rows)
    c = x["counted"]
    assert (c["people_who_answered"], c["support"]["people"], c["undecided"]["people"], c["oppose"]["people"]) == (n, k, u, o)
    assert {a["van_name"]: a["people"] for a in c["answers"]} == Counter(r["_answer"] for r in rows)
    assert x["answer_lines"][0] == (f"Northstar Field, Sep 28 to Oct 16, Mayor support: support {tr.pct(k, n)}% ({k} of {n:,} people "
                                    f"who answered), undecided {tr.pct(u, n)}% ({u}), oppose {tr.pct(o, n)}% ({o}).")
    assert ("Support means Strong support and Lean support, and oppose means Lean oppose and Strong oppose, as Northstar Field's "
            "settings say.") in x["answer_lines"]
    assert "first ask" in x["note"] and "never added" in x["note"]


@pytest.mark.parametrize("by,key", [("office", lambda r: r["_office"]), ("precinct", lambda r: (rb.precinct_name(r["VanID"]), r["_office"])),
                                    ("person", lambda r: rb.true_person(r["_by"]))])
async def test_groups_split_the_same_people_and_add_to_the_total(tb, by, key):
    x = await ask(tb, question="Mayor support", group_by=by)
    want = Counter(key(r) for r in tr.answers(ra.SUPPORT))
    groups = x["groups"]
    assert sum(g["people_who_answered"] for g in groups) == sum(want.values()) == x["counted"]["people_who_answered"]
    if by == "person":          # Tess has two accounts nobody joined, so the tool shows Tess twice
        assert sorted(g["people_who_answered"] for g in groups if not g["person"].startswith("Tess")) == sorted(
            v for k, v in want.items() if k != "tess-lindqvist")
    elif by == "precinct":      # people with no precinct in VAN stay with their own office, so they're a group in each
        assert {(g[by] if g[by] != "no precinct in VAN" else None, g["office"]): g["people_who_answered"] for g in groups} == want
        assert len(groups) == len(want) and len([1 for p, _ in want if p is None]) > 1
    else:
        assert {g[by]: g["people_who_answered"] for g in groups} == want
    assert sum(g["support"]["people"] for g in groups) == x["counted"]["support"]["people"]


async def test_canvassers_go_by_how_many_people_they_talked_to(tb):
    """Never by what those people said: the list, and who the "and 12 more" leaves out of it, went by supporters."""
    for answer in (None, "support", "oppose", "Lean support"):
        x = await ask(tb, question="Mayor support", group_by="person", **({"answer": answer} if answer else {}))
        n = [g["people_who_answered"] for g in x["groups"]]
        assert len(n) > 6 and n == sorted(n, reverse=True), answer
        rows = [line for line in _lines(x).splitlines() if line.startswith("- ")]
        assert [r.split(",")[0] for r in rows[:6]] == [f"- {g['person']}" for g in x["groups"][:6]]


async def test_canvasser_works_for_person_and_a_wrong_word_is_refused(tb):
    assert (await ask(tb, question="Yard sign", group_by="canvasser"))["groups"] == (
        await ask(tb, question="Yard sign", group_by="person"))["groups"]
    with pytest.raises(ToolInputError, match="none, office, week, person or precinct"):
        await ask(tb, question="Yard sign", group_by="day")
    with pytest.raises(ToolInputError, match="Name the question to split up"):
        await ask(tb, group_by="office")


async def test_an_office_alone_is_its_part_of_the_program(tb):
    groups = {g["office"]: g for g in (await ask(tb, question="Mayor support", group_by="office"))["groups"]}
    for office in rb.TARGET:
        x = await ask(tb, question="Mayor support", office=office)
        assert x["counted"]["people_who_answered"] == groups[office]["people_who_answered"]


@pytest.mark.parametrize("word", ["oppose", "opposed", "Opposition", "opponents"])
async def test_opposition_is_what_the_settings_say_it_is(tb, word):
    rows = tr.answers(ra.SUPPORT)
    x = await ask(tb, answer=word, group_by="office")
    assert x["counted"]["asked_about"]["people"] == tr.gave(rows, tr.AGAINST) == sum(g["oppose"]["people"] for g in x["groups"])
    # The lines name only what was asked for; support and undecided are in each row beside it.
    assert "support 6" not in _lines(x) and all({"support", "undecided"} <= set(g) for g in x["groups"])
    unset = Toolbox(tb.store, [Program(rb.NS, rb.COMMITTEE_ID, ("Northside", "Eastside", "Harbor"), survey=Survey(
        ra.SUPPORT, support=("Strong support", "Lean support")))], tb.config)
    with pytest.raises(ToolInputError, match="Nobody has set which answers to Mayor support mean oppose, so ask about its answers by name: "):
        await ask(unset, question="Mayor support", answer=word)
    assert ", oppose" not in _lines(await ask(unset, question="Mayor support"))


async def test_weeks_follow_support_and_opposition(tb):
    x = await ask(tb, question="Mayor support", group_by="week")
    assert [m["answer"] for m in x["weeks"]] == ["support", "undecided", "oppose"]
    assert "Harbor, support by week: " in _lines(x) and "Harbor, oppose by week: " in _lines(x)
    assert "undecided by week: " not in _lines(x) and x["weeks_note"] == "undecided by week is in weeks too."
    assert _lines(x).count("different people on different turf") == 1


async def test_weeks_and_which_office_is_moving(tb):
    x = await ask(tb, answer="support", group_by="week")
    (moves,) = x["weeks"]
    assert moves["weeks"] == ["Sep 28 to Oct 4", "Oct 5 to 11", "Oct 12 to 16"]
    by = {s["of"]: s for s in moves["series"]}
    for office in rb.TARGET:
        assert [str(p) for p in by[office]["percent"]] == tr.weekly_support(office)
    assert by["Harbor"]["first_to_last"] == "more than chance alone would give"
    assert by["Northside"]["first_to_last"] == by["Eastside"]["first_to_last"] == "no more than chance alone could give"
    harbor = by["Harbor"]
    assert harbor["change_in_points_first_to_last"] == harbor["percent"][2] - harbor["percent"][0] == sum(
        harbor["change_in_points_from_the_week_before"])
    assert _lines(x).count("different people on different turf") == 1


async def test_weeks_are_labeled_by_the_days_asked_about(tb):
    x = await ask(tb, question="Yard sign", group_by="week", start_date="2026-10-01", end_date="2026-10-12")
    assert x["weeks"][0]["weeks"] == ["Oct 1 to 4", "Oct 5 to 11", "Oct 12"]
    one = await ask(tb, question="Yard sign", group_by="week", start_date="2026-10-12", end_date="2026-10-13")
    assert one["weeks"][0]["weeks"] == ["Oct 12 to 13"] and "chance" not in _lines(one)


async def test_among_looks_at_the_same_people_on_the_same_day(tb):
    x = await ask(tb, question="Most important issue", among_answer="undecided")
    group, rows = tr.among(ra.ISSUE, ra.SUPPORT, tr.UNSURE)
    c = x["counted"]
    assert c["among"] == {"question": "Mayor support", "answer": "undecided", "people": group, "with_an_answer": len(rows),
                          "with_no_answer": group - len(rows), "an_answer_is": "one from the same day as the other"}
    assert {a["answer"]: a["people"] for a in c["answers"]} == Counter(r["_answer"] for r in rows)
    top = max(c["answers"], key=lambda a: a["people"])["answer"]
    everyone = max((await ask(tb, question="Most important issue"))["counted"]["answers"], key=lambda a: a["people"])["answer"]
    assert (top, everyone) == ("Health care", "Cost of housing")
    split = await ask(tb, question="Most important issue", among_answer="undecided", group_by="office")
    assert sum(g["people_who_answered"] for g in split["groups"]) == len(rows)
    assert sum(g["people_without_an_answer"] for g in split["groups"]) == group - len(rows)
    for bad, says in (({"among_question": "Mayor support"}, "needs among_answer"), ({"among_answer": "undecided", "question":
                      "Mayor support"}, "both Mayor support"), ({"among_answer": "undecided", "question": None}, "Name the question")):
        with pytest.raises(ToolInputError, match=says):
            await ask(tb, **({"question": "Yard sign"} | bad))


async def test_the_two_asks_are_never_added(tb):
    x = await ask(tb, question="Mayor support, second ask")
    first, rows = tr.among(ra.SECOND, ra.SUPPORT, tr.UNSURE)
    u = x["counted"]["undecided_at_first"]
    assert (u["people"], u["asked_again"], u["moved_to_support"], u["stayed_undecided"]) == (
        first, len(rows), tr.gave(rows, tr.SUPPORTS), tr.gave(rows, tr.UNSURE))
    assert u["moved_to_oppose"] == tr.gave(rows, tr.AGAINST) > 0
    assert u["went_elsewhere"] == u["asked_again"] - u["moved_to_support"] - u["moved_to_oppose"] - u["stayed_undecided"]
    assert f"{u['moved_to_oppose']} moved to oppose, " in _lines(x)
    assert x["counted"]["people_who_answered"] == len(tr.answers(ra.SECOND)) != first
    # Strong support is an answer to both; alone, it means the first ask.
    assert (await ask(tb, answer="Strong support"))["counted"]["question"] == "Mayor support"


async def test_a_few_people_asked_again_are_called_too_few(tb):
    many = await ask(tb, question="Mayor support, second ask")
    assert many["counted"]["undecided_at_first"]["asked_again"] >= 30 and "too few" not in _lines(many)
    x = await ask(tb, question="Mayor support, second ask", office="Harbor", start_date="2026-10-05", end_date="2026-10-11")
    u = x["counted"]["undecided_at_first"]
    assert 0 < u["asked_again"] < 30 and u["too_few_to_read_much_into"] is True
    (line,) = [y for y in x["answer_lines"] if y.startswith("Of the ")]
    assert line.endswith(f"went elsewhere. {u['asked_again']} people is too few to read much into.")


async def test_who_was_asked_is_said_when_the_settings_give_it(tb):
    assert f"of {len(tr.answers(ra.SIGN))} supporters asked" in _lines(await ask(tb, question="Yard sign"))
    bare = Toolbox(tb.store, [Program(rb.NS, rb.COMMITTEE_ID, ("Northside", "Eastside", "Harbor"))], tb.config)
    x = await ask(bare, question="Yard sign")
    assert "people who answered" in _lines(x) and "supporters" not in _lines(x) and "Nobody has set" in x["support_not_set"]


async def test_the_mayor_question_is_the_one_the_program_asks(tb):
    """Found on the model run: "Mayor" fits three questions, and the person was asked which one."""
    assert (await ask(tb, question="Mayor"))["counted"] == (await ask(tb, question="Mayor support"))["counted"]
    # Lakeline has set no support question, but nearly everyone it talks to is asked the one.
    assert (await ask(tb, question="Mayor", **LL))["counted"]["question"] == "Mayor likelihood"
    # With nothing set, the first ask and the second are both asked a lot, so the person says which.
    bare = Toolbox(tb.store, [Program(rb.NS, rb.COMMITTEE_ID, ("Northside", "Eastside", "Harbor"))], tb.config)
    with pytest.raises(ToolInputError, match="could be 3 questions: Mayor support .*second ask.*Mayor likelihood.*Ask which one"):
        await ask(bare, question="Mayor")


async def test_supporters_asked_for_a_sign_are_everyone_who_was_asked(tb):
    """Found on the model run: supporters by the first ask alone left out the people who came around at the second."""
    signs = tr.answers(ra.SIGN)
    for among in ({"among_answer": "supporters"}, {"among_question": "Mayor support", "among_answer": "support"}):
        x = await ask(tb, question="Yard sign", **among)
        assert x["counted"]["people_who_answered"] == len(signs) and "among" not in x["counted"]
        assert "Only supporters are asked Yard sign, so this is everyone who was asked" in _lines(x)
    strong = await ask(tb, question="Yard sign", among_answer="Strong support")
    assert strong["counted"]["among"]["with_an_answer"] < len(signs) and "everyone who was asked" not in _lines(strong)
    issue = await ask(tb, question="Most important issue", among_answer="support")          # everybody is asked this one
    assert issue["counted"]["among"]["answer"] == "support"


async def test_a_program_that_asks_it_another_way_is_said(tb):
    """Found on two model runs: Lakeline's few answers to Northstar's question were given as Lakeline's support."""
    x = await ask(tb, question="Mayor support", **LL)
    n = len(tr.answers(ra.LIKELY, program=rb.LL))
    assert x["counted"]["asks_instead"][0] == {"question": "Mayor likelihood", "people_who_answered": n}
    assert x["answer_lines"][0].startswith("Lakeline Canvass hardly asks Mayor support: 17 people answered it. It mostly asks "
                                           f"Mayor likelihood ({n} people)")
    assert "Mayor likelihood" in x["next_step"] and list(x).index("next_step") < list(x).index("answer_lines")
    ours = await ask(tb, question="Mayor support")
    assert "asks_instead" not in ours["counted"] and "next_step" not in ours
    # The one line each has no percentage for it, so none can be taken for Lakeline's.
    all_ = await ask(tb, **LL)
    assert [q["question"] for q in all_["counted"]["questions"]] == [ra.ISSUE, ra.LIKELY]
    assert [q["question"] for q in all_["counted"]["hardly_asked"]] == [ra.SUPPORT, ra.PLAN, ra.SIGN]
    assert not any(line.startswith(("Mayor support", "Vote plan", "Yard sign")) for line in all_["answer_lines"])
    assert "Hardly asked by Lakeline Canvass, so there is nothing to read in them: Mayor support (17 people)" in _lines(all_)
    # One day of a question only supporters get has few answers, and that says nothing about the script.
    day = await ask(tb, question="Vote plan", office="Harbor", start_date="2026-10-05", end_date="2026-10-05")
    assert day["counted"]["people_who_answered"] < 30 and "asks_instead" not in day["counted"]


async def test_a_yes_or_no_question_leads_with_the_yes(tb):
    signs = tr.answers(ra.SIGN)
    yes = tr.gave(signs, {"Yes"})
    assert yes < len(signs) - yes                                 # most said no, and the line still gives the yes
    line = next(x for x in (await ask(tb))["answer_lines"] if x.startswith("Yard sign:"))
    assert line == f"Yard sign: yes {tr.pct(yes, len(signs))}% ({yes} of {len(signs)} supporters asked)."


async def test_first_and_last_day_of_a_question(tb):
    plan, volunteer = await ask(tb, question="Vote plan"), await ask(tb, question="Volunteer")
    assert plan["counted"]["first_answer"] == "2026-10-05" and "last_answer" not in plan["counted"]
    assert volunteer["counted"]["last_answer"] == "2026-10-10" and "Volunteer: last answer Oct 10." in volunteer["answer_lines"]
    assert not {"first_answer", "last_answer"} & set((await ask(tb, question="Yard sign"))["counted"])


async def test_every_question_in_one_line_each(tb):
    x = await ask(tb)
    asked = {q["question"]: q["people_who_answered"] for q in x["counted"]["questions"]}
    hardly = {q["question"]: q["people_who_answered"] for q in x["counted"]["hardly_asked"]}
    assert asked | hardly == {q: len(tr.answers(q)) for q in ra.QUESTIONS if tr.answers(q)} and list(hardly) == ["Town square plan"]
    assert all(sum(line.startswith(f"{q}: ") for line in x["answer_lines"]) == 1 for q in asked)
    assert "Hardly asked by Northstar Field, so there is nothing to read in it: Town square plan (4 people)." in x["answer_lines"]
    # On a day when every question has few answers, none is singled out: that says nothing about the script.
    day = await ask(tb, office="Harbor", start_date="2026-10-12", end_date="2026-10-12")
    assert "hardly_asked" not in day["counted"] and "too few people to read much into" in _lines(day)


async def test_every_question_in_one_line_points_to_the_codes(tb):
    """Found on the model run: asked about renters, it said no question covers that. A code does."""
    x = await ask(tb)
    assert "Renter" in x["also_recorded"]["activist_codes"] and "activist_codes_applied" in x["also_recorded"]["next_step"]


async def test_two_programs_and_two_scales_stay_apart(tb):
    x = await ask(tb, question="Mayor likelihood", **LL)
    assert x["counted"]["people_who_answered"] == len(tr.answers(ra.LIKELY, program=rb.LL)) and "support" not in x["counted"]
    assert (await ask(tb, question="Mayor likelihood"))["counted"]["people_who_answered"] == 0
    with pytest.raises(ToolInputError, match="more than one program"):
        await survey_results(tb, **ALL)
    with pytest.raises(ToolInputError, match="Nobody has set which question and answers mean support for Lakeline Canvass"):
        await ask(tb, answer="support", **LL)


@pytest.mark.parametrize("kw,says", [
    ({"question": "vo"}, "could be 2 questions: Vote plan .*Volunteer.*Ask which one"),
    ({"question": "Ride to vote"}, "there is an activist code Ride to vote. Use activist_codes_applied"),
    ({"question": "Potholes"}, "No survey question is called 'Potholes'. The questions in this data"),
    ({"question": "Mayor support", "answer": "strong"}, "could be 2 answers: Strong support .*; Strong oppose"),
    ({"question": "Mayor support", "answer": "Maybe"}, "has no answer called 'Maybe'"),
    ({"answer": "Yes"}, "is an answer to 2 questions: Yard sign; Volunteer"),
    ({"question": "Yard sign", "answer": "support"}, "mean support")])
async def test_words_that_fit_several_things_are_asked_about(tb, kw, says):
    with pytest.raises(ToolInputError, match=says):
        await ask(tb, **kw)


async def test_names_ids_and_numbers_all_find_the_same_thing(tb):
    want = (await ask(tb, question="Mayor support", answer="Strong support"))["counted"]
    for q, a in (("MAYOR SUPPORT", "1 - Strong support"), (str(ra.QUESTION_ID[ra.SUPPORT]), str(ra.ANSWER_ID[(ra.SUPPORT, ra.STRONG)])),
                 ("Mayor support", "strong")):
        if a != "strong":
            assert (await ask(tb, question=q, answer=a))["counted"] == want
        else:
            with pytest.raises(ToolInputError, match="2 answers"):
                await ask(tb, question=q, answer=a)


# -- codes ----------------------------------------------------------------------------------------


async def test_a_label_and_vans_name_find_the_same_code(tb):
    want = len(tr.people(tr.said(ra.CODES, ra.RENT)))
    for word in ("Rent or mortgage", "rb26_rent", str(ra.CODE_ID[ra.RENT])):
        x = await ask(tb, activist_codes_applied, code=word)
        (one,) = x["counted"]["codes"]
        assert x["counted"]["people"] == want and (one["code"], one["van_name"]) == ("Rent or mortgage", "RB26_RENT")


async def test_people_and_codes_are_two_numbers(tb):
    rows = [r for r in tr.said(ra.CODES) if ra.CODE_LABELS.get(r["_code"], ("", ""))[1] == ra.HARD]
    x = await ask(tb, activist_codes_applied, group="what's been hard")
    people, codes = len(tr.people(rows)), len({(r["VanID"], r["_code"]) for r in rows})
    assert (x["counted"]["people"], x["counted"]["codes_applied"]) == (people, codes) and codes > people
    assert "codes add up to more than the people" in _lines(x) and "%" not in _lines(x)
    for by in ("office", "person", "precinct"):
        got = (await ask(tb, activist_codes_applied, group="What's been hard", group_by=by))["groups"]
        assert (sum(g["people"] for g in got), sum(g["codes_applied"] for g in got)) == (people, codes)


async def test_a_code_with_no_label_is_never_explained(tb):
    x = await ask(tb, activist_codes_applied, code=ra.UNLABELED)
    (one,) = x["counted"]["codes"]
    assert one["code"] == ra.UNLABELED and "isn't known here" in one["no_label"] and one["group"] is None
    assert "it has no label" in x["answer_lines"][0]


async def test_codes_away_from_a_door_and_taken_off_are_apart(tb):
    x = await ask(tb, activist_codes_applied, code="Ride to vote")
    assert x["counted"]["applied_away_from_a_door"]["people"] == 6
    assert x["counted"]["people"] == len(tr.people(tr.said(ra.CODES, ra.RIDE)))
    renters = await ask(tb, activist_codes_applied, code="Renter")
    assert renters["counted"]["removed_later"] == 2
    assert "nothing is saved for a box nobody checked, so there's no percentage" in _lines(renters)      # the page prints only the lines
    texts = await ask(tb, activist_codes_applied, code="Okay to text")
    assert texts["left_out"]["other_groups_in_the_committee"]["codes"] >= 120      # the client's upload


async def test_none_or_a_handful_of_codes_is_an_ordinary_answer(tb):
    x = await ask(tb, activist_codes_applied, **LL)
    assert x["counted"]["people"] == 5 and "Lakeline Canvass talked to" in _lines(x)
    none = await ask(tb, activist_codes_applied, code="RB26_VET", **LL)
    assert none["counted"]["people"] == 0 and "nobody has it from these dates" in none["answer_lines"][0]


@pytest.mark.parametrize("kw,says", [
    ({"code": "Volunteer"}, "there is a survey question Volunteer. Use survey_results"),
    ({"code": "Follow up"}, "is a group of codes; pass it as group"), ({"code": "rent"}, "could be 2 codes"),
    ({"group": "Weather"}, "The groups: What's been hard; Who they are; Follow up"),
    ({"code": "Renter", "group": "Follow up"}, "a code or a group, not both"), ({"code": "Zebra"}, "No activist code is called")])
async def test_a_code_that_isnt_one_says_what_to_ask_for(tb, kw, says):
    with pytest.raises(ToolInputError, match=says):
        await ask(tb, activist_codes_applied, **kw)


async def test_a_question_and_a_code_with_one_name_are_said_apart(tb):
    """A program that calls a code Yard sign, beside the question."""
    ns = Program(rb.NS, rb.COMMITTEE_ID, ("Northside", "Eastside", "Harbor"), codes={ra.PARENT: CodeLabel("Yard sign")})
    both = Toolbox(tb.store, [ns], tb.config)
    assert "activist_codes_applied counts it" in _lines(await ask(both, question="Yard sign"))
    assert "survey_results counts them" in _lines(await ask(both, activist_codes_applied, code="Yard sign"))


# -- canvassers ------------------------------------------------------------------------------------


async def test_conversations_with_nothing_recorded_come_first(tb):
    x = await ask(tb, conversations_without_answers)
    rows = tr.talks()
    assert (x["counted"]["conversations"], x["counted"]["with_an_answer"]) == (len(rows), sum(r["_answered"] for r in rows))
    ben, alex = x["people"][:2]
    assert ben["person"] == "Ben C." and ben["with_an_answer"] == 0 and alex["person"] == "Alex M."
    codes = {r["_contact"] for r in tr.said(ra.CODES)}
    assert ben["with_no_answer_but_a_code"] == sum(r["CanvassedBy"] == ra.BEN and r["ContactsContactID"] in codes for r in rows)
    assert set(ben["those_codes"]) == {"Spanish speaker needed"}
    one = await ask(tb, conversations_without_answers, question="Yard sign")
    assert one["counted"]["with_an_answer"] < x["counted"]["with_an_answer"] and one["counted"]["question"] == "Yard sign"
    # Someone with a few conversations isn't in the others' range, and the line doesn't say they are.
    few = await ask(tb, conversations_without_answers, question="Mayor support", office="Eastside")
    (small,) = [p for p in few["people"] if 0 < p["conversations"] < 30]
    assert "The other 4 people with 30 or more conversations each have an answer" in _lines(few)
    assert f"Too few conversations to read much into: {small['person']} ({small['conversations']})." in _lines(few)
    # It names people, so it says what the list is and isn't, in the lines a person reads.
    for lines in (_lines(x), _lines(one)):
        assert lines.count("not why, so it's something to look at and not a finding") == 1


async def test_who_stands_apart(tb):
    x = await ask(tb, compare_canvassers)
    assert [p["person"] for p in x["stand_apart"]] == ["Priya S.", "Ruth B."]
    rows = [r for r in tr.answers(ra.SUPPORT, office="Northside")]
    mine, rest = ([r for r in rows if (r["_by"] == ra.PRIYA) is own] for own in (True, False))
    s = x["stand_apart"][0]["support"]
    assert (s["people"], s["rest_people"]) == (tr.gave(mine, tr.SUPPORTS), tr.gave(rest, tr.SUPPORTS))
    assert (x["stand_apart"][0]["people_who_answered"], x["stand_apart"][0]["rest_who_answered"]) == (len(mine), len(rest))
    text = json.dumps(x).lower()
    assert _lines(x).count("not a finding") == 1 and not [w for w in ("fake", "made up", "invent", "fabricat", "suspicious") if w in text]


async def test_comparing_on_a_question_with_no_support_setting(tb):
    x = await ask(tb, compare_canvassers, question="Yard sign")
    assert x["counted"]["compared"] == ["No", "Yes"] and not x["stand_apart"]
    with pytest.raises(ToolInputError, match="Nobody has set"):
        await ask(tb, compare_canvassers, **LL)
    y = await ask(tb, compare_canvassers, question="Mayor likelihood", **LL)
    assert y["counted"]["people_who_answered"] == len(tr.answers(ra.LIKELY, program=rb.LL))


# -- the arithmetic ----------------------------------------------------------------------------------


def test_percentages_round_halves_up_and_never_show_someone_as_nobody():
    assert [an.percent(k, n) for k, n in ((1, 8), (1, 3), (2, 3), (0, 5), (1, 200))] == [13, 33, 67, 0, 1] and an.percent(0, 0) is None
    assert an.percent_words(1, 1000) == "under 1%" and an.percent_words(0, 1000) == "0%"


def test_fifteen_points_apart_is_worked_out_before_rounding():
    assert an.percent(546, 1000) - an.percent(404, 1000) == 15 and not an.far_apart(546, 1000, 404, 1000)      # really 14.2
    assert an.far_apart(55, 100, 40, 100) and an.far_apart(40, 100, 55, 100) and not an.far_apart(1, 1, 0, 0)

    def said(yes, n):
        return [an.Said({"answer_id": int(i < yes)}, "counted", "2026-10-05") for i in range(n)]

    for yes, stands in ((546, at.USUAL), (554, at.APART)):
        got = at._side_by_side({1: said(yes, 1000), 2: said(202, 500), 3: said(202, 500)}, [("yes", {1})])
        assert [got[i]["standing"] for i in (1, 2, 3)] == [stands, at.USUAL, at.USUAL] and got[1]["yes"]["points_from_the_rest"] == 15


def test_more_than_chance():
    assert an.beyond_chance(50, 100, 70, 100) is True and an.beyond_chance(50, 100, 55, 100) is False
    assert an.beyond_chance(10, 29, 90, 100) is None           # too few people
    assert an.beyond_chance(0, 100, 2, 100) is None            # too few of them gave it
    assert an.beyond_chance(50, 100, 65, 100) is True and an.beyond_chance(50, 100, 65, 100, an.SURE) is False


# -- shapes the demo doesn't have -----------------------------------------------------------------------


@pytest.fixture
def small(tmp_path):
    """One canvasser, a few knocks, and whatever answers a test adds."""
    store = Store(tmp_path / "small.sqlite")
    store.set_lookups("contact_type", [(2, "Walk"), (1, "Phone")])
    store.set_lookups("input_type", [(14, "MiniVAN"), (2, "Manual")])
    store.set_lookups("result", [(14, "Canvassed"), (1, "Not Home")])
    store.import_roster([{"program": "P", "person": "ana", "first_name": "Ana", "last_name": "Ruiz", "office": "North", "van_user_id": 1,
                          "role": "canvasser"}], "x", "test")
    pull = store.start_pull("ContactHistory", "a", "b")
    store.upsert_contacts([{"contact_id": i, "van_id": 100 + i, "result_id": 14, "canvassed_by": 1, "committee_id": 5,
                            "date_canvassed": f"2026-10-05T10:{i:02}:00", "input_type_id": 14, "contact_type_id": 2, "deleted": False}
                           for i in range(1, 5)], pull, "t")
    store.finish_pull(pull, status="ok")
    store.set_questions([{"surveyQuestionId": 9, "name": "Mayor", "responses": [
        {"surveyResponseId": 1, "name": "Yes"}, {"surveyResponseId": 2, "name": "Undecided"}]}])
    n = store.start_pull(SURVEY, "a", "b")
    store.finish_pull(n, status="ok", resource=SURVEY)

    def add(*rows):
        store.upsert_answers(SURVEY, [{"question_id": 9, "van_id": 100 + (r.get("contact_id") or 0), "recorded_by": 1, "committee_id": 5,
                                       "date_canvassed": "2026-10-05T10:30:00", "input_type_id": 14, "contact_type_id": 2,
                                       "deleted": False} | r for r in rows], n, "t")
        p = Program("P", 5, ("North",), survey=Survey("Mayor", support=("Yes",), undecided=("Undecided",)))
        return Toolbox(store, [p], Config(audit_log=None))

    yield add
    store.close()


async def test_one_question_asked_twice_at_a_door_counts_the_person_once(small):
    """A script that asks the same question again after a pitch, with no question of its own for it."""
    tb = small({"record_id": 1, "contact_id": 1, "answer_id": 2}, {"record_id": 2, "contact_id": 1, "answer_id": 1},
               {"record_id": 3, "contact_id": 2, "answer_id": 2}, {"record_id": 4, "contact_id": 2, "answer_id": 2},
               {"record_id": 5, "contact_id": 3, "answer_id": 1})
    x = await survey_results(tb, "2026-10-05", question="Mayor")
    c = x["counted"]
    assert (c["people_who_answered"], c["support"]["people"], c["undecided"]["people"]) == (3, 2, 1)
    assert c["asked_twice_the_same_day"] == {"people": 2, "changed_their_answer": 1}
    assert "2 people have two answers to it from the same day. Each counts once, by the last one; 1 changed." in x["answer_lines"]
    assert "too few to read much into" in _lines(x)


def _two_offices(tb, looked_up: bool, precincts=True) -> Toolbox:
    """Ana in North and Bo in South. North's list has precinct 1 and South's has 2. Person 101 lives in 1, and VAN has no
    precinct for anyone else, or nobody has looked yet."""
    tb.store.import_roster([{"program": "P", "person": who.lower(), "first_name": who, "last_name": "Ruiz", "office": office,
                             "van_user_id": uid, "role": "canvasser"} for who, office, uid in (("Ana", "North", 1), ("Bo", "South", 2))],
                           "x", "test")
    tb.store.set_precincts([(101, "1")] + [(v, None) for v in range(102, 120) if looked_up], "t")
    lists = {"North": ("1",), "South": ("2",)} if precincts else {}
    return Toolbox(tb.store, [replace(tb.programs[0], offices=("North", "South"), precincts=lists)], Config(audit_log=None))


@pytest.mark.parametrize("looked_up,precincts,word", [(True, True, "no precinct in VAN"), (False, True, "a precinct not looked up"),
                                                      (False, False, "no precinct list set"), (True, False, "no precinct list set")])
async def test_people_with_no_precinct_are_split_by_their_own_office(small, looked_up, precincts, word):
    """Found in review: they were one group, under the office of whoever came first."""
    loose = {"contact_id": None, "answer_id": 1}
    tb = _two_offices(small({"record_id": 1, "contact_id": 1, "answer_id": 1}, loose | {"record_id": 2, "van_id": 110},
                            *(loose | {"record_id": i, "van_id": 108 + i, "recorded_by": 2} for i in (3, 4))), looked_up, precincts)
    n = tb.store.start_pull(CODES, "a", "b")
    tb.store.finish_pull(n, status="ok", resource=CODES)
    tb.store.set_codes([{"activistCodeId": 4, "name": "Renter"}])
    tb.store.upsert_answers(CODES, [{"code_id": 4, "van_id": v, "recorded_by": by, "committee_id": 5, "input_type_id": 14, "contact_type_id": 2,
                                     "deleted": False, "record_id": v, "contact_id": None, "date_canvassed": "2026-10-05T10:30:00"}
                                    for v, by in ((101, 1), (110, 1), (111, 2), (112, 2))], n, "t")
    want = {("1", "North"): 1, (word, "North"): 1, (word, "South"): 2} if precincts else {(word, "North"): 2, (word, "South"): 2}
    x = await survey_results(tb, "2026-10-05", question="Mayor", group_by="precinct")
    assert {(g["precinct"], g["office"]): g["people_who_answered"] for g in x["groups"]} == want
    assert f"- People with {word}, South: support 100% (2 of 2 people), undecided 0% (0), too few people to read much into" in _lines(x)
    codes = await activist_codes_applied(tb, "2026-10-05", code="Renter", group_by="precinct")
    assert {(g["precinct"], g["office"]): g["people"] for g in codes["groups"]} == want
    assert f"- {word[0].upper()}{word[1:]}, South: 2 people" in codes["answer_lines"]
    # Said when a later pull may move them, as it is of doors.
    waiting = ("3 people count for the canvasser's office for now: their precinct hasn't been looked up yet, so a later pull may change "
               "that.")
    every, side = await survey_results(tb, "2026-10-05"), await compare_canvassers(tb, "2026-10-05")
    assert [waiting in y["answer_lines"] for y in (x, codes, every, side)] == [precincts and not looked_up] * 4
    # The offices say the same.
    offices = await survey_results(tb, "2026-10-05", question="Mayor", group_by="office")
    assert {g["office"]: g["people_who_answered"] for g in offices["groups"]} == {"North": 2, "South": 2}


async def test_what_isnt_in_an_answer_is_said_in_the_lines(small):
    """The page with no model key shows only the lines, so what a count leaves out can't be in `left_out` alone."""
    phone = {"contact_id": None, "contact_type_id": 1, "input_type_id": 2, "answer_id": 1}
    tb = _two_offices(small({"record_id": 1, "contact_id": 1, "answer_id": 1}, phone | {"record_id": 2, "van_id": 110},
                            *(phone | {"record_id": i, "van_id": 108 + i, "recorded_by": 2} for i in (3, 4)),
                            {"record_id": 5, "contact_id": None, "van_id": 113, "answer_id": 1, "recorded_by": None}), True)
    away = "{} to Mayor {} recorded by the same accounts away from a door (a call, a hand entry or an upload), and {} in this."
    unknown = "1 answer to Mayor in the whole committee doesn't show who recorded it, so it is in no program's count."
    for tool, kw in ((survey_results, {"question": "Mayor"}), (compare_canvassers, {"question": "Mayor"})):
        x = await tool(tb, "2026-10-05", **kw)
        assert away.format("Another 3 answers", "were", "aren't") in x["answer_lines"] and unknown in x["answer_lines"]
        assert x["left_out"]["away_from_door"]["answers"] == 3 and "these_cover" not in x["left_out"]
        # An office's lines are about that office. What `left_out` counts is the program's, and it says so.
        x = await tool(tb, "2026-10-05", office="North", **kw)
        assert away.format("Another 1 answer", "was", "isn't") in x["answer_lines"]
        assert x["left_out"]["away_from_door"]["answers"] == 3 and x["left_out"]["these_cover"].startswith("more than North: all of P,")
        x = await tool(tb, "2026-10-05", office="South", **kw)
        assert away.format("2 answers", "were", "aren't") in x["answer_lines"]
    assert away.replace(" to Mayor", "").format("Another 3 answers", "were", "aren't") in (await survey_results(tb, "2026-10-05"))["answer_lines"]


async def test_accounts_not_reviewed_are_said_in_the_list_of_questions_too(tb):
    n = sum(s.bucket == "unreviewed" for s in _heard(tb).said)
    assert n and f"{n} answers by accounts not reviewed yet, across all of Northstar Field, aren't in this." in (await ask(tb))["answer_lines"]


async def test_blank_kinds_come_from_the_knock_and_the_recorder_wins(small):
    tb = small({"record_id": 1, "contact_id": 1, "answer_id": 1, "contact_type_id": None, "input_type_id": None},
               {"record_id": 2, "contact_id": 2, "answer_id": 1, "recorded_by": 77},          # somebody else's, on Ana's knock
               {"record_id": 3, "contact_id": 3, "answer_id": 1, "recorded_by": None, "committee_id": None, "date_canvassed": None})
    x = await survey_results(tb, "2026-10-05", question="Mayor")
    assert x["counted"]["people_who_answered"] == 2 and x["left_out"]["other_groups_in_the_committee"]["answers"] == 1


async def test_a_person_whose_answer_changed_counts_by_the_last_and_once_in_each_week(small):
    tb = small({"record_id": 1, "contact_id": 1, "answer_id": 2},
               {"record_id": 2, "contact_id": None, "van_id": 101, "answer_id": 1, "date_canvassed": "2026-10-13T10:00:00"})
    x = await survey_results(tb, "2026-10-05", "2026-10-16", question="Mayor", group_by="week")
    assert x["counted"]["people_who_answered"] == 1 and x["counted"]["support"]["people"] == 1
    (one,) = x["weeks"][0]["series"]
    assert one["people_who_answered"] == [1, 1] and "too few people to say" in _lines(x)
    assert one["weeks_with_too_few_people_to_read_much_into"] == ["Oct 5 to 11", "Oct 12 to 16"]
    assert "Too few people to read much into: Oct 5 to 11 (1) and Oct 12 to 16 (1)." in _lines(x)


async def test_only_the_weeks_with_a_few_people_are_called_too_few(tb):
    assert "Too few" not in _lines(await ask(tb, answer="support", group_by="week"))
    x = await ask(tb, answer="support", group_by="week", start_date="2026-10-04", end_date="2026-10-16")
    whole = x["weeks"][0]["series"][0]
    few = [w for w, n in zip(x["weeks"][0]["weeks"], whole["people_who_answered"], strict=True) if 0 < n < 30]
    assert whole.get("weeks_with_too_few_people_to_read_much_into", []) == few
    y = await ask(tb, answer="support", group_by="week", office="Harbor", start_date="2026-10-11", end_date="2026-10-12")
    (harbor,) = y["weeks"][0]["series"]
    assert min(n for n in harbor["people_who_answered"] if n) < 30
    assert all(f"{w} ({n})" in _lines(y).split("Too few people to read much into: ")[1] for w, n in zip(
        y["weeks"][0]["weeks"], harbor["people_who_answered"], strict=True) if 0 < n < 30)


async def test_records_with_no_date_and_no_knock_are_said_never_dropped_in_silence(small):
    """Everything but VAN's own ID can be blank. With no date and no knock to take one from, a record is in no dates at all."""
    lost = {"contact_id": None, "van_id": 150, "answer_id": 1, "date_canvassed": None}
    tb = small({"record_id": 1, "contact_id": 1, "answer_id": 1},
               {"record_id": 2, "contact_id": 2, "answer_id": 1, "date_canvassed": None},      # the knock's date is used
               lost | {"record_id": 3}, lost | {"record_id": 4, "recorded_by": None, "committee_id": None},
               lost | {"record_id": 5, "deleted": True}, lost | {"record_id": 6, "committee_id": 6},
               lost | {"record_id": 7, "question_id": 8})
    n = tb.store.start_pull(CODES, "a", "b")
    tb.store.finish_pull(n, status="ok", resource=CODES)
    tb.store.set_codes([{"activistCodeId": 4, "name": "Renter"}])
    tb.store.upsert_answers(CODES, [{"code_id": 4, "van_id": 101, "recorded_by": 1, "committee_id": 5, "input_type_id": 14, "contact_type_id": 2,
                                     "deleted": False, "record_id": i, "contact_id": k, "date_canvassed": None}
                                    for i, k in ((1, 1), (2, None))], n, "t")
    assert tb.store.undated(SURVEY, 5) == {9: 2, 8: 1} and tb.store.undated(CODES, 5) == {4: 1}
    mayor = ("2 answers to Mayor in the whole committee have no date, and no knock that would give them one, so they are in no count "
             "whatever dates are asked about.")
    x = await survey_results(tb, "2026-10-05", question="Mayor")
    assert x["counted"]["people_who_answered"] == 2 and mayor in x["answer_lines"]
    assert x["left_out"]["no_date"]["answers_in_the_whole_committee"] == 2
    every = await survey_results(tb, "2026-10-05")
    assert "3 answers in the whole committee have no date" in _lines(every) and every["left_out"]["no_date"]
    assert mayor in (await compare_canvassers(tb, "2026-10-05"))["answer_lines"]
    talks = await conversations_without_answers(tb, "2026-10-05")
    assert "3 answers in the whole committee have no date" in _lines(talks)
    assert (talks["left_out"]["answers_with_no_date"], talks["left_out"]["codes_with_no_date"]) == (3, 1)
    codes = await activist_codes_applied(tb, "2026-10-05", code="Renter")
    assert codes["counted"]["people"] == 1 and "1 code for Renter in the whole committee has no date" in _lines(codes)
    assert codes["left_out"]["no_date"]["codes_in_the_whole_committee"] == 1
    # A day with nothing on it still says so.
    assert mayor in (await survey_results(tb, "2026-10-09", question="Mayor"))["answer_lines"]


async def test_an_office_has_its_own_first_and_last_day(small):
    """Found in review: North was said to have been asked until the day South was."""
    tb = _two_offices(small(*({"record_id": i, "contact_id": None, "van_id": 200 + i, "answer_id": 1, "recorded_by": by,
                               "date_canvassed": f"2026-10-{d:02}T10:00:00"} for i, (by, d) in enumerate([(1, 5), (1, 6), (2, 8), (2, 9)], 1))),
                      True, precincts=False)
    # A first or last day is only news when they were talking to people before or after it.
    n = tb.store.start_pull("ContactHistory", "a", "b")
    tb.store.upsert_contacts([{"contact_id": 100 * by + d, "van_id": 300 + 100 * by + d, "result_id": 14, "canvassed_by": by, "committee_id": 5,
                               "input_type_id": 14, "date_canvassed": f"2026-10-{d:02}T10:00:00", "contact_type_id": 2, "deleted": False}
                              for by in (1, 2) for d in (2, 12)], n, "t")
    tb.store.finish_pull(n, status="ok")
    for office, first, last in ((None, "2026-10-05", "2026-10-09"), ("North", "2026-10-05", "2026-10-06"), ("South", "2026-10-08", "2026-10-09")):
        c = (await survey_results(tb, "2026-10-01", "2026-10-16", question="Mayor", office=office))["counted"]
        assert (c["first_answer"], c["last_answer"]) == (first, last)


async def test_people_picked_by_one_answer_are_in_the_office_that_answer_puts_them_in(small):
    """Ana in North asked the first question and Bo in South the other. Found in review: the person was in South's group and in
    none when South alone was asked about."""
    tb = _two_offices(small({"record_id": 1, "contact_id": None, "van_id": 201, "answer_id": 2},
                            {"record_id": 2, "contact_id": None, "van_id": 201, "answer_id": 5, "question_id": 8, "recorded_by": 2}), True, False)
    tb.store.set_questions([{"surveyQuestionId": 9, "name": "Mayor", "responses": [{"surveyResponseId": 2, "name": "Undecided"}]},
                            {"surveyQuestionId": 8, "name": "Issue", "responses": [{"surveyResponseId": 5, "name": "Roads"}]}])
    kw = {"question": "Issue", "among_answer": "undecided", "group_by": "office"}
    x = await survey_results(tb, "2026-10-05", **kw)
    assert {g["office"]: g["people_who_answered"] for g in x["groups"]} == {"North": 1, "South": 0}
    assert [(await survey_results(tb, "2026-10-05", office=o, **kw))["counted"]["among"]["people"] for o in ("North", "South")] == [1, 0]


async def test_an_answer_saved_days_later_still_belongs_to_its_conversation(small):
    """VAN links it to the knock, so the conversation has an answer, whatever date the answer carries."""
    tb = small({"record_id": 1, "contact_id": 1, "answer_id": 1, "date_canvassed": "2026-10-07T09:00:00"},
               {"record_id": 2, "contact_id": 2, "answer_id": 1, "date_canvassed": "2026-10-07T09:00:00", "deleted": True})
    x = await conversations_without_answers(tb, "2026-10-05")
    assert (x["counted"]["conversations"], x["counted"]["with_an_answer"]) == (4, 1)
    assert "That's too few conversations to read much into." in x["answer_lines"][0]


# -- canvassers in an office with few of them ------------------------------------------------------------


def _office_of(small, offices: dict[str, list[tuple[str, int, int]]], ids: dict[str, int] | None = None) -> Toolbox:
    """Each canvasser as (name, people who answered Mayor, how many of them said Yes). `ids` gives their accounts, which is also
    the order they're added in, so the order can be turned around."""
    names = [(who, office, n, yes) for office, people in offices.items() for who, n, yes in people]
    uid = ids or {who: 11 + i for i, (who, *_) in enumerate(names)}
    rows, next_ = [], iter(range(1, 10_000))
    for who, _, n, yes in names:
        for i in range(n):
            r = next(next_)
            rows.append({"record_id": r, "contact_id": None, "van_id": 1000 + r, "recorded_by": uid[who], "answer_id": 1 if i < yes else 2})
    tb = small(*rows)
    tb.store.import_roster([{"program": "P", "person": who.lower(), "first_name": who, "last_name": "Ruiz", "office": office,
                             "van_user_id": uid[who], "role": "canvasser"} for who, office, *_ in sorted(names, key=lambda x: uid[x[0]])],
                           "x", "test")
    return Toolbox(tb.store, [replace(tb.programs[0], offices=tuple(offices))], Config(audit_log=None))


def _standing(x) -> dict[str, str]:
    return {p["person"].split()[0]: p["standing"] for p in x["stand_apart"] + x["everyone_else"]}


@pytest.mark.parametrize("ids", [{"Bo": 11, "Cy": 12}, {"Bo": 12, "Cy": 11}])
async def test_of_two_who_differ_neither_is_singled_out(small, ids):
    """Found in review: the one with the higher ID was said to stand apart, and the other to be within the usual range."""
    tb = _office_of(small, {"North": [("Bo", 40, 32), ("Cy", 40, 16)]}, ids)
    x = await compare_canvassers(tb, "2026-10-05")
    assert x["stand_apart"] == [] and set(_standing(x).values()) == {at.DIFFERS} and "within the usual range" not in _lines(x)
    assert x["answer_lines"][:2] == [
        "P on Oct 5, Mayor: the canvassers in North differ, and nothing shows whose answers are unusual.",
        "- North: support, Bo R. 80% (32 of 40) and Cy R. 40% (16 of 40); undecided, Bo R. 20% (8 of 40) and Cy R. 60% (24 of 40)."]
    assert "not a finding" in _lines(x)


async def test_when_as_many_differ_as_agree_nobody_is_singled_out(small):
    four = [("Bo", 100, 90), ("Cy", 100, 90), ("Di", 100, 40), ("Ed", 100, 40)]
    x = await compare_canvassers(_office_of(small, {"North": four}), "2026-10-05")
    assert x["stand_apart"] == [] and set(_standing(x).values()) == {at.DIFFERS}


@pytest.mark.parametrize("high,apart", [((90,), {"Bo"}), ((90, 90), {"Bo", "Cy"})])
async def test_a_few_beside_a_larger_group_that_agrees_still_stand_apart(small, high, apart):
    people = [(who, 100, yes) for who, yes in zip(("Bo", "Cy", "Di", "Ed", "Flo", "Gus"), (*high, 40, 41, 40), strict=False)]
    x = await compare_canvassers(_office_of(small, {"North": people}), "2026-10-05")
    assert {p["person"].split()[0] for p in x["stand_apart"]} == apart
    assert {who for who, s in _standing(x).items() if s == at.USUAL} == {"Di", "Ed", "Flo", "Cy"} & {p[0] for p in people} - apart
    assert "3 other canvassers with 30 or more people are within the usual range." in x["answer_lines"]


async def test_canvassers_with_a_few_answers_each_count_as_a_group_when_they_have_enough_together(small):
    """Cy, Di and Ed have under 30 each. Together they say who is unusual only with 30 or more, and a few answers settle nothing."""
    x = await compare_canvassers(_office_of(small, {"North": [("Bo", 50, 45), ("Cy", 20, 8), ("Di", 20, 8)]}), "2026-10-05")
    assert _standing(x) == {"Bo": at.APART, "Cy": at.SMALL, "Di": at.SMALL}
    assert "Bo R., North: support 90% (45 of 50 people), where the rest have 40% (16 of 40)" in _lines(x)
    assert "Too few people to compare: Cy R. (20) and Di R. (20)." in x["answer_lines"] and "usual range" not in _lines(x)


async def test_a_few_answers_dont_settle_which_of_two_is_unusual(small):
    x = await compare_canvassers(_office_of(small, {"North": [("Bo", 50, 45), ("Cy", 50, 20), ("Di", 3, 1)]}), "2026-10-05")
    assert _standing(x) == {"Bo": at.DIFFERS, "Cy": at.DIFFERS, "Di": at.SMALL} and not x["stand_apart"]
    assert "- North: support, Bo R. 90% (45 of 50) and Cy R. 40% (20 of 50);" in _lines(x) and "(1 of 3)" not in _lines(x)


@pytest.mark.parametrize("others", [[], [("Cy", 20, 2), ("Di", 9, 0)]])
async def test_someone_with_too_few_answers_beside_theirs_is_not_called_usual(small, others):
    """Found in review: alone in the office, or beside 29 answers, they were within the usual range."""
    tb = _office_of(small, {"North": [("Bo", 40, 32), *others], "South": [("Ed", 50, 25), ("Flo", 50, 26)]})
    x = await compare_canvassers(tb, "2026-10-05")
    assert _standing(x) == {"Bo": at.ALONE, "Ed": at.USUAL, "Flo": at.USUAL} | {who: at.SMALL for who, *_ in others}
    assert "Too few answers to compare them with the rest of their office: Bo R. (40)." in x["answer_lines"]
    assert "2 canvassers with 30 or more people are within the usual range." in x["answer_lines"]
    assert x["answer_lines"][0].endswith("of those who can be compared, nobody's answers stand apart from the rest of the same office.")
    north = await compare_canvassers(tb, "2026-10-05", office="North")
    assert "usual range" not in _lines(north) and north["answer_lines"][0] == (
        "North on Oct 5, Mayor: nobody can be compared. That takes answers from 30 people, and from 30 more by others in the same office.")


async def test_one_canvasser_with_many_answers_doesnt_make_a_usual_one_look_apart(small):
    """Found in review: Xi is most of the office, so beside everyone else Yo looked as unusual as Xi and was named too."""
    people = [("Xi", 1000, 900), ("Yo", 30, 13), *((who, 40, 20) for who in ("Bo", "Cy", "Di", "Ed"))]
    x = await compare_canvassers(_office_of(small, {"North": people}), "2026-10-05")
    assert _standing(x) == {"Xi": at.APART} | dict.fromkeys(("Yo", "Bo", "Cy", "Di", "Ed"), at.USUAL)
    assert "- Xi R., North: support 90% (900 of 1,000 people), where the rest have 49% (93 of 190);" in _lines(x)
    yo = next(p for p in x["everyone_else"] if p["person"] == "Yo R.")
    assert (yo["rest_who_answered"], yo["support"]["rest_people"]) == (160, 80)          # beside the four, not beside Xi


@pytest.mark.parametrize("yes,says", [(38, "1 canvasser has answers that stand apart from the rest of the same office."),
                                      (20, "nobody's answers stand apart from the rest of the same office.")])
async def test_a_canvasser_with_answers_in_two_offices_is_one_canvasser(small, yes, says):
    """An answer is the office's whose precinct the voter lives in, so one canvasser can be beside both offices' others."""
    others = {"North": [(who, 40, 20) for who in ("Bo", "Cy")], "South": [(who, 40, 20) for who in ("Di", "Ed")]}
    tb = _office_of(small, others)
    tb.store.import_roster([{"program": "P", "person": "ana", "first_name": "Ana", "last_name": "Ruiz", "office": "North", "van_user_id": 1,
                             "role": "canvasser"}], "x", "test")
    small(*({"record_id": 5000 + i, "contact_id": None, "van_id": 5000 + i, "answer_id": 1 if i % 40 < yes else 2} for i in range(80)))
    tb.store.set_precincts([(v, "2" if v >= 5040 or 1080 < v < 5000 else "1") for v in (*range(1001, 1161), *range(5000, 5080))], "t")
    tb = Toolbox(tb.store, [replace(tb.programs[0], precincts={"North": ("1",), "South": ("2",)})], Config(audit_log=None))
    x = await compare_canvassers(tb, "2026-10-05")
    assert x["answer_lines"][0].endswith(says) and x["counted"]["people_who_answered"] == 240
    rows = [p for p in x["stand_apart"] + x["everyone_else"] if p["person"] == "Ana R."]
    assert [(p["office"], p["people_who_answered"]) for p in rows] == [("North", 40), ("South", 40)]
    usual = "4 other canvassers" if yes == 38 else "5 canvassers"
    assert f"{usual} with 30 or more people are within the usual range." in x["answer_lines"]


async def test_a_canvasser_with_no_office_is_in_every_split_and_beside_nobody(small):
    """Found in review: their answers were in the total and in no group, so the parts didn't add up to it."""
    tb = _office_of(small, {"North": [("Bo", 40, 20), ("Cy", 40, 20)]})
    tb.store.import_roster([{"program": "P", "person": "ana", "first_name": "Ana", "last_name": "Ruiz", "office": None, "van_user_id": 1,
                             "role": "canvasser"}], "x", "test")
    small(*({"record_id": 5000 + i, "contact_id": None, "van_id": 5000 + i, "answer_id": 1} for i in range(40)))
    _with_codes(tb, {"record_id": 1, "van_id": 5000}, {"record_id": 2, "van_id": 1001, "recorded_by": 11})
    line = "{}: support 100% (40 of 40 people), undecided 0% (0)"
    for by, who in (("office", "In no office yet"), ("person", "Ana R.")):
        x = await survey_results(tb, "2026-10-05", question="Mayor", group_by=by)
        assert sum(g["people_who_answered"] for g in x["groups"]) == x["counted"]["people_who_answered"] == 120
        assert f"- {line.format(who)}" in x["answer_lines"]
        assert sum(g["people"] for g in (await activist_codes_applied(tb, "2026-10-05", group_by=by))["groups"]) == 2
    weeks = (await survey_results(tb, "2026-10-05", question="Mayor", group_by="week"))["weeks"][0]["series"]
    assert sum(s["people_who_answered"][0] for s in weeks[1:]) == weeks[0]["people_who_answered"][0] == 120
    x = await compare_canvassers(tb, "2026-10-05")
    assert _standing(x) == {"Ana": at.NOBODY, "Bo": at.USUAL, "Cy": at.USUAL}
    assert "In no office yet, so there is nobody to compare them with: Ana R. (40)." in x["answer_lines"]
    assert x["answer_lines"][0].startswith("P on Oct 5, Mayor: of those who can be compared, nobody's answers stand apart")


async def test_where_the_precinct_says_whose_a_door_is_a_canvasser_isnt_called_officeless():
    """Their accounts are ours by a name rule and have no office of their own, so their office was read out as "no office yet"."""
    store = Store(demo_store_path("rule"), read_only=True)
    try:
        tb = Toolbox(store, demo_programs(), Config(audit_log=None))
        x = await survey_results(tb, **ALL | NS, question="Mayor support", group_by="person")
        assert "- Priya S.: support 97% (131 of 135 people), undecided 1% (2), oppose 1% (1)" in x["answer_lines"] and x["groups"][0]["office"] is None
        for tool, kw in ((conversations_without_answers, {}), (activist_codes_applied, {"group_by": "person"})):
            assert "no office" not in " ".join((await tool(tb, **ALL | NS, **kw))["answer_lines"])
        # The few with no precinct in VAN are in no office. What those canvassers have in an office is compared there.
        x = await survey_results(tb, **ALL | NS, question="Mayor support", group_by="office")
        assert [g["office"] for g in x["groups"]] == ["Northside", "Eastside", "Harbor", at.NO_OFFICE]
        assert any(line.startswith("- In no office yet: support 80% (12 of 15 people)") for line in x["answer_lines"])
        lines = (await compare_canvassers(tb, **ALL | NS))["answer_lines"]
        assert lines[1].startswith("- Priya S., Northside: support 97%")
        assert any(line.startswith("In no office yet, so there is nobody to compare them with: Priya S. (4), ") for line in lines)
        assert any(line.startswith("Too few people to compare: Alex M. (25), ") for line in lines)
    finally:
        store.close()


# -- names as VAN has them, or doesn't -------------------------------------------------------------------


def _scripts(small, questions, survey=Survey(), **answers: list[int]) -> Toolbox:
    """People who each gave the answers in one of the lists, as {"q9": [1, 1, 2]}."""
    rows = [{"question_id": int(q[1:]), "answer_id": a, "van_id": 200 + i} for q, given in answers.items() for i, a in enumerate(given)]
    tb = small(*(r | {"record_id": i, "contact_id": None} for i, r in enumerate(rows, 1)))
    if questions:
        tb.store.set_questions([{"surveyQuestionId": q, "name": name, "responses": [{"surveyResponseId": i, "name": n} for i, n in of]}
                                for q, name, of in questions])
    return Toolbox(tb.store, [replace(tb.programs[0], survey=survey)], Config(audit_log=None))


async def test_a_range_of_ages_keeps_both_ends(small):
    """Found in review: "18 - 34" was read as a numbered answer and came out as "34"."""
    tb = _scripts(small, [(8, "Age", [(4, "18 - 34"), (5, "35 - 49"), (6, "50+"), (7, "1 - Won't say")])], q8=[4] * 30 + [5] * 9 + [7])
    x = await survey_results(tb, "2026-10-05", question="Age")
    assert "P on Oct 5, Age, of 40 people who answered: 18 - 34 75% (30), 35 - 49 23% (9), Won't say 3% (1)." in x["answer_lines"]
    assert (await survey_results(tb, "2026-10-05", question="Age", answer="18 - 34"))["counted"]["asked_about"]["people"] == 30


async def test_two_questions_or_answers_with_one_name_are_told_apart(small):
    """Found in review: two answers named Other were one line in a split, and the second one's people were lost."""
    survey = Survey("Mayor", support=("Yes",), undecided=("Undecided",))
    asked = [(9, "Mayor", [(1, "Yes"), (2, "Undecided")]), (7, "Mayor", [(1, "Yes"), (2, "Undecided")]), (8, "Issue", [(5, "Other"), (6, "Other")])]
    tb = _scripts(small, asked, survey, q9=[1] * 60 + [2] * 30, q7=[1] * 3, q8=[5] * 30 + [6] * 10)
    x = await survey_results(tb, "2026-10-05")
    assert [q["question"] for q in x["counted"]["questions"]] == ["Mayor (9)", "Issue"]
    assert "Hardly asked by P, so there is nothing to read in it: Mayor (7) (3 people)." in x["answer_lines"]
    assert (await survey_results(tb, "2026-10-05", question="Mayor"))["counted"]["question"] == "Mayor (9)"          # the one it asks
    assert (await survey_results(tb, "2026-10-05", question="7"))["counted"]["people_who_answered"] == 3
    (north,) = (await survey_results(tb, "2026-10-05", question="Issue", group_by="office"))["groups"]
    assert north["answers"] == {"Other (5)": 30, "Other (6)": 10}


async def test_support_set_by_number_counts_before_any_name_is_loaded(small):
    """A key that can't read the list of questions still has their numbers, and the settings can name those."""
    tb = _scripts(small, None, Survey("9", support=("1",), undecided=("2",)), q9=[1] * 30 + [2] * 10)
    with tb.store.tx() as db:
        db.execute("DELETE FROM survey_answers")
        db.execute("DELETE FROM survey_questions")
    x = await survey_results(tb, "2026-10-05", answer="support")
    assert x["answer_lines"][0] == "P on Oct 5, question 9: support 75% (30 of 40 people who answered)."


async def test_an_answer_the_settings_give_two_meanings_is_refused(small):
    """Found in review: support by its name and undecided by its number, so one answer was in both shares. The settings
    alone can't show that; the questions can. What has nothing to do with support still answers."""
    tb = _scripts(small, [(9, "Mayor", [(1, "Yes"), (2, "Undecided")])], Survey("Mayor", support=("Yes",), undecided=("1", "Undecided")),
                  q9=[1] * 30 + [2] * 10)
    for tool, kw in ((survey_results, {}), (survey_results, {"answer": "support"}), (compare_canvassers, {})):
        with pytest.raises(ToolInputError, match="P's settings have Yes on Mayor as both support and undecided"):
            await tool(tb, "2026-10-05", **kw)
    assert (await conversations_without_answers(tb, "2026-10-05"))["answer_lines"]


async def test_asked_again_is_said_without_a_support_setting(small):
    """Found in review: with only the undecided answers set, everyone asked again was said to have gone elsewhere."""
    asked = [(9, "Mayor", [(1, "Yes"), (2, "Undecided")]), (8, "Mayor again", [(1, "Yes"), (2, "Undecided")])]
    tb = _scripts(small, asked, Survey("Mayor", undecided=("Undecided",), second_ask="Mayor again"), q9=[2] * 40, q8=[1] * 35 + [2] * 5)
    line = next(x for x in (await survey_results(tb, "2026-10-05", question="Mayor again"))["answer_lines"] if "asked again" in x)
    assert line.startswith("Of the 40 people undecided on Mayor, 40 were asked again the same day") and "elsewhere" not in line


async def test_answers_given_as_often_as_each_other_are_both_named(small):
    tb = _scripts(small, [(8, "Issue", [(5, "Roads"), (6, "Taxes")])], q8=[5] * 20 + [6] * 20)
    (issue,) = (await survey_results(tb, "2026-10-05"))["counted"]["questions"]
    assert issue["answers"] == {"Roads": 20, "Taxes": 20}


# -- records that were taken back, show too little, or are from a shared list ------------------------------


def _with_codes(tb, *rows) -> None:
    n = tb.store.start_pull(CODES, "a", "b")
    tb.store.finish_pull(n, status="ok", resource=CODES)
    tb.store.set_codes([{"activistCodeId": 4, "name": "Renter"}])
    tb.store.upsert_answers(CODES, [{"code_id": 4, "recorded_by": 1, "committee_id": 5, "input_type_id": 14, "contact_type_id": 2, "deleted": False,
                                     "contact_id": None, "date_canvassed": "2026-10-05T10:30:00"} | r for r in rows], n, "t")


async def test_what_was_taken_back_isnt_waiting_for_a_review():
    """Found in review: a deleted answer by an account nobody reviewed was counted among those waiting for one."""
    store = Store(demo_store_path("standard"))
    try:
        box = Toolbox(store, demo_programs(), Config(audit_log=None))
        waiting = [s.row for s in _heard(box).said if s.bucket == "unreviewed"]
        first = waiting[0]
        knock = next(r["contact_id"] for r in waiting if r["contact_id"] not in (None, first["contact_id"]))
        gone = {first["record_id"]} | {r["record_id"] for r in waiting if r["contact_id"] == knock}
        with store.tx() as db:
            db.execute("UPDATE survey_responses SET deleted = 1 WHERE record_id = ?", (first["record_id"],))
            db.execute("UPDATE contacts SET deleted = 1 WHERE contact_id = ?", (knock,))
        after = {s.row["record_id"]: s.bucket for s in _heard(box).said}
        assert len(gone) > 1 and {after[i] for i in gone} == {an.GONE}
        assert sum(b == "unreviewed" for b in after.values()) == len(waiting) - len(gone)
        x, n = await ask(box), sum(s.bucket == "unreviewed" for s in _heard(box).said)
        assert x["left_out"]["unreviewed"]["answers"] == n and f"{n} answers by accounts not reviewed yet" in _lines(x)
    finally:
        store.close()


async def test_a_record_that_doesnt_show_what_was_recorded_is_in_no_count_and_said(small):
    """Found in review: a blank answer was read out as "None", and a blank code stopped the tool."""
    tb = small({"record_id": 1, "contact_id": 1, "answer_id": 1}, {"record_id": 2, "contact_id": 2, "answer_id": None},
               {"record_id": 3, "contact_id": 3, "answer_id": 1, "question_id": None}, {"record_id": 4, "contact_id": 4, "answer_id": None,
                                                                                        "recorded_by": 77})
    _with_codes(tb, {"record_id": 1, "van_id": 101}, {"record_id": 2, "van_id": 102, "code_id": None})
    for kw in ({}, {"question": "Mayor"}):
        x = await survey_results(tb, "2026-10-05", **kw)
        assert x["counted"].get("people_who_answered", x["counted"].get("people")) == 1 and "None" not in _lines(x)
        assert "2 answers by P's canvassers don't show which question or which answer, so they are in no count." in x["answer_lines"]
        assert x["left_out"]["blank"]["answers"] == 2
    x = await activist_codes_applied(tb, "2026-10-05")
    assert x["counted"]["codes_applied"] == 1 and "1 code by P's canvassers doesn't show which code, so it is in no count." in x["answer_lines"]


async def test_a_deleted_record_keeps_what_it_said_before(small):
    """VAN's row for a deletion can come with its other columns blank. Without its old date, it was in no dates at all."""
    tb = small({"record_id": 1, "contact_id": None, "van_id": 150, "answer_id": 1})
    small({"record_id": 1, "contact_id": None, "van_id": None, "answer_id": None, "question_id": None, "recorded_by": None, "committee_id": None,
           "date_canvassed": None, "deleted": True})
    (row,) = tb.store.rows("SELECT question_id, answer_id, van_id, recorded_by, committee_id, canvass_date, deleted FROM survey_responses")
    assert tuple(row.values()) == (9, 1, 150, 1, 5, "2026-10-05", 1)
    x = await survey_results(tb, "2026-10-05", question="Mayor")
    assert x["counted"]["people_who_answered"] == 0 and x["left_out"]["removed"]["answers"] == 1 and "no date" not in _lines(x)


async def test_an_answer_that_fits_two_conversations_is_in_neither_and_said(small):
    """Ana talked to person 101 twice that day. An answer with no recorder and no knock could be from either one."""
    tb = small({"record_id": 1, "contact_id": None, "van_id": 101, "answer_id": 1, "recorded_by": None},
               {"record_id": 2, "contact_id": 2, "answer_id": 1})
    n = tb.store.start_pull("ContactHistory", "a", "b")
    tb.store.upsert_contacts([{"contact_id": 9, "van_id": 101, "result_id": 14, "canvassed_by": 1, "committee_id": 5, "input_type_id": 14,
                               "date_canvassed": "2026-10-05T12:00:00", "contact_type_id": 2, "deleted": False}], n, "t")
    tb.store.finish_pull(n, status="ok")
    x = await conversations_without_answers(tb, "2026-10-05")
    assert (x["counted"]["conversations"], x["counted"]["with_an_answer"]) == (5, 1)
    assert ("1 answer doesn't show who recorded it, or at which of the conversations with the same person that day, so it is in none of them."
            in x["answer_lines"])


async def test_what_was_taken_back_isnt_counted_as_maybe_either(small):
    tb = small(*({"record_id": i, "contact_id": i, "answer_id": 1, "recorded_by": 7, "deleted": i == 2} for i in (1, 2, 3)))
    with tb.store.tx() as db:
        db.execute("INSERT INTO roster (program, van_user_id, status) VALUES ('P', 7, 'maybe')")
        db.execute("UPDATE contacts SET deleted = 1 WHERE contact_id = 3")
    x = await survey_results(tb, "2026-10-05", question="Mayor")
    assert x["counted"]["people_who_answered"] == 0 and x["left_out"] == {"maybe": {"answers": 1, "why": an.WHY["maybe"]}}


async def test_an_answer_with_no_person_is_about_the_person_at_its_knock(small):
    tb = small({"record_id": 1, "contact_id": 1, "answer_id": 2}, {"record_id": 2, "contact_id": 1, "answer_id": 1, "van_id": None})
    tb = _two_offices(tb, True)
    x = await survey_results(tb, "2026-10-05", question="Mayor", group_by="precinct")
    assert x["counted"]["people_who_answered"] == 1 and x["counted"]["support"]["people"] == 1
    assert [(g["precinct"], g["people_who_answered"]) for g in x["groups"]] == [("1", 1)]


async def test_a_list_shared_with_another_group_is_left_out_of_answers_and_codes(small):
    lone = {"contact_id": None, "van_id": None}
    tb = small({"record_id": 1, "contact_id": 1, "answer_id": 1}, {"record_id": 2, "contact_id": 2, "answer_id": 1},
               {"record_id": 3, "contact_id": 3, "answer_id": 1, "van_id": None}, lone | {"record_id": 4, "van_id": 102, "answer_id": 1})
    _with_codes(tb, {"record_id": 1, "van_id": 101}, {"record_id": 2, "van_id": 102})
    tb.store.add_exclusion({"program": "P", "kind": "shared_list", "van_ids": [102, 103], "reason": "shared"})
    x = await survey_results(tb, "2026-10-05", question="Mayor")
    assert x["counted"]["people_who_answered"] == 1 and x["left_out"]["excluded_shared_list"]["answers"] == 3
    codes = await activist_codes_applied(tb, "2026-10-05")
    assert codes["counted"]["people"] == 1 and codes["left_out"]["excluded_shared_list"]["codes"] == 1


async def test_records_that_show_no_committee_are_said(small):
    none = {"contact_id": None, "committee_id": None, "van_id": 150, "answer_id": 1}
    tb = small({"record_id": 1, "contact_id": 1, "answer_id": 1}, {"record_id": 2, "contact_id": 2, "answer_id": 1, "committee_id": None},
               none | {"record_id": 3}, none | {"record_id": 4, "recorded_by": None}, none | {"record_id": 5, "deleted": True})
    _with_codes(tb, {"record_id": 1, "van_id": 101}, {"record_id": 2, "van_id": 150, "committee_id": None})
    says = "2 answers{} don't show which committee they are from, so they are in no program's count."
    x = await survey_results(tb, "2026-10-05", question="Mayor")
    assert x["counted"]["people_who_answered"] == 2 and says.format(" to Mayor") in x["answer_lines"]      # the knock's committee is used
    assert x["left_out"]["no_committee_shown"]["answers"] == 2
    assert says.format("") in (await survey_results(tb, "2026-10-05"))["answer_lines"]
    assert says.format(" to Mayor") in (await compare_canvassers(tb, "2026-10-05"))["answer_lines"]
    codes = await activist_codes_applied(tb, "2026-10-05")
    assert "1 code doesn't show which committee it is from, so it is in no program's count." in codes["answer_lines"]


async def test_a_person_with_codes_from_two_offices_is_in_one_of_them(small):
    """Found in review: asked for one at a time, each office counted them."""
    tb = _two_offices(small({"record_id": 1, "contact_id": 1, "answer_id": 1}), True)
    _with_codes(tb, {"record_id": 1, "van_id": 110}, {"record_id": 2, "van_id": 110, "recorded_by": 2, "date_canvassed": "2026-10-05T12:00:00"})
    split = await activist_codes_applied(tb, "2026-10-05", group_by="office")
    alone = {o: (await activist_codes_applied(tb, "2026-10-05", office=o))["counted"]["people"] for o in ("North", "South")}
    assert {g["office"]: g["people"] for g in split["groups"]} == alone == {"North": 0, "South": 1}


async def test_one_offices_few_answers_dont_say_what_the_program_asks(small):
    """Found in review: a question asked in South all week was "hardly asked" by the program, going by North's 4 answers."""
    def rows(start, n, by, question, answer):
        return [{"record_id": start + i, "contact_id": None, "van_id": start + i, "recorded_by": by, "question_id": question, "answer_id": answer}
                for i in range(n)]

    small({"record_id": 1, "contact_id": 1, "answer_id": 1}).store.set_questions([
        {"surveyQuestionId": 9, "name": "Mayor", "responses": [{"surveyResponseId": 1, "name": "Yes"}, {"surveyResponseId": 2, "name": "Undecided"}]},
        {"surveyQuestionId": 8, "name": "Roads", "responses": [{"surveyResponseId": 5, "name": "Fix them"}]},
        {"surveyQuestionId": 7, "name": "Parks", "responses": [{"surveyResponseId": 6, "name": "More"}]}])
    tb = _two_offices(small(*rows(1000, 60, 1, 9, 1), *rows(2000, 4, 1, 8, 5), *rows(3000, 80, 2, 8, 5), *rows(4000, 3, 1, 7, 6),
                            *rows(5000, 2, 2, 7, 6)), True)
    north = await survey_results(tb, "2026-10-05", office="North")
    assert [q["question"] for q in north["counted"]["questions"]] == ["Mayor", "Roads"]
    assert "Roads: most common answer Fix them, 100% (4 of 4 people who answered). That's too few people to read much into." in north["answer_lines"]
    # Parks really is hardly asked: 5 people in both offices, and that's the number said.
    assert "Hardly asked by P, so there is nothing to read in it (all offices together): Parks (5 people)." in north["answer_lines"]
    roads = await survey_results(tb, "2026-10-05", office="North", question="Roads")
    assert "asks_instead" not in roads["counted"] and "hardly" not in _lines(roads) and "4 people is too few to read much into." in roads["answer_lines"]
    parks = await survey_results(tb, "2026-10-05", office="North", question="Parks")
    assert parks["answer_lines"][0] == ("P hardly asks Parks: 5 people answered it, 3 of them in North. It mostly asks Roads (84 people) and "
                                        "Mayor (61 people).")


async def test_nobody_with_a_few_conversations_is_listed_without_saying_so(small):
    """Found in review: 2 conversations and no answer read like 200 and no answer."""
    x = await conversations_without_answers(small(), "2026-10-05")
    assert "- Ana R., North: 4 conversations, none with a survey answer, too few to read much into." in x["answer_lines"]


# -- not loaded, not set up, private ---------------------------------------------------------------------


TOOLS = (survey_results, activist_codes_applied, conversations_without_answers, compare_canvassers)


@pytest.mark.parametrize("tool", TOOLS)
async def test_an_old_database_opened_read_only_says_not_loaded(tool):
    path = demo_store_path("standard")
    db = sqlite3.connect(path)
    for table in ("answer_pulls", "survey_responses", "codes_applied", "survey_questions", "survey_answers", "activist_codes"):
        db.execute(f"DROP TABLE {table}")
    db.commit()
    db.close()
    old = Store(path, read_only=True)
    try:
        box = Toolbox(old, demo_programs(), Config(audit_log=None))
        x = await ask(box, tool)
        assert "isn't zero" in x["not_loaded"]["say_first"] and "before they could be loaded" in x["not_loaded"]["why"]
        assert "counted" not in x and "answer_lines" not in x
        assert (await data_status(box))["survey_answers_and_codes"]["survey_answers"]["loaded"] is False
    finally:
        old.close()


@pytest.mark.parametrize("tool", TOOLS)
async def test_no_roster_gives_no_count(tool):
    store = Store(demo_store_path("fresh"), read_only=True)
    try:
        x = await ask(Toolbox(store, demo_programs(), Config(audit_log=None)), tool)
        assert "roster_not_set_up" in x and "counted" not in x
    finally:
        store.close()


async def test_a_day_with_nothing_is_a_plain_none(tb):
    for tool in TOOLS:
        x = await tool(tb, "2026-10-11", program=rb.NS)      # a Sunday
        assert x["answer_lines"] and not json.dumps(x["counted"]).count("NaN")


@pytest.mark.parametrize("state", STATES)
async def test_no_voter_comes_out_and_the_log_keeps_no_typed_words(state, audit_path):
    store, private = Store(demo_store_path(state), read_only=True), set(tr.pii_values())
    server = build_server(Config(audit_log=None), store, demo_programs(), AuditLog(audit_path))
    calls = [("survey_results", {}), ("compare_canvassers", {}), ("conversations_without_answers", {}), ("activist_codes_applied", {}),
             ("survey_results", {"question": "Zebulon Quillfeather"})]
    calls += [("survey_results", {"question": "Mayor support", "group_by": g}) for g in ("office", "week", "person", "precinct")]
    calls += [("activist_codes_applied", {"group": "Follow up", "group_by": g}) for g in ("week", "person", "precinct")]
    try:
        async with Client(server) as c:
            for tool, args in calls:
                text = (await c.call_tool(tool, ALL | NS | args)).content[0].text
                assert not [w for w in re.findall(r"\d{9}", text) if w in private]
                assert len(text) < 24_500
    finally:
        store.close()
    log = read_audit(audit_path)
    assert [x["tool"] for x in log] == [t for t, _ in calls] and "Zebulon" not in audit_path.read_text()
    assert [x["args"]["group_by"] for x in log[-3:]] == ["week", "person", "precinct"]


# -- small things a review left for later ------------------------------------------------------------------


async def test_a_gap_on_too_few_people_is_said_to_be_that(small):
    """30 people each and nobody to compare: the line said that takes 30 people each, which they had."""
    given = [(uid, 1 if i < k else 2) for uid, k in ((1, 5), (2, 0)) for i in range(30)]
    tb = _two_offices(small(*({"record_id": i, "contact_id": None, "van_id": 200 + i, "answer_id": a, "recorded_by": uid}
                              for i, (uid, a) in enumerate(given, 1))), True, precincts=False)
    tb.store.import_roster([{"program": "P", "person": "bo", "first_name": "Bo", "last_name": "Ruiz", "office": "North", "van_user_id": 2,
                             "role": "canvasser"}], "x", "test")
    x = await compare_canvassers(tb, "2026-10-05")
    assert [(p["people_who_answered"], p["rest_who_answered"], p["standing"]) for p in x["everyone_else"]] == [(30, 30, at.ALONE)] * 2
    assert x["answer_lines"][0].endswith("nobody can be compared. The gaps between them rest on too few people to rule out chance.")
    assert "That takes" not in _lines(x) and "Too few answers" not in _lines(x)
    assert "A gap to the rest of their office that rests on too few people to rule out chance: Ana R. (30) and Bo R. (30)." in x["answer_lines"]


async def test_an_answer_that_shows_nothing_is_in_no_conversation(small):
    """survey_results has them in no count, and here they made a conversation look answered."""
    tb = small({"record_id": 1, "contact_id": 1, "answer_id": 1}, {"record_id": 2, "contact_id": 2, "question_id": None, "answer_id": None},
               {"record_id": 3, "contact_id": None, "van_id": 103, "question_id": None, "answer_id": 1},
               {"record_id": 4, "contact_id": 4, "answer_id": None})
    for kw in ({}, {"question": "Mayor"}):
        x = await conversations_without_answers(tb, "2026-10-05", **kw)
        assert (x["counted"]["conversations"], x["counted"]["with_an_answer"]) == (4, 1)
        assert "3 answers by P's canvassers don't show which question or which answer, so they are in no count." in x["answer_lines"]
        assert x["left_out"]["answers_with_a_blank"] == 3
    assert (await survey_results(tb, "2026-10-05", question="Mayor"))["counted"]["people_who_answered"] == 1


@pytest.mark.parametrize("by", [1, None])
async def test_an_answer_from_a_call_isnt_the_conversation_at_the_door(small, by):
    """Same account, same person and same day, and VAN says it was a phone call or typed in by hand."""
    call = {"contact_id": None, "answer_id": 1, "recorded_by": by}
    tb = small(call | {"record_id": 1, "van_id": 101, "contact_type_id": 1, "input_type_id": 2}, call | {"record_id": 2, "van_id": 102},
               # Nothing says how this one was made, so it stays with the one conversation it can be from.
               call | {"record_id": 3, "van_id": 103, "contact_type_id": None, "input_type_id": None},
               {"record_id": 4, "contact_id": 4, "answer_id": 2})
    x = await conversations_without_answers(tb, "2026-10-05")
    assert (x["counted"]["conversations"], x["counted"]["with_an_answer"]) == (4, 3)


async def test_codes_somebody_else_applied_are_said(small):
    """A person is with the canvasser of their latest code, and so are the codes another one applied."""
    tb = _two_offices(small({"record_id": 1, "contact_id": 1, "answer_id": 1}), True, precincts=False)
    n = tb.store.start_pull(CODES, "a", "b")
    tb.store.finish_pull(n, status="ok", resource=CODES)
    tb.store.set_codes([{"activistCodeId": 4, "name": "Renter"}, {"activistCodeId": 5, "name": "Sign"}])
    tb.store.upsert_answers(CODES, [{"code_id": c, "van_id": v, "recorded_by": by, "committee_id": 5, "input_type_id": 14, "contact_type_id": 2,
                                     "deleted": False, "record_id": i, "contact_id": None, "date_canvassed": f"2026-10-05T10:{i:02}:00"}
                                    for i, (v, c, by) in enumerate(((110, 4, 1), (110, 5, 2), (111, 4, 1)), 1)], n, "t")
    for split, who, under in (("person", "canvasser", "whoever applied the latest one"), ("office", "office", "the office of the latest one")):
        x = await activist_codes_applied(tb, "2026-10-05", group_by=split)
        assert sorted((g["people"], g["codes_applied"]) for g in x["groups"]) == [(1, 1), (1, 2)]
        assert f"1 person has codes from more than one {who}. Each is counted once, with all their codes, under {under}." in x["answer_lines"]
    for kw in ({"group_by": "week"}, {"code": "Sign", "group_by": "person"}, {}):       # nobody in these has two
        assert "more than one" not in _lines(await activist_codes_applied(tb, "2026-10-05", **kw)).replace("One person can carry several", "")
