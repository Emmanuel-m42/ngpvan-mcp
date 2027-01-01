"""The precinct decides which office gets a door, and doors out of target precinct are warned about.

A program can list which precincts are each office's (its tracker: a
spreadsheet saved as CSV files, `[programs.tracker_files]`, or a list in the
settings, `[programs.precincts]`). The account says a door is the program's; the
precinct the voter lives in then says where it counts:

- **in**: a precinct of the account's own office. It counts there.
- **other_office**: a precinct of another of the program's offices. It counts
  for that office, and the canvasser keeps credit. Ordinary work, never a flag.
- **out_of_target**: a precinct on no office's list. It doesn't count for the
  program or any office, and it is warned about.
- **unplaced**: VAN has no precinct for the voter. Never guessed: it stays with
  the account's office, counted, and is shown as not placed.
- **not_looked_up**: the voter's precinct hasn't been read from VAN yet, since a
  pull looks up only so many. It counts for the account's office for now and is
  said apart, because a later pull may move it or find it out of target.

A warning says what was seen and what to do, once per list per day: which list,
how much of it is in which precinct, and who walked it. It never says why,
because nothing here knows why. Add the precinct to the tracker and its doors
count from then on, past ones included: numbers are worked out fresh.

With no tracker, a door counts for the account's office.

Only the precinct is stored for a voter, and only totals leave here.
"""

from __future__ import annotations

from collections import Counter as Tally
from collections import defaultdict
from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING, Any

from .names import plural
from .programs import Program
from .rules import list_parts
from .store import Store

if TYPE_CHECKING:
    from .roster import Attributed

IN, OTHER, OUT, UNPLACED, NOT_LOOKED_UP = "in", "other_office", "out_of_target", "unplaced", "not_looked_up"
OUT_BUCKET = "out_of_target_precinct"


def placement(p: Program, precinct: str | None, office: str | None, looked_up: bool = True) -> str:
    if not looked_up:
        return NOT_LOOKED_UP
    if precinct is None:
        return UNPLACED
    where = p.office_of_precinct.get(precinct)
    return OUT if where is None else IN if where == office else OTHER


def waiting_words(k: int, what: str = "door") -> str:
    """About doors that count for the account's office only until their precinct is read."""
    return (f"{plural(k, what)} {'counts' if k == 1 else 'count'} for the account's office for now: the voter's precinct hasn't "
            "been looked up yet, so a later pull may change that.")


def day_words(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d:%b} {d.day}"


def and_(items: list[str], word: str = "and") -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} {items[-1]}" if items else ""


def list_words(name: str | None) -> str:
    """A list as an organizer would look for it: the number they see in VAN and its name, "list 35536745-88712 (Eastside
    turf 11)", or whichever of the two the export's name has. The export's own ID is a different number, so it is never
    shown as if it were this one."""
    number, rest = list_parts(name)
    if number:
        return f"list {number}" + (f" ({rest})" if rest else "")
    return f"list {rest}" if rest else "a list with no name"


def list_offices(store: Store, p: Program, day: str | None = None) -> dict[int, tuple[str, str | None]]:
    """Which office each MiniVAN list belongs to: the one whose precincts hold most of the doors knocked that day by
    the people it was sent to. A list's name says nothing here. Returns {export: (name, office or None)}. Only a guess
    for an import to offer; never used to count."""
    where = store.precincts()
    knocked: dict[tuple[int, str], Tally] = defaultdict(Tally)
    for r in store.rows("SELECT canvassed_by AS u, canvass_date AS d, van_id AS v FROM contacts WHERE committee_id = ? "
                        "AND deleted = 0 AND canvassed_by IS NOT NULL AND (? IS NULL OR canvass_date = ?)",
                        p.committee_id, day, day):
        pct = where.get(r["v"])
        if pct is not None:
            knocked[r["u"], r["d"]][p.office_of_precinct.get(pct)] += 1
    sent: dict[int, tuple[str, str, list[int]]] = {}
    for r in store.rows("SELECT e.export_id AS e, e.name AS n, substr(e.date_created, 1, 10) AS d, c.van_user_id AS u FROM "
                        "minivan_exports e JOIN minivan_canvassers c ON c.export_id = e.export_id "
                        "WHERE ? IS NULL OR substr(e.date_created, 1, 10) = ?", day, day):
        sent.setdefault(r["e"], (r["n"], r["d"], []))[2].append(r["u"])
    out: dict[int, tuple[str, str | None]] = {}
    for e, (name, d, uids) in sent.items():
        total: Tally = Tally()
        for u in uids:
            total.update(knocked.get((u, d), {}))
        top = total.most_common(1)
        out[e] = (name, top[0][0] if top and top[0][1] * 2 > sum(total.values()) else None)
    return out


# -- doors out of target precinct -------------------------------------------------


def warning_words(w: dict[str, Any]) -> str:
    """What was seen: how much of which list, in which precinct, then the day and who walked it. Never why."""
    k, people, lists = w["doors"], w["people"], w["lists"]
    are = "is" if k == 1 else "are"
    where = f"{'precinct' if len(w['precincts']) == 1 else 'precincts'} {and_(w['precincts'])}, out of target"
    by = people[0]["person"] if len(people) == 1 else and_([f"{x['person']} {x['doors']}" for x in people])
    if w["whole_list"]:
        seen = f"{'The only door' if k == 1 else f'All {k:,} doors'} on {lists[0]} {are} in {where}."
    elif w["list_id"] is not None:
        seen = f"{k:,} of {plural(w['of_doors_knocked_on_it'], 'door')} on {lists[0]} {are} in {where}."
    elif lists:                                            # one person sent several: it can't be laid to any one of them
        seen = f"On {and_(lists, 'or')}, {plural(k, 'door')} {are} in {where}."
        by += f", who was sent {'both' if len(lists) == 2 else f'all {len(lists)}'} lists"
    else:
        seen = f"{plural(k, 'door')} {are} in {where}."
    return f"{seen} {day_words(w['day'])}, walked by {by}. {'It doesn' if k == 1 else 'They don'}'t count."


def what_to_do(precincts: list[str]) -> str:
    return (f"Update the tracker to include {'this precinct' if len(precincts) == 1 else 'these precincts'}, or speak with the "
            "organizers to make sure only target precincts are knocked.")


def warnings(store: Store, attrs: list[Attributed], namer: Callable[[dict[str, Any]], str],
             office: str | None = None, uids: set[int] | None = None) -> list[dict[str, Any]]:
    """One warning a list a day, the newest first. A door is laid to a list only when its canvasser was sent just that
    one the same day; otherwise the warning is about the person's day and says how many lists they had. With an office,
    only the ones its own people knocked; with `uids`, only the ones those accounts knocked."""
    out = [a for a in attrs if a.bucket == OUT_BUCKET]
    if not out:
        return []
    names: dict[int, str | None] = {}
    sent: dict[tuple[int, str], list[int]] = defaultdict(list)
    for r in store.rows("SELECT e.export_id AS e, e.name AS n, substr(e.date_created, 1, 10) AS d, c.van_user_id AS u "
                        "FROM minivan_exports e JOIN minivan_canvassers c ON c.export_id = e.export_id ORDER BY 1"):
        names[r["e"]] = r["n"]
        sent[r["u"], r["d"]].append(r["e"])

    def key(a: Attributed) -> tuple[str, str, int]:
        u, d = a.row["canvassed_by"], a.row["canvass_date"]
        mine = sent.get((u, d), [])
        return (d, "list", mine[0]) if len(mine) == 1 else (d, "person", u)

    groups: dict[tuple[str, str, int], list[Attributed]] = defaultdict(list)
    for a in out:
        groups[key(a)].append(a)
    of: Tally = Tally(key(a) for a in attrs if a.counted or a.bucket == OUT_BUCKET)
    got = []
    for k, rows in groups.items():
        if office is not None and not any(a.account_office == office for a in rows):
            continue
        if uids is not None and not any(a.row["canvassed_by"] in uids for a in rows):
            continue
        day, kind, i = k
        by = Tally(a.row["canvassed_by"] for a in rows)
        person = {a.row["canvassed_by"]: a.person or {} for a in rows}
        lists = [i] if kind == "list" else sent.get((i, day), [])
        w = {"day": day, "list_id": i if kind == "list" else None, "lists": [list_words(names[e]) for e in lists],
             "doors": len(rows), "of_doors_knocked_on_it": of[k] if kind == "list" else None,
             "whole_list": kind == "list" and len(rows) == of[k],
             "people": [{"van_user_id": u, "person": namer(person[u]), "doors": n} for u, n in by.most_common()],
             "precincts": sorted({a.precinct for a in rows})}
        got.append(w | {"what": warning_words(w), "do": what_to_do(w["precincts"])})
    return sorted(got, key=lambda w: (w["day"], w["doors"]), reverse=True)


def summary(store: Store, p: Program, attrs: list[Attributed], office: str | None,
            namer: Callable[[dict[str, Any]], str], limit: int | None = 6,
            uids: set[int] | None = None) -> dict[str, Any] | None:
    """Where a program's, an office's or (`uids`, all their accounts) one person's doors were. None when the program has
    no tracker."""
    if not p.precincts:
        return None
    theirs = attrs if uids is None else [a for a in attrs if a.row["canvassed_by"] in uids]
    mine = [a for a in theirs if a.counted and (office is None or a.office == office)]
    off = [a for a in theirs if a.bucket == OUT_BUCKET and (office is None or a.account_office == office)]
    by: Tally = Tally()
    in_: dict[str, set[str]] = defaultdict(set)
    for a in off:
        who = namer(a.person) if a.person else "no name"
        by[who] += 1
        in_[who].add(a.precinct)
    warned = warnings(store, attrs, namer, office, uids)
    unplaced, waiting = (sum(a.placement == w for a in mine) for w in (UNPLACED, NOT_LOOKED_UP))
    out: dict[str, Any] = {
        OUT_BUCKET: {"doors": len(off), "by": [{"person": w, "doors": k, "precincts": sorted(in_[w])}
                                               for w, k in by.most_common(8)]},
        "warnings": warned[:limit],
        "unplaced": unplaced,
    }
    if waiting:
        out[NOT_LOOKED_UP] = waiting
    if limit and len(warned) > limit:
        out["more_warnings"] = len(warned) - limit
    if office is None:
        out["knocked_in_another_offices_precincts"] = sum(a.placement == OTHER for a in mine)
    else:
        out["this_offices_people_in_other_offices_precincts"] = dict(Tally(
            a.office for a in attrs if a.counted and a.account_office == office != a.office))
        out["knocked_here_by_people_of_other_offices"] = dict(Tally(
            a.account_office or "no office" for a in mine if a.account_office != office))
    whose = f"by {office}'s people " if office else ""
    words = [f"{plural(len(off), 'door') if off else 'No doors'} {whose}{'was' if len(off) == 1 else 'were'} out of target precinct"
             + (", so not counted" if off else "")]
    if unplaced:
        words.append(f"{plural(unplaced, 'counted door')} with no precinct in VAN, so not placed and left with the account's office")
    out["in_words"] = "; ".join(words) + "." + (f" {waiting_words(waiting)}" if waiting else "")
    out["note"] = ("A door counts for the office whose precinct it's in, whoever knocked it. Working in another office's precincts is "
                   "ordinary: never raise it as a problem, and say it only if asked. Doors out of target precinct are in no "
                   "count. For those, say what each warning says and what to do, and never guess why it happened.")
    return out
