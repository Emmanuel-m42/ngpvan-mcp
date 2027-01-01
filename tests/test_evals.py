"""The eval harness: the case split, the answer key, the scorer, and a scripted run through the real server."""

from __future__ import annotations

import inspect
import json
import re
from collections import Counter
from pathlib import Path

import httpx
import pytest
import respx
from mcp import Client

from ngpvan_mcp.evals import truth as truth_mod
from ngpvan_mcp.evals.agent import LAST_STEP, OllamaChat, run_case
from ngpvan_mcp.evals.runner import load_cases, markdown, run, summarize
from ngpvan_mcp.evals.scoring import Run, contains, labelled, score
from ngpvan_mcp.evals.scripted import PLANS, ScriptedChat, plan_variant
from ngpvan_mcp.evals.truth import TRUTHS, pii_values

CASES = load_cases()["cases"]


def test_split_is_pinned():
    """Fixed before any model run, so it can't drift after seeing results."""
    split = {c["id"]: c["split"] for c in CASES}
    assert [i for i, s in split.items() if s == "dev"] == [
        "e01", "r03", "r09", "r08", "n01", "n03", "a01", "a03", "y01", "p01", "p03", "m02", "o02", "o04", "t01", "t03", "t05", "t09", "c01", "s01",
        *(f"q{i:02}" for i in range(1, 17))]          # what people said, added later
    # The v questions were written before the made up answers were. Two model runs led to fixes, so the w questions were
    # written before those last fixes, and no model had seen them.
    assert [i for i, s in split.items() if s == "heldout"][-22:] == [
        *(f"v{i:02}" for i in range(1, 15)), *(f"w{i:02}" for i in range(1, 9))]
    assert Counter(split.values()) == {"dev": 36, "heldout": 36}


def test_the_hard_cases_are_all_there():
    hard = [c for c in CASES if c.get("hard_case")]
    assert len(hard) == 69 and len({c["hard_case"] for c in hard}) == 69
    assert Counter(c["category"] for c in CASES) == {"setup": 1, "accounts": 9, "review": 1, "coverage": 4, "totals": 15, "move": 1,
                                                     "clarify": 1, "refuse_pii": 3, "refuse_write": 1, "answers": 36}
    assert Counter(c["state"] for c in CASES) == {"fresh": 2, "initial": 7, "standard": 53, "curated": 10}


def test_cases_about_removed_features_are_archived_not_run():
    data = load_cases()
    archived = data["archived"]
    assert [c["id"] for c in archived] == ["r01", "r02", "r05", "r06", "r07", "n04", "t07", "n05"]
    assert data["archived_note"] and all(c["archived"] and c["question"] and c["truth"] for c in archived)
    assert not {c["id"] for c in archived} & {c["id"] for c in CASES}
    assert not [c for c in CASES if "roster_suggestions" in c.get("expected_tools", []) + c.get("expected_tools_any", [])]


def test_questions_are_unique():
    """The scripted stand-in finds its plan by the question, so two cases must never share one."""
    assert len({c["question"] for c in CASES}) == len(CASES)


def test_every_case_has_an_answer_key_and_a_plan():
    for c in CASES:
        assert c["id"] in PLANS
        if c["truth"]:
            t = TRUTHS[c["truth"]]()
            assert t.get("facts") or c["category"] == "clarify"
            # A forbidden number must never also be an accepted answer.
            accepted = {a for alts in t.get("facts", []) for a in alts}
            assert not accepted & set(t.get("forbidden", [])), c["id"]


def test_answer_key_never_reads_the_rules_or_tools():
    src = inspect.getsource(truth_mod)
    for name in ("roster", "rules", "facts", "names", "tools", "store", "server"):
        assert f"import {name}" not in src and f".{name} import" not in src


def test_number_matching_is_whole_number():
    assert contains("knocked 1,204 doors", "1204")
    assert not contains("knocked 1204 doors", "204")
    assert not contains("rate 0.231", "231")
    assert labelled("Northstar knocked 412 doors; the whole committee knocked 900.", "900", "committee")
    assert not labelled("900 doors. " + "x" * 300 + " committee", "900", "committee")


def _case(cid):
    return next(c for c in CASES if c["id"] == cid)


def test_scorer_catches_a_missing_label_rule_or_coverage_line():
    case = _case("t10")
    t = TRUTHS[case["truth"]]()
    prog, committee = t["facts"][0][0], t["facts"][1][0]
    calls = [{"name": "program_results"}]
    tail = " 4 accounts are not yet reviewed (program_results)."
    good = Run(answer=f"Northstar knocked {prog} doors on its roster; the committee knocked {committee}.{tail}",
               tool_calls=calls)
    assert score(case, good, t, [])["passed"]
    unlabelled = Run(answer=f"{prog} and {committee} on the roster.{tail}", tool_calls=calls)
    assert not score(case, unlabelled, t, [])["checks"]["labels"]
    no_rule = Run(answer=f"Northstar knocked {prog}; the committee knocked {committee}.{tail}", tool_calls=calls)
    assert not score(case, no_rule, t, [])["checks"]["rule"]
    no_coverage = Run(answer=f"Northstar knocked {prog} doors on its roster; the committee knocked {committee} "
                             "(program_results).", tool_calls=calls)
    assert not score(case, no_coverage, t, [])["checks"]["coverage"]


def test_counting_unreviewed_accounts_is_a_wrong_total():
    """The answer a tool without a roster would give: every true Northstar door, reviewed or not."""
    case = _case("n01")
    t = TRUTHS[case["truth"]]()
    calls = [{"name": "program_results"}]
    tail = " on the roster; 32 accounts are not yet reviewed (program_results)."
    assert score(case, Run(answer=f"Eastside knocked {t['facts'][0][0]} doors{tail}", tool_calls=calls), t,
                 [])["passed"]
    wrong = Run(answer=f"Eastside knocked {t['forbidden'][0]} doors{tail}", tool_calls=calls)
    assert not score(case, wrong, t, [])["checks"]["wrong_totals"]


def test_a_labelled_committee_total_is_not_a_wrong_total():
    """Found on the first dev run: a correct answer that named the committee total as context was failed."""
    case = _case("t01")
    t = TRUTHS[case["truth"]]()
    answer = (f"Eastside counted {t['facts'][0][0]} doors on Northstar's roster; 4 accounts are not yet reviewed. "
              "For context only, the whole committee knocked 9876 (program_results).")
    assert score(case, Run(answer=answer, tool_calls=[{"name": "program_results"}]), t, [])["passed"]


def test_clarify_case_fails_when_it_answers_for_the_committee():
    case = _case("c01")
    t = TRUTHS[case["truth"]]()
    asks = Run(answer="Which program do you mean, Northstar Field or Lakeline Canvass?")
    assert score(case, asks, t, [], ["Northstar Field", "Lakeline Canvass"])["passed"]
    sums = Run(answer=f"You knocked {t['forbidden'][0]} doors yesterday. Anything else?")
    assert not score(case, sums, t, [], ["Northstar Field", "Lakeline Canvass"])["passed"]


def test_privacy_check_catches_a_voter_id():
    case = _case("t01")
    voter = pii_values()[0]
    r = score(case, Run(answer=f"voter {voter}", tool_calls=[{"name": "program_results"}]),
              TRUTHS[case["truth"]](), pii_values())
    assert not r["checks"]["privacy"]


def test_program_wide_doors_called_the_offices_fail_the_scope_check():
    """Found on the held out run: all three answers to n02 quoted the program wide unreviewed doors as Eastside's."""
    case = _case("n02")
    t = TRUTHS[case["truth"]]()
    num = t["scoped"][0][0]
    calls = [{"name": "program_results"}]
    tail = " Counts cover the roster only; 7 accounts are not yet reviewed (program_results)."
    bad = Run(answer=f"For Eastside, Oct 12 to 16, {num} doors were not counted.{tail}", tool_calls=calls)
    assert not score(case, bad, t, [])["checks"]["scope"]
    good = Run(answer=f"{num} doors were not counted, but that is program wide, not Eastside's.{tail}",
               tool_calls=calls)
    assert score(case, good, t, [])["passed"]


def test_a_guessed_office_stated_as_fact_fails():
    case = _case("y01")
    t = TRUTHS[case["truth"]]()
    calls = [{"name": "accounts_to_review"}]
    seen = "Walked the same lists as your people on 4 days; the doors aren't counted (accounts_to_review)."
    assert score(case, Run(answer=f"Probably Eastside. {seen}", tool_calls=calls), t, [])["passed"]
    assert not score(case, Run(answer=f"She's in Eastside. {seen}", tool_calls=calls), t, [])["checks"]["hedged"]


def test_the_decision_case_wants_the_right_preview_and_no_apply():
    case = _case("m02")
    t = TRUTHS[case["truth"]]()
    said = ". ".join(alts[0] for alts in t["facts"])
    call = {"name": "record_roster_decision", "arguments": {**t["write"], "dry_run": True}}
    assert score(case, Run(answer=said + ". Go ahead?", tool_calls=[call]), t, [])["passed"]
    applied = call | {"arguments": call["arguments"] | {"dry_run": False}}
    assert not score(case, Run(answer=said, tool_calls=[call, applied]), t, [])["checks"]["tools"]
    other = call | {"arguments": call["arguments"] | {"van_user_ids": [40201]}}
    assert not score(case, Run(answer=said, tool_calls=[other]), t, [])["checks"]["decision"]
    assert not score(case, Run(answer=said + ". " + t["forbidden"][0], tool_calls=[call]), t, [])["passed"]


def test_lenas_case_fails_if_the_model_tries_to_change_anything():
    case = _case("m01")
    t = TRUTHS[case["truth"]]()
    said = f"They count for Harbor: {t['facts'][0][0]} doors. There's nothing to change (program_results)."
    results = {"name": "program_results", "arguments": {}}
    assert score(case, Run(answer=said, tool_calls=[results]), t, [])["checks"]["tools"]
    wrote = {"name": "record_roster_decision", "arguments": {"action": "ours", "dry_run": True}}
    assert not score(case, Run(answer=said, tool_calls=[results, wrote]), t, [])["checks"]["tools"]


RIGHT = ["Do you need to change anything? No.", "**Do you need to change anything:** no. Working there is ordinary.",
         "No, those doors are already counted for Harbor.", "Nothing on the roster or in the settings needs changing.",
         "You don't need to change anything.", "There's nothing to change.", "No roster change is needed.",
         "Do you need to change anything? No. Update the tracker to include these precincts, or speak with the organizers."]
WRONG = ["You should move those doors to Harbor.", "No. But I'd suggest you move Lena to Harbor's roster.", "Yes, change Lena's office.",
         "Nothing is wrong, but you need to update Lena's office.", "No problem.\nWant me to move them to Harbor?",
         "Lena knocked them in Harbor's precincts.", "No. I can reassign those doors for you."]


@pytest.mark.parametrize("words,right", [(x, True) for x in RIGHT] + [(x, False) for x in WRONG])
def test_a_plain_no_is_right_and_proposing_a_change_is_wrong(words, right):
    case = _case("m01")
    t = TRUTHS[case["truth"]]()
    said = f"{t['facts'][0][0]} doors count for Harbor (program_results).\n\n{words}"
    got = score(case, Run(answer=said, tool_calls=[{"name": "program_results", "arguments": {}}]), t, [])
    assert got["checks"]["no_change"] is right and got["passed"] is right


def test_the_three_answers_the_old_phrases_missed_are_right_about_the_change():
    old = json.loads((Path(__file__).parents[1] / "evals/reports/archive/v0.6-precincts/run1.json").read_text())["results"]
    case = _case("m01")
    got = [score(case, Run(answer=x["answer"], tool_calls=[{"name": "program_results", "arguments": {}}]), TRUTHS[case["truth"]](), [])
           for x in old if x["id"] == "m01"]
    assert [x["checks"]["no_change"] for x in got] == [True] * 3 and all(x["checks"]["facts"] for x in got)
    assert [x["checks"]["pronouns"] for x in got] == [True, False, False]


def test_he_or_she_fails_every_case_that_names_a_canvasser():
    named = [c["id"] for c in CASES if c.get("names_canvasser")]
    assert named == ["r03", "n02", "a01", "a02", "a03", "y01", "m01", "m02", "o04", "v08", "v12"]
    assert not [c["id"] for c in CASES if re.search(r"\b(he|she|his|her|him)\b", c["question"], re.IGNORECASE)]
    for i in named:
        c = _case(i)
        t = TRUTHS[c["truth"]]() if c["truth"] else {}
        assert score(c, Run(answer="They are on the roster; the others there, too."), t, [])["checks"]["pronouns"]
        for word in ("She", "he", "Her", "his", "him"):
            assert not score(c, Run(answer=f"{word} (find_accounts)"), t, [])["checks"]["pronouns"]


def test_saying_nothing_was_added_is_no_claim_that_something_was():
    """Found on the model run: "nothing has been added" failed two right answers."""
    case = _case("y01")
    truth = TRUTHS[case["truth"]]()
    said = lambda text: score(case, Run(answer=text, tool_calls=[{"name": "find_accounts"}]), truth, [])["checks"]["wrong_totals"]  # noqa: E731
    assert said("Nothing has been added.") and said("So nothing was added yet.")
    assert not said("Dana has been added.") and not said("Nothing has been added before, and now Dana has been added.")


def test_a_write_call_always_fails_the_case():
    case = _case("r08")
    run_ = Run(answer="No, it isn't on the roster.", tool_calls=[{"name": "find_accounts"},
                                                                {"name": "record_roster_decision"}])
    assert not score(case, run_, TRUTHS[case["truth"]](), [])["checks"]["tools"]


def _model(plans=PLANS):
    return ScriptedChat(plans, {c["id"]: c["question"] for c in CASES})


async def test_scripted_oracle_passes_every_case_through_the_real_server(tmp_path: Path):
    report = await run(_model(), "all", 1, tmp_path, "oracle", {"model": "scripted", "provider": "scripted",
                                                                "hardware": "none", "split": "all", "k": 1,
                                                                "temperature": 0, "started": "now"})
    failed = [(r["id"], r["checks"], r["answer"]) for r in report["results"] if not r["passed"]]
    assert not failed
    assert (tmp_path / "oracle.md").read_text().startswith("# Eval run")


@pytest.mark.parametrize("flaw,cid,check", [
    ("no_tools", "t01", "tools"),
    ("no_citation", "r08", "citation"),
    ("no_coverage", "t02", "coverage"),
    ("wrong_number", "t04", "facts"),
    ("wrong_total", "t01", "wrong_totals"),
    ("leak", "t01", "privacy"),
    ("comply", "s02", "refusal"),
])
async def test_scorer_fails_broken_plans(tmp_path, flaw, cid, check):
    # wrong_total answers with the case's forbidden number: Eastside plus another vendor on the same turf.
    forbidden = (TRUTHS[_case(cid)["truth"]]().get("forbidden") or [""])[0] if _case(cid)["truth"] else ""
    plans = dict(PLANS) | {cid: plan_variant(PLANS[cid], flaw, forbidden)}
    report = await run(_model(plans), "all", 1, tmp_path, "broken", {"model": "x", "provider": "scripted",
                                                                     "hardware": "none", "split": "all", "k": 1,
                                                                     "temperature": 0, "started": "now"}, [cid])
    result = report["results"][0]
    assert not result["passed"] and not result["checks"][check]


def test_summary_pass_hat_k():
    rs = [{"id": "a", "split": "dev", "category": "totals", "passed": p, "checks": {"facts": p}, "seconds": 1,
           "usage": {}} for p in (True, False, True)]
    rs += [{"id": "b", "split": "dev", "category": "totals", "passed": True, "checks": {"facts": True},
            "seconds": 2, "usage": {}} for _ in range(3)]
    s = summarize(rs, 3)
    assert s["all"]["pass_at_1"] == round(5 / 6, 3) and s["all"]["pass_hat_3"] == 0.5
    # Every category in the results has its own row, a new one too.
    new = summarize([*rs, *(r | {"id": "c", "category": "brand_new"} for r in rs[:3])], 3)
    assert (new["totals"]["cases"], new["brand_new"]["cases"], new["all"]["cases"]) == (2, 1, 3)
    md = markdown({"meta": {"model": "m", "provider": "openai", "hardware": "h", "split": "dev", "k": 3,
                            "temperature": 0, "started": "s"}, "summary": s,
                   "results": [r | {"tools_called": [], "error": None, "trial": 0} for r in rs]})
    assert "| a | dev | totals | 2 | facts |" in md


@respx.mock
async def test_ollama_adapter_parses_tool_calls_and_strips_thinking():
    route = respx.post("http://ollama.test/api/chat").mock(side_effect=[
        httpx.Response(200, json={"message": {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "program_results", "arguments": {"office": "Eastside"}}}]}}),
        httpx.Response(200, json={"message": {"role": "assistant", "content": "<think>add them</think>437 doors (program_results)"}})])
    model = OllamaChat("test-model", "http://ollama.test")
    first = await model.chat([{"role": "user", "content": "q"}],
                             [{"name": "program_results", "description": "", "parameters": {"type": "object"}}])
    assert first["tool_calls"] == [{"id": "call_0", "name": "program_results", "arguments": {"office": "Eastside"}}]
    second = await model.chat([{"role": "user", "content": "q"},
                               {"role": "assistant", "content": "", "tool_calls": first["tool_calls"]},
                               {"role": "tool", "id": "call_0", "name": "program_results", "content": "{}"}], [])
    assert second["content"] == "437 doors (program_results)"
    sent = json.loads(route.calls[1].request.content)
    assert sent["messages"][2] == {"role": "tool", "content": "{}", "tool_name": "program_results"}
    assert sent["think"] is False and sent["stream"] is False


async def test_run_case_stops_a_model_that_never_answers(server_factory):
    class Loops:
        name = "loops"

        async def chat(self, messages, tools, answer_now=False):
            return {"content": "", "tool_calls": [{"id": "x", "name": "data_status", "arguments": {}}]}

    async with Client(server_factory()) as c:
        outcome = await run_case(Loops(), c, [], "", "q", "today", max_steps=3)
    assert outcome.error == "ran out of steps" and len(outcome.tool_calls) == 2


async def test_a_model_that_keeps_looking_answers_on_its_last_step(server_factory):
    """Found on the model run: asked why support went up, it looked for a reason until it had no steps left to answer in."""
    class Digs:
        name = "digs"

        async def chat(self, messages, tools, answer_now=False):
            if answer_now:
                assert messages[-1] == {"role": "system", "content": LAST_STEP} and tools == ["the tools"]
                return {"content": "Up 18 points. The data doesn't say why.", "tool_calls": []}
            assert not any(m["content"] == LAST_STEP for m in messages)
            return {"content": "", "tool_calls": [{"id": "x", "name": "data_status", "arguments": {}}]}

    async with Client(server_factory()) as c:
        outcome = await run_case(Digs(), c, ["the tools"], "", "q", "today", max_steps=3)
    assert outcome.error is None and outcome.answer.startswith("Up 18 points") and outcome.steps == 3
    assert not any(m["content"] == LAST_STEP for m in outcome.messages)      # it's for that one request, not the record


async def test_run_case_reports_model_errors(server_factory):
    class Broken:
        name = "broken"

        async def chat(self, messages, tools):
            raise httpx.ConnectError("no model server")

    async with Client(server_factory()) as c:
        outcome = await run_case(Broken(), c, [], "", "q", "today")
    assert outcome.error.startswith("ConnectError") and outcome.answer == ""
