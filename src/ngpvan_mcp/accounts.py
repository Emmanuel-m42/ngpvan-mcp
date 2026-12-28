"""The record of canvasser accounts: made on each office's account page, read here.

This server doesn't make accounts. An organizer makes a canvasser's account
on their office's page, wherever a program keeps it (`account_page` in the
settings links to it), and that tool keeps a record of what it made. The
record is loaded here, one row an account:

- `van_user_id`: the VAN user the account is, the same ID as `CanvassedBy`;
- `van_name`: its name in VAN, prefix and all, such as "NSF_Alex Marsh";
- `office`: whose it is;
- `made_on`: the day it was made (YYYY-MM-DD). Its doors count from that day;
- `made_by`: who made it, blank when nobody noted it;
- `role`: optional: canvasser (the default) or organizer.

`ngpvan-mcp-pull import accounts accounts.csv` loads it, and can run after
every pull: an account already loaded is left as it was, so an edit to an old
row never moves doors that were already counted. An account a person has
already decided keeps that decision. Each load is one entry in the log.
"""

from __future__ import annotations

import json
from collections import Counter as Tally
from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any

from .names import Namer, plural, signed, strip_tag, whole
from .programs import Program
from .roster import Roster, apply_decision
from .store import ROLES, Store

FIELDS = ("van_user_id", "van_name", "office", "made_on", "made_by")


class AccountRecordError(ValueError):
    """A row of the record can't be read; the message says which and why."""


def _read(program: Program, i: int, row: dict[str, Any]) -> dict[str, Any]:
    got = {k: " ".join(str(row.get(k) or "").split()) for k in (*FIELDS, "role")}
    missing = [k for k in FIELDS if not got[k] and (k != "made_by" or k not in row)]
    if missing:
        raise AccountRecordError(f"row {i} of the account record has no {', '.join(missing)}")
    if whole(got["van_user_id"]) is None:
        raise AccountRecordError(f"row {i}: van_user_id is a number, not {got['van_user_id']!r}")
    if got["office"] not in program.offices:
        raise AccountRecordError(f"row {i}: {got['office']} isn't an office of {program.name}: {', '.join(program.offices)}")
    try:
        date.fromisoformat(got["made_on"])
    except ValueError:
        raise AccountRecordError(f"row {i}: made_on is a date like 2026-10-14, not {got['made_on']!r}") from None
    role = got["role"] or "canvasser"
    if role not in ROLES:
        raise AccountRecordError(f"row {i}: role is one of {', '.join(ROLES)}")
    return got | {"van_user_id": int(got["van_user_id"]), "role": role}


def load(store: Store, program: Program, rows: Iterable[dict[str, Any]], *, by: str = "account record",
         via: str = "import") -> dict[str, Any]:
    """Put the record's new accounts on the program's roster, each for its office from the day it was made. Returns
    how many were added, how many were already loaded, and any left alone, with why."""
    read = [_read(program, i, row) for i, row in enumerate(rows, 1)]
    here = {a["van_user_id"] for a in store.accounts(program.name)}
    decided = {r["van_user_id"] for r in store.roster(program.name)}
    theirs = Roster(store, program).elsewhere       # on another program's roster, by a person or its prefix
    ops: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    alone: list[dict[str, Any]] = []
    already = 0
    for a in read:
        uid = a["van_user_id"]
        if uid in here:
            already += 1
            continue
        if uid in decided or uid in theirs:
            alone.append({"van_user_id": uid, "van_name": a["van_name"], "why": f"on {theirs[uid]}'s roster" if uid in theirs
                          else "a person already decided it"})
            continue
        here.add(uid)
        added.append(a)
        first, _, last = a["van_name"].partition(" ")
        person = f"new{uid}"
        ops += [{"op": "new_person", "ref": person, "first_name": strip_tag(first, program.matching.our_tags),
                 "last_name": last, "office": a["office"], "role": a["role"]},
                {"op": "set_roster", "van_user_id": uid, "status": "ours", "person": person,
                 "effective_from": a["made_on"], "effective_to": None},
                {"op": "add_account", "van_user_id": uid, "person": person, "van_name": a["van_name"],
                 "first_name": first, "last_name": last, "office": a["office"], "made_on": a["made_on"],
                 "made_by": a["made_by"]}]
    out = {"added": len(added), "already_loaded": already, "left_alone": alone, "decision_id": None}
    if added:
        by_office = Tally(a["office"] for a in added)
        words = [f"{plural(len(added), 'account')} from the account record: "
                 + ", ".join(f"{by_office[o]} for {o}" for o in program.offices if by_office[o])
                 + ". Their doors count from the day each was made."]
        out["decision_id"] = apply_decision(
            store, {"action": "accounts", "program": program.name, "van_user_ids": [a["van_user_id"] for a in added],
                    "ops": ops, "would_change": words, "warnings": []}, "made on the offices' account pages", by, via)
    return out


def load_file(store: Store, programs: Sequence[Program], rows: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Load a record that can cover several programs: its `program` column says whose each row is, and one program needs
    none. Every row is read before any is saved, and all of it is saved or none. Returns `load`'s answer for each program."""
    names = {p.name: p for p in programs}
    by: dict[str, list[dict[str, Any]]] = {}
    for i, row in enumerate(rows, 1):
        name = row.get("program") or (programs[0].name if len(programs) == 1 else "")
        if name not in names:
            raise AccountRecordError(f"row {i}: the program column must be one of {', '.join(names)}, not {name!r}")
        _read(names[name], i, row)
        by.setdefault(name, []).append(row)
    with store.tx():
        return {name: load(store, names[name], mine) for name, mine in by.items()}


# -- how each account got on the roster ----------------------------------------

_HOW = {"ours": "added by {who}, {on}", "merge": "joined to its person by {who}, {on}", "unmerge": "split off by {who}, {on}",
        "roster": "imported by {who}, {on}", "import": "imported by {who}, {on}"}


def how_added(store: Store, ro: Roster, namer: Namer | None = None) -> dict[int, str]:
    """For each roster account that isn't on the account record, how it got there: who added or imported it and when,
    from the log, or the program's prefix."""
    out = {u: "added by hand" for u in ro.ours() if u not in ro.made}
    for d in store.rows("SELECT action, reviewer, decided_at, changes, program FROM decisions WHERE undone_by IS NULL "
                        "ORDER BY decision_id"):
        how = _HOW.get(d["action"])
        if how is None:       # setting dates, say, isn't adding
            continue
        day = date.fromisoformat(d["decided_at"][:10])
        for c in json.loads(d["changes"]):
            if c["table"] == "roster" and c["key"][0] == ro.program and c["key"][1] in out \
                    and (c["after"] or {}).get("status") == "ours":
                out[c["key"][1]] = how.format(who=signed(d["reviewer"], namer) or "a reviewer", on=f"{day:%b} {day.day}")
    for u in out:
        if (ro.person(u) or {}).get("by_rule"):
            out[u] = "matched by your prefix"
    return out


def why_counted(store: Store, ro: Roster, uids: Iterable[int], namer: Namer | None = None) -> dict[str, Any]:
    """Why these accounts' doors count: how many were made on each office's account page, and how each of the rest got
    on the roster."""
    uids = sorted(set(uids))
    how = how_added(store, ro, namer)
    return {"made_on_account_pages": dict(Tally(ro.made[u]["office"] for u in uids if u in ro.made)),
            "added_another_way": [{"van_user_id": u, "how": how.get(u, "added by hand")} for u in uids if u not in ro.made]}
