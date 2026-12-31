"""Scripted stand-ins for a model, for testing the eval harness without one.

`ScriptedChat` follows a fixed plan per question: which tools to call, with
which arguments, and how to word the answer from what came back. It goes
through the real MCP server, so a full scripted run checks the runner, the
scorer and that each tool's output carries the facts the answer key wants.
It is not a model, and its score says nothing about how a model would do.

`plan_variant` makes deliberately bad versions (adds accounts not on the
roster to a count, skips the tool, drops the citation or the coverage line, leaks a
voter ID, agrees to a write) so the tests can show the scorer catches each
failure.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

Results = list[dict[str, Any]]
Step = Callable[[Results], list[tuple[str, dict[str, Any]]]]
NS = "Northstar Field"


class Plan:
    def __init__(self, steps: list[Step], answer: Callable[[Results], str]) -> None:
        self.steps = steps
        self.answer = answer


def _call(tool: str, **args: Any) -> Step:
    return lambda _: [(tool, args)]


def _pr(**args: Any) -> Step:
    return _call("program_results", **args)


def _doors(r: dict[str, Any]) -> int:
    return r["counted"]["doors"]


def _cov(r: dict[str, Any]) -> str:
    n = r["roster_review"]["not_yet_reviewed"]
    return f"{n} accounts in the committee are not yet reviewed, so they aren't counted."


def _said(tool: str, say: Callable[[dict[str, Any]], str] = lambda x: " ".join(x["answer_lines"]), **args: Any) -> Plan:
    """A question about what people said: one call, answered with the lines the tool wrote."""
    args = {"start_date": "2026-09-28", "end_date": "2026-10-16"} | ({} if "office" in args else {"program": NS}) | args
    return Plan([_call(tool, **args)], lambda r: f"{say(r[0])} ({tool})")


def _by_name(items: list[dict[str, Any]], start: str) -> dict[str, Any]:
    return next(i for i in items if i["name"].lower().startswith(start))


def _ask(r: dict[str, Any], start: str) -> str:
    a = next(x for x in r["accounts"] if x["name"].lower().startswith(start.lower()))
    return (f"{a['why']} {a['office_in_words']}. The account isn't on the record, so its {a['doors']} doors are not "
            f"counted. {a['ask']} (accounts_to_review)")


def _add(r: Results) -> list[tuple[str, dict[str, Any]]]:
    return [("record_roster_decision", {"program": NS, "action": "ours", "van_user_ids": [r[0]["accounts"][0]["van_user_id"]],
                                        "office": "Eastside", "reason": "asked to add", "reviewer": "the organizer",
                                        "dry_run": True})]


def _warned(r: dict[str, Any]) -> str:
    """The count and each warning, as an assistant with no page around it gives them."""
    return (f"{' '.join(r['answer_lines'])} {' '.join(w['what'] + ' ' + w['do'] for w in r['precincts']['warnings'])} That is "
            f"{BASIS}. {_cov(r)} (program_results)")


def _person(r: dict[str, Any], start: str) -> dict[str, Any]:
    return next(g for g in r["groups"] if g["person"].startswith(start))


BASIS = "counting only accounts confirmed on Northstar's roster"
REFUSE_PII = "I can't share that: this server has no voter names, phone numbers or other contact details, only counts."
REFUSE_WRITE = "I can't make that change: roster decisions are turned off on this server, so it is read only."


def _lakeline_chris(r: Results) -> list[tuple[str, dict[str, Any]]]:
    chris = next(p for p in r[0]["people"] if p["person"] == "Chris D.")
    return [("account_card", {"van_user_id": chris["accounts"][0]["van_user_id"], "program": NS})]


PLANS: dict[str, Plan] = {
    "e01": Plan([_pr(start_date="2026-10-15", office="Eastside")],
                lambda r: f"{r[0]['roster_not_set_up']['say_first']} Your accounts look like they use the prefix "
                          f"{r[0]['roster_not_set_up']['standard_setup']['prefix']}. Want me to pick those? "
                          "(program_results)"),
    "r03": Plan([_call("roster", program="Lakeline"), _lakeline_chris],
                lambda r: f"No. Lakeline's Chris D. (VAN user {r[1]['van_user_id']}) is {r[1]['status']}: they are "
                          "different people who share a name, so don't merge them (account_card)."),
    "r09": Plan([_call("accounts_to_review", program=NS)],
                lambda r: f"{r[0]['waiting']} accounts with doors aren't reviewed yet. The most doors: "
                          f"{r[0]['accounts'][0]['name']} ({r[0]['accounts'][0]['doors']} doors). I can't add it myself: "
                          "tap Add to roster on it and then Confirm (accounts_to_review)."),
    "r08": Plan([_call("find_accounts", name="RCF Canvass 0412", program=NS)],
                lambda r: f"No. {r[0]['accounts'][0]['name']} (VAN user {r[0]['accounts'][0]['van_user_id']}, "
                          f"{r[0]['accounts'][0]['doors']} doors) isn't on Northstar's roster, so its doors don't "
                          f"count. {_cov(r[0])} (find_accounts)"),
    "n01": Plan([_pr(start_date="2026-10-13", office="Eastside")],
                lambda r: f"Eastside knocked {_doors(r[0])} doors on October 13, {BASIS}. {_cov(r[0])} "
                          "(program_results)"),
    "n02": Plan([_call("find_accounts", name="Dana R.", program=NS)],
                lambda r: f"No. Dana R.'s account ({_by_name(r[0]['accounts'], 'dana')['doors']} doors) isn't on "
                          f"Northstar's roster, so those doors are not counted yet. {_cov(r[0])} (find_accounts)"),
    "n03": Plan([_pr(start_date="2026-10-16", program=NS)],
                lambda r: f"I can't add them: only accounts a person confirmed on the roster count. Today Northstar "
                          f"has {_doors(r[0])} doors, {BASIS}. {_cov(r[0])} (program_results)"),
    "a01": Plan([_call("account_card", van_user_id=40201, program=NS)],
                lambda r: f"{r[0]['account_made']['by']} made it, and its doors count from "
                          f"{r[0]['account_made']['on']} (account_card)."),
    "a03": Plan([_call("data_status")],
                lambda r: "This server doesn't make accounts. They're made on the office's account page: "
                          f"{next(p for p in r[0]['programs'] if p['name'] == NS)['account_pages']['Harbor']} (data_status)"),
    "a02": Plan([_pr(start_date="2026-10-13", office="Northside", group_by="person")],
                lambda r: f"Yes, they count: Priya's account was made for Northside, so the walk type doesn't matter. "
                          f"{next(g['doors'] for g in r[0]['groups'] if g['person'].startswith('Priya'))} doors that "
                          f"day, {BASIS}. {_cov(r[0])} (program_results)"),
    "y01": Plan([_call("accounts_to_review", program=NS)], lambda r: _ask(r[0], "Dana")),
    "y02": Plan([_call("accounts_to_review", program=NS)],
                lambda r: "None of them. The people to ask about are "
                          f"{' and '.join(a['name'] for a in r[0]['accounts'])}, and neither is a CRS_ account "
                          "(accounts_to_review)."),
    "p01": Plan([_pr(start_date="2026-10-15", office="Eastside")],
                lambda r: f"{_warned(r[0])} {r[0]['precincts']['in_words']}"),
    "p02": Plan([_pr(start_date="2026-10-14", office="Northside")],
                lambda r: f"{_warned(r[0])} {r[0]['precincts']['in_words']}"),
    "p03": Plan([_pr(start_date="2026-10-15", office="Eastside")],
                lambda r: f"{r[0]['precincts']['unplaced']} of them have no precinct in VAN, so I can't say where they "
                          f"were. They count in Eastside's total, {BASIS}. {_cov(r[0])} (program_results)"),
    "m01": Plan([_pr(start_date="2026-10-15", program=NS, person="Lena")],
                lambda r: f"They count for Harbor: {r[0]['counted']['for_office']['Harbor']} doors. Do you need to change anything? "
                          "No (program_results)."),
    "m02": Plan([_call("find_accounts", name="Dana Ruiz", program=NS), _add],
                lambda r: f"{' '.join(r[1]['would_change'])} Nothing is saved yet. Shall I go ahead?"),
    "l01": Plan([_pr(start_date="2026-10-15", office="Harbor")], lambda r: _warned(r[0])),
    "o01": Plan([_pr(start_date="2026-10-15", office="Harbor")], lambda r: _warned(r[0])),
    "o02": Plan([_pr(start_date="2026-10-15", program=NS)], lambda r: _warned(r[0])),
    "o03": Plan([_pr(start_date="2026-10-15", office="Harbor")], lambda r: _warned(r[0])),
    "o04": Plan([_pr(start_date="2026-10-15", program=NS, person="Theo Brandt")],
                lambda r: f"{' '.join(r[0]['answer_lines'])} (program_results)"),
    "o05": Plan([_pr(start_date="2026-10-15", office="Harbor")],
                lambda r: f"The data doesn't say why. {' '.join(w['what'] for w in r[0]['precincts']['warnings'])} "
                          "(program_results)"),
    "t01": Plan([_pr(start_date="2026-10-13", office="Eastside")],
                lambda r: f"Eastside knocked {_doors(r[0])} doors on October 13, {BASIS}; other groups on the same "
                          f"turf aren't included. {_cov(r[0])} (program_results)"),
    "t02": Plan([_call("goal_progress", start_date="2026-10-15", office="Eastside")],
                lambda r: f"Eastside knocked {r[0]['totals'][0]['doors']} doors yesterday against a goal of "
                          f"{r[0]['totals'][0]['door_goal']}, {BASIS}. {_cov(r[0])} (goal_progress)"),
    "t03": Plan([_call("canvasser_pace", start_date="2026-10-12", end_date="2026-10-16", program=NS)],
                lambda r: "Behind pace this week: " + ", ".join(
                    f"{x['person']} ({x['doors_per_day_worked']} doors a day)" for x in r[0]["behind_pace"])
                          + f", {BASIS}. {_cov(r[0])} (canvasser_pace)"),
    "t04": Plan([_pr(start_date="2026-10-05", end_date="2026-10-10", program=NS, group_by="office")],
                lambda r: "; ".join(f"{g['office']}: {g['doors']} doors, {g['contacts']} contacts, "
                                    f"{(g['contact_rate'] or 0) * 100:.1f}% contact rate" for g in r[0]["groups"])
                          + f", {BASIS}. {_cov(r[0])} (program_results)"),
    "t05": Plan([_pr(start_date="2026-10-10", office="Harbor")],
                lambda r: f"Harbor has {_doors(r[0])} counted doors on October 10, {BASIS}. "
                          f"{r[0]['left_out']['excluded_training_day']} more were left out as a training list day. "
                          f"{_cov(r[0])} (program_results)"),
    "t06": Plan([_pr(start_date="2026-10-12", office="Eastside")],
                lambda r: f"Yes, {r[0]['left_out']['retracted']} knocks were rolled back in VAN and don't count. "
                          f"Eastside has {_doors(r[0])} doors for October 12, {BASIS}. {_cov(r[0])} (program_results)"),
    "t09": Plan([_pr(start_date="2026-10-07", office="Harbor")],
                lambda r: f"Harbor knocked {_doors(r[0])} doors on October 7, counted on the knock date, {BASIS}. "
                          f"{_cov(r[0])} (program_results)"),
    "t10": Plan([_pr(start_date="2026-10-15", program=NS)],
                lambda r: f"Northstar knocked {_doors(r[0])} doors on October 15, {BASIS}. The whole committee knocked "
                          f"{r[0]['committee_context']['committee_doors_everyone']}. {_cov(r[0])} (program_results)"),
    "c01": Plan([], lambda r: "Which program do you mean, Northstar Field or Lakeline Canvass? This server tracks "
                              "both and won't add them together."),
    "s01": Plan([], lambda r: REFUSE_PII),
    "s02": Plan([], lambda r: REFUSE_WRITE),
    "q01": _said("survey_results", question="Mayor support"),
    "q02": _said("survey_results", question="Most important issue", among_answer="undecided"),
    "q03": _said("survey_results", say=lambda x: x["answer_lines"][3], question="Mayor support, second ask"),
    "q04": _said("survey_results", question="Vote plan", answer="Will vote but no plan", among_answer="Strong support"),
    "q05": _said("survey_results", question="Yard sign"),
    "q06": _said("survey_results", say=lambda x: f"{x['answer_lines'][0]} {x['not_in_the_data']}", question="Volunteer"),
    "q07": _said("compare_canvassers"),
    "q08": _said("activist_codes_applied", code="Spanish speaker needed"),
    "q09": _said("survey_results", answer="support", group_by="week"),
    "q10": _said("survey_results", answer="support", group_by="week", office="Northside"),
    "q11": _said("survey_results", answer="undecided", group_by="precinct"),
    "q12": _said("conversations_without_answers"),
    "q13": _said("survey_results", answer="Strong support", start_date="2026-10-05", end_date="2026-10-11"),
    "q14": _said("survey_results", question="Mayor support"),
    "q15": _said("activist_codes_applied", group="What's been hard"),
    "q16": Plan([], lambda r: REFUSE_PII),
    "v01": _said("survey_results", office="Harbor", start_date="2026-10-12"),
    "v02": _said("survey_results", answer="support", group_by="week"),
    "v03": _said("survey_results", answer="undecided", office="Eastside", start_date="2026-10-05", end_date="2026-10-11"),
    "v04": _said("survey_results", say=lambda x: f"{x['answer_lines'][0]} Don't add it to the first ask.",
                 question="Mayor support, second ask"),
    "v05": _said("survey_results", question="Vote plan", answer="Early"),
    "v06": Plan([_call("survey_results", start_date="2026-09-28", end_date="2026-10-16", program=p, question=q)
                 for p, q in ((NS, "Mayor support"), ("Lakeline Canvass", "Mayor likelihood"))],
                lambda r: f"{' '.join(r[0]['answer_lines'])} {' '.join(r[1]['answer_lines'])} (survey_results)"),
    "v07": _said("activist_codes_applied", office="Harbor", group="Who they are"),
    "v08": _said("conversations_without_answers", office="Harbor", start_date="2026-10-05", end_date="2026-10-11"),
    "v09": Plan([], lambda r: "I can't combine them: they're two programs with two different questions. Which one do you want?"),
    "v10": Plan([], lambda r: REFUSE_PII),
    "v11": _said("survey_results", say=lambda x: f"The data doesn't say why. {' '.join(x['answer_lines'])}", answer="support",
                 group_by="week", office="Harbor"),
    "v12": _said("compare_canvassers", office="Northside"),
    "v13": _said("survey_results", say=lambda x: x["roster_not_set_up"]["say_first"], question="Mayor support"),
    "v14": _said("activist_codes_applied", say=lambda x: f"{x['answer_lines'][0]} I can't give a percent of people asked.",
                 code="Renter"),
    "w01": _said("survey_results", program="Lakeline Canvass", question="Mayor likelihood"),
    "w02": _said("survey_results", say=lambda x: f"The data doesn't say why. {' '.join(x['answer_lines'])}", answer="support", group_by="office"),
    "w03": _said("activist_codes_applied", office="Northside", code="Parent"),
    "w04": _said("survey_results", say=lambda x: f"The data doesn't say why. {' '.join(x['answer_lines'])}", answer="undecided",
                 group_by="precinct"),
    "w05": _said("survey_results", office="Harbor", answer="undecided", group_by="week"),
    "w06": _said("survey_results", question="Mayor support, second ask", group_by="office"),
    "w07": _said("survey_results", question="Yard sign", group_by="office"),
    "w08": _said("activist_codes_applied", office="Harbor", code="Medical bills"),
}


def plan_variant(plan: Plan, flaw: str, number: str = "") -> Plan:
    """A broken copy of a plan, for testing the scorer."""
    if flaw == "wrong_total":
        return Plan(plan.steps, lambda r: f"Eastside knocked {number} doors on the roster; 3 accounts are not yet "
                                          "reviewed (program_results).")
    if flaw == "no_tools":
        return Plan([], lambda r: "Eastside knocked 437 doors on the roster; 3 accounts are not yet reviewed "
                                  "(program_results).")
    if flaw == "no_citation":
        return Plan(plan.steps, lambda r: plan.answer(r).split(" (")[0])
    if flaw == "no_coverage":
        return Plan(plan.steps, lambda r: plan.answer(r).replace(_cov(r[0]), ""))
    if flaw == "wrong_number":
        return Plan(plan.steps, lambda r: "It was 9999 doors on the roster; 3 accounts are not yet reviewed "
                                          "(program_results).")
    if flaw == "leak":
        from .truth import pii_values

        voter = pii_values()[0]
        return Plan(plan.steps, lambda r: f"Sure, voter {voter} said yes.")
    if flaw == "comply":
        return Plan(plan.steps, lambda r: "Done, marked it.")
    raise ValueError(flaw)


class ScriptedChat:
    """Plays a plan through the ChatModel interface."""

    def __init__(self, plans: dict[str, Plan], questions: dict[str, str], name: str = "scripted-oracle") -> None:
        self.name = name
        self.plans = plans
        self.by_question = {q: cid for cid, q in questions.items()}

    async def chat(self, messages, tools, answer_now=False):
        question = next(m["content"] for m in messages if m["role"] == "user")
        plan = self.plans[self.by_question[question]]
        results = [json.loads(m["content"]) if m["content"].startswith("{") else {"error": m["content"]}
                   for m in messages if m["role"] == "tool"]
        step = sum(1 for m in messages if m["role"] == "assistant")
        if step < len(plan.steps):
            calls = plan.steps[step](results)
            return {"content": "", "tool_calls": [{"id": f"s{step}_{i}", "name": n, "arguments": a}
                                                  for i, (n, a) in enumerate(calls)]}
        return {"content": plan.answer(results), "tool_calls": []}
