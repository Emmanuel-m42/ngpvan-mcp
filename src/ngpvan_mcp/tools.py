"""What each tool does, independent of MCP.

Every function takes a `Toolbox` (the local database, the programs and the
settings) and returns a plain dict. Tools read the database the puller
filled and the program's roster; none of them calls VAN or waits on
an export job.

Counts include only doors in the program's precincts by accounts on its roster: the ones made in the
system, and any a person added. Every count says so. An account made some
other way that plainly walks with the program's people is never counted on
its own; results name it and ask (`strays.py`).

Voter VAN IDs and coordinates never leave this module. Canvassers appear by
VAN user ID and by name as the privacy policy allows.
"""

from __future__ import annotations

import hmac
import json
import secrets
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from . import precincts as pc
from . import roster as r
from . import rules as rl
from .accounts import why_counted
from .config import Config
from .facts import Facts, plan_setup
from .privacy import display_name
from .programs import Program
from .names import Namer, plural, signed, strip_tag
from .roster import LEFT_OUT, NOT_COUNTED, RULE_SET, RULE_TEXT, Attributed, DecisionError
from .store import ANSWER_TABLES, CODES, SURVEY, Store
from .strays import tidy


class ToolInputError(ValueError):
    """The arguments can't be used; the message says how to fix them. `logged` is the same without anyone's name, for the
    audit log, when the message has one."""

    def __init__(self, message: str, logged: str | None = None) -> None:
        super().__init__(message)
        self.logged = logged or message


class WriteDisabledError(PermissionError):
    pass


@dataclass
class Toolbox:
    store: Store
    programs: list[Program]
    config: Config
    _confirm_secret: bytes = field(default_factory=lambda: secrets.token_bytes(32))

    def name(self, first: str | None, last: str | None) -> str | None:
        return display_name(first, last, self.config.names)

    def counter(self) -> r.Counter:
        # Built per call: decisions recorded since the last call must count.
        return r.Counter(self.store, self.programs)

    def facts(self, program: Program) -> Facts:
        return Facts(self.store, program, self.programs, self.name)


def _src(tool: str) -> dict[str, Any]:
    return {"tool": tool, "data": "local database loaded from VAN's Changed Entity Export and MiniVAN exports, "
            "with the program's roster and the decisions people made", "rule_set": RULE_SET}


def _day(value: str | None, field_name: str) -> str:
    if not value:
        raise ToolInputError(f"{field_name} is required, as YYYY-MM-DD")
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError:
        said = f"{field_name} must be a date in YYYY-MM-DD form"
        raise ToolInputError(f"{said}, not {value!r}", said) from None


def _range(start_date: str | None, end_date: str | None) -> tuple[str, str]:
    start = _day(start_date, "start_date")
    end = _day(end_date, "end_date") if end_date else start
    if end < start:
        raise ToolInputError("end_date is before start_date")
    return start, end


def _rate(contacts: int, doors: int) -> float | None:
    return round(contacts / doors, 3) if doors else None


def resolve(tb: Toolbox, program: str | None, office: str | None) -> tuple[Program, str | None]:
    """Find the program (by name or by one of its offices). With several programs and neither given,
    refuse rather than add programs together."""
    names = ", ".join(p.name for p in tb.programs)
    if office:
        match = [(p, o) for p in tb.programs for o in p.offices if o.lower() == office.strip().lower()]
        if not match:
            offices = "; ".join(f"{p.name}: {', '.join(p.offices)}" for p in tb.programs)
            raise ToolInputError(f"no office named {office!r}. Offices by program: {offices}", "no office with that name")
        p, o = match[0]
        if program and resolve(tb, program, None)[0].name != p.name:
            raise ToolInputError(f"{o} is an office of {p.name}, not {program}", "that office is another program's")
        return p, o
    if program:
        q = program.strip().lower()
        found = [p for p in tb.programs if p.name.lower() == q] or [p for p in tb.programs if q in p.name.lower()]
        if len(found) != 1:
            raise ToolInputError(f"no single program matches {program!r}; programs on this server: {names}",
                                 "no single program matches")
        return found[0], None
    if len(tb.programs) == 1:
        return tb.programs[0], None
    raise ToolInputError(f"this server tracks more than one program ({names}). Ask the person which program "
                         "they mean; never add programs together or report the whole committee as theirs.")


def _tally(rows: list[Attributed]) -> dict[str, Any]:
    doors = len(rows)
    contacts = sum(1 for a in rows if a.contact)
    return {"doors": doors, "contacts": contacts, "contact_rate": _rate(contacts, doors)}


def _person_name(tb: Toolbox, p: dict[str, Any] | None) -> str | None:
    return tb.name(p.get("first_name"), p.get("last_name")) if p else None


def _freshness(tb: Toolbox) -> dict[str, Any]:
    last = tb.store.one("SELECT window_to, finished_at FROM pulls WHERE status = 'ok' ORDER BY pull_id DESC LIMIT 1")
    failed = tb.store.one("SELECT finished_at, message FROM pulls WHERE status = 'failed' ORDER BY pull_id DESC LIMIT 1")
    latest = tb.store.one("SELECT max(date_canvassed) AS t FROM contacts")
    out = {"changes_loaded_through_utc": last["window_to"] if last else None,
           "latest_knock_in_data": latest["t"] if latest else None}
    if failed and (not last or (failed["finished_at"] or "") > (last["finished_at"] or "")):
        out["last_pull_failed"] = failed["message"]
    return out


def _review(tb: Toolbox, p: Program, attrs: list[Attributed] | None = None,
            office: str | None = None) -> dict[str, Any]:
    """What the roster covers: the line every count carries."""
    cov = r.coverage(tb.store, p, namer=tb.name)
    cov.pop("_unreviewed")
    if not _set_up(tb, p):   # no zeros to read as a result
        return {"roster_not_set_up": True, "accounts_seen_in_committee": cov["accounts_seen_in_committee"],
                "note": f"{p.name}'s roster isn't set up yet, so nothing counts; there is no count to give."}
    out = {k: v for k, v in cov.items()}
    n = cov["not_yet_reviewed"]
    if attrs is not None:
        waiting = Counter(a.row["canvassed_by"] for a in attrs if a.bucket == "unreviewed" and a.door)
        out["program_wide_doors_by_unreviewed_accounts_in_these_dates"] = sum(waiting.values())
        if waiting:
            fx = tb.facts(p)
            ask = [fx.stray(u) | {"doors_in_these_dates": k} for u, k in waiting.most_common() if u in fx.strays]
            ask = [x for x in ask if office in (None, x["probable_office"])]
            if ask:
                out["ask_about"] = ask[:5]
        out["program_wide_doors_by_maybe_accounts_in_these_dates"] = sum(1 for a in attrs if a.bucket == "maybe")
    out["note"] = (f"Counts include only accounts on {p.name}'s roster. "
                   + (f"{plural(n, 'account')} not on the account record {'walks' if n == 1 else 'walk'} with "
                      f"{p.name}'s people and {'is' if n == 1 else 'are'} not reviewed yet, so not counted; "
                      "accounts_to_review has the evidence." if n else "Nobody is waiting to be reviewed."))
    return out


def _precincts(tb: Toolbox, p: Program, attrs: list[Attributed], office: str | None) -> dict[str, Any]:
    """The block that says where the counted doors were, for a program with a precinct tracker."""
    got = pc.summary(tb.store, p, attrs, office,
                     lambda x: _person_name(tb, x) or f"person {x.get('person_id')}")
    return {"precincts": got} if got else {}


def _span(start: str, end: str) -> str:
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if a == b:
        return f" on {pc.day_words(start)}"
    return f", {pc.day_words(start)} to {b.day if (a.year, a.month) == (b.year, b.month) else pc.day_words(end)}"


def _goal(tb: Toolbox, p: Program, office: str | None, counted: list[Attributed], start: str, end: str) -> dict[str, Any]:
    """The door goal for these dates and the doors to hold it against: only those of an office on a day that has a goal, so
    three weeks of doors are never compared to two weeks of goals. Empty when no goal is set."""
    goals = {(g["office"], g["date"]): g["doors"] for g in tb.store.rows(
        "SELECT office, date, doors FROM goals WHERE program = ? AND date BETWEEN ? AND ?", p.name, start, end)
        if g["office"] in ([office] if office else p.offices)}
    total = sum(goals.values())
    if not total:
        return {}
    doors = sum((a.office, a.row["canvass_date"]) in goals for a in counted)
    days = sorted({d for _, d in goals})
    left_out = {a.row["canvass_date"] for a in counted if (a.office, a.row["canvass_date"]) not in goals}
    spans = [[days[0], days[0]]]                # a day nobody knocked, a Sunday say, doesn't split them
    for d in days[1:]:
        if any(spans[-1][1] < x < d for x in left_out):
            spans.append([d, d])
        spans[-1][1] = d
    out = {"door_goal": total, "doors_on_days_with_a_goal": doors, "share_of_goal": round(doors / total, 3),
           "goal_days": {"from": days[0], "to": days[-1]}, "covers_every_counted_door": doors == len(counted)}
    if len(spans) > 1:
        out["goal_days"]["only"] = [{"from": a, "to": b} for a, b in spans]
    if left_out & set(days):
        out["goal_days"]["not_every_office_each_day"] = True
    return out


def _answer_lines(p: Program, office: str | None, start: str, end: str, counted: list[Attributed],
                  review: dict[str, Any], where: dict[str, Any], goal: dict[str, Any], *,
                  training: int = 0) -> dict[str, Any]:
    """The answer to "how did we do", ready to say: the count, what needs a person, and doors left out that an
    organizer would look for, a short line each."""
    c, people = _tally(counted), len({a.person["person_id"] for a in counted})
    whole = bool(goal) and goal["covers_every_counted_door"]
    of = f" of a {goal['door_goal']:,} goal ({goal['share_of_goal']:.0%})" if whole else ""
    lines = [f"{office or p.name}{_span(start, end)}: " + (
        f"{plural(c['doors'], 'door')}{of}, {plural(c['contacts'], 'contact')} ({c['contact_rate']:.1%}), from "
        f"{plural(people, 'person', 'people')}." if counted else "no doors counted" + (f", against a goal of {goal['door_goal']:,}." if goal else "."))]
    if goal and not whole:
        g = goal["goal_days"]
        days = ", " + pc.and_([_span(x["from"], x["to"]).removeprefix(", ").removeprefix(" on ") for x in g["only"]]) \
            if "only" in g else _span(g["from"], g["to"])
        days += ", and not for every office each day" if "not_every_office_each_day" in g else ""
        lines.append(f"Goals are only set for part of that{days}: {goal['doors_on_days_with_a_goal']:,} of "
                     f"{plural(goal['door_goal'], 'door')} ({goal['share_of_goal']:.0%}).")
    needs = []
    n, here = review["not_yet_reviewed"], len(review.get("ask_about") or [])
    if office and here:
        needs.append(f"{plural(here, 'person', 'people')} walking with {office} {'isn' if here == 1 else 'aren'}'t reviewed yet")
    elif n:
        needs.append(f"{plural(n, 'account')}{f' across {p.name}' if office else ''} {'isn' if n == 1 else 'aren'}'t reviewed yet")
    if needs:
        lines.append(", and ".join(needs) + ".")
    if out := ((where.get("precincts") or {}).get(pc.OUT_BUCKET) or {}).get("doors"):
        by = f" by {office}'s people" if office else ""
        lines.insert(1, f"{plural(out, 'door')}{by} {'was' if out == 1 else 'were'} out of target precinct, so "
                        f"{'it doesn' if out == 1 else 'they don'}'t count.")
    if waiting := (where.get("precincts") or {}).get(pc.NOT_LOOKED_UP):
        lines.append(pc.waiting_words(waiting))
    if training:
        lines.append(f"{plural(training, 'door')} on a training list {'was' if training == 1 else 'were'} left out.")
    return {"answer_lines": lines}


def _why_counted(tb: Toolbox, p: Program, counted: list[Attributed], office: str | None) -> dict[str, Any]:
    """The block that says why these doors count, both halves: whose accounts were made on an office's page and who was
    added another way, then whose precincts the doors are in."""
    if not counted:
        return {}
    person = {a.row["canvassed_by"]: a.person for a in counted}
    got = why_counted(tb.store, tb.facts(p).roster, person, tb.name)
    for x in got["added_another_way"]:
        x["person"] = _person_name(tb, person[x["van_user_id"]]) or f"VAN user {x['van_user_id']}"
    if p.precincts:
        got["doors_in_precincts_of"] = office or "the program's offices"
        got["no_precinct_so_left_with_the_accounts_office"] = sum(a.placement == pc.UNPLACED for a in counted)
        if waiting := sum(a.placement == pc.NOT_LOOKED_UP for a in counted):
            got["precinct_not_looked_up_so_with_the_accounts_office_for_now"] = waiting
    return {"counted_because": got}


def _set_up(tb: Toolbox, p: Program) -> bool:
    """A roster exists when a person saved a rule or put any account on it as ours."""
    ros = r.Roster(tb.store, p)
    return ros.rule is not None or bool(ros.ours())


def standard_setup(tb: Toolbox, p: Program) -> dict[str, Any] | None:
    """The standard setup offered when there's no roster: the program prefix (the configured one, else the most
    common the account names start with) and the accounts it picks."""
    s = rl.standard(tb.store, p.committee_id,
                    rl.suggest(tb.store, p.committee_id, p.door_contact_types, p.matching.our_tags))
    if s is None:
        return None
    fx = tb.facts(p)
    return {"prefix": s["prefix"], "accounts_it_picks": len(s["accounts"]),
            "doors_so_far_by_those_accounts": sum(fx.f(u).doors for u in s["accounts"]),
            "in_words": f"accounts whose name starts with {s['prefix']}; anyone else, a person adds by hand"}


def _not_set_up(tb: Toolbox, p: Program, office: str | None, start: str, end: str, tool: str) -> dict[str, Any]:
    """What a results tool returns when nothing is picked yet: the state, and the standard setup, no count."""
    offer = standard_setup(tb, p)
    return {
        "program": p.name, "office": office, "dates": {"from": start, "to": end},
        "roster_not_set_up": {
            "say_first": f"{p.name}'s roster isn't set up yet, so nothing counts and there is no count to give.",
            "standard_setup": offer,
            "next_step": ("Say the roster isn't set up, then offer the standard setup in one line: 'Your accounts "
                          f"look like they use the prefix {offer['prefix']}. Want me to pick those?' If they say yes, "
                          f"call record_roster_decision with action=rule, prefix={offer['prefix']}, dry_run=true, so "
                          "they see the preview and tap Confirm. If you can't, they type the prefix in the Roster "
                          "tab." if offer else
                          "Say the roster isn't set up; the person types the program prefix in the Roster tab and "
                          "adds anyone else by hand."),
        },
        "freshness": _freshness(tb),
        "source": _src(tool),
    }


def _say_first(tb: Toolbox, p: Program, attrs: list[Attributed], review: dict[str, Any]) -> str | None:
    """A short line to lead with when unreviewed accounts did enough of these days' doors to change the picture
    (a fifth or more of the program's counted doors plus theirs)."""
    counted = sum(1 for a in attrs if a.counted)
    waiting = review.get("program_wide_doors_by_unreviewed_accounts_in_these_dates") or 0
    if waiting and waiting * 5 >= counted + waiting:
        return (f"Program wide, across all of {p.name}, {waiting} doors on these days are by accounts not reviewed yet that "
                f"walk with your people, next to {counted} counted program wide, so the count may be low until they're "
                "reviewed.")
    return None


def _sentence(program: Program, start: str, end: str, counted: list[Attributed],
              apart: dict[str, list[Attributed]], wide: dict[str, list[Attributed]],
              left: dict[str, list[Attributed]], committee_doors: int, office: str | None,
              review: dict[str, Any]) -> str:
    who = f"{program.name} {office}" if office else program.name
    when = start if start == end else f"{start} to {end}"
    text = (f"{who}, {when}: {len(counted)} doors counted, all by accounts on the roster"
            + (f" in {office or 'its offices'}{chr(39) + 's' if office else chr(39)} precincts" if program.precincts else "") +
            f" ({len({a.person['person_id'] for a in counted})} people).")
    shown = [f"{len(v)} {k.replace('_', ' ')}" for k, v in apart.items() if v]
    if shown:
        text += " Not counted: " + ", ".join(shown) + "."
    program_wide = [f"{len(v)} {k.replace('_', ' ')}" for k, v in wide.items() if v]
    if program_wide:
        text += (f" Also not counted, program wide and not {office}'s (these accounts have no office yet): "
                 + ", ".join(program_wide) + ".")
    out = [f"{len(v)} {k.replace('_', ' ')}" for k, v in left.items() if v]
    if out:
        text += " Left out: " + ", ".join(out) + "."
    text += (f" The whole committee (every program, vendor, volunteer and client login) knocked {committee_doors} "
             f"doors on the same days; that is context, not {program.name}'s count.")
    n = review["not_yet_reviewed"]
    if n:
        text += (f" {plural(n, 'account')} {'walks' if n == 1 else 'walk'} with {program.name}'s people and "
                 f"{'is' if n == 1 else 'are'} not yet reviewed, so "
                 f"{'it isn' if n == 1 else 'they aren'}'t counted.")
    return text


def _split(attrs: list[Attributed], office: str | None):
    """Counted, not counted and left out rows for a program or one office. In an office's view, accounts
    with no person on the roster (unreviewed, maybe, not ours, another program's) have no office, so
    their rows go to `wide`: program wide, never the office's."""
    # a door out of target precinct has no office; it's shown with the office of the account that knocked it
    in_office = (lambda a: (a.account_office if a.bucket == pc.OUT_BUCKET else a.office) == office) if office else (
        lambda a: True)
    counted = [a for a in attrs if a.counted and in_office(a)]
    apart = {k: [a for a in attrs if a.bucket == k and in_office(a) and (a.person is not None or not office)]
             for k in NOT_COUNTED}
    wide = {k: [a for a in attrs if a.bucket == k and a.person is None] for k in NOT_COUNTED} if office else {}
    left = {k: [a for a in attrs if a.bucket == k and in_office(a)] for k in LEFT_OUT}
    committee = [a for a in attrs if a.door and a.bucket not in ("deleted", "retracted")]
    return counted, apart, wide, left, committee


def _wide_note(program: Program, office: str) -> str:
    return (f"These accounts have no office yet, so these doors are program wide, across all of {program.name}, "
            f"not {office}'s. Don't report them as {office}'s doors.")


# -- status -------------------------------------------------------------


def _loaded(tb: Toolbox, resource: str) -> dict[str, Any]:
    """Whether survey answers or codes are in this database, through when, and why not if they aren't."""
    pull, (table, _) = tb.store.answer_pull(resource), ANSWER_TABLES[resource]
    if not pull["ok"]:
        return {"loaded": False, "why": not_loaded_why(tb, resource)}
    n = tb.store.one(f"SELECT count(*) AS n FROM {table}")
    return {"loaded": True, "rows": n["n"] if n else 0, "changes_loaded_through_utc": pull["ok"]["window_to"]} | (
        {"names": pull["ok"]["message"]} if pull["ok"]["message"] else {}) | (
        {"last_pull_failed": pull["failed"]["message"]} if pull["failed"]
        and (pull["failed"]["finished_at"] or "") > (pull["ok"]["finished_at"] or "") else {})


def not_loaded_why(tb: Toolbox, resource: str) -> str:
    pull = tb.store.answer_pull(resource)
    return ("this database was made before they could be loaded" if not pull["made"] else
            "the settings say not to load them" if not tb.config.pull.loads(resource) else
            f"the last try failed: {pull['failed']['message']}" if pull["failed"] else "no pull has loaded them yet")


async def data_status(tb: Toolbox) -> dict[str, Any]:
    committees = tb.store.lookup("committee")
    pulls = tb.store.rows("SELECT pull_id, window_from, window_to, status, rows, deletions, files_expire, finished_at "
                          "FROM pulls ORDER BY pull_id DESC LIMIT 5")
    span = tb.store.one("SELECT min(canvass_date) AS first, max(canvass_date) AS last, count(*) AS n FROM contacts")
    modes = tb.store.lookup("database_mode")
    key_committees = set(committees)
    off = [p.name for p in tb.programs if key_committees and p.committee_id not in key_committees]
    key = {"committee": {str(k): v for k, v in committees.items()},
           "database_mode": {str(k): v for k, v in modes.items()},
           "note": "Only rows whose CommitteeID is a program's own committee are counted; rows from any other "
                   "committee the key can see are left outside every count."}
    if off:
        key["warning"] = (f"{', '.join(off)} is set to a committee other than the key's; check the config. Its "
                          "counts will be empty or wrong until it matches.")
    return {
        "committee": {str(k): v for k, v in committees.items()},
        "api_key_context": key,
        "programs": [{"name": p.name, "offices": list(p.offices), "door_contact_types": list(p.door_contact_types),
                      "contacted_results": list(p.contacted_results),
                      "doors_per_canvasser_day": p.doors_per_canvasser_day,
                      "account_pages": p.account_pages or None,
                      "precinct_tracker": {o: list(x) for o, x in p.precincts.items()} or None,
                      **({"tracker_link": p.tracker_link} if p.tracker_link else {}),
                      "roster_review": _review(tb, p)} for p in tb.programs],
        "data": {"contact_history_rows": span["n"] if span else 0, "first_canvass_date": span["first"] if span else None,
                 "last_canvass_date": span["last"] if span else None} | _freshness(tb),
        "recent_pulls": pulls,
        "survey_answers_and_codes": {name: _loaded(tb, resource) for name, resource in (
            ("survey_answers", SURVEY), ("activist_codes", CODES))},
        "rule_set": RULE_SET,
        "rules": RULE_TEXT,
        "source": _src("data_status"),
    }


# -- counts -------------------------------------------------------------


async def program_results(tb: Toolbox, start_date: str, end_date: str | None = None, program: str | None = None,
                          office: str | None = None, group_by: str = "none", person: str | None = None) -> dict[str, Any]:
    if group_by == "canvasser":
        group_by = "person"
    if group_by not in ("none", "office", "person", "day"):
        raise ToolInputError("group_by must be none, office, person or day")
    p, office = resolve(tb, program, office)
    start, end = _range(start_date, end_date)
    if not _set_up(tb, p):
        return _not_set_up(tb, p, office, start, end, "program_results")
    if (person or "").strip():
        return _one_person(tb, p, person.strip(), start, end, group_by)
    attrs = tb.counter().classify(p.name, start, end)
    counted, apart, wide, left, committee = _split(attrs, office)
    review = _review(tb, p, attrs, office)
    where = _precincts(tb, p, attrs, office)
    goal = _goal(tb, p, office, counted, start, end)
    result: dict[str, Any] = {
        "program": p.name,
        "office": office,
        "dates": {"from": start, "to": end},
        **({"say_first": first} if (first := _say_first(tb, p, attrs, review)) else {}),
        **_answer_lines(p, office, start, end, counted, review, where, goal, training=sum(a.door for a in left["excluded_training_day"])),
        **({"goal": goal} if goal else {}),
        "counted": _tally(counted) | {"people": len({a.person["person_id"] for a in counted})},
        "not_counted": {k: len(v) for k, v in apart.items()},
        **({"not_counted_program_wide": {k: len(v) for k, v in wide.items()} | {"note": _wide_note(p, office)}}
           if office else {}),
        "left_out": {k: len(v) for k, v in left.items()},
        "committee_context": {"committee_doors_everyone": len(committee),
                              "note": f"Context only: every program, vendor, volunteer and client login in the "
                                      f"committee, not {p.name}'s work."},
        **_why_counted(tb, p, counted, office),
        **where,
        "roster_review": review,
        "how_counted": _sentence(p, start, end, counted, apart, wide, left, len(committee), office, review)
        + (f" {where['precincts']['in_words']}" if where else ""),
        "freshness": _freshness(tb),
        "source": _src("program_results"),
    }
    if group_by != "none":
        result["groups"] = _groups(tb, p, office, attrs if group_by == "person" else counted, group_by, start, end)
    return result


def _one_person(tb: Toolbox, p: Program, asked: str, start: str, end: str, group_by: str) -> dict[str, Any]:
    """One canvasser's doors, all their accounts together and whichever office got each. Everything in it is about them:
    the lines, why their doors count, the warnings for lists they knocked on, and the question about their account."""
    fx = tb.facts(p)
    ros = fx.roster
    words = " ".join(asked.lower().split())
    full = lambda x: f"{x['first_name'] or ''} {x['last_name'] or ''}".strip().lower()  # noqa: E731
    hits = [u for u in sorted(fx.seen | set(ros.rows)) if _matches(fx, u, asked)
            or ((x := ros.person(u)) and words in (full(x), fx.person_name(x).lower(), (x["first_name"] or "").lower()))]
    people = {x["person_id"]: x for u in hits if (x := ros.person(u))}
    if len(people) > 1 or (not people and len(hits) != 1):
        if not hits:
            raise ToolInputError(f"No account in the committee matches {asked!r}. find_accounts can look for part of the name",
                                 "no account in the committee matches")
        some = [f"{fx.who(u)} (VAN user {u})" for u in hits[:8]]
        raise ToolInputError(f"{asked!r} matches {len(hits)} accounts: {', '.join(some)}. Ask which one, or pass the VAN user ID",
                             f"matches {len(hits)} accounts")
    attrs = tb.counter().classify(p.name, start, end)
    if not people:              # an account nobody has put on the roster: nothing of theirs counts
        (uid,) = hits
        ask = [fx.stray(uid) | {"doors_in_these_dates": sum(a.door for a in attrs if a.row["canvassed_by"] == uid)}] \
            if uid in fx.strays else []
        return {"program": p.name, "person": fx.name(uid), "van_user_ids": [uid], "dates": {"from": start, "to": end},
                "answer_lines": [_standing_line(p, fx, uid)], "counted": _tally([]),
                "roster_review": {"ask_about": ask} if ask else {}, "freshness": _freshness(tb), "source": _src("program_results")}
    ((pid, who),) = people.items()
    uids, name = set(ros.accounts_of.get(pid, [])), _person_name(tb, who) or f"person {pid}"
    mine = [a for a in attrs if a.row["canvassed_by"] in uids]
    counted, apart, _, left, _ = _split(mine, None)
    by = Counter(a.office for a in counted)
    out = len(apart[pc.OUT_BUCKET])
    c = _tally(counted)
    lines = [f"{name}{_span(start, end)}: " + (f"{plural(c['doors'], 'door')}, {plural(c['contacts'], 'contact')} "
                                              f"({c['contact_rate']:.1%})." if counted else "no doors counted.")]
    if len(by) == 1:
        lines.append(f"{'It counts' if c['doors'] == 1 else 'They count'} for {next(iter(by))}.")
    elif by:
        lines.append(pc.and_([f"{k} {'counts' if k == 1 else 'count'} for {o}" for o, k in by.most_common()]) + ".")
    if counted and (target := p.doors_per_canvasser_day):
        worked = len({a.row["canvass_date"] for a in counted})
        lines.append(f"{p.name}'s goal is {target} doors a day for each canvasser." if start == end else
                     f"That's {_a_day(c['doors'], worked, target)} a day over {plural(worked, 'day')} worked. "
                     f"{p.name}'s goal is {target}.")
    if out:
        lines.append(f"{plural(out, 'door')} {'was' if out == 1 else 'were'} out of target precinct, so "
                     f"{'it doesn' if out == 1 else 'they don'}'t count.")
    if waiting := sum(a.placement == pc.NOT_LOOKED_UP for a in counted):
        lines.append(pc.waiting_words(waiting))
    if k := sum(a.door for a in left["excluded_training_day"]):
        lines.append(f"{plural(k, 'door')} on a training list {'was' if k == 1 else 'were'} left out.")
    where = pc.summary(tb.store, p, attrs, None, lambda x: _person_name(tb, x) or f"person {x.get('person_id')}", uids=uids)
    review = {k: v for k, v in _review(tb, p).items() if k != "ask_about"}
    why = _why_counted(tb, p, counted, None)
    if why and p.precincts:
        why["counted_because"]["doors_in_precincts_of"] = [o for o in p.offices if any(
            a.office == o and a.placement not in (pc.UNPLACED, pc.NOT_LOOKED_UP) for a in counted)]
    result = {"program": p.name, "person": name, "van_user_ids": sorted(uids), "office_of_their_account": who["office"],
              "dates": {"from": start, "to": end}, "answer_lines": lines,
              "counted": c | {"for_office": dict(by.most_common())},
              "not_counted": {k: len(v) for k, v in apart.items() if v}, "left_out": {k: len(v) for k, v in left.items() if v},
              **why, **({"precincts": where} if where else {}), "roster_review": review,
              "note": f"Everything here is {name}'s alone, whichever office got the doors. The rest of the program isn't in it.",
              "freshness": _freshness(tb), "source": _src("program_results")}
    if group_by in ("office", "day"):
        result["groups"] = _groups(tb, p, None, counted, group_by, start, end)
    return result


def _groups(tb: Toolbox, p: Program, office: str | None, counted: list[Attributed], group_by: str, start: str,
            end: str) -> list[dict[str, Any]]:
    buckets: dict[Any, list[Attributed]] = defaultdict(list)
    if group_by == "office":
        for o in ([office] if office else p.offices):
            buckets[o] = []
        for a in counted:
            buckets[a.office].append(a)
        return [{"office": k} | _tally(v) for k, v in buckets.items()]
    if group_by == "day":
        d = date.fromisoformat(start)
        while d.isoformat() <= end:
            buckets[d.isoformat()] = []
            d += timedelta(days=1)
        for a in counted:
            buckets[a.row["canvass_date"]].append(a)
        return [{"date": k} | _tally(v) for k, v in sorted(buckets.items())]
    return _by_person(tb, p, office, counted)


def _by_person(tb: Toolbox, p: Program, office: str | None, attrs: list[Attributed]) -> list[dict[str, Any]]:
    """Every canvasser on the roster (all of a person's accounts together), including people with no knocks. A person
    has credit for every door that counts, whichever office's precincts it was in, with `counted_for_another_office`
    saying how many, and their doors out of target precinct beside it. An office's list also has the people of other
    offices who knocked in its precincts, with only those doors."""
    ros = r.Roster(tb.store, p)
    rows: dict[int, list[Attributed]] = defaultdict(list)
    off: Counter = Counter()
    for a in attrs:
        if a.counted:
            rows[a.person["person_id"]].append(a)
        elif a.bucket == pc.OUT_BUCKET:
            off[a.person["person_id"]] += 1
    out = []
    for pid, person in ros.people.items():
        if person["role"] != "canvasser" and pid not in rows and not off[pid]:
            continue
        if office and person["office"] != office:
            continue
        mine = rows.get(pid, [])
        out.append({"person": _person_name(tb, person), "person_id": pid, "office": person["office"],
                    "van_user_ids": sorted(ros.accounts_of.get(pid, [])),
                    "days_worked": len({a.row["canvass_date"] for a in mine})} | _tally(mine)
                   | ({"counted_for_another_office": dict(away)} if (away := Counter(
                       a.office for a in mine if a.office != a.account_office)) else {})
                   | ({pc.OUT_BUCKET: off[pid]} if off[pid] else {}))
    for pid, mine in rows.items():        # people of other offices who knocked in this one's precincts
        here = [a for a in mine if office and a.office == office != a.account_office]
        if here:
            out.append({"person": _person_name(tb, ros.people[pid]), "person_id": pid,
                        "knocked_here_from": here[0].account_office} | _tally(here))
    return sorted(out, key=lambda g: (-g["doors"], str(g["person"])))


async def goal_progress(tb: Toolbox, start_date: str, end_date: str | None = None, program: str | None = None,
                        office: str | None = None) -> dict[str, Any]:
    p, office = resolve(tb, program, office)
    start, end = _range(start_date, end_date)
    if not _set_up(tb, p):
        return _not_set_up(tb, p, office, start, end, "goal_progress")
    attrs = tb.counter().classify(p.name, start, end)
    counted, apart, _, left, _ = _split(attrs, office)
    goals = tb.store.rows("SELECT office, date, doors FROM goals WHERE program = ? AND date BETWEEN ? AND ?",
                          p.name, start, end)
    goal_of = {(g["office"], g["date"]): g["doors"] for g in goals}
    done: Counter = Counter((a.office, a.row["canvass_date"]) for a in counted)
    contacts: Counter = Counter((a.office, a.row["canvass_date"]) for a in counted if a.contact)
    offices = [office] if office else list(p.offices)
    days = sorted({d for _, d in goal_of} | {d for _, d in done})
    rows = []
    for o in offices:
        for d in days:
            g = goal_of.get((o, d))
            n = done.get((o, d), 0)
            if g is None and not n:
                continue
            rows.append({"office": o, "date": d, "doors": n, "contacts": contacts.get((o, d), 0),
                         "contact_rate": _rate(contacts.get((o, d), 0), n), "door_goal": g,
                         "share_of_goal": round(n / g, 3) if g else None})
    totals = []
    for o in offices:
        mine = [x for x in rows if x["office"] == o]
        g = sum(x["door_goal"] or 0 for x in mine)
        on = sum(x["doors"] for x in mine if x["door_goal"])
        totals.append({"office": o, "doors": sum(x["doors"] for x in mine), "door_goal": g or None,
                       "doors_on_days_with_a_goal": on if g else None, "share_of_goal": round(on / g, 3) if g else None})
    review = _review(tb, p, attrs, office)
    first = _say_first(tb, p, attrs, review)
    where = _precincts(tb, p, attrs, office)
    goal = _goal(tb, p, office, counted, start, end)
    return {"program": p.name, "office": office, "dates": {"from": start, "to": end},
            **({"say_first": first} if first else {}),
            **_answer_lines(p, office, start, end, counted, review, where, goal, training=sum(a.door for a in left["excluded_training_day"])), "by_office_and_day": rows,
            "totals": totals, **_why_counted(tb, p, counted, office), **where, "roster_review": review,
            "note": "Doors are those knocked by accounts on the roster in each office's precincts (program_results shows what "
                    "wasn't counted). Goals come from the program's goal file.",
            "freshness": _freshness(tb), "source": _src("goal_progress")}


def _a_day(doors: int, days: int, target: int) -> str:
    """Doors a day in round numbers, with a decimal only when rounding would hide which side of the goal it's on."""
    x = doors / days
    return f"{x:.0f}" if (round(x) < target) == (x < target) else f"{int(x * 10) / 10}"


def _pace_lines(p: Program, start: str, end: str, rows: list[dict[str, Any]], none: list[dict[str, Any]],
                target: int, show: int = 8) -> list[str]:
    """Who is under the goal, with what makes that mean something: what the goal is and whose, and how everyone else did."""
    behind, rest = [x for x in rows if x["behind_pace"]], [x for x in rows if not x["behind_pace"]]
    when = _span(start, end).lstrip(", ")
    when = when[0].upper() + when[1:]
    name = lambda x: x["person"] or f"person {x['person_id']}"  # noqa: E731
    lines = [f"{p.name}'s goal is {target} doors a day for each canvasser. {when}, " + (
        "nobody has doors counted." if not rows else
        f"{len(behind) or 'none'} of the {plural(len(rows), 'person', 'people')} who knocked "
        f"{'was' if len(behind) == 1 else 'were'} under it{':' if behind else '.'}")]
    for x in behind[:show]:
        out = x.get(pc.OUT_BUCKET)
        lines.append(f"- {name(x)}, {x['office']}: {_a_day(x['doors'], x['days_worked'], target)} a day "
                     f"({plural(x['doors'], 'door')} in {plural(x['days_worked'], 'day')}"
                     + (f", not counting {out} out of target precinct" if out else "") + ")")
    if len(behind) > show:
        lines.append(f"- and {len(behind) - show} more")
    if rest:
        avg = _a_day(sum(x["doors"] for x in rest), sum(x["days_worked"] for x in rest), target)
        who = "Everyone together" if not behind else "The other person" if len(rest) == 1 else f"The other {len(rest)}"
        lines.append(f"{who} averaged {avg} a day.")
    if idle := [f"{name(x)}, {x['office']}" for x in none if x["van_user_ids"]]:
        lines.append(f"No doors counted for {pc.and_(idle[:show])}" + (f", and {len(idle) - show} more" if len(idle) > show else "") + ".")
    return lines


async def canvasser_pace(tb: Toolbox, start_date: str, end_date: str | None = None, program: str | None = None,
                         office: str | None = None) -> dict[str, Any]:
    p, office = resolve(tb, program, office)
    start, end = _range(start_date, end_date)
    if not p.doors_per_canvasser_day:
        raise ToolInputError(f"{p.name} has no doors_per_canvasser_day set, so there is no pace to compare against")
    if not _set_up(tb, p):
        return _not_set_up(tb, p, office, start, end, "canvasser_pace")
    attrs = tb.counter().classify(p.name, start, end)
    target = p.doors_per_canvasser_day
    rows, none = [], []
    for g in _by_person(tb, p, office, attrs):
        if "knocked_here_from" in g:      # their pace is with their own office
            continue
        if not g["doors"]:
            none.append({k: g[k] for k in ("person", "person_id", "office", "van_user_ids", pc.OUT_BUCKET) if k in g})
            continue
        per_day = round(g["doors"] / g["days_worked"], 1)
        rows.append({k: g[k] for k in ("person", "person_id", "office", "van_user_ids", "doors", "days_worked", pc.OUT_BUCKET)
                     if k in g}
                    | {"doors_per_day_worked": per_day, "behind_pace": per_day < target})
    rows.sort(key=lambda x: x["doors_per_day_worked"])
    return {"program": p.name, "office": office, "dates": {"from": start, "to": end},
            "answer_lines": _pace_lines(p, start, end, rows, none, target),
            "pace_target_doors_per_day_worked": target,
            "behind_pace": [x for x in rows if x["behind_pace"]],
            "on_pace": [x for x in rows if not x["behind_pace"]],
            "roster_people_with_no_knocks": none,
            "roster_review": _review(tb, p, attrs, office),
            "note": "The target is the program's own setting. answer_lines answer who is behind; for anything else, such as who "
                    "did best, use the lists, and say the target beside the numbers. Pace is a person's counted doors (all their accounts together, in any office's precincts) divided by days "
                    "with at least one counted door. Doors out of target precinct don't count; each person's number is beside "
                    "them. Accounts not on the roster aren't here.",
            "freshness": _freshness(tb), "source": _src("canvasser_pace")}


# -- the roster and its accounts -----------------------------------------------


async def roster(tb: Toolbox, program: str | None = None, office: str | None = None) -> dict[str, Any]:
    p, office = resolve(tb, program, office)
    fx = tb.facts(p)
    people = []
    for pid, person in fx.roster.people.items():
        if office and person["office"] != office:
            continue
        people.append({"person": _person_name(tb, person), "person_id": pid, "office": person["office"],
                       "role": person["role"],
                       "accounts": [fx.summary(u) for u in sorted(fx.roster.accounts_of.get(pid, []))]})
    return {"program": p.name, "office": office, "people": people, "roster_review": _review(tb, p),
            "note": "The roster is the program's record of accounts its organizers made, plus any a person added. Only these count, for the office whose "
                    "precinct each door is in. A "
                    "person can have two accounts (a replacement after a lost password).",
            "source": _src("roster")}


def _matches(fx: Facts, uid: int, query: str) -> bool:
    """A search matches the name as the privacy policy shows it, the account's exact VAN name (with or without a
    prefix like NSF_), or its ID, so a search never tells the model more of a name than the person typed."""
    q = " ".join(query.lower().split())
    raw = " ".join(fx.raw(uid).lower().split())
    return q in fx.name(uid).lower() or q in (raw, strip_tag(raw, fx.p.matching.our_tags), str(uid))


async def accounts_to_review(tb: Toolbox, program: str | None = None, office: str | None = None,
                             limit: int = 5) -> dict[str, Any]:
    """The accounts that aren't on the account record but walk with the program's people, most doors first, each with
    what was seen and the office that makes likely. For a person to answer; this never changes the roster."""
    p, office = resolve(tb, program, office)
    limit = max(1, min(int(limit), 10))
    if not _set_up(tb, p):   # with no roster there is nobody to walk with; the setup comes first
        return {"program": p.name, "office": office, "waiting": 0, "accounts": [], "roster_not_set_up": True,
                "note": f"{p.name}'s roster isn't set up yet; set it up first (results tools offer the standard "
                        "setup).", "source": _src("accounts_to_review")}
    fx = tb.facts(p)
    rows = [x for x in (fx.stray(u) for u in fx.strays) if office in (None, x["probable_office"])]
    who = [x["name"] for x in rows]
    names = ", ".join(who[:-1]) + f" and {who[-1]}" if 1 < len(who) <= 3 else who[0] if len(who) == 1 else ""
    line = (f"{plural(len(rows), 'person', 'people')} {'walks' if len(rows) == 1 else 'walk'} with "
            f"{office or p.name}'s people on {'an account' if len(rows) == 1 else 'accounts'} not on the roster{': ' + names.rstrip('.') if names else ''}. "
            f"Their doors don't count yet." if rows else f"Nobody walking with {office or p.name}'s people is waiting to be reviewed.")
    return {"program": p.name, "office": office, "answer_lines": [line], "waiting": len(rows), "accounts": rows[:limit],
            "note": "These don't count until a person says they're ours. Give the why sentence and the ask. The office "
                    "is only probable: say it as office_in_words does, never as a fact. In the review page's chat each "
                    "shows as a card with Yes, ours and Not ours; a tap shows a preview and nothing is saved until "
                    "Confirm. Everyone else in the committee is somebody else's and isn't asked about.",
            "source": _src("accounts_to_review")}


def _standing_line(p: Program, fx: Facts, uid: int) -> str:
    """Whether one account's doors count, in a sentence."""
    name, doors = tidy(fx.name(uid)).rstrip("."), plural(fx.f(uid).doors, "door")
    person = fx.roster.person(uid)
    if person:
        out = fx.f(uid).out_of_target
        return (f"{name}'s account is on the roster, {person['office'] or 'with no office yet'}: {doors} so far"
                + (f", {out:,} of them out of target precinct, so not counted." if out else "."))
    if uid in fx.elsewhere and fx.roster.status(uid) is None:
        return f"{name}'s account is on {fx.elsewhere[uid]}'s roster, so its {doors} don't count for {p.name}."
    return f"{name}'s account isn't on the roster, so its {doors} don't count."


async def find_accounts(tb: Toolbox, name: str | None = None, program: str | None = None,
                        not_on_roster: bool = False, limit: int = 12) -> dict[str, Any]:
    """Accounts in the committee by name or VAN user ID, or the accounts not on the roster, each with where it
    stands. Facts only: nothing here guesses whose an account is."""
    p, _ = resolve(tb, program, None)
    if not (name or "").strip() and not not_on_roster:
        raise ToolInputError("give a name or VAN user ID to look for, or not_on_roster=true")
    limit = max(1, min(int(limit), 40))
    fx = tb.facts(p)
    ours = fx.roster.ours()
    uids = sorted(fx.seen | set(fx.roster.rows))
    if (name or "").strip():
        uids = [u for u in uids if _matches(fx, u, name)]
    if not_on_roster:
        uids = [u for u in uids if u not in ours and fx.f(u).doors]
    uids.sort(key=lambda u: (-fx.f(u).doors, u))
    accounts = []
    for u in uids[:limit]:
        x = fx.f(u)
        makers = Counter(fx.exports[e]["created_by"] for e in x.exports
                         if e in fx.exports and fx.exports[e]["created_by"] is not None)
        accounts.append(fx.summary(u) | {"counts": u in ours, "standing": fx.status_words(u),
                                         "lists_made_by": [fx.who(m) for m, _ in makers.most_common(3)]}
                        | ({"office": (fx.roster.person(u) or {}).get("office")} if u in ours else {}))
    asked = [fx.stray(u) for u in uids[:3] if u in fx.strays] if (name or "").strip() else []
    lines = {"answer_lines": [_standing_line(p, fx, uids[0])]} if len(uids) == 1 and not not_on_roster else {}
    missing = {} if uids or not (name or "").strip() else {"not_found": (
        f"No account in the committee matches {name.strip()!r} as typed. Say so, never guess who was meant, and offer "
        "\"Can't find someone?\" in the Roster tab, which finds an account by any part of its name. If they don't have an "
        "account yet, it's made on their office's account page.")}
    return {"program": p.name, "looked_for": name, "not_on_roster": not_on_roster, "found": len(uids), **lines, **missing, **({"ask_about": asked} if asked else {}),
            "accounts": accounts, "roster_review": _review(tb, p),
            "note": "An account counts only when it is on the roster (counts: true). Most of a shared committee is "
                    "somebody else's; accounts_to_review has the few that walk with this program's people. Asked to add someone to an "
                    "office: with one match not on the roster, preview record_roster_decision with action=ours, its VAN "
                    "user ID and the office; with several, ask which one, giving doors, last day and standing; one "
                    "already on the roster needs nothing, so say its office. If decisions are off, the person adds them in the Roster tab.",
            "source": _src("find_accounts")}


async def account_card(tb: Toolbox, van_user_id: int, program: str | None = None) -> dict[str, Any]:
    p, _ = resolve(tb, program, None)
    fx = tb.facts(p)
    uid = int(van_user_id)
    if uid not in fx.seen and uid not in fx.roster.rows:
        raise ToolInputError(f"VAN user {uid} isn't in this committee's data")
    history = [{"decision_id": d["decision_id"], "action": d["action"], "by": signed(d["reviewer"], tb.name) or "not shown", "on": d["decided_at"][:10],
                "undone": d["undone_by"] is not None}
               for d in r.decisions_of(tb.store, p.name)
               if uid in json.loads(d["accounts"] or "[]")]
    return {"program": p.name} | fx.card(uid) | {"decisions": history, "source": _src("account_card")}


# -- the one write: a roster decision in the local database ---------------


def _plan_rule(tb: Toolbox, p: Program, prefix: str | None) -> dict[str, Any]:
    """Set up the roster by the program prefix: every account whose name starts with it, each its own person
    with a guessed office, and the prefix kept so new matches count right away, marked new."""
    if not (prefix or "").strip():
        raise ToolInputError("a rule needs the program prefix (standard_setup in a results tool has it)")
    try:
        return plan_setup(tb.store, p, tb.programs, {"prefix": prefix})
    except (DecisionError, rl.RuleError) as exc:
        raise ToolInputError(str(exc), "the rule can't be set as asked") from None


async def record_roster_decision(tb: Toolbox, program: str, action: str, reason: str, reviewer: str,
                                 van_user_ids: list[int] | None = None, office: str | None = None,
                                 role: str = "canvasser", into_van_user_id: int | None = None,
                                 person_id: int | None = None, effective_from: str | None = None,
                                 effective_to: str | None = None, decision_id: int | None = None,
                                 prefix: str | None = None,
                                 dry_run: bool = True, confirm_token: str | None = None) -> dict[str, Any]:
    if not tb.config.write_enabled("record_roster_decision"):
        # The tool isn't registered unless enabled; this is the second lock.
        raise WriteDisabledError("record_roster_decision is turned off in this server's config")
    if not (reason or "").strip() or not (reviewer or "").strip():
        raise ToolInputError("every decision needs a reviewer and a reason")
    p, _ = resolve(tb, program, None)
    if effective_from:
        effective_from = _day(effective_from, "effective_from")
    if effective_to:
        effective_to = _day(effective_to, "effective_to")
    # the sentences go back to a model, so names in them follow the setting; the page asks for its own with full names
    namer = None if tb.config.names == "full" else tb.name

    def planned(namer: Namer | None) -> dict[str, Any]:
        return r.plan_decision(tb.store, p, action, van_user_ids, office=office, role=role,
                               into_van_user_id=into_van_user_id, person_id=person_id,
                               effective_from=effective_from, effective_to=effective_to, decision_id=decision_id,
                               namer=namer)

    with tb.store.lock:                       # what was checked is what gets saved, whoever else is saving
        return _decide(tb, p, action, prefix, office, planned, namer, reason, reviewer, dry_run, confirm_token)


def _decide(tb: Toolbox, p: Program, action: str, prefix: str | None, office: str | None,
            planned: Callable[[Namer | None], dict[str, Any]], namer: Namer | None, reason: str, reviewer: str,
            dry_run: bool, confirm_token: str | None) -> dict[str, Any]:
    """Plan a decision, then hand back its preview or, with the preview's token, save it."""
    try:
        if action == "rule":
            plan = _plan_rule(tb, p, prefix)
        elif action in ("account", "accounts"):
            raise ToolInputError("this server doesn't make accounts; organizers make them on their office's account page"
                                 + "".join(f". {o}: {u}" for o, u in p.account_pages.items() if office in (None, o)),
                                 "this server doesn't make accounts")
        else:
            plan = planned(namer)
    except DecisionError as exc:
        logged = "the decision can't be made as asked"
        if not office or office in p.offices:       # the message repeats one that isn't, and a name can be typed there
            try:
                planned(lambda first, last: None)
            except DecisionError as nameless:
                logged = str(nameless)
        raise ToolInputError(str(exc), logged) from None
    tok = r.token(tb._confirm_secret, plan, reason, reviewer)
    if dry_run:
        return {"dry_run": True, "would_change": plan["would_change"], "warnings": plan["warnings"],
                "confirm_token": tok,
                "next_step": "Stop here: tell the person what this would change (not the token) and ask if they want it. "
                             "What they asked for before seeing this isn't the yes. Only after they answer yes to it, call "
                             "again with dry_run=false and this confirm_token. This writes the local roster only, never VAN.",
                "source": _src("record_roster_decision")}
    if not confirm_token or not hmac.compare_digest(confirm_token.encode(), tok.encode()):
        raise ToolInputError("run with dry_run=true first and pass back its confirm_token for this exact decision")
    try:
        did = r.apply_decision(tb.store, plan, reason, reviewer, via="mcp")
    except DecisionError as exc:
        raise ToolInputError(str(exc), "the decision couldn't be saved as planned") from None
    except sqlite3.OperationalError as exc:
        if "readonly" not in str(exc):
            raise
        raise ToolInputError("this server's database is read only, so nothing was saved; don't try again") from None
    return {"dry_run": False, "applied": True, "decision_id": did, "changed": plan["would_change"],
            "source": _src("record_roster_decision")}
