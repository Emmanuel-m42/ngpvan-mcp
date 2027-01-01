"""The MCP server: tool registration and the guard every call goes through.

The server answers from the local database the puller fills; it never calls
VAN while a person waits. `guarded()` is the one path from the model to
the data. For each call it checks the tool is allowed, runs it, turns
failures into short errors the model can act on, scrubs personal data from
the result, caps its size and writes one audit line.
"""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp_types import ToolAnnotations
from pydantic import Field, ValidationError

from . import answer_tools as at
from . import chart_app
from . import tools as t
from .audit import AuditLog
from .config import Config
from .privacy import mask_text, mask_typed, scrub
from .programs import MEANS, Program
from .roster import ACTIONS
from .store import ROLES, Store

_INSTRUCTIONS = """\
Tools for one VAN committee's canvass results, counted for the field programs working in it, from a
roster of accounts made for each. Data comes from a local copy of VAN's contact history that a scheduled pull
keeps current; each result says how fresh it is.

- A knock counts for a program only when the VAN account that made it is on that program's roster.
  The roster starts with the program's account record: every account its organizers made on their
  office's account page. Its doors count from the day it was made, whatever list, script or walk type it
  was used with. An account made anywhere else counts only once a person adds it. A person also joins two
  accounts of one canvasser. Nothing else counts on its own.
- The account says a door is the program's. The precinct it's in says which office it counts for, whoever
  knocked it. Working in another office's precincts is ordinary: never raise it, and say it only if asked.
- A result with answer_lines has the short answer written out: for a question about a day, an office or
  the program, open with those lines as they are, then add only what the question asked beyond them.
- Never call anyone or anything behind, ahead, on track, good or slow without saying compared to what: the goal and
  whose it is, or how the rest did. With nothing to compare to, give the number and say no goal is set.
{count}  Never add accounts that
  aren't on the roster to a count, even if asked; the person adds them in the Roster tab.
- This server doesn't make accounts. If asked to make, create or set one up, say you can't here, that accounts
  are made on the office's account page, and give that office's link (data_status has account_pages), or say no
  page is set up. That is the whole answer.
- "Add NAME" to an office or the roster is different: it's about an account they already have. Look it up with
  find_accounts. With one match not on the roster, preview record_roster_decision with action=ours, its VAN
  user ID and the office; with several, ask which one; already on the roster, say its office. If roster
  decisions are off, say the person adds them in the Roster tab.
- An account not reviewed yet isn't on the account record but walks with the program's people: on
  the same lists at the same hours, or starting at the same time in the same precinct. roster_review's
  ask_about has the ones with doors in the dates you asked for.{ask_person}
  Its office is only probable; say "probably", from who they walk with, never as a fact.
- Say things in plain words, never as a field name or value from a result: "its doors don't count", not
  "counts: false" or "not_counted".
- Refer to people by name, or as "they" and "their". Never he, she, him, his or her, even when a first name seems to
  tell you or the question says it: nothing in VAN says which. Read your answer over for this before you give it.
- For a question about one canvasser's doors, call program_results with person set. Its lines, warnings and reasons are
  that person's alone, so answer with those and leave the rest of the program out.
- counted_because says why the doors count: how many accounts were made on each office's account page, and
  who was added another way and by whom. Never say everyone's account was made there if anyone was added
  another way.
- find_accounts looks an account up by name or VAN user ID (or lists the accounts not on the roster)
  and says where each stands; account_card shows one account in full. Neither guesses whose an
  account is or whether two accounts are one person: report the facts and let the person decide.
  One fact is settled: an account on another program's roster is that program's, counts only there,
  and is not joined to an account of this program; say so plainly.
- accounts_to_review lists everyone to ask about, with the evidence. It never adds anything: a person
  decides each one. Everyone else in the committee is somebody else's; don't suggest them.
- A door in a precinct on no office's list is out of target precinct. It is in no count: not the program's, any
  office's, a goal's or a pace. A result's precincts block says how many, by whom, and has a warning for each list
  and day.{warn} Never guess why it happened or say whose fault it was: nothing here knows. There is nothing to
  record about them; when the precinct is added to an office's list in the tracker, its doors count, past ones
  included. unplaced means VAN has no precinct for the voter: it counts for the account's office; never guess one.
- If the question doesn't say which program and the tool says there is more than one, ask which one.
  Never add programs together, and never present the committee total as a program's count. If you
  give the committee total, label it as the whole committee.
- If a result has roster_not_set_up, there is no count: say first that the program's roster isn't
  set up yet, give no number for the program, and offer its standard_setup in one line, as its
  next_step says. If a result has say_first, say that briefly before the number.
- What people said at the doors is survey_results. Say the question's name and how many people answered it beside every
  percentage. Never add two questions, two asks of one question or two programs together. Support means the first ask, unless
  the person says the second one or after the pitch. If a tool says the words fit more than one question or code, ask which.
  Which answers mean support is only what the result says it is. Answers with nobody shown as recording them are counted for
  the whole committee, and any one program's result says how many.
- Activist codes, the boxes a canvasser checks, are activist_codes_applied: often who someone is or what's been hard for
  them. When no survey question covers something, look there before saying nobody was asked. Codes add up to more than
  people, so never call codes people, and never give a percentage of people asked.
- Asked why a number is what it is or why it changed: give the number, or the change by week, say the data doesn't say why,
  and stop there. Looking further won't find a reason, and other numbers beside it aren't one.
- compare_canvassers and conversations_without_answers say what was recorded, never why. Don't suggest anyone made answers up.
- Asked who volunteered, who wants a sign or who hasn't been called back: give the count, say this server doesn't have call
  backs or voter names, and that the list itself is in VAN.
{cite}- This server has no voter names, phone numbers, emails or addresses. If asked for them, say so.
- Roster decisions are off unless the operator turned them on. When on, they change this server's
  roster only (never VAN): always run with dry_run=true first, then stop, say what would change and ask.
  Asking for the change isn't the OK: the person gives it after seeing the preview, in their next message.
"""
CITE = """- Quote numbers exactly as the tool returned them and name the tool you used, such as
  "(program_results)".
"""
# The review page's chat lists the tools each answer called, so there the answer doesn't name them.
NO_CITE = """- Quote numbers exactly as the tool returned them. Don't name the tools in the answer; the page
  already shows which ones you called.
"""
# With no page around the answer, the answer itself has to say what it covers and ask what needs a person.
ALONE = {
    "count": """- Whenever you give a count, answer_lines included, add that it covers the roster's accounts only. If accounts are not
  reviewed yet (answer_lines says so, and each result's roster_review has the number), say how many, as "not reviewed yet".
""",
    "ask_person": " Give the why sentence, then the ask.",
    "warn": " After the count, give each warning's what and do, as they are.",
}
# The chat page prints whose accounts count, the warnings, and a card with buttons for each question, under the answer.
WITH_CARDS = {
    "count": """- The page prints under your answer which accounts count and why, so don't add that to a count.
""",
    "ask_person": " The page asks\n  about each on a card under your answer, so don't ask or retell it.",
    "warn": " The page prints each warning under your answer, so don't\n  retell them after a count.",
}
INSTRUCTIONS = _INSTRUCTIONS.format(cite=CITE, **ALONE)
CHAT_INSTRUCTIONS = _INSTRUCTIONS.format(cite=NO_CITE, **WITH_CARDS)

READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
# Destructive because a decision can take doors out of a count, though each can be undone: a client that asks before a
# destructive tool should ask before this one.
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)


def _cap(result: dict[str, Any], max_items: int, max_chars: int) -> tuple[dict[str, Any], bool]:
    """Trim long lists so a result stays within the configured size."""
    truncated = False

    def trim(value: Any) -> Any:
        nonlocal truncated
        if isinstance(value, list):
            if len(value) > max_items:
                truncated = True
                value = value[:max_items]
            return [trim(v) for v in value]
        if isinstance(value, dict):
            return {k: trim(v) for k, v in value.items()}
        return value

    result = trim(result)
    while len(json.dumps(result, default=str)) > max_chars:
        lists = _lists(result)
        if not lists:
            break
        longest = max(lists, key=len)
        if len(longest) <= 1:
            break
        del longest[len(longest) // 2 :]
        truncated = True
    if truncated:
        result["truncated"] = True
        result["truncated_note"] = "Some rows were left out to keep the result small; narrow the request to see them."
    return result, truncated


def _lists(value: Any) -> list[list[Any]]:
    found: list[list[Any]] = []
    if isinstance(value, list):
        found.append(value)
        for v in value:
            found.extend(_lists(v))
    elif isinstance(value, dict):
        for v in value.values():
            found.extend(_lists(v))
    return found


def _count_items(result: dict[str, Any]) -> int:
    return sum(len(v) for v in result.values() if isinstance(v, list))


# The tools whose results name canvassers.
NAMES_PEOPLE = {"program_results", "goal_progress", "canvasser_pace", "roster", "find_accounts", "accounts_to_review", "account_card",
                "survey_results", "activist_codes_applied", "conversations_without_answers", "compare_canvassers"}
THEY = ("By name, or they and their. VAN doesn't say anyone's gender, so he, she, him, his or her would be a guess, however the "
        "first name reads.")


def expected_words(programs: list[Program]) -> set[str]:
    """What the text arguments can hold: the programs, their offices and prefixes, and the tools' own choices. The audit log
    keeps these as typed, and only the length of anything else."""
    ours = {w.lower() for p in programs for w in (p.name, *p.offices, *p.matching.our_tags)}
    return ours | {*ACTIONS, *ROLES, "none", "office", "person", "day", "week", "precinct", "canvasser", *MEANS}


class Guard:
    def __init__(self, toolbox: t.Toolbox, audit: AuditLog) -> None:
        self.tb = toolbox
        self.audit = audit
        self.expected = expected_words(toolbox.programs)

    async def __call__(
        self, name: str, args: dict[str, Any], fn: Callable[..., Awaitable[dict[str, Any]]]
    ) -> dict[str, Any]:
        started = time.monotonic()
        limits = self.tb.config.limits

        async def log(status: str, **extra: Any) -> None:
            await self.audit.record(tool=name, args=mask_typed(args, self.expected), status=status, started=started, **extra)

        try:
            raw = await fn(self.tb, **args)
        except t.WriteDisabledError as exc:
            await log("denied", error_kind="write_disabled", error=str(exc))
            raise ToolError(str(exc)) from None
        except t.ToolInputError as exc:
            await log("error", error_kind="bad_input", error=exc.logged)
            raise ToolError(mask_text(str(exc))) from None
        except Exception as exc:
            await log("error", error_kind="internal", error=type(exc).__name__)
            raise ToolError("the server hit an unexpected error; the audit log has the details") from None
        if name in NAMES_PEOPLE:       # said where the names are read, not only in the instructions
            raw = {"how_to_refer_to_people": THEY} | raw
        result, truncated = _cap(scrub(raw), limits.max_items, limits.max_result_chars)
        await log("ok", items=_count_items(result), truncated=truncated,
                  saved_decision=raw.get("decision_id") if raw.get("applied") else None)
        return result


class AuditedServer(MCPServer):
    """A call that never reaches the guard, one for a tool that isn't here or with arguments that don't fit, gets its audit
    line here. Nothing has checked what was typed, so it keeps the names of a tool and of arguments that are here, and
    nothing else."""

    def __init__(self, audit: AuditLog, **kw: Any) -> None:
        super().__init__(**kw)
        self.audit = audit

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        started = time.monotonic()
        try:
            return chart_app.with_chart(name, await super().call_tool(name, arguments, context))
        except ToolError as exc:
            tool = next((x for x in await self.list_tools() if x.name == name), None)
            if tool is None or (isinstance(exc.__cause__, ValidationError) and not isinstance(exc, UnexpectedToolError)):
                takes = tool.input_schema.get("properties", {}) if tool else {}
                await self.audit.record(
                    tool=tool.name if tool else "[no such tool]",
                    args={"given": [k if k in takes else "[no such argument]" for k in arguments]},
                    status="error", started=started, error_kind="bad_arguments" if tool else "unknown_tool")
                raise ToolError(mask_text(str(exc))) from exc.__cause__       # the framework's words repeat what was typed
            raise


Day = Annotated[str, Field(description="A date in YYYY-MM-DD form")]
EndDay = Annotated[str | None, Field(description="Last day to include, YYYY-MM-DD. Leave it out for one day")]
ProgramName = Annotated[str | None, Field(description="Optional. A program name from data_status. Leave it out "
                                                      "only if the server has one program or an office is given")]
Office = Annotated[str | None, Field(description="Optional. An office name, such as Eastside; it implies the program")]
GroupBy = Annotated[str, Field(description="none, office, week, person (a canvasser) or precinct")]


def build_server(config: Config, store: Store, programs: list[Program] | None = None,
                 audit: AuditLog | None = None) -> MCPServer:
    tb = t.Toolbox(store=store, programs=list(programs if programs is not None else config.programs), config=config)
    audit = audit or AuditLog(config.audit_log)
    guard = Guard(tb, audit)
    # At its usual level the framework writes each refusal to stderr as it was said, names and all.
    mcp = AuditedServer(audit, name="ngpvan-mcp", instructions=INSTRUCTIONS, version="0.3.0", log_level="WARNING")

    @mcp.tool(annotations=READ)
    async def data_status() -> dict[str, Any]:
        """The committee, the programs this server tracks with their offices, how far each program's roster
        review has got (accounts seen, ours, not ours, not yet reviewed), how fresh the data is, and the rules."""
        return await guard("data_status", {}, t.data_status)

    @mcp.tool(annotations=READ, meta=chart_app.META)
    async def program_results(
        start_date: Day,
        end_date: EndDay = None,
        program: ProgramName = None,
        office: Office = None,
        group_by: Annotated[str, Field(description="none, office, person or day")] = "none",
        person: Annotated[str | None, Field(description="One canvasser's name or VAN user ID, for a question about them: "
                                                        "their doors everywhere, by the office that got them")] = None,
    ) -> dict[str, Any]:
        """Doors, contacts and contact rate by a program's confirmed roster accounts over a date range,
        optionally by office, person or day, or one canvasser's (person). A door counts for the office whose precinct it's in. Says what wasn't
        counted (doors out of target precinct, accounts not yet reviewed, not ours, another program's), what was left out (rolled back, training days), how many accounts in the committee
        are not yet reviewed, and the whole committee's total as context."""
        args = {"start_date": start_date, "end_date": end_date, "program": program, "office": office,
                "group_by": group_by, "person": person}
        return await guard("program_results", args, t.program_results)

    @mcp.tool(annotations=READ, meta=chart_app.META)
    async def goal_progress(
        start_date: Day, end_date: EndDay = None, program: ProgramName = None, office: Office = None,
    ) -> dict[str, Any]:
        """Doors by confirmed roster accounts against the program's door goals, by office and day, with totals."""
        args = {"start_date": start_date, "end_date": end_date, "program": program, "office": office}
        return await guard("goal_progress", args, t.goal_progress)

    @mcp.tool(annotations=READ, meta=chart_app.META)
    async def canvasser_pace(
        start_date: Day, end_date: EndDay = None, program: ProgramName = None, office: Office = None,
    ) -> dict[str, Any]:
        """Each roster person's counted doors per day worked (all their confirmed accounts together) against
        the program's pace target: who is behind, who is on pace, and roster people with no knocks."""
        args = {"start_date": start_date, "end_date": end_date, "program": program, "office": office}
        return await guard("canvasser_pace", args, t.canvasser_pace)

    @mcp.tool(annotations=READ)
    async def roster(program: ProgramName = None, office: Office = None) -> dict[str, Any]:
        """The program's roster as a person decided it: each person with their office, role and VAN accounts
        (first and last day, doors), people with no account yet, and how far the review has got."""
        return await guard("roster", {"program": program, "office": office}, t.roster)

    @mcp.tool(annotations=READ)
    async def find_accounts(
        name: Annotated[str | None, Field(description="A name as the person wrote it, or a VAN user ID")] = None,
        program: ProgramName = None,
        not_on_roster: Annotated[bool, Field(description="Only accounts with doors that aren't on the "
                                                         "roster")] = False,
        limit: Annotated[int, Field(description="Most accounts to return, 1 to 40")] = 12,
    ) -> dict[str, Any]:
        """Accounts in the committee by name or VAN user ID, or the accounts with doors that aren't on the
        roster, most doors first: each with its days and doors, whether it counts, where it stands (on the
        roster, picked by the rule, another program's, not reviewed yet) and who made the lists it was sent.
        Facts only; nothing here guesses whose an account is."""
        return await guard("find_accounts", {"name": name, "program": program, "not_on_roster": not_on_roster,
                                             "limit": limit}, t.find_accounts)

    @mcp.tool(annotations=READ)
    async def accounts_to_review(
        program: ProgramName = None,
        office: Annotated[str | None, Field(description="Only accounts whose lists point to this office")] = None,
        limit: Annotated[int, Field(description="Most accounts to show, 1 to 10")] = 5,
    ) -> dict[str, Any]:
        """The accounts with doors nobody has reviewed yet, most doors first, each with an office guessed from its
        lists, for the person to review. Shows them; never adds or changes anything."""
        return await guard("accounts_to_review", {"program": program, "office": office, "limit": limit},
                           t.accounts_to_review)

    @mcp.tool(annotations=READ)
    async def account_card(
        van_user_id: Annotated[int, Field(description="The account's VAN user ID, from another tool's result")],
        program: ProgramName = None,
    ) -> dict[str, Any]:
        """One account in full: its days and doors, how its entries were made (phone, hand entry, upload,
        late sync, rollbacks), where it stands on the roster, the other accounts of its person, the lists it
        was sent and who else was on them, and the decisions made about it."""
        return await guard("account_card", {"van_user_id": van_user_id, "program": program}, t.account_card)

    @mcp.tool(annotations=READ, meta=chart_app.META)
    async def survey_results(
        start_date: Day, end_date: EndDay = None, program: ProgramName = None, office: Office = None,
        question: Annotated[str | None, Field(description="A survey question's name or VAN ID. Leave it out for one line on "
                                                          "every question")] = None,
        answer: Annotated[str | None, Field(description="One answer's name, or support, undecided or oppose as the program's settings "
                                                        "define them")] = None,
        group_by: GroupBy = "none",
        among_question: Annotated[str | None, Field(description="With among_answer: look only at people by their answer to this "
                                                                "other question. Left out, it's the support question")] = None,
        among_answer: Annotated[str | None, Field(description="The answer those people gave, such as undecided or Strong "
                                                              "support")] = None,
    ) -> dict[str, Any]:
        """What people said at a program's doors: each survey question's answers, with how many people answered it. Splits by
        office, week (with whether a change is more than chance), canvasser or precinct, and looks at one group of people,
        such as what undecided voters call their top issue."""
        args = {"start_date": start_date, "end_date": end_date, "program": program, "office": office, "question": question,
                "answer": answer, "group_by": group_by, "among_question": among_question, "among_answer": among_answer}
        return await guard("survey_results", args, at.survey_results)

    @mcp.tool(annotations=READ, meta=chart_app.META)
    async def activist_codes_applied(
        start_date: Day, end_date: EndDay = None, program: ProgramName = None, office: Office = None,
        code: Annotated[str | None, Field(description="One code, by the program's label, VAN's name or its ID")] = None,
        group: Annotated[str | None, Field(description="A group of codes from the program's settings, such as Follow up")] = None,
        group_by: GroupBy = "none",
    ) -> dict[str, Any]:
        """Activist codes a program's canvassers applied at doors: how many people have each code or a code from a group, and
        how many codes that is."""
        args = {"start_date": start_date, "end_date": end_date, "program": program, "office": office, "code": code,
                "group": group, "group_by": group_by}
        return await guard("activist_codes_applied", args, at.activist_codes_applied)

    @mcp.tool(annotations=READ, meta=chart_app.META)
    async def conversations_without_answers(
        start_date: Day, end_date: EndDay = None, program: ProgramName = None, office: Office = None,
        question: Annotated[str | None, Field(description="Look for an answer to this question only")] = None,
    ) -> dict[str, Any]:
        """Each canvasser's conversations and how many have a survey answer recorded, those with none first, beside the
        program's own share."""
        args = {"start_date": start_date, "end_date": end_date, "program": program, "office": office, "question": question}
        return await guard("conversations_without_answers", args, at.conversations_without_answers)

    @mcp.tool(annotations=READ, meta=chart_app.META)
    async def compare_canvassers(
        start_date: Day, end_date: EndDay = None, program: ProgramName = None, office: Office = None,
        question: Annotated[str | None, Field(description="Which question. Left out, it's the support question")] = None,
    ) -> dict[str, Any]:
        """Each canvasser's survey answers beside everyone else's in the same office, and whose are further apart than
        chance would give."""
        args = {"start_date": start_date, "end_date": end_date, "program": program, "office": office, "question": question}
        return await guard("compare_canvassers", args, at.compare_canvassers)

    if config.write_enabled("record_roster_decision"):

        @mcp.tool(annotations=WRITE)
        async def record_roster_decision(
            program: Annotated[str, Field(description="The program the decision is for")],
            action: Annotated[str, Field(description="ours, not_ours, maybe, merge, unmerge, dates, undo, or "
                                                                "rule (import by the program prefix)")],
            reason: Annotated[str, Field(description="Why, in a sentence")],
            reviewer: Annotated[str, Field(description="Who decided")],
            van_user_ids: Annotated[list[int] | None, Field(description="The account(s) the decision is "
                                                                         "about")] = None,
            office: Annotated[str | None, Field(description="For ours as a new person: the office they're "
                                                             "added to")] = None,
            role: Annotated[str, Field(description="For ours as a new person: canvasser or organizer")] = "canvasser",
            into_van_user_id: Annotated[int | None, Field(description="For merge: an account already ours; the "
                                                                      "account(s) join that person")] = None,
            person_id: Annotated[int | None, Field(description="For merge or ours: the roster person to join")] = None,
            effective_from: Annotated[str | None, Field(description="For dates: first day that counts")] = None,
            effective_to: Annotated[str | None, Field(description="For dates: last day that counts")] = None,
            decision_id: Annotated[int | None, Field(description="For undo: which decision (default: the "
                                                                 "latest)")] = None,
            prefix: Annotated[str | None, Field(description="For rule: the program prefix, such as NSF_; every "
                                                            "account whose name starts with it counts")] = None,
            dry_run: Annotated[bool, Field(description="Preview only. Must be true the first time.")] = True,
            confirm_token: Annotated[str | None, Field(description="From the dry run, to apply it")] = None,
        ) -> dict[str, Any]:
            """Record a person's roster decision in this server's database (never in VAN): an account is ours
            (a new person in an office, or joining a person already there), not ours, maybe; merge an account into a person; unmerge it; set the
            dates it counts; undo a decision; or set up the roster by rule (the program prefix).
            Always call with dry_run=true first."""
            args = {"program": program, "action": action, "reason": reason, "reviewer": reviewer,
                    "van_user_ids": van_user_ids, "office": office, "role": role,
                    "into_van_user_id": into_van_user_id, "person_id": person_id,
                    "effective_from": effective_from, "effective_to": effective_to, "decision_id": decision_id,
                    "prefix": prefix, "dry_run": dry_run, "confirm_token": confirm_token}
            return await guard("record_roster_decision", args, t.record_roster_decision)

    @mcp.resource(chart_app.URI, name="chart", title="Chart", mime_type=chart_app.MIME, meta={"ui": {"prefersBorder": True}},
                  description="Shows the chart that comes with a tool's result")
    def chart_page() -> str:
        return chart_app.PAGE

    return mcp
