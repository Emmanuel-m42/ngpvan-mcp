"""The Chat tab: an organizer asks, a model answers through the real MCP tools, and the page shows its calls.

The model is DeepSeek V4.1 Flash on DeepSeek's hosted API, set up as in the
evals (`OpenAIChat`, thinking on), with the key read from DEEPSEEK_API_KEY on
the server and never sent to the page. Without a key the page falls back to
a scripted model that answers the starter questions through the same tools,
so it still works.

The model only ever dry runs a roster decision. The page shows what would
change with a Confirm button; the person's tap applies it through the same
tool with the dry run's token. A model call that tries to apply a decision
itself gets an error back telling it to ask for the tap.
"""

from __future__ import annotations

import html
import json
import logging
import os
import re
import secrets
import threading
import time
import traceback
from calendar import month_abbr, month_name
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

import anyio
from mcp import Client

from .accounts import how_added
from .audit import AuditLog
from .bullets import bullets
from .charts import Chart, chart_or_none
from .config import Config
from .evals.agent import CHAT_SYSTEM, OpenAIChat, mcp_tools, next_step
from .flow import page_link, stray_row, warning_card
from .names import plural, signed
from .privacy import display_name, mask_typed
from .programs import Program
from .roster import Roster, about, account_name
from .server import CHAT_INSTRUCTIONS, build_server, expected_words
from .store import Store
from .strays import tidy
from .tools import Toolbox, record_roster_decision

log = logging.getLogger(__name__)

MODEL = "deepseek-flash"
MODEL_LABEL = "DeepSeek V4.1 Flash"
WRITE_TOOL = "record_roster_decision"
MAX_STEPS = 8       # tool rounds for one question; on the last one the model has to answer
KEEP = 500          # chats kept before an unused one makes room
STARTERS = ("How did Eastside do yesterday?", "What are people saying at the doors?", "Who's behind pace this week?",
            "Is anyone walking with us who isn't on the roster?",
            "Where do new canvassers get an account?", "Merge Tess2 into Tess")
# With real data the suggestions name one of the program's own offices and nobody made up.
REAL_STARTERS = ("How did {office} do yesterday?", *STARTERS[1:-1])
ACCOUNT_WORDS = ("On their office's account page. The organizer types their name, and the account goes on your roster with "
                 "that office. From then on, their doors in your target precincts count, for the office that has the precinct.")
EXTRA = """The organizer you're talking with works for {program}; use that program unless they name another.
Roster decisions: call record_roster_decision with dry_run=true and reviewer "{reviewer}". You can't apply a
decision yourself: the page shows the organizer what would change with a Confirm button, and their tap applies
it. After the dry run, say in a sentence what will change and ask them to tap Confirm (call it a preview, not a
dry run). To find an account by
name, use find_accounts (and account_card for detail); never guess a VAN user ID.
The roster starts with the record of accounts organizers made on their office's account page; its doors in the
program's target precincts count from the day it was made, for the office that has the precinct. Nobody picks it. You can't make an account and never say you did or
will. If they ask where or how canvassers get one, call no tool and say: "{words}" If they ask you to make one, call no
tool and say: "I can't make it here. Accounts are made {made}" Then one line of nothing but links, one an office, or only the
office they named: [Office](its address) [Office](its address).
{pages}
The page prints counted_because under your answer, with the link, so don't write anything about where or how their accounts were made or whose precincts the doors are in.
Don't guess whose an
account is or whether two accounts are one person; give the facts, and say an account not on the roster
doesn't count until the organizer adds it.
An account not on that record that walks with our people is worth asking about; nobody else in the committee is. A
result's roster_review.ask_about has them for the dates and office asked, and the page shows each under your answer
as a card with the evidence and Yes, ours and Not ours; accounts_to_review has everyone.
Never add or reject an account yourself unless they ask for that account.
"Add NAME to OFFICE": call find_accounts with the name as they typed it.
- One match not on the roster: dry run record_roster_decision with action=ours, its van_user_id and the office. Then
  say in one sentence who would go where and what the preview says of its doors, how many would count, for which office, and any that wouldn't
  ("would": nothing has happened yet), and
  ask them to tap Confirm. If it comes back with a warning (another program's roster), say the warning in the answer.
- Several matches: call nothing more. Ask which one, a short line each: name, VAN user ID, doors, last day, and where it stands.
- Already on the roster: say which office they're on. There is nothing to add.
- No match: "Nobody named NAME turned up. You can search for part of the name below." The page puts the search there.
  Nothing more.
If they didn't name an office, ask which one before the dry run.
If the roster isn't set up, say so first and offer the standard setup in one line; once they say yes, dry run
record_roster_decision with action=rule and its prefix.
The page prints each of precincts.warnings under your answer, with what to do. There is nothing to decide or record
about them: doors out of target precinct count once their precinct is on an office's list in the precinct tracker, the program's own spreadsheet.
The page draws a chart over your answer from the tool's result whenever there is something to compare: offices, days, weeks,
canvassers, precincts, answers or codes. Asked for a chart, a graph or to see it, call the tool with those numbers again, with group_by when
they want things side by side, and answer as usual. Never draw one in text and never say you can't.
A chart by office, person, day, week or precinct already has every row with its number, so never write the rows out, one to a line
or all in a sentence: give the answer_lines, then only what the question asked that the rows don't show, if anything.
Asked which office, person or day did best or had the most, go by doors unless they said contacts or rate: read every row, then
say which one and its number in one sentence. Add no other most, highest or lowest they didn't ask for.
They read this on a phone. When a result has answer_lines, your answer is those lines, word for word, one to a line (say_first
goes above them if there is one). Stop there unless they asked for more than the lines say. Asked about one
person's doors, call program_results with person set: its lines are that person's. Asked about one
list or the doors out of target precinct, answer only that and leave the lines out. Never write a question a
card asks, and never retell its case.
With no answer_lines: two or three short lines, the number they asked for first, or the state when
there is no number. Days like Oct 15, never 2026-10-15. Add one short line on what isn't counted only when it changes the picture (a say_first line
does). If roster_review.ask_about is empty, don't bring up accounts not reviewed. No committee totals unless asked. Use commas
or colons, not dashes, between parts of a line. Refer to canvassers by name or as they and their, never as he, she, his or
her, even if the organizer does."""

# First names that are also ordinary words or months: only the whole name says a question is about that person.
_WORDS = {"will", "may", "mark", "grace", "hope", "drew", "art", "pat", "bill", "grant", "chase", "rob", "sue", "dawn", "april",
          "june", "august", "joy", "rose", "faith", "guy", "miles", "case", "page", "van", "data", "paper"}
_COUNTS = ("program_results", "goal_progress")


def today(store: Store) -> str:
    """The day the chat goes by: today where this runs, or the demo's own."""
    return store.demo_today or date.today().isoformat()


def _e(v: Any) -> str:
    return html.escape("" if v is None else str(v))


@dataclass
class Item:
    kind: str                       # user, answer, note, confirm, review, warnings
    text: str = ""
    calls: list[dict[str, Any]] = field(default_factory=list)
    seconds: float | None = None
    pending: dict[str, Any] | None = None
    done: str | None = None         # for a confirm card: confirmed, cancelled
    data: dict[str, Any] | None = None  # who or what a card asks about, or why an answer's doors count, from the tools
    turn: str | None = None         # for a question: the id its browser gave it
    again: str | None = None        # for a note about a failed turn: the question to send again


@dataclass
class Turn:
    """One thing the page asked for (a question, a tap), by the id its browser gave it. It runs once; its outcome
    stays here, so a browser that lost the reply can still pick it up."""
    id: str
    kind: str                       # ask, review, confirm
    text: str = ""
    done: bool = False
    start: int = 0                  # where its items begin in the session
    items: list[Item] = field(default_factory=list)
    card: int | None = None         # for a confirm: the card it decided


@dataclass
class Session:
    messages: list[dict[str, Any]] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    turns: dict[str, Turn] = field(default_factory=dict)
    later: list[str] = field(default_factory=list)      # notes that came mid turn, for the model's next one
    book: threading.Lock = field(default_factory=threading.Lock)       # held to look up or add a turn
    working: threading.Lock = field(default_factory=threading.Lock)    # held while a turn runs, one at a time


def unlogged(error: str) -> str:
    """What the page adds to a change that was saved while the audit log couldn't be written."""
    return f" The audit log couldn't be written ({error}); this is in the decision log only."


class ChatLog(AuditLog):
    """The audit log as the chat's tools write to it. A decision is saved by the time its line is written, so when that
    line can't be, the call still answers that it was saved, and Confirm says what's missing. Any other call fails."""

    def __init__(self, log: AuditLog) -> None:
        self.log = log.under("review_chat:")
        self.missed: dict[int, str] = {}        # by decision, why its line wasn't written

    async def record(self, *, saved_decision: int | None = None, **line: Any) -> dict[str, Any]:
        try:
            return await self.log.record(saved_decision=saved_decision, **line)
        except OSError as exc:
            if saved_decision is None:
                raise
            self.missed[saved_decision] = type(exc).__name__
            return {}


class Chat:
    def __init__(self, store: Store, programs: list[Program], reviewer: str, config: Config | None = None,
                 audit: AuditLog | None = None) -> None:
        self.programs = programs
        self.reviewer = reviewer
        config = replace(config or Config(audit_log=None), audit_log=None, writes={WRITE_TOOL: True})
        self.names = config.names                   # what the model may read of a name; the page shows them in full
        self.audit = ChatLog(audit or AuditLog(None))
        self.mcp = build_server(config, store, programs, self.audit)
        self.page_tools = Toolbox(store, programs, replace(config, names="full"))
        self.store = store
        self.sessions: dict[str, Session] = {}
        self.fallback = not os.environ.get("DEEPSEEK_API_KEY")
        self.model: Any = None
        if self.fallback:
            self.model = ScriptedChat(store, programs)
            self.label = "a scripted stand in (no model key on this server)"
        else:
            self.label = MODEL_LABEL

    def starters(self, p: Program) -> tuple[str, ...]:
        if self.store.demo_today:
            return STARTERS
        return tuple(q.format(office=p.offices[0] if p.offices else p.name) for q in REAL_STARTERS)

    def new_model(self) -> Any:
        """The model for one turn. Each turn runs in its own event loop, so the hosted model's HTTP client is
        made fresh per turn rather than shared across loops."""
        if self.model is not None:
            return self.model
        return OpenAIChat(MODEL, "https://api.deepseek.com", "DEEPSEEK_API_KEY", 0.0, "high", "enabled",
                          timeout=240.0)

    def pages(self, p: Program) -> str:
        """Each office's account page, for the model to hand on."""
        if not p.account_pages:
            return "No account page is set up for this program, so there is no link to give."
        return "Account pages:\n" + "\n".join(f"{o}: {u}" for o, u in p.account_pages.items())

    def session(self, sid: str | None) -> tuple[str, Session]:
        s = self.sessions.get(sid or "")
        if sid and s:
            return sid, s
        sid, s = secrets.token_hex(12), Session()
        self.sessions[sid] = s
        if len(self.sessions) > KEEP:           # a visitor that keeps no cookie makes one a page: the oldest unused goes
            old = next((k for k, x in list(self.sessions.items()) if x is not s and not (x.turns or x.items or x.messages)), None)
            self.sessions.pop(old or "", None)
        return sid, s

    def clear(self, sid: str) -> None:
        self.sessions.pop(sid, None)

    def namer(self, first: str | None, last: str | None) -> str | None:
        return display_name(first, last, self.names)

    async def page_words(self, args: dict[str, Any], told: dict[str, Any]) -> dict[str, list[str]]:
        """A preview's sentences for the card, with full names for the person deciding; `told` is what the model got.
        The same preview worded again, not a call the chat makes, so the audit log has the one line the call wrote."""
        try:
            told = await record_roster_decision(self.page_tools, **args | {"dry_run": True})
        except ValueError:              # the roster changed in between; Confirm will say so
            pass
        return {"would_change": told.get("would_change") or [], "warnings": told.get("warnings") or []}

    def roster_changed(self, program: str, plan: dict[str, Any], by: Session | None = None) -> None:
        """A decision saved on the page (the Roster tab, Start over, an undo, a Confirm in a chat) makes earlier tool
        results stale; every open chat is told, so its next answer asks the tools again instead of repeating an old
        number. `by` is the chat it was confirmed in, which has its own word for it."""
        words = about(self.store, plan["action"], plan["van_user_ids"], self.namer)
        note = (f"(The page changed {program}'s roster: {words}. Earlier tool results are out of date; call the "
                "tools again before answering.)")
        for s in list(self.sessions.values()):      # another thread may be starting a chat
            if s.messages and s is not by:
                if s.working.acquire(blocking=False):
                    s.messages.append({"role": "user", "content": note})
                    s.working.release()
                else:                    # a turn is running, maybe between a tool call and its result
                    s.later.append(note)

    # -- once per id -------------------------------------------------------------

    def once(self, s: Session, tid: str, kind: str, work: Callable[[], list[Item]], text: str = "",
             card: int | None = None) -> Turn:
        """Run `work` for this id, or return the turn that already has it, running or done. Work runs to its end
        whether or not the browser is still there."""
        with s.book:
            if tid in s.turns:
                return s.turns[tid]
            t = s.turns[tid] = Turn(tid, kind, text, card=card)
        with s.working:
            try:
                t.items = work()
            except Exception as exc:
                t.items = [Item("note", f"That didn't finish ({type(exc).__name__}). Check the decision log before "
                                        "you try again.")]
                s.items.extend(t.items)
            t.start = len(s.items) - len(t.items)
            t.done = True
        return t

    def outcome(self, n: int, s: Session, t: Turn | None, csrf: str) -> dict[str, Any]:
        """A turn as the page takes it: unknown (it never got here), running, or done with what to show."""
        if t is None or not t.done:
            return {"state": "running" if t else "unknown"}
        skip = 1 if t.items and t.items[0].kind == "user" else 0        # the page already shows the question
        out = {"state": "done", "html": self.render(n, t.items[skip:], t.start + skip, csrf)}
        if t.card is not None and t.card < len(s.items):
            out["card"] = self.render_item(n, s.items[t.card], t.card, csrf)
        return out

    def log(self, n: int, s: Session, csrf: str) -> tuple[str, bool]:
        """The messages so far, and whether a question is still being answered. A page opened mid answer shows
        that question with the dots, which carry its id so the page can pick the answer up."""
        running = next((t for t in list(s.turns.values()) if t.kind == "ask" and not t.done), None)
        if running is None:
            return self.render(n, s.items, csrf=csrf), False
        items = list(s.items)
        at = next((i for i, it in enumerate(items) if it.turn == running.id), None)
        items = items + [Item("user", running.text)] if at is None else items[:at + 1]
        return (self.render(n, items, csrf=csrf) + f'<div class="msg bot typing" data-turn="{_e(running.id)}">'
                "<span></span><span></span><span></span></div>", True)

    # -- one turn ----------------------------------------------------------------

    def ask(self, sid: str, program: Program, text: str, tid: str | None = None) -> list[Item]:
        _, s = self.session(sid)
        text = text.strip()[:600]
        if not text:
            return []
        before, said, notes = len(s.items), len(s.messages), list(s.later)
        s.items.append(Item("user", text, turn=tid))
        try:
            anyio.run(self._turn, s, program, text)
        except Exception as exc:  # the page says what went wrong; the key is never in it
            while isinstance(exc, BaseExceptionGroup) and len(exc.exceptions) == 1:
                exc = exc.exceptions[0]
            del s.messages[said:]  # the model never sees a half finished turn
            s.later[:0] = [x for x in notes if x not in s.later]        # nor misses what it was to be told
            del s.items[before + 1:]
            why, key = str(exc), os.environ.get("DEEPSEEK_API_KEY", "").strip()
            if key:                 # an HTTP library or the API can quote the header it didn't like
                why = why.replace(key, "[key]")
            s.items.append(Item("note", f"The model didn't answer ({type(exc).__name__}: {why[:200]}). "
                                        "Try again.", again=text))
        return s.items[before:]

    async def _turn(self, s: Session, program: Program, text: str) -> None:
        prompt = CHAT_SYSTEM.format(today=today(self.store), instructions=CHAT_INSTRUCTIONS) + "\n\n" + EXTRA.format(
            program=program.name, reviewer=signed(self.reviewer, self.namer) or "the organizer", pages=self.pages(program), words=ACCOUNT_WORDS,
            made=ACCOUNT_WORDS[0].lower() + ACCOUNT_WORDS[1:])
        s.messages[:1] = [{"role": "system", "content": prompt}]          # each turn's, so a chat left open knows the day
        while s.later:
            s.messages.append({"role": "user", "content": s.later.pop(0)})
        s.messages.append({"role": "user", "content": text})
        calls: list[dict[str, Any]] = []
        started = time.monotonic()
        model = self.new_model()
        http = getattr(model, "http", None)
        try:
            await self._loop(s, program, model, calls, started)
        finally:
            if http is not None and model is not self.model:
                await http.aclose()

    async def _loop(self, s: Session, program: Program, model: Any, calls: list[dict[str, Any]], started: float) -> None:
        pending = None
        lost: str | None = None
        review: dict[str, Any] | None = None
        counts: list[tuple[dict[str, Any], dict[str, Any]]] = []       # each count's arguments and result
        async with Client(self.mcp) as client:
            tools = await mcp_tools(client)
            for step in range(1, MAX_STEPS + 1):
                last = step == MAX_STEPS
                reply = await next_step(model, s.messages, tools, last)
                if last and not reply["content"]:
                    break
                if not reply["tool_calls"]:
                    final = {"role": "assistant", "content": reply["content"]}
                    if reply.get("reasoning_content") is not None:
                        final["reasoning_content"] = reply["reasoning_content"]
                    s.messages.append(final)
                    text = next((i.text for i in reversed(s.items) if i.kind == "user"), "")
                    because, warned, review = await self._about(client, program, text, counts, review)
                    item = Item("answer", reply["content"], calls, time.monotonic() - started,
                                data={"because": because} if because else None)
                    s.items.append(item)
                    if warned:
                        s.items.append(Item("warnings", data={"warnings": warned}))
                    if review and review.get("accounts") and not (pending and pending["args"].get("action") == "ours"):
                        s.items.append(Item("review", data=review))
                    if pending:
                        s.items.append(Item("confirm", pending=pending))
                    elif lost:
                        s.items.append(Item("find", lost))
                    return
                assistant = {"role": "assistant", "content": reply["content"], "tool_calls": reply["tool_calls"]}
                if reply.get("reasoning_content") is not None:
                    assistant["reasoning_content"] = reply["reasoning_content"]
                s.messages.append(assistant)
                for call in reply["tool_calls"]:
                    args = dict(call["arguments"] or {})
                    if call["name"] != "data_status" and not args.get("program") and not args.get("office"):
                        args["program"] = program.name          # the page is one program's, so nobody is asked which
                    if call["name"] == WRITE_TOOL and args.get("dry_run") is False:
                        out = json.dumps({"error": "Only the organizer applies a decision, with the Confirm button "
                                                   "under your answer. Tell them what will change and ask them to "
                                                   "tap Confirm."})
                        err = True
                        await self.audit.record(tool=WRITE_TOOL, status="denied", started=time.monotonic(), error_kind="needs_confirm",
                                                args=mask_typed(args | {"reviewer": self.reviewer}, expected_words(self.programs)))
                    else:
                        if call["name"] == WRITE_TOOL:
                            args |= {"dry_run": True, "reviewer": self.reviewer}
                        result = await client.call_tool(call["name"], args)
                        out = result.content[0].text if result.content else ""
                        err = bool(result.is_error)
                        if call["name"] == "accounts_to_review" and not err:
                            review = _json(out)
                        elif call["name"] == "find_accounts" and not err:
                            got = _json(out)
                            lost = got["looked_for"].strip() if got.get("not_found") else None
                            if got.get("ask_about") and review is None:
                                review = {"accounts": got["ask_about"], "waiting": len(got["ask_about"])}
                        elif call["name"] in _COUNTS and not err:
                            counts.append((args, _json(out)))
                        if call["name"] == WRITE_TOOL and not err:
                            data = _json(out)
                            if data.get("confirm_token"):
                                pending = {"args": args, "token": data["confirm_token"]} | await self.page_words(args, data)
                    calls.append({"name": call["name"], "arguments": args, "is_error": err, "result": out})
                    s.messages.append({"role": "tool", "id": call["id"], "name": call["name"], "content": out})
        s.items.append(Item("note", "The model ran out of steps without an answer.", calls))

    def _named(self, program: Program, text: str) -> list[int]:
        """The canvassers a question names, one account each: people on the roster, and accounts that walk with them."""
        fx = Toolbox(self.store, self.programs, Config(audit_log=None, names="full")).facts(program)
        people: dict[Any, tuple[int, str, str]] = {}
        for u in sorted({*fx.roster.rows, *fx.strays}):
            who = fx.roster.person(u)
            if who:
                people.setdefault(who["person_id"], (u, who["first_name"] or "", who["last_name"] or ""))
            elif u in fx.strays:
                first, _, last = tidy(fx.raw(u)).partition(" ")
                people[f"account {u}"] = (u, first, last)
        said = " ".join(text.lower().replace("\u2019", "'").split())
        has = lambda w: re.search(rf"(?<!\w){re.escape(w)}(?!\w)", said) is not None  # noqa: E731
        by_first: dict[str, list[tuple[int, bool]]] = {}
        for u, first, last in people.values():
            first, last = first.lower().strip(), last.lower().strip(" .")
            if not first or first in {o.lower() for o in program.offices} or not has(first):
                continue
            whole = bool(last) and (has(f"{first} {last}") or has(f"{first} {last[0]}"))
            if whole or first not in _WORDS:
                by_first.setdefault(first, []).append((u, whole))
        # "Chris Dale" is one Chris; "Chris" alone is all of them
        return [u for xs in by_first.values() for u, whole in xs if whole or not any(w for _, w in xs)]

    async def _about(self, client: Client, program: Program, text: str, counts: list[tuple[dict[str, Any], dict[str, Any]]],
                     review: dict[str, Any] | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None]:
        """What the page prints under an answer: why the doors count, the warnings and the people to ask about, for whoever
        the question was about. Asked about one person or one office, a wider count the model also looked at doesn't bring
        everyone else's warnings with it: the same dates are asked again for just them."""
        said = text.lower()
        who = [str(u) for u in self._named(program, text)]
        if not who:                      # "and which list was that?": the model looked one person up
            who = list(dict.fromkeys(str(x["van_user_ids"][0]) for a, x in counts if a.get("person") and x.get("van_user_ids")))
        offices = [] if who or program.name.split()[0].lower() in said or re.search(r"\b(we|us|each|every|all) \b", said + " ") else [
            o for o in program.offices if re.search(rf"\b{re.escape(o.lower())}\b", said)]
        if who or offices:
            key, wanted = ("person", who) if who else ("office", offices)
            kept: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for dates in dict.fromkeys((a.get("start_date"), a.get("end_date")) for a, _ in counts):
                for w in wanted[:6]:
                    have = next((c for c in counts if (c[0].get("start_date"), c[0].get("end_date")) == dates and (
                        int(w) in (c[1].get("van_user_ids") or []) if who else c[0].get("office") == w and not c[0].get("person"))), None)
                    if have is None:
                        args = {"program": program.name, "start_date": dates[0], "end_date": dates[1], key: w}
                        got = await client.call_tool("program_results", args)
                        have = (args, _json(got.content[0].text)) if got.content and not got.is_error else None
                    if have:
                        kept.append(have)
            counts = kept
        because = [x["counted_because"] for _, x in counts if x.get("counted_because")]
        if because:                             # who added someone, in full: this line is the page's, not the model's
            how = how_added(self.store, Roster(self.store, program))
            for x in (x for b in because for x in b["added_another_way"]):
                x["how"] = how.get(x["van_user_id"], x["how"])
        warned = {w["what"]: w for _, x in counts for w in (x.get("precincts") or {}).get("warnings") or []}
        asked = {a["van_user_id"]: a for _, x in counts for a in (x.get("roster_review") or {}).get("ask_about") or []}
        if review is None and asked:     # the page asks, whether or not the model calls for the list
            office = counts[0][1].get("office") if len(counts) == 1 else None
            review = {"accounts": list(asked.values()), "office": office, "waiting": len(asked)}
        elif review and offices:
            review = review | {"accounts": [a for a in review.get("accounts") or [] if a.get("probable_office") in offices]}
        elif review and who and not re.search(r"\b(walk|review)", said):        # "who walks with Lena?" is about the others
            review = review | {"accounts": [a for a in review.get("accounts") or [] if str(a["van_user_id"]) in who],
                               "waiting": 0}
        return because, list(warned.values()), review

    # -- the person's tap ----------------------------------------------------------

    def review(self, sid: str, program: Program, uid: int, action: str, office: str | None) -> list[Item]:
        """A tap on a card (Yes, ours; Not ours): the same dry run the model's write gets, shown as a preview card. Nothing is saved until Confirm."""
        _, s = self.session(sid)
        if action not in ("ours", "not_ours"):
            return [Item("note", "That isn't a review action.")]
        args: dict[str, Any] = {"program": program.name, "action": action, "van_user_ids": [uid],
                                "reason": "reviewed in the chat", "reviewer": self.reviewer, "dry_run": True}
        if action == "ours" and office:
            args["office"] = office

        async def preview() -> tuple[str, bool, dict[str, list[str]]]:
            async with Client(self.mcp) as client:
                res = await client.call_tool(WRITE_TOOL, args)
                out = res.content[0].text if res.content else ""
                return out, bool(res.is_error), {} if res.is_error else await self.page_words(args, _json(out))

        out, err, words = anyio.run(preview)
        data = _json(out)
        if err or not data.get("confirm_token"):
            item = Item("note", f"Can't do that: {data.get('error') or out}"[:300])
        else:
            item = Item("confirm", pending={"args": args, "token": data["confirm_token"]} | words)
        s.items.append(item)
        return [item]

    def confirm(self, sid: str, index: int, yes: bool) -> list[Item]:
        _, s = self.session(sid)
        if not (0 <= index < len(s.items)) or s.items[index].kind != "confirm" or s.items[index].done:
            return [Item("note", "That change was already decided or isn't there any more.")]
        card = s.items[index]
        if not yes:
            card.done = "cancelled"
            s.messages.append({"role": "user", "content": "(I tapped Cancel; nothing was changed.)"})
            return [Item("note", "Cancelled. Nothing changed.")]
        p = card.pending or {}

        async def apply() -> dict[str, Any]:
            async with Client(self.mcp) as client:
                res = await client.call_tool(WRITE_TOOL, p["args"] | {"dry_run": False, "confirm_token": p["token"]})
                return _json(res.content[0].text if res.content else "") | {"_error": bool(res.is_error)}

        data = anyio.run(apply)
        if data.get("_error") or not data.get("applied"):
            card.done = "failed"
            msg = data.get("error") or data.get("message") or "the roster changed since the preview; ask again"
            return [Item("note", f"Not saved: {msg}")]
        card.done = "confirmed"
        told = " ".join(data.get("changed") or [])
        words = " ".join(p.get("would_change") or data.get("changed") or [])
        s.messages.append({"role": "user", "content": f"(I tapped Confirm. Decision {data['decision_id']} saved: "
                                                      f"{told})"})
        args = p["args"]
        self.roster_changed(args["program"], {"action": args["action"], "van_user_ids": [
            int(u) for u in args.get("van_user_ids") or []]}, by=s)
        missed = self.audit.missed.pop(data["decision_id"], None)
        return [Item("note", f"Saved as decision {data['decision_id']}. {words} It shows in the Roster tab now; "
                             "undo it from the decision log." + (unlogged(missed) if missed else ""))]

    # -- rendering ---------------------------------------------------------------

    def render(self, n: int, items: list[Item], start: int = 0, csrf: str = "") -> str:
        return "".join(self.render_item(n, i, start + k, csrf) for k, i in enumerate(items))

    def render_item(self, n: int, it: Item, index: int, csrf: str) -> str:
        if it.kind == "user":
            return f'<div class="msg me">{_e(it.text)}</div>'
        if it.kind == "note":
            again = f'<button type=button class=btn2 data-q="{_e(it.again)}">Try again</button>' if it.again else ""
            return f'<div class="msg bot note">{_md(it.text, n=n)}{again}</div>'
        if it.kind == "find":       # nobody by that name: the search, started with the first name they typed
            word = it.text.split()[0]
            return (f'<div class="msg bot note"><p><b>Can\'t find someone?</b> The search looks at every account in the committee, '
                    f'by any part of a name.</p><a class=btn2 data-tab=roster href="/p/{n}/roster?q={_e(quote(word))}#find">'
                    f"Search for \u201c{_e(word)}\u201d</a></div>")
        if it.kind == "review":
            return self.render_review(n, it.data or {}, csrf)
        if it.kind == "warnings":
            def full(w: dict[str, Any]) -> dict[str, Any]:       # the page shows full names, as the review card does
                return w | {"people": [x | {"person": self._full(x["van_user_id"]) or x["person"]} for x in w["people"]]}

            p = self.programs[n]
            ro = Roster(self.store, p)
            cards = "".join(warning_card(p, full(w), ro) for w in (it.data or {}).get("warnings") or [])
            return f'<div class="msg bot review"><p class=tag>Out of target precinct</p>{cards}</div>'
        if it.kind == "confirm":
            p = it.pending or {}
            items = "".join(f"<li>{_e(w)}</li>" for w in p.get("would_change", []))
            warn = "".join(f"<p class=warn>{_e(w)}</p>" for w in p.get("warnings", []))
            if it.done:
                state = {"confirmed": "Confirmed", "cancelled": "Cancelled", "failed": "Not saved"}[it.done]
                return f'<div class="msg bot confirm done"><p class=tag>{state}</p><ul>{items}</ul></div>'
            return (f'<div class="msg bot confirm"><p class=tag>Preview: nothing is saved yet</p><ul>{items}</ul>{warn}'
                    f'<p><small>Not VAN.</small></p>'
                    f'<form method=post action="/p/{n}/chat/confirm"><input type=hidden name=csrf value="{_e(csrf)}">'
                    f'<input type=hidden name=i value={index}>'
                    f'<button class=btn name=yes value=1 data-confirm="{index}" data-yes=1>Confirm</button> '
                    f'<button class=btn2 name=yes value=0 data-confirm="{index}" data-yes=0>Cancel</button></form></div>')
        calls = ""
        if it.calls:
            rows = []
            for c in it.calls:
                args = ", ".join(f"{k}={json.dumps(v)}" for k, v in c["arguments"].items()
                                 if k not in ("confirm_token",) and v not in (None, ""))
                seen = _pretty(c["result"])
                rows.append(f'<div class=call><code class=tool>{_e(c["name"])}</code><code class=args>({_e(args)})'
                            f'</code>{" <b class=err>error</b>" if c["is_error"] else ""}'
                            f"<details><summary>What the model saw</summary><pre>{_e(seen)}</pre></details></div>")
            calls = (f"<details class=calls><summary>Tools it called ({len(it.calls)})</summary>{''.join(rows)}"
                     "</details>")
        took = f'<small class=took>{it.seconds:.0f} s</small>' if it.seconds else ""
        p = self.programs[n]
        words = lambda text: _md(text, [c["name"] for c in it.calls], n, p.account_pages.values(), p.tracker_link)  # noqa: E731
        charts, rest, shown = _charted(it)
        body = "".join(c.html for c in charts) + (words(rest) if rest.strip() or not charts else "")
        if shown:
            body += f"<details class=nums><summary>The same numbers in words</summary>{words(shown)}</details>"
        return f'<div class="msg bot{" charted" if charts else ""}">{body}{self.render_because(n, it)}{calls}{took}</div>'

    def _full(self, uid: int) -> str | None:
        """A roster person's full name, for the page; the model gets the privacy policy's."""
        who = self.store.one("SELECT p.first_name AS f, p.last_name AS l FROM roster r JOIN people p ON p.person_id = "
                             "r.person_id WHERE r.van_user_id = ?", uid)
        return f"{who['f'] or ''} {who['l'] or ''}".strip() if who else None

    def render_because(self, n: int, it: Item) -> str:
        """The line under an answer with numbers: whose accounts were made on an office's page, linked, and who was
        added another way. From the tools' own results, never the model's words."""
        blocks = (it.data or {}).get("because") or []
        offices = [o for o in self.programs[n].offices if any(o in b["made_on_account_pages"] for b in blocks)]
        rest = {x["van_user_id"]: x for b in blocks for x in b["added_another_way"]}
        if not offices and not rest:
            return ""
        pages = self.programs[n].account_pages
        link = lambda o, w: page_link(pages[o], w) if o in pages else _e(w)  # noqa: E731
        by_how: dict[str, list[str]] = {}
        for u, x in rest.items():
            by_how.setdefault(x["how"], []).append(self._full(u) or x["person"])
        others = _and([f"{_e(_and(sorted(set(w))) if len(set(w)) <= 3 else f'{len(set(w))} people')} ({_e(how)})"
                       for how, w in by_how.items()])
        if not offices:
            return f"<p class=because>Counted because they were put on the roster: {others}{self._doors_in(blocks)}</p>"
        one = sum(k for b in blocks for k in b["made_on_account_pages"].values()) == 1 and not others
        made = (link(offices[0], f"{offices[0]}'s account page") if len(offices) == 1 else
                "the account pages for " + _and([link(o, o) for o in offices]))
        return (f"<p class=because>Counted because their {'account was' if one else 'accounts were'} made on {made}"
                + (f", except {others}" if others else "") + f"{self._doors_in(blocks)}</p>")

    @staticmethod
    def _doors_in(blocks: list[dict[str, Any]]) -> str:
        """The second half of why doors count: whose precincts they're in, and how many VAN has no precinct for."""
        named = [b["doors_in_precincts_of"] for b in blocks if b.get("doors_in_precincts_of")]
        whose = list(dict.fromkeys(o for x in named for o in ([x] if isinstance(x, str) else x)))      # a person's is a list
        if not whose:
            return ""
        no = sum(b["no_precinct_so_left_with_the_accounts_office"] for b in blocks)
        waiting = sum(b.get("precinct_not_looked_up_so_with_the_accounts_office_for_now", 0) for b in blocks)
        where = "your offices' precincts" if "the program's offices" in whose else _and([f"{o}'s" for o in whose]) + " precincts"
        return _e(f", and the doors are in {where}" + (
            f", except {no} with no precinct in VAN, {'which counts' if no == 1 else 'which count'} for the account's office"
            if no else "") + (f"{' and' if no else ', except'} {waiting} whose precinct hasn't been looked up yet" if waiting else ""))

    def render_review(self, n: int, data: dict[str, Any], csrf: str) -> str:
        """The people to ask about: what was seen, then Yes, ours or Not ours. A tap only previews."""
        rows = []
        for a in data.get("accounts") or []:
            u = int(a["van_user_id"])

            def tap(act: str, label: str, cls: str) -> str:
                office = (f'<input type=hidden name=office value="{_e(a["probable_office"])}">'
                          if act == "ours" and a.get("probable_office") else "")
                return (f'<form method=post action="/p/{n}/chat/review" class=rv><input type=hidden name=csrf '
                        f'value="{_e(csrf)}"><input type=hidden name=uid value={u}><input type=hidden name=act '
                        f'value={act}>{office}<button class={cls}>{label}</button></form>')

            # the page shows full names to the person picking, like the Roster tab; the model's policy is separate
            name = display_name(*account_name(self.store, u), "full") or a.get("name") or f"VAN user {u}"
            rows.append(stray_row(self.programs[n], a, tidy(name), tap("ours", "Yes, ours", "btn") + tap("not_ours", "Not ours", "btn2")))
        waiting = int(data.get("waiting") or 0)
        more = (f'<a class=rvall data-tab=roster href="/p/{n}/roster?part=review">'
                f'{"Everyone to review" if data.get("office") else f"Review all {waiting}"}</a>'
                if data.get("office") or waiting > len(rows) else "")
        return (f'<div class="msg bot review"><p class=tag>Walking with your people, not on your account record</p>'
                f'{"".join(rows)}<p><small>A tap shows a preview; nothing is saved until you Confirm.</small> '
                f'{more}</p></div>')


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" and {items[-1]}" if items else ""


def _json(text: str) -> dict[str, Any]:
    try:
        v = json.loads(text)
        return v if isinstance(v, dict) else {"value": v}
    except (json.JSONDecodeError, TypeError):
        return {"error": text}


def _pretty(text: str, limit: int = 4000) -> str:
    try:
        out = json.dumps(json.loads(text), indent=1)
    except (json.JSONDecodeError, TypeError):
        out = text
    return out if len(out) <= limit else out[:limit] + "\n... (cut here on the page; the model saw all of it)"


def _plain(line: str) -> str:
    return " ".join(line.replace("**", "").strip().lstrip("-*\u2022 ").split()).casefold()


# A heading that only says what its rows are has no word but these and the chart's own names.
HEADING_WORDS = frozenset(
    "a all an and answer answered answers are asked at breakdown breaks broken by canvasser canvassers code codes contact contacts count counts "
    "day days did door doors down each every for from goal had has have here how in is it knocked number numbers of office offices on one "
    "oppose opposed opposing opposition over people per percent person precinct precincts program rate results said same share shares show "
    "shows split support survey table that the their these this to total under undecided was week weeks were who with".split())
_MONTH = "|".join(x for m in range(1, 13) for x in (month_name[m], month_abbr[m])) + "|Sept"
_DATES = re.compile(rf"\b({_MONTH})\.? (\d+)(?:\s*(?:to|through|-|\u2013)\s*(?:({_MONTH})\.? )?(\d+))?\b(?:,? 20\d\d\b)?", re.IGNORECASE)
# In a sentence over or under some rows: these are rows the chart may not have counted.
UNCOUNTED = re.compile(r"\b(?:not?|never|none|neither|nor|without|out of|outside|off|left out|uncounted|exclud\w*|except|too few|review\w*|rolled back|"
                       r"training)\b|n['\u2019]t\b", re.IGNORECASE)
# A sentence about the rows over it, or the ones under it. "These counts cover the roster's accounts only" says nothing against them.
ABOUT_THEM = re.compile(r"(?!(?:\w+\s+){1,4}covers?\b)(?:these|those|they|none|neither|both|all (?:of )?(?:these|those|them))\b", re.IGNORECASE)
ABOVE = re.compile(r"(?!(?:\w+\s+){1,4}covers?\b).*\b(?:above|these|those)\b", re.IGNORECASE)
LOOKS_DOWN = re.compile(r"(?!(?:\w+\s+){1,4}covers?\b).*\b(?:these|those|below|following)\b", re.IGNORECASE)
BULLET = re.compile(r"\s*(?:[-*\u2022]|\d+[.)])\s")


def _only(text: str, known: frozenset[str]) -> bool:
    """Whether a line has nothing in it but known words, numbers and plain punctuation: not even a footnote's star."""
    text = re.sub(r"['\u2019]s\b", "", text.casefold())
    found = re.findall(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*", text)
    left = re.sub(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*|\d+", "", text)
    return known.issuperset(found) and not left.strip(" .,:;()%&/-\u2013\u2014")


def _only_a_title(line: str, charts: list[Chart]) -> bool:
    """Whether a heading says nothing but what its rows are: "By office, Oct 12 to 16:", and not "Out of target precinct:". Its
    only numbers are the chart's own dates."""
    def left(c: Chart) -> str:
        own = lambda m: {f"{m[1][:3]} {m[2]}".casefold(), f"{(m[3] or m[1])[:3]} {m[4] or m[2]}".casefold()} <= c.days  # noqa: E731
        return _DATES.sub(lambda m: "" if own(m) else m[0], _plain(line).strip("#*_ "))
    return any(not re.search(r"\d", x) and _only(x, HEADING_WORDS | c.words) for c in charts for x in [left(c)])


@dataclass
class _Part:
    """Some lines of an answer that go together: a heading or a sentence, and the rows under it."""

    title: int | None = None                                # the heading, which folds away only with everything under it
    lines: list[int] = field(default_factory=list)
    keep: bool = False                                      # the heading says something the chart doesn't, so all of it stays


def _charted(it: Item) -> tuple[list[Chart], str, str]:
    """The charts for an answer, the words that stay beside them, and the words they already show, which fold away. A fault in
    sorting them out never costs anyone the answer: then it's all words, with no chart."""
    try:
        return _sorted_out(it)
    except Exception as exc:
        at = traceback.extract_tb(exc.__traceback__)[-1]
        log.error("No chart beside an answer: %s in %s, line %s", type(exc).__name__, at.name, at.lineno)
        return [], it.text, ""


def _sorted_out(it: Item) -> tuple[list[Chart], str, str]:
    """`_charted`, when nothing goes wrong. Only the tool's own lines fold away, and a heading with nothing else under it. What a
    model put in its own words stays in sight, even when it repeats a row: it may say something the chart doesn't.

    A chart is for a result the answer was read from: one whose lines are in it. An answer in the model's own words gets
    the last survey result it asked for."""
    every = it.text.splitlines()
    lines = {i: _uncite(x, [c["name"] for c in it.calls]) for i, x in enumerate(every) if x.strip()}
    if not lines:       # a model that said nothing
        return [], it.text, ""
    said = {_plain(x) for x in lines.values()}
    made: dict[str, Chart] = {}
    for c in it.calls:
        if not c["is_error"] and (got := chart_or_none(c["name"], _json(c["result"]))):
            made.setdefault(got.html, got)
    used = [c for c in made.values() if said & {_plain(x) for x in c.lines}]
    if not used and it.calls and (last := chart_or_none(it.calls[-1]["name"], _json(it.calls[-1]["result"]))):
        used = [last]
    shown, told = {_plain(x) for c in used for x in c.covers}, {_plain(x) for c in used for x in c.lines}
    exact = {i for i, x in lines.items() if _plain(x) in shown}
    names = frozenset().union(*(c.words for c in used))
    parts, deep = [_Part()], [len(x) - len(x.lstrip()) for x in lines.values()]
    for (i, x), here, after in zip(lines.items(), deep, [*deep[1:], 0], strict=True):
        now, text, bullet = parts[-1], _plain(x).strip("*_ "), BULLET.match(x) is not None
        about = UNCOUNTED.search(text) is not None
        # A heading ends in a colon, or is a line that doesn't end like a sentence, or a bullet with others under it.
        opens = after > here if bullet else not text.rstrip("\"\u201d)").endswith((".", "!", "?"))
        if i not in exact and (text.endswith(":") or opens):
            # Under "Not counted:", a bullet that is a heading too, or an office's name alone, is still part of it.
            under = now.keep and (bullet or _only(text.strip("#*_ :"), names))
            parts.append(_Part(i, [], under or text not in told and not _only_a_title(x, used)))
            continue
        plain = text in told or _only_a_title(x, used)
        if not plain and ABOUT_THEM.match(text):                # "Those don't count." after the rows, or "They were thrown away."
            now.keep = True
        elif not plain and about and ABOVE.match(text):         # "The above don't count.", with other lines in between or not
            for p in reversed(parts):
                p.keep = True
                if p.lines:
                    break
        if bullet or i in exact and not (now.keep and now.lines):
            now.lines.append(i)
        elif i in exact:
            parts.append(_Part(None, [i]))
        else:
            # A sentence over the rows holds them when it's about what isn't counted, or is about them and more than a heading.
            down = not plain and LOOKS_DOWN.match(re.split(r"(?<=[.!?])\s+", text)[-1]) is not None
            parts.append(_Part(None, [], about and text not in told or down))
    folds: set[int] = set()
    for p in parts:
        fold = [i for i in p.lines if i in exact and not p.keep]
        folds |= {*fold, *([p.title] if p.title is not None and fold and fold == p.lines else [])}
    return (used, "\n".join(x for i, x in enumerate(every) if i not in folds), "\n".join(every[i] for i in sorted(folds)))


def _uncite(text: str, tools: list[str]) -> str:
    """Drop a citation like "(program_results)" the model added anyway: the box under the answer lists the tools."""
    for nm in tools:
        text = re.sub(rf'\s*["\u201c]?\(`?{re.escape(nm)}`?(?:,\s*`?\w+`?)*\)["\u201d]?', "", text)
    return text


def _short_day(day: str) -> str:
    try:
        d = date.fromisoformat(day[:10])
    except ValueError:
        return day
    return f"{d.strftime('%b')} {d.day}"


def _md(text: str, tools: list[str] | None = None, n: int | None = None, pages: Iterable[str] = (),
        tracker: str = "") -> str:
    """Light markdown as safe HTML: paragraphs, bullet and numbered lists (see bullets.py), **bold**, `code`, tool names, and a
    mention of the Roster or Results tab as a link that switches to it, and "the tracker" as a link to it. The offices'
    account pages and the tracker, from the settings, are the only addresses that become links: a model's own never do."""
    pages = [*pages, *([tracker] if tracker else [])]
    names = sorted(set(tools or []), key=len, reverse=True)
    text = _uncite(text or "", names)

    def tab(m: re.Match[str]) -> str:
        to = f"/p/{n}/roster" if m.group(1) == "Roster" else f"/p/{n}/results"
        return f'<a data-tab={m.group(1).lower()} href="{to}">{m.group(0)}</a>'

    known = "|".join(re.escape(_e(u)) for u in sorted(set(pages), key=len, reverse=True))

    def out_link(m: re.Match[str]) -> str:
        url = m.group(2) or m.group(3) or m.group(4)
        return page_link(html.unescape(url), html.unescape(m.group(1) or url).rstrip("\u2197\ufe0e "))

    def inline(s: str) -> str:
        s = _e(s)
        if known:
            s = re.sub(rf"\[([^\]\[]+)\]\(({known})\)|&lt;({known})&gt;|(?<![\"\w/])({known})(?![\w/-])", out_link, s)
        if n is not None:
            s = re.sub(r"\b(Roster|Results) tab\b", tab, s)
        if tracker:
            s = re.sub(r"\b([Tt]he (?:precinct )?)tracker\b(?![^<]*</a>)", lambda m: m.group(1) + page_link(tracker, "tracker"), s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"`([^`]+)`", r"<code class=tool>\1</code>", s)
        for nm in names:              # a tag is matched whole and left alone: a link's address can have a tool's name in it
            s = re.sub(rf"<[^>]*>|(?<![\w>]){re.escape(nm)}(?![\w<])",
                       lambda m: m.group(0) if m.group(0)[0] == "<" else f"<code class=tool>{m.group(0)}</code>", s)
        return s

    out, lst = [], None
    for line in (text or "").splitlines():
        t = line.strip()
        m = re.match(r"^(?:[-*+]|\d+[.)])\s+(.*)", t)
        if m:
            tag = "ol" if t[0].isdigit() else "ul"
            if lst != tag:
                if lst:
                    out.append(f"</{lst}>")
                out.append(f"<{tag}>")
                lst = tag
            out.append(f"<li>{inline(m.group(1))}</li>")
            continue
        if lst:
            out.append(f"</{lst}>")
            lst = None
        if not t:
            continue
        h = re.match(r"^#{1,6}\s+(.*)", t)
        if h:
            out.append(f"<p><b>{inline(h.group(1))}</b></p>")
            continue
        for block in bullets(t):        # a line that runs through names and numbers is a list, whoever wrote it
            out.append(f"<p>{inline(block)}</p>" if isinstance(block, str)
                       else f"<ul>{''.join(f'<li>{inline(x)}</li>' for x in block)}</ul>")
    if lst:
        out.append(f"</{lst}>")
    return "".join(out) or "<p class=muted>(no answer)</p>"


# -- the stand in when there's no model key -------------------------------------


class ScriptedChat:
    """Answers the starter questions and simple add and merge requests through the same tools, by keywords.
    Only used when the server has no model key."""

    name = "scripted"
    ADD = re.compile(r"\badd (.+?)(?: to (?:(?:the|our|my) roster|(\w+)))?[.!?]?$", re.IGNORECASE)

    def __init__(self, store: Store, programs: list[Program]) -> None:
        self.store = store
        self.offices = [o for p in programs for o in p.offices]

    def _uid(self, word: str) -> int | None:
        word = word.lower().strip()
        for r in self.store.rows("SELECT van_user_id, first_name, last_name FROM van_users ORDER BY van_user_id"):
            first = re.sub(r"^[A-Za-z0-9]{2,10}_", "", r["first_name"] or "").lower()
            if first == word:
                return r["van_user_id"]
        return None

    def _plan(self, q: str, program: str, messages: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
        t = q.lower()
        now = date.fromisoformat(today(self.store))
        if re.match(r"^(yes|yeah|yep|sure|ok|okay|please|do it|pick (them|those))\b", t.strip()):
            states = [_json(m["content"]).get("roster_not_set_up") for m in reversed(messages) if m["role"] == "tool"]
            offer = next((x["standard_setup"] for x in states if isinstance(x, dict)), None)
            if offer:
                return [(WRITE_TOOL, {"program": program, "action": "rule", "prefix": offer["prefix"],
                                      "reason": "the program prefix", "dry_run": True})]
        if (m := re.search(r"doors did ([a-z]+(?: [a-z]+)?) knock", t)) and self._uid(m.group(1).split()[0]):
            return [("program_results", {"start_date": (now - timedelta(days=1)).isoformat(), "program": program,
                                         "person": m.group(1)})]
        if "saying at the doors" in t:
            return [("survey_results", {"start_date": (now - timedelta(days=20)).isoformat(), "end_date": now.isoformat(),
                                       "program": program})]
        if "yesterday" in t or "how did" in t:
            office = next((o for o in self.offices if o.lower() in t), None)
            return [("program_results", {"start_date": (now - timedelta(days=1)).isoformat(), "program": program,
                                         "office": office})]
        if "pace" in t:
            return [("canvasser_pace", {"start_date": (now - timedelta(days=4)).isoformat(), "end_date": now.isoformat(),
                                        "program": program})]
        if "isn't on our roster" in t or "not on our roster" in t or "new account" in t:
            return [("find_accounts", {"program": program, "not_on_roster": True, "limit": 8})]
        if "walking with us" in t:
            return [("accounts_to_review", {"program": program})]
        m = re.search(r"merge (\w+) into (\w+)", t)
        if m:
            a, b = self._uid(m.group(1)), self._uid(m.group(2))
            if a and b:
                return [(WRITE_TOOL, {"program": program, "action": "merge", "van_user_ids": [a],
                                      "into_van_user_id": b, "reason": q, "dry_run": True})]
        if m := self.ADD.search(q):
            return [("find_accounts", {"program": program, "name": m.group(1)})]
        return []

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], answer_now: bool = False) -> dict[str, Any]:
        last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
        q = messages[last_user]["content"]
        program = re.search(r"works for (.+?);", messages[0]["content"]).group(1)
        results = [m for m in messages[last_user + 1:] if m["role"] == "tool"]
        if not results and re.search(r"\b(make|create|set up|get)\b.*\baccounts?\b", q, re.IGNORECASE):
            pages = dict(re.findall(r"^(.+): (https?://\S+)$", messages[0]["content"], re.MULTILINE))
            asked = {o: u for o, u in pages.items() if o.lower() in q.lower()} or pages
            words = ACCOUNT_WORDS if re.search(r"\b(where|how)\b", q, re.IGNORECASE) else \
                "I can't make it here. Accounts are made " + ACCOUNT_WORDS[0].lower() + ACCOUNT_WORDS[1:]
            text = words + "\n\n" + " ".join(f"[{o}]({u})" for o, u in asked.items())
            return {"content": text, "tool_calls": []}
        if not results:
            plan = self._plan(q, program, messages)
            if plan:
                return {"content": "", "tool_calls": [{"id": f"s{i}", "name": n, "arguments": a}
                                                      for i, (n, a) in enumerate(plan)]}
            return {"content": f"Without a model key, this {'demo' if self.store.demo_today else 'chat'} answers the suggested questions and \"add NAME\" or "
                               "\"merge NAME into NAME\" only.", "tool_calls": []}
        adding = self.ADD.search(q)
        if adding and len(results) == 1 and results[0]["name"] == "find_accounts":
            got = _json(results[0]["content"])
            new = [x for x in got.get("accounts") or [] if not x["counts"]]
            if len(got.get("accounts") or []) == 1 and new:
                return {"content": "", "tool_calls": [{"id": "add", "name": WRITE_TOOL, "arguments": {
                    "program": program, "action": "ours", "van_user_ids": [new[0]["van_user_id"]],
                    "office": (adding.group(2) or "").title() or None, "reason": q, "dry_run": True}}]}
            if got.get("not_found"):
                return {"content": f"Nobody called {adding.group(1)} turned up. You can look below.", "tool_calls": []}
            if len(got["accounts"]) == 1:
                x = got["accounts"][0]
                return {"content": f"{x['name']} is already on your roster, in {x['office']}.", "tool_calls": []}
            return {"content": "Which one?\n" + "\n".join(
                f"- {x['name']} (VAN user {x['van_user_id']}), {plural(x['doors'], 'door')}, {x['standing']}"
                for x in got["accounts"]), "tool_calls": []}
        name, data = results[-1]["name"], _json(results[-1]["content"])
        if "error" in data:
            return {"content": f"The tool said: {data['error']}", "tool_calls": []}
        if "roster_not_set_up" in data:
            s, offer = data["roster_not_set_up"], data["roster_not_set_up"]["standard_setup"]
            text = s["say_first"]
            if offer:
                text += f"\n\nYour accounts look like they use the prefix {offer['prefix']}. Want me to pick those?"
        elif stop := data.get("not_loaded") or data.get("can_not_say"):
            text = stop["say_first"] + (f" The reason: {stop['why'].rstrip('.')}." if stop.get("why") else "")
        elif name == "program_results":
            text = "\n\n".join([*([data["say_first"]] if data.get("say_first") else []), *data["answer_lines"]])
        elif name in ("canvasser_pace", "survey_results"):
            text = "\n".join(data["answer_lines"])
        elif name == "accounts_to_review":
            text = " ".join(data["answer_lines"])
        elif name == "find_accounts":
            items = data["accounts"]
            text = f"{data['found']} accounts knocked doors but aren't on the roster. The most doors:\n" + "\n".join(
                f"- {x['name']} (VAN user {x['van_user_id']}), {x['doors']} doors, {x['standing']}" for x in items
            ) + "\n\nNone of them count until you add them in the Roster tab."
        else:
            text = " ".join([*(data.get("would_change") or []), *(data.get("warnings") or [])]) + " Tap Confirm to save it, or Cancel."
        return {"content": text, "tool_calls": []}
