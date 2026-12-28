"""Roster by prefix: the program names its canvasser accounts with a prefix, and matching accounts count.

The standard setup: a program gives every canvasser account a name that starts
with its prefix, like NSF_. The rule is that one prefix. Every account whose
name starts with it is picked; anyone else, a person adds by hand.

Matching ignores case, and the prefix may be typed with or without the
separator after it: "NSF", "nsf_" and "NSF_" all match "NSF_Gil Moreno" and
"NSF Gil Moreno". What follows the prefix in the name has to be the end of
the name or a separator (underscore, space, hyphen, period or colon), so
"NSF" never matches "NSFX Lee".

The rule is a default, not the last word. An account a person decided (ours,
not ours, maybe) on this program's roster keeps that decision; an account
decided onto another program's roster stays theirs; and an account two
programs' prefixes both match counts for neither until a person decides.
**Once an account matches, all its knocks count.**

Rules saved before the prefix only design may carry other parts (lists,
organizers, teams, types, scripts, campaigns, other name text). They are read
as their first name prefix alone, or as no rule when they have none.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from .store import Store

NEW_ACCOUNTS = ("count", "hold")
SEPARATORS = "_ -.:"
_MONTH = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?(?=\s|$|\d)", re.IGNORECASE)
_TAG = re.compile(r"^([A-Za-z0-9]{2,10}[_\-.:])(?=\S)")


class RuleError(ValueError):
    """The rule can't be used as given; the message says why."""


def empty() -> dict[str, Any]:
    return {"prefix": ""}


_LIST_NUMBER = re.compile(r"(?:\blist\s+)?(?<!\d)(\d{5,}-\d{3,})(?!\d)", re.IGNORECASE)


def list_parts(name: str | None) -> tuple[str | None, str]:
    """A MiniVAN export's name as (the list number an organizer sees in VAN, the rest of the name). VAN names an export
    made from a numbered list "List 35536745-88712"; a typed name may sit beside the number, or be all there is."""
    text = (name or "").strip()
    m = _LIST_NUMBER.search(text)
    if not m:
        return None, text
    rest = re.sub(r"\s+", " ", text[:m.start()] + " " + text[m.end():]).strip(" ,:-")
    return m.group(1), rest[1:-1].strip() if rest.startswith("(") and rest.endswith(")") else rest


def list_pattern(name: str | None) -> str:
    """A list's name with its list number, days, months and other numbers taken out: "Lakeline Oct 5" is "Lakeline #"."""
    number, rest = list_parts(name)
    text = _MONTH.sub("#", rest or ("List #" if number else ""))
    text = re.sub(r"\d+", "#", text)
    text = re.sub(r"#(\s*#)+", "#", text)
    return re.sub(r"\s+", " ", text).strip() or "(no name)"


def normalize(rule: dict[str, Any] | None) -> dict[str, Any]:
    """A rule in its one shape, {"prefix": text}. Accepts the saved shape, loose input from a form or a model,
    and the older shape with a name part (its first prefix is kept; every other part is dropped)."""
    rule = rule or {}
    prefix = rule.get("prefix")
    if prefix is None and isinstance(rule.get("name"), dict):
        old = rule["name"].get("prefix") or []
        prefix = old[0] if isinstance(old, list) and old else old or ""
    if prefix is None:
        prefix = ""
    if isinstance(prefix, list):
        if len(prefix) > 1:
            raise RuleError("a program has one prefix")
        prefix = prefix[0] if prefix else ""
    if not isinstance(prefix, str):
        raise RuleError("the prefix is text, like NSF_")
    prefix = prefix.strip()
    if prefix and not prefix.rstrip(SEPARATORS):
        raise RuleError("the prefix needs a letter or digit, like NSF_")
    if len(prefix) > 30:
        raise RuleError("the prefix is the short text every canvasser account name starts with, like NSF_")
    return {"prefix": prefix}


def from_form(f: dict[str, list[str]]) -> dict[str, Any]:
    """The rule a page's Program prefix field describes. A suggestion's Use button sends its prefix after the
    field's, so the last value given wins; an empty field clears the rule."""
    given = [v for v in f.get("prefix") or [] if v.strip()]
    return normalize({"prefix": given[-1] if given else ""})


def is_set(rule: dict[str, Any] | None) -> bool:
    return bool(rule and rule.get("prefix"))


def _core(prefix: str) -> str:
    return prefix.strip().rstrip(SEPARATORS).lower()


def prefix_matches(prefix: str, name: str) -> bool:
    """Does a name start with the prefix? Any case; the prefix's own separator is optional, and the name must
    end or go on with a separator right after it."""
    core, n = _core(prefix), (name or "").strip().lower()
    if not core or not n.startswith(core):
        return False
    rest = n[len(core):]
    return not rest or rest[0] in SEPARATORS


def tags(rule: dict[str, Any] | None) -> tuple[str, ...]:
    """The prefix as a name tag to take off a person's name: ("NSF_",) or ()."""
    return (rule["prefix"],) if is_set(rule) else ()


def describe(rule: dict[str, Any] | None, store: Store | None = None) -> str:
    """The rule in one plain sentence."""
    if not is_set(rule):
        return "no rule: nothing is picked"
    return f"accounts whose name starts with {rule['prefix']}"


# -- what the data offers --------------------------------------------------


def door_type_ids(store: Store, door_contact_types: tuple[str, ...] | list[str]) -> set[int]:
    return {i for i, n in store.lookup("contact_type").items() if n in door_contact_types}


def account_names(store: Store) -> dict[int, str]:
    return {r["van_user_id"]: " ".join(x for x in (r["first_name"], r["last_name"]) if x)
            for r in store.rows("SELECT van_user_id, first_name, last_name FROM van_users")}


def tag_of(name: str) -> str | None:
    m = _TAG.match(name.strip())
    return m.group(1) if m else None


def prefixes_found(store: Store, committee_id: int,
                   door_contact_types: tuple[str, ...] | list[str]) -> list[dict[str, Any]]:
    """The prefixes the committee's account names start with (two or more accounts each), most accounts first,
    with how many accounts and doors carry each. Accounts are counted the way match() picks them, so the
    suggestion's count is what using it picks."""
    doors = door_type_ids(store, door_contact_types)
    marks = ",".join("?" * len(doors)) or "NULL"
    door_by = {r["u"]: r["n"] for r in store.rows(
        f"SELECT canvassed_by AS u, count(*) AS n FROM contacts WHERE committee_id = ? AND deleted = 0 AND "
        f"contact_type_id IN ({marks}) GROUP BY canvassed_by", committee_id, *doors)} if doors else {}
    found: dict[str, list[int]] = {}
    for uid, name in account_names(store).items():
        t = tag_of(name)
        if t:
            found.setdefault(t, []).append(uid)
    return sorted(({"prefix": t, "accounts": len(us), "doors": sum(door_by.get(u, 0) for u in us)}
                   for t, us in found.items() if len(us) >= 2), key=lambda x: (-x["accounts"], -x["doors"], x["prefix"]))


def suggest(store: Store, committee_id: int, door_contact_types: tuple[str, ...] | list[str],
            configured: tuple[str, ...] | list[str] = ()) -> str | None:
    """The prefix to offer: the program's configured one when it has one, else the most common found."""
    for t in configured:
        if t:
            return t
    found = prefixes_found(store, committee_id, door_contact_types)
    return found[0]["prefix"] if found else None


def standard(store: Store, committee_id: int, prefix: str | None) -> dict[str, Any] | None:
    """The standard setup for a prefix: the rule and the accounts it picks. None with no prefix. Nothing is
    saved; a person confirms it."""
    if not prefix:
        return None
    rule = normalize({"prefix": prefix})
    return {"rule": rule, "prefix": rule["prefix"], "accounts": sorted(match(store, rule, committee_id))}


# -- matching ------------------------------------------------------------------


@dataclass
class Match:
    """One account a prefix picks, and when it first shows up in the committee."""

    uid: int
    first_seen: str | None = None


def match_many(store: Store, rules: dict[str, tuple[dict[str, Any], int]]) -> dict[str, dict[int, Match]]:
    """Which accounts each program's prefix matches. `rules` maps a program to (rule, committee_id)."""
    out: dict[str, dict[int, Match]] = {p: {} for p in rules}
    live = {p: (r, c) for p, (r, c) in rules.items() if is_set(r)}
    if not live:
        return out
    committees = sorted({c for _, c in live.values()})
    marks = ",".join("?" * len(committees))
    first = {(r["u"], r["c"]): r["d"] for r in store.rows(
        f"SELECT canvassed_by AS u, committee_id AS c, min(canvass_date) AS d FROM contacts WHERE deleted = 0 "
        f"AND canvassed_by IS NOT NULL AND committee_id IN ({marks}) GROUP BY canvassed_by, committee_id",
        *committees)}
    for uid, name in account_names(store).items():
        for program, (rule, committee_id) in live.items():
            if prefix_matches(rule["prefix"], name):
                out[program][uid] = Match(uid, first.get((uid, committee_id)))
    return out


def match(store: Store, rule: dict[str, Any], committee_id: int) -> dict[int, Match]:
    return match_many(store, {"_": (rule, committee_id)})["_"]


# -- the saved rule --------------------------------------------------------------


def saved(store: Store, program: str | None = None) -> dict[str, dict[str, Any]]:
    """The saved rules by program, each with its rule, new account setting and when it was saved. A rule saved
    in the older shape with no name prefix reads as no rule."""
    try:
        rows = store.rows("SELECT * FROM rules" + (" WHERE program = ?" if program else ""),
                          *([program] if program else []))
    except sqlite3.OperationalError:  # a database from before rules, opened read only
        return {}
    out = {}
    for r in rows:
        try:
            rule = normalize(json.loads(r["rule"]))
        except RuleError:
            continue
        if is_set(rule):
            out[r["program"]] = r | {"rule": rule}
    return out


def data_through(store: Store, committee_id: int) -> str | None:
    r = store.one("SELECT max(canvass_date) AS d FROM contacts WHERE committee_id = ?", committee_id)
    return r["d"] if r else None
