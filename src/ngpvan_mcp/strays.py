"""Accounts that aren't on the account record but walk with our people: the few worth asking a person about.

An account on the record needs no question, and most of a shared
committee is somebody else's. What's left is the stray: a canvasser on an
account made some other way who is plainly out with the team. Two signs,
each on three days or more:

- **the same lists**: on the same MiniVAN list as our people, out the same
  day at the same hours;
- **the same start**: first door within 20 minutes of one of ours, in the
  same precinct (a van dropping a team off).

A list's name, a script or a name that looks alike says nothing here.
Signs come only through people on the roster, never through another stray.
Never suggested: an account a person already decided, one on another
program's roster or matched by its prefix, one named with another group's
prefix, and a numbered or generic login (a login isn't a person).

A suggestion changes no count. It says what was seen in one sentence and
which office the account walked with, and a person answers.
"""

from __future__ import annotations

import re
from collections import Counter as Tally
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from . import rules as rl
from .names import plural
from .programs import Program
from .store import Store

if TYPE_CHECKING:
    from .roster import Roster

DAYS = 3                    # how many days a sign has to show up on
START_MINUTES = 20
_LOGIN = re.compile(r"\d{3,}|\b(canvass|login|user|ipad|tablet|phone|device|team|shared|test)\b", re.IGNORECASE)


@dataclass
class Stray:
    uid: int
    doors: int
    list_days: list[str] = field(default_factory=list)
    start_days: list[str] = field(default_factory=list)
    office: str | None = None                 # the office most of the people they walk with are in: probably theirs
    mates: list[int] = field(default_factory=list)      # our accounts they walk with, most days first

    def sentence(self) -> str:
        """What was seen, in one plain sentence."""
        if len(self.list_days) >= DAYS:
            return f"Walked the same lists as your people on {plural(len(self.list_days), 'day')}."
        return (f"Started within {START_MINUTES} minutes of your people, in the same precinct, on "
                f"{plural(len(self.start_days), 'day')}.")

    def probably(self) -> str | None:
        return f"Probably {self.office}, from who they walk with" if self.office else None


@dataclass
class _Out:
    """One account's day on the doors: first and last knock, and the precinct of the first."""

    first: datetime
    last: datetime
    precinct: str | None


def _days_out(store: Store, p: Program) -> dict[int, dict[str, _Out]]:
    types = [i for i, n in store.lookup("input_type").items() if n in p.door_input_types]
    marks = ",".join("?" * len(types)) or "NULL"
    where = f"c.committee_id = ? AND c.deleted = 0 AND c.canvassed_by IS NOT NULL AND c.input_type_id IN ({marks})"
    last = {(r["u"], r["d"]): r["t"] for r in store.rows(
        f"SELECT c.canvassed_by AS u, c.canvass_date AS d, max(c.date_canvassed) AS t FROM contacts c WHERE {where} "
        "GROUP BY 1, 2", p.committee_id, *types)}
    precincts = store.precincts()
    out: dict[int, dict[str, _Out]] = defaultdict(dict)
    for r in store.rows(        # SQLite takes the other columns from the row that has the minimum
            f"SELECT c.canvassed_by AS u, c.canvass_date AS d, min(c.date_canvassed) AS t, c.van_id AS v FROM contacts c "
            f"WHERE {where} GROUP BY 1, 2", p.committee_id, *types):
        out[r["u"]][r["d"]] = _Out(datetime.fromisoformat(r["t"]), datetime.fromisoformat(last[r["u"], r["d"]]),
                                   precincts.get(r["v"]))
    return out


def _might_be_ours(uid: int, roster: Roster, p: Program, name: str) -> bool:
    if uid in roster.rows or uid in roster.elsewhere or roster.claim(uid) or roster.claimed_by.get(uid):
        return False
    tag = rl.tag_of(name)
    if tag and not any(rl._core(tag) == rl._core(t) for t in p.matching.our_tags):
        return False                         # named with another group's prefix
    return bool(name) and not _LOGIN.search(name)


def find(store: Store, p: Program, roster: Roster) -> dict[int, Stray]:
    """The strays to ask about, by account, the most doors first."""
    ours = {u for u in roster.ours() if (roster.person(u) or {}).get("role") != "data_entry"}
    if not ours:
        return {}
    names = rl.account_names(store)
    days = _days_out(store, p)
    asked = {u for u in days if _might_be_ours(u, roster, p, names.get(u, ""))}
    if not asked:
        return {}
    on_list: dict[int, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    lists: dict[int, tuple[str, set[int]]] = {}
    for r in store.rows("SELECT e.export_id AS e, substr(e.date_created, 1, 10) AS d, c.van_user_id AS u "
                        "FROM minivan_exports e JOIN minivan_canvassers c ON c.export_id = e.export_id"):
        lists.setdefault(r["e"], (r["d"], set()))[1].add(r["u"])
    for day, sent in lists.values():
        for u in sent & asked:
            me = days[u].get(day)
            for v in sent & ours if me else ():
                them = days.get(v, {}).get(day)
                if them and me.first <= them.last and them.first <= me.last:       # out at the same hours
                    on_list[u][day].add(v)
    started: dict[int, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    by_day: dict[str, list[tuple[int, _Out]]] = defaultdict(list)
    for v in ours:
        for d, o in days.get(v, {}).items():
            by_day[d].append((v, o))
    for u in asked:
        for d, me in days[u].items():
            for v, them in by_day[d]:
                if me.precinct and me.precinct == them.precinct \
                        and abs((me.first - them.first).total_seconds()) <= START_MINUTES * 60:
                    started[u][d].add(v)
    doors = {r["u"]: r["n"] for r in store.rows(
        "SELECT canvassed_by AS u, count(*) AS n FROM contacts WHERE committee_id = ? AND deleted = 0 GROUP BY 1",
        p.committee_id)}
    out = []
    for u in asked:
        if max(len(on_list[u]), len(started[u])) < DAYS:
            continue
        with_: Tally = Tally()
        for signs in (on_list[u], started[u]):
            if len(signs) >= DAYS:
                for mates in signs.values():
                    with_.update(mates)
        offices: Tally = Tally()
        for v, n in with_.items():
            offices[(roster.person(v) or {}).get("office")] += n
        top, n = offices.most_common(1)[0]
        out.append(Stray(u, doors.get(u, 0), sorted(on_list[u]), sorted(started[u]),
                         top if n * 2 > sum(offices.values()) else None, [v for v, _ in with_.most_common(6)]))
    return {s.uid: s for s in sorted(out, key=lambda s: (-s.doors, s.uid))}


def question(name: str) -> str:
    return f"Is {name} yours?"


def tidy(name: str) -> str:
    """A name typed all in lower case, written as a name."""
    return name.title() if name.islower() else name


def as_dict(s: Stray, name: str, mates: list[str]) -> dict[str, Any]:
    """A stray as the tools and pages show it."""
    name = tidy(name)
    first = re.sub(r"^[A-Za-z0-9]{2,10}_", "", name.split()[0]) if name and not name.startswith("VAN user") else name
    return {"van_user_id": s.uid, "name": name, "doors": s.doors, "why": s.sentence(), "walks_with": mates,
            "probable_office": s.office, "office_in_words": s.probably(), "ask": question(first)}
