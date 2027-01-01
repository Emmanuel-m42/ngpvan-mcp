"""Whose work is whose: count what the program's rule or a person put on the roster, and record decisions.

A knock counts for a program when the VAN account that made it
(`CanvassedBy`) is the program's. That is settled when the account is made:
an organizer makes it on their office's account page, and the record of it
(`accounts.py`) says whose it is, which office and from which day. An account
not on that record counts once a person puts it on the roster, or when it matches the
prefix a person saved for the program (`rules.py`), the way in for accounts
that already exist. Nothing else admits a knock or drops one: not the list,
its name, the script or the walk type. Everything else is shown apart, so an
answer can say what isn't reviewed yet.

Which wins, for one account:

1. A person's decision on this program's roster (ours, not ours, maybe).
2. Ours on another program's roster: it's theirs.
3. Two programs' rules both match it: it counts for neither (**contested**)
   until a person decides.
4. This program's rule matches it: it counts (**rule**), or, when the
   program holds new accounts for a person, an account first seen after
   the rule was saved waits (**held_new**).

Buckets for one program, rule set `roster-v5`:

- counted: **roster** (a confirmed account, canvasser or organizer) and
  **rule** (matched by the program's saved rule).
- left out of a count it would be in: **retracted** (VAN marked the record
  deleted, such as a rolled back MiniVAN commit), **excluded_training_day**
  and **excluded_shared_list** (the program's own exclusions).
- not counted, shown apart: **out_of_target_precinct** (above), **unreviewed** (an account that walks with the
  program's people but isn't on the account record: `strays.py`),
  **held_new** and **contested** (above), **maybe**,
  **not_ours**, **other_program** (on another program's roster) and
  **outside_dates** (ours, but outside the dates given).
- outside the count entirely: **not_on_roster** (everyone else in the
  committee: nobody put them on the roster and nothing suggests they belong
  there), **other_committee**, **not_door**, **deleted**.

The account says a door is the program's; the precinct it's in then says which
office it counts for (`precincts.py`). A door in a precinct on no office's list
is **out_of_target_precinct**: not counted for the program or any office, and
shown apart. A door with no precinct in VAN stays with the account's office,
and so does every door of a program with no precinct list.

Decisions write the local database only, never VAN: the rule, ours (a new
person or into one), not ours, maybe, merge, unmerge, dates and undo. Each one is
planned first (a dry run, in plain words) and logged with what it changed.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections import Counter as Tally
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from functools import partial
from typing import Any

from . import names, precincts, strays
from . import rules as rl
from .names import Namer, plural
from .programs import Program
from .store import ROLES, Store

RULE_SET = "roster-v5"
COUNTED = ("roster", "rule")
NOT_COUNTED = (precincts.OUT_BUCKET, "unreviewed", "held_new", "contested", "maybe", "not_ours", "other_program", "outside_dates")
LEFT_OUT = ("retracted", "excluded_training_day", "excluded_shared_list")
OUTSIDE = ("not_on_roster", "other_committee", "not_door", "deleted")

RULE_TEXT = {
    "roster": "the account that made the knock is on the program's roster: on the program's record of accounts its "
              "organizers made, or added by a person",
    "rule": "the account matches the rule a person saved for the program; all its knocks count, and a person's "
            "decision on the account overrides the rule",
    precincts.OUT_BUCKET: "the account is ours, but the door is in a precinct on none of the program's offices' lists; not "
                          "counted for the program or any office until the precinct is on the list",
    "unreviewed": "an account not on the account record that walks with the program's people; a person hasn't said "
                  "whether it's theirs, so it isn't counted",
    "not_on_roster": "somebody else's account: not on the roster, and nothing suggests it belongs there",
    "held_new": "a new account the program's rule matches, held for a person to confirm (the program's setting); "
                "not counted yet",
    "contested": "two programs' rules both match the account; it counts for neither until a person decides",
    "maybe": "a person marked the account maybe; not counted",
    "not_ours": "a person marked the account not ours",
    "other_program": "the account is on another program's roster",
    "outside_dates": "the account is ours, but outside the dates the roster gives it",
    "retracted": "VAN marked the record deleted (for example a rolled back MiniVAN commit)",
    "excluded_training_day": "a training list day: canvasser days under the floor are left out",
    "excluded_shared_list": "a knock on a list the program shared with another group",
}


@dataclass
class Attributed:
    row: dict[str, Any]
    bucket: str
    person: dict[str, Any] | None = None
    office: str | None = None
    door: bool = True
    contact: bool = False
    other_program: str | None = None
    account_office: str | None = None         # the office of the account; `office` is where the door counts
    precinct: str | None = None
    placement: str | None = None              # precincts.py: in, other_office, out_of_target, unplaced, not_looked_up

    @property
    def counted(self) -> bool:
        return self.bucket in COUNTED


SAVED: Any = object()  # Roster(rule=SAVED): use the program's saved rule


class Roster:
    """One program's roster as it stands: people, what was decided for each account, and what the
    program's rule matches. `rule` previews an unsaved rule (None: no rule) in place of the saved one."""

    def __init__(self, store: Store, program: Program | str, *, rule: Any = SAVED, new_accounts: str | None = None,
                 selection: dict[int, int] | None = None) -> None:
        """`selection` previews a picked roster in place of this program's decisions: each picked account
        mapped to the account that stands for its person (itself, or the one it's merged into). A prefix says nothing of
        an office, so its accounts have none, unless the program (given whole, not by name) has only one."""
        only = program.offices[0] if isinstance(program, Program) and len(program.offices) == 1 else None
        program = program.name if isinstance(program, Program) else program
        self.program = program
        self.selection = selection
        self.people = {p["person_id"]: p for p in store.people(program)} if selection is None else {}
        self.rows = {r["van_user_id"]: r for r in store.roster(program)} if selection is None else {}
        self.made = {a["van_user_id"]: a for a in store.accounts(program)}
        self.elsewhere: dict[int, str] = {}
        explicit: dict[int, set[str]] = defaultdict(set)
        explicit_ours: dict[int, set[str]] = defaultdict(set)
        for r in store.roster():
            if selection is not None and r["program"] == program:
                continue
            explicit[r["van_user_id"]].add(r["program"])
            if r["status"] == "ours":
                explicit_ours[r["van_user_id"]].add(r["program"])
            if r["program"] != program and r["status"] == "ours":
                self.elsewhere.setdefault(r["van_user_id"], r["program"])
        self.accounts_of: dict[int, list[int]] = defaultdict(list)
        for uid, r in self.rows.items():
            if r["status"] == "ours" and r["person_id"] is not None:
                self.accounts_of[r["person_id"]].append(uid)
        # The rules: this program's (saved or previewed) and every other program's saved one.
        saved = rl.saved(store)
        mine = saved.get(program)
        self.rule_saved = mine
        if rule is SAVED:
            self.rule = mine["rule"] if mine else None
            self.new_accounts = new_accounts or (mine["new_accounts"] if mine else "count")
            self.data_through = mine["data_through"] if mine else None
        else:
            self.rule = rl.normalize(rule) if rule is not None else None
            self.new_accounts = new_accounts or (mine["new_accounts"] if mine else "count")
            self.data_through = (mine["data_through"] if mine else None) or None
        wanted = {q: (x["rule"], x["committee_id"]) for q, x in saved.items() if q != program}
        committee = mine["committee_id"] if mine else None
        if self.rule is not None:
            committee = committee or _committee_of(store, program, saved)
            if committee is not None:
                wanted[program] = (self.rule, committee)
        matched = rl.match_many(store, wanted)
        self.matched: dict[int, rl.Match] = matched.pop(program, {})
        self.claimed_by: dict[int, list[str]] = defaultdict(list)    # other programs whose rule claims it
        for q, ms in matched.items():
            for uid in ms:
                # Another program's rule claims an account its own roster didn't decide and no other
                # program confirmed.
                if q not in explicit.get(uid, set()) and not explicit_ours.get(uid, set()) - {q}:
                    self.claimed_by[uid].append(q)
        self.claims: dict[int, str] = {}
        for uid, m in ({} if selection is not None else self.matched).items():
            if uid in self.rows or uid in self.elsewhere:
                continue
            if self.claimed_by.get(uid):
                self.claims[uid] = "contested"
            elif self.new_accounts == "hold" and self.is_new(uid):
                self.claims[uid] = "held_new"
            else:
                self.claims[uid] = "rule"
        for uid, qs in self.claimed_by.items():
            if uid not in self.rows and uid not in self.elsewhere and uid not in self.matched:
                self.elsewhere[uid] = qs[0]                        # another program's rule, uncontested
        if selection is not None:
            self.claims = {u: "rule" for u in selection}
        self.by_rule: set[int] = {u for u, c in self.claims.items() if c == "rule"}
        if selection is not None:
            roots: dict[int, list[int]] = defaultdict(list)
            for u, root in selection.items():
                roots[root].append(u)
            tags = rl.tags(self.rule)
            for root, uids in roots.items():
                first, last = _split_name(store, root)
                tag = rl.tag_of(f"{first or ''} {last or ''}")
                first, last = names.clean_name(first, last, tags + ((tag,) if tag else ()))
                self.people[-root] = {"person_id": -root, "program": program, "first_name": first or None,
                                      "last_name": last or None, "office": only, "role": "canvasser", "active": 1,
                                      "created_at": None, "by_rule": True}
                self.accounts_of[-root] = sorted(uids)
            return
        for uid in self.by_rule:
            first, last = names.clean_name(*_split_name(store, uid), rl.tags(self.rule))
            pid = -uid
            self.people[pid] = {"person_id": pid, "program": program, "first_name": first or None,
                                "last_name": last or None, "office": only, "role": "canvasser", "active": 1,
                                "created_at": None, "by_rule": True}
            self.accounts_of[pid] = [uid]

    def is_new(self, uid: int) -> bool:
        """First seen after the rule was saved (after the last knock date in the data at that time)."""
        if self.selection is not None:
            return False
        m = self.matched.get(uid)
        return bool(m and m.first_seen and self.data_through and m.first_seen > self.data_through)

    def claim(self, uid: int | None) -> str | None:
        """What the rule says for an account no person decided: rule, held_new, contested or None."""
        return self.claims.get(uid) if uid is not None else None

    def status(self, uid: int | None) -> str | None:
        r = self.rows.get(uid) if uid is not None else None
        return r["status"] if r else None

    def person(self, uid: int | None) -> dict[str, Any] | None:
        if uid is not None and uid in self.by_rule:
            return self.people.get(-(self.selection[uid] if self.selection is not None else uid))
        r = self.rows.get(uid) if uid is not None else None
        if not r or r["status"] != "ours":
            return None
        return self.people.get(r["person_id"])

    def ours(self) -> set[int]:
        """Accounts that count: confirmed ours, and matched by the rule."""
        return {uid for uid, r in self.rows.items() if r["status"] == "ours"} | self.by_rule

    def in_dates(self, uid: int, day: str) -> bool:
        if uid in self.by_rule:
            return True
        r = self.rows[uid]
        return (not r["effective_from"] or r["effective_from"] <= day) and (not r["effective_to"]
                                                                            or day <= r["effective_to"])


def _committee_of(store: Store, program: str, saved: dict[str, dict[str, Any]]) -> int | None:
    if program in saved:
        return saved[program]["committee_id"]
    r = store.one("SELECT committee_id FROM contacts WHERE committee_id IS NOT NULL GROUP BY committee_id "
                  "ORDER BY count(*) DESC LIMIT 1")
    return r["committee_id"] if r else None


def _split_name(store: Store, uid: int) -> tuple[str | None, str | None]:
    r = store.one("SELECT first_name, last_name FROM van_users WHERE van_user_id = ?", uid)
    return (r["first_name"], r["last_name"]) if r else (None, None)


class Counter:
    """Classifies a program's committee rows by the roster, loaded once per question."""

    def __init__(self, store: Store, programs: list[Program]) -> None:
        self.store = store
        self.programs = {p.name: p for p in programs}
        self.contact_types = store.lookup("contact_type")
        self.input_types = store.lookup("input_type")
        self.results = store.lookup("result")
        self.exclusions = store.rows("SELECT * FROM exclusions")
        self.strays: dict[int, strays.Stray] = {}   # of the program last classified
        self.rule_override: dict[str, Any] = {}   # program to an unsaved rule, for a preview

    def roster(self, program: str) -> Roster:
        return Roster(self.store, self.programs[program], rule=self.rule_override.get(program, SAVED))

    def classify(self, program: str, start: str, end: str) -> list[Attributed]:
        p = self.programs[program]
        roster = self.roster(program)
        self.strays = strays.find(self.store, p, roster)
        rows = self.store.rows("SELECT * FROM contacts WHERE canvass_date BETWEEN ? AND ? ORDER BY contact_id",
                               start, end)
        out = [self.classify_row(p, roster, r) for r in rows]
        self._training(p, out)
        self.place(p, out)
        return out

    def place(self, p: Program, out: list[Attributed]) -> None:
        """Which office each of our doors counts for: the one that has its precinct, or none when no office does. Worked
        out fresh from the raw rows and the precinct list every time, so a precinct added to the list counts at once,
        past doors included."""
        where = self.store.precincts() if p.precincts else {}
        for a in out:
            if not a.counted:
                continue
            a.account_office = a.office
            if p.precincts:
                v = a.row["van_id"]
                a.precinct = where.get(v)
                a.placement = precincts.placement(p, a.precinct, a.account_office, looked_up=v is None or v in where)
                if a.placement == precincts.OUT:
                    a.bucket, a.office = precincts.OUT_BUCKET, None
                elif a.placement == precincts.OTHER:
                    a.office = p.office_of_precinct[a.precinct]

    def classify_row(self, p: Program, roster: Roster, row: dict[str, Any]) -> Attributed:
        if row.get("committee_id") != p.committee_id:
            return Attributed(row, "other_committee", door=False)
        if not p.is_door(self.contact_types.get(row.get("contact_type_id")),
                         self.input_types.get(row.get("input_type_id"))):
            return Attributed(row, "not_door", door=False)
        return self.whose(p, roster, row)

    def whose(self, p: Program, roster: Roster, row: dict[str, Any]) -> Attributed:
        """Whose a row is by its account, whatever kind of contact it was: a knock, or an answer or a code recorded about
        somebody (answers.py). `strays` has to be this program's."""
        uid = row.get("canvassed_by")
        a = Attributed(row, "unreviewed", contact=self.results.get(row.get("result_id"), "") in p.contacted_results)
        status = roster.status(uid)
        person = roster.person(uid)
        if person is not None:
            a.person, a.office = person, person["office"]
            if not roster.in_dates(uid, row["canvass_date"]):
                a.bucket = "outside_dates"
            else:
                a.bucket = "rule" if person.get("by_rule") else "roster"
        elif status in ("not_ours", "maybe"):
            a.bucket = status
        elif uid in roster.elsewhere:
            a.bucket, a.other_program = "other_program", roster.elsewhere[uid]
        elif roster.claim(uid) in ("held_new", "contested"):
            a.bucket = roster.claim(uid) or "unreviewed"
        elif uid not in self.strays:
            a.bucket = "not_on_roster"
        if row.get("deleted"):
            a.bucket = "retracted" if a.counted else "deleted"
        elif a.counted and self._shared_list(p, row):
            a.bucket = "excluded_shared_list"
        return a

    def _shared_list(self, p: Program, row: dict[str, Any]) -> bool:
        for ex in self.exclusions:
            if ex["program"] != p.name or ex["kind"] != "shared_list":
                continue
            if (ex["date"] and row["canvass_date"] < ex["date"]) or (ex["date_to"] and row["canvass_date"] > ex["date_to"]):
                continue
            if row.get("van_id") in set(json.loads(ex["van_ids"] or "[]")):
                return True
        return False

    def _training(self, p: Program, out: list[Attributed]) -> None:
        for ex in self.exclusions:
            if ex["program"] != p.name or ex["kind"] != "training_day":
                continue
            days: dict[Any, list[Attributed]] = defaultdict(list)
            for a in out:
                if a.counted and a.row["canvass_date"] == ex["date"] and (not ex["office"] or a.office == ex["office"]):
                    days[a.row.get("canvassed_by")].append(a)
            for rows in days.values():
                if ex["floor"] is None or len(rows) < ex["floor"]:
                    for a in rows:
                        a.bucket = "excluded_training_day"


# -- who is in the committee ------------------------------------------------


def seen_accounts(store: Store, committee_id: int) -> set[int]:
    """Every account seen in the committee: CanvassedBy and CreatedBy in the export, and the canvassers
    and creators on MiniVAN exports."""
    out: set[int] = set()
    for r in store.rows("SELECT DISTINCT canvassed_by AS u FROM contacts WHERE committee_id = ? "
                        "UNION SELECT DISTINCT created_by FROM contacts WHERE committee_id = ? "
                        "UNION SELECT DISTINCT van_user_id FROM minivan_canvassers "
                        "UNION SELECT DISTINCT created_by FROM minivan_exports", committee_id, committee_id):
        if r["u"] is not None:
            out.add(int(r["u"]))
    return out


def coverage(store: Store, program: Program, roster: Roster | None = None, namer: Namer | None = None) -> dict[str, Any]:
    """How far the person's review has got: every account seen, split by what was decided and by what
    the program's rule matches."""
    roster = roster or Roster(store, program)
    seen = seen_accounts(store, program.committee_id)
    ours = {u for u in seen if roster.status(u) == "ours"}
    not_ours = {u for u in seen if roster.status(u) == "not_ours"}
    maybe = {u for u in seen if roster.status(u) == "maybe"}
    elsewhere = {u for u in seen if roster.status(u) is None and u in roster.elsewhere}
    by_rule = {u for u in seen if roster.claim(u) == "rule"}
    held = {u for u in seen if roster.claim(u) == "held_new"}
    contested = {u for u in seen if roster.claim(u) == "contested"}
    unreviewed = set(strays.find(store, program, roster))
    others = seen - ours - not_ours - maybe - elsewhere - by_rule - held - contested - unreviewed
    people = [p for p in roster.people.values() if not p.get("by_rule")]
    out = {
        "accounts_seen_in_committee": len(seen),
        "ours": len(ours),
        "ours_people": len({roster.rows[u]["person_id"] for u in ours}),
        "not_ours": len(not_ours),
        "maybe": len(maybe),
        "on_another_programs_roster": len(elsewhere),
        "not_yet_reviewed": len(unreviewed),
        "other_accounts_not_on_the_roster": len(others),
        "accounts_made_in_the_system": len(roster.made),
        "people_on_roster": len(people),
        "people_with_no_account_yet": sorted(_new_name(p["first_name"], p["last_name"], namer) or f"person {p['person_id']}" for p in people
                                             if not roster.accounts_of.get(p["person_id"])),
        "_unreviewed": unreviewed,
    }
    if roster.rule is not None:
        new = sorted(u for u in by_rule | held if roster.is_new(u))
        out |= {
            "rule": rl.describe(roster.rule, store),
            "rule_saved_at": roster.rule_saved["saved_at"] if roster.rule_saved else None,
            "new_accounts_setting": roster.new_accounts,
            "matched_by_rule": len(by_rule),
            "new_matched_rule": [{"van_user_id": u, "name": _label(store, u, namer), "first_seen": roster.matched[u].first_seen,
                                  "counting": u in by_rule} for u in new],
            "held_for_confirmation": len(held),
            "contested_with_another_programs_rule": [
                {"van_user_id": u, "name": _label(store, u, namer), "also_matched_by": roster.claimed_by[u]}
                for u in sorted(contested)],
        }
    return out


# -- decisions ---------------------------------------------------------------

ACTIONS = ("ours", "not_ours", "maybe", "merge", "unmerge", "dates", "undo", "rule", "roster")


class DecisionError(ValueError):
    """The decision can't be made as asked; the message says why."""


def account_name(store: Store, uid: int) -> tuple[str | None, str | None]:
    r = store.one("SELECT first_name, last_name FROM van_users WHERE van_user_id = ?", uid)
    return (r["first_name"], r["last_name"]) if r else (None, None)


def _new_name(first: str | None, last: str | None, namer: Namer | None) -> str:
    return (namer(first, last) or "") if namer else " ".join(x for x in (first, last) if x)


def _named(first: str | None, last: str | None, namer: Namer | None) -> str:
    name = _new_name(first, last, namer)
    return f", {name}" if name else ""


def _label(store: Store, uid: int, namer: Namer | None = None) -> str:
    name = _new_name(*account_name(store, uid), namer)
    return f"VAN user {uid}" + (f" ({name})" if name else "")


def _person_label(p: dict[str, Any], namer: Namer | None = None) -> str:
    name = _new_name(p["first_name"], p["last_name"], namer)
    if p.get("by_rule"):
        return f"{name or f'VAN user {-p['person_id']}'} (matched by the rule)"
    return f"{name} (person {p['person_id']})" if name else f"person {p['person_id']}"


def about(store: Store, action: str, uids: list[int], namer: Namer) -> str:
    """What a saved decision was, for a model: what was done and to which accounts, by the name setting. The sentences
    saved with it have full names, so they stay on the page."""
    shown = [_label(store, u, namer) for u in uids[:5]]
    more = f" and {len(uids) - 5} more" if len(uids) > 5 else ""
    return ACTION_WORDS.get(action, action).lower() + (f": {', '.join(shown)}{more}" if shown else "")


ACTION_WORDS = {"accounts": "Read the account record", "ours": "Added to the roster", "not_ours": "Marked not ours",
                "maybe": "Marked maybe", "merge": "Joined accounts of one person", "unmerge": "Split off an account",
                "dates": "Set the days it counts", "undo": "Undid a decision", "rule": "Saved the prefix",
                "roster": "Saved the imported roster", "reset": "Started over", "import": "Imported a roster"}


def doors_by_place(store: Store, program: Program, uid: int, office: str | None) -> Tally:
    """An account's doors so far by the office each would count for if the account were in `office`. Doors out of target
    precinct are under OUT_BUCKET, and those whose precinct hasn't been looked up yet under NOT_LOOKED_UP: people off the
    roster are looked up last, so this is where most of those are."""
    types, inputs = store.lookup("contact_type"), store.lookup("input_type")
    where = store.precincts() if program.precincts else {}
    out: Tally = Tally()
    for x in store.rows("SELECT contact_type_id AS c, input_type_id AS i, van_id AS v FROM contacts WHERE canvassed_by = ? "
                        "AND committee_id = ? AND deleted = 0", uid, program.committee_id):
        if not program.is_door(types.get(x["c"]), inputs.get(x["i"])):
            continue
        pct = where.get(x["v"])
        if program.precincts and x["v"] is not None and x["v"] not in where:
            out[precincts.NOT_LOOKED_UP] += 1
        else:
            out[office if pct is None else program.office_of_precinct.get(pct, precincts.OUT_BUCKET)] += 1
    return out


def _would_count(by: Tally, office: str | None) -> str:
    """What an account's doors so far would do once it's on the roster, in a sentence or two."""
    out, waiting = by[precincts.OUT_BUCKET], by[precincts.NOT_LOOKED_UP]
    went = [(o, k) for o, k in by.most_common() if k and o not in (precincts.OUT_BUCKET, precincts.NOT_LOOKED_UP)]
    if len(went) == 1 and went[0][0]:
        words = f" Its {plural(went[0][1], 'door')} so far {'counts' if went[0][1] == 1 else 'count'} for {went[0][0]}."
    elif went:
        words = (f" Its {plural(sum(k for _, k in went), 'door')} so far count where they are: "
                 + precincts.and_([f"{k} for {o or 'no office'}" for o, k in went]) + ".")
    else:
        words = ""
    return (words + (f" {plural(out, 'door')} out of target precinct {'does' if out == 1 else 'do'}n't count." if out else "")
            + (f" {precincts.waiting_words(waiting)}" if waiting else ""))


def plan_decision(store: Store, program: Program, action: str, van_user_ids: list[int] | None = None, *,
                  office: str | None = None, role: str = "canvasser", into_van_user_id: int | None = None,
                  person_id: int | None = None, first_name: str | None = None, last_name: str | None = None,
                  effective_from: str | None = None, effective_to: str | None = None,
                  decision_id: int | None = None, namer: Namer | None = None) -> dict[str, Any]:
    """What a decision would change, as operations and plain sentences. Writes nothing. The sentences have full names, for
    the page, or the names `namer` gives, for a model; the operations are the same either way."""
    label = partial(_label, store, namer=namer)
    if action not in ACTIONS:
        raise DecisionError(f"action must be one of {', '.join(ACTIONS)}")
    roster = Roster(store, program)
    if action == "undo":
        return _plan_undo(store, program, decision_id, namer)
    if action in ("rule", "roster"):
        raise DecisionError(f"plan a {action} with plan_{action}")
    uids = [int(u) for u in (van_user_ids or [])]
    if not uids:
        raise DecisionError("name at least one VAN user ID")
    seen = seen_accounts(store, program.committee_id) | set(roster.rows)
    for u in uids:
        if u not in seen:
            raise DecisionError(f"VAN user {u} isn't in this committee's data")
    if office and office not in program.offices:
        raise DecisionError(f"{office} isn't an office of {program.name}: {', '.join(program.offices)}")
    if role not in ROLES:
        raise DecisionError(f"role must be one of {', '.join(ROLES)}")
    ops: list[dict[str, Any]] = []
    words: list[str] = []
    warnings: list[str] = []

    def confirm(p: dict[str, Any]) -> dict[str, Any]:
        """A person the rule made becomes a real person first, so another account can join them."""
        if not p.get("by_rule"):
            return p
        uid = -p["person_id"]
        ref = f"new{uid}"
        ops.append({"op": "new_person", "ref": ref, "first_name": p["first_name"], "last_name": p["last_name"],
                    "office": office or p["office"], "role": "canvasser"})
        ops.append({"op": "set_roster", "van_user_id": uid, "status": "ours", "person": ref,
                    "effective_from": None, "effective_to": None})
        words.append(f"{label(uid)}, matched by the rule, is confirmed as ours first.")
        return p | {"person_id": ref, "by_rule": False, "_label": _new_name(p["first_name"], p["last_name"], namer)
                                    or f"the person of VAN user {uid}"}

    def knocked(uid: int) -> int:
        return sum(doors_by_place(store, program, uid, office).values())

    def target_person() -> dict[str, Any] | None:
        if person_id is not None:
            p = roster.people.get(int(person_id))
            if not p:
                raise DecisionError(f"no person {person_id} on {program.name}'s roster")
            return confirm(p)
        if into_van_user_id is not None:
            p = roster.person(int(into_van_user_id))
            if not p:
                raise DecisionError(f"VAN user {into_van_user_id} isn't ours on {program.name}'s roster, so there "
                                    "is no person to merge into")
            return confirm(p)
        return None

    def leaving(uid: int) -> None:
        """If the account's current person keeps no other account, that person goes inactive."""
        p = roster.person(uid)
        if p and p.get("by_rule"):
            return  # a person the rule made has nothing to deactivate
        if p and [u for u in roster.accounts_of.get(p["person_id"], []) if u not in uids] == []:
            ops.append({"op": "deactivate_person", "person_id": p["person_id"]})
            words.append(f"{_person_label(p, namer)} has no other account, so that person comes off the roster.")

    if action in ("ours", "merge"):
        target = target_person()
        if action == "merge" and target is None:
            raise DecisionError("merge needs into_van_user_id (an account already ours) or person_id")
        if target is None and len(uids) > 1 and (first_name or last_name):
            raise DecisionError("one name can't be given to several new people; decide them one at a time")
        for u in uids:
            current = roster.person(u)
            if current and current.get("by_rule") and target is None:
                current = None  # confirming what the rule matched
            if target and current and current["person_id"] == target["person_id"]:
                raise DecisionError(f"{label(u)} already belongs to {_person_label(target, namer)}")
            if current and target is None:
                raise DecisionError(f"{label(u)} is already ours as {_person_label(current, namer)}; use merge "
                                    "to move it to another person")
            if u in roster.elsewhere:
                theirs, n = roster.elsewhere[u], knocked(u)
                fixed = store.one("SELECT 1 AS x FROM roster WHERE program = ? AND van_user_id = ? AND status = 'ours'", theirs, u)
                warnings.append(f"{label(u)} is on {theirs}'s roster. " + (
                    f"If you add it, its {plural(n, 'door')} can count for both programs until one of them gives it dates." if fixed
                    else f"If you add it, its {plural(n, 'door')} stop counting for {theirs} and "
                         + ("the ones in your target precincts " if program.precincts else "")
                         + f"count for {program.name}."))
            if current:
                leaving(u)
            if target:
                was = roster.rows.get(u) or {}     # an account keeps the dates it already has
                ops.append({"op": "set_roster", "van_user_id": u, "status": "ours", "person": target["person_id"],
                            "effective_from": effective_from or was.get("effective_from"),
                            "effective_to": effective_to or was.get("effective_to")})
                who = target.get("_label") or _person_label(target, namer)
                words.append(f"{label(u)} joins {who} as another of their accounts.")
            else:
                f, la = (first_name, last_name) if (first_name or last_name) else names.clean_name(
                    *account_name(store, u), program.matching.our_tags)
                ref = f"new{u}"
                ops.append({"op": "new_person", "ref": ref, "first_name": f, "last_name": la, "office": office,
                            "role": role})
                ops.append({"op": "set_roster", "van_user_id": u, "status": "ours", "person": ref,
                            "effective_from": effective_from, "effective_to": effective_to})
                where = f"in {office}" if office else "with no office yet"
                words.append(f"{label(u)} becomes ours as a new person{_named(f, la, namer)}, {where} ({role})."
                             + (_would_count(doors_by_place(store, program, u, office), office)
                                if not (effective_from or effective_to) else ""))
    elif action in ("not_ours", "maybe"):
        for u in uids:
            if roster.person(u):
                leaving(u)
            ops.append({"op": "set_roster", "van_user_id": u, "status": action, "person": None,
                        "effective_from": None, "effective_to": None})
            words.append(f"{label(u)} is marked {'not ours' if action == 'not_ours' else 'maybe'}; its "
                         "knocks don't count.")
    elif action == "unmerge":
        for u in uids:
            p = roster.person(u)
            if not p:
                raise DecisionError(f"{label(u)} isn't ours, so there is nothing to unmerge")
            if len(roster.accounts_of.get(p["person_id"], [])) < 2:
                raise DecisionError(f"{label(u)} is {_person_label(p, namer)}'s only account")
            f, la = (first_name, last_name) if (first_name or last_name) else names.clean_name(
                *account_name(store, u), program.matching.our_tags)
            ref = f"new{u}"
            ops.append({"op": "new_person", "ref": ref, "first_name": f, "last_name": la,
                        "office": office or p["office"], "role": p["role"]})
            r = roster.rows[u]
            ops.append({"op": "set_roster", "van_user_id": u, "status": "ours", "person": ref,
                        "effective_from": r["effective_from"], "effective_to": r["effective_to"]})
            words.append(f"{label(u)} leaves {_person_label(p, namer)} and becomes its own person{_named(f, la, namer)}.")
    else:  # dates
        for u in uids:
            p = roster.person(u)
            if not p:
                raise DecisionError(f"{label(u)} isn't ours, so it has no dates to set")
            if p.get("by_rule"):
                raise DecisionError(f"{label(u)} counts by the rule; confirm it as ours first to give it dates")
            ops.append({"op": "set_roster", "van_user_id": u, "status": "ours", "person": p["person_id"],
                        "effective_from": effective_from, "effective_to": effective_to})
            span = f"from {effective_from or 'the start'} to {effective_to or 'open'}"
            words.append(f"{label(u)} counts for {_person_label(p, namer)} only {span}.")
    return {"action": action, "program": program.name, "van_user_ids": uids, "ops": ops, "would_change": words,
            "warnings": warnings, "stands": _stands(store, program.name, uids)}


def _stands(store: Store, program: str, uids: list[int] | None = None) -> Any:
    """What a preview was made against: these accounts' answers, or the program's latest decision for a plan about all of
    them. An answer about somebody else in between doesn't matter to the first kind."""
    if uids is None:
        return (store.one("SELECT max(decision_id) AS n FROM decisions WHERE program = ?", program) or {}).get("n")
    rows = {x["van_user_id"]: x for x in store.roster(program)}
    return [rows.get(u) for u in uids]


def _on(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d:%b} {d.day}"


def plan_rule(store: Store, program: Program, rule: dict[str, Any] | None, new_accounts: str = "count",
              data_through: str | None = None) -> dict[str, Any]:
    """What saving this rule would change, in counts and words. Writes nothing. `rule` None clears it."""
    if new_accounts not in rl.NEW_ACCOUNTS:
        raise DecisionError("new_accounts is count (new matches count right away, flagged) or hold (wait for a "
                            "person)")
    rule = rl.normalize(rule) if rule is not None else None
    if rule is not None and not rl.is_set(rule):
        raise DecisionError("type the program prefix, like NSF_")
    before, after = Roster(store, program), Roster(store, program, rule=rule, new_accounts=new_accounts)
    was, now = before.by_rule, after.by_rule
    words = []
    if rule is None:
        words.append(f"Clear {program.name}'s rule. {plural(len(was), 'account')} it matched stop counting unless a person "
                     "confirmed them.")
    else:
        words.append(f"Save {program.name}'s rule: {rl.describe(rule, store)}.")
        words.append(f"It counts {plural(len(now), 'account')} no person has decided"
                     + (f" ({len(now - was)} more, {len(was - now)} fewer than now)." if before.rule else "."))
        held = sum(1 for c in after.claims.values() if c == "held_new")
        contested = sum(1 for c in after.claims.values() if c == "contested")
        if contested:
            words.append(f"{plural(contested, 'account')} another program's rule also matches count for neither until a person "
                         "decides.")
        words.append("New accounts that match later " + ("count right away, flagged as new."
                                                          if new_accounts == "count" else
                                                          "wait for a person to confirm them.")
                     + (f" {held} are held now." if held else ""))
        decided = sum(1 for u in after.matched if u in after.rows)
        if decided:
            words.append(f"{plural(decided, 'matching account')} a person already decided keep that decision.")
    committee = program.committee_id
    op = {"op": "set_rule", "rule": rule, "new_accounts": new_accounts, "committee_id": committee,
          "data_through": data_through or rl.data_through(store, committee)}
    return {"action": "rule", "program": program.name, "van_user_ids": sorted(now ^ was), "ops": [op],
            "would_change": words, "warnings": [], "stands": _stands(store, program.name)}


def plan_roster(store: Store, program: Program, selected: dict[int, int], *, offices: dict[int, str | None] | None = None,
                roles: dict[int, str] | None = None, rest_not_ours: bool = True, rule: dict[str, Any] | None = None,
                new_accounts: str = "count") -> dict[str, Any]:
    """What saving a picked roster would change: one person per group of picked accounts (`selected` maps
    each account to the account standing for its person), the rest marked not ours if asked, and the rule
    for new accounts set or cleared. Writes nothing; applied as one decision, so one undo puts it all back."""
    if new_accounts not in rl.NEW_ACCOUNTS:
        raise DecisionError("new_accounts is count or hold")
    offices, roles = offices or {}, roles or {}
    for root, office in offices.items():
        if office and office not in program.offices:
            raise DecisionError(f"{office} isn't an office of {program.name}: {', '.join(program.offices)}")
    current = Roster(store, program)
    seen = seen_accounts(store, program.committee_id)
    groups: dict[int, list[int]] = defaultdict(list)
    for uid, root in selected.items():
        groups[root].append(uid)
    ops: list[dict[str, Any]] = []
    words: list[str] = []
    kept, made = 0, 0
    leaving_people: set[int] = set()
    for root, uids in sorted(groups.items()):
        uids = sorted(uids)
        people = {current.rows[u]["person_id"] for u in uids if current.status(u) == "ours"}
        if len(people) == 1 and len([u for u in uids if current.status(u) == "ours"]) == len(uids):
            pid = next(iter(people))
            if sorted(current.accounts_of.get(pid, [])) == uids:
                kept += 1
                continue
        for u in uids:
            if current.status(u) == "ours":
                leaving_people.add(current.rows[u]["person_id"])
        f0, l0 = account_name(store, root)
        tag = rl.tag_of(f"{f0 or ''} {l0 or ''}")
        first, last = names.clean_name(f0, l0, tuple(program.matching.our_tags) + ((tag,) if tag else ()))
        role = roles.get(root) or "canvasser"
        if role not in ROLES:
            raise DecisionError(f"role must be one of {', '.join(ROLES)}")
        ref = f"new{root}"
        ops.append({"op": "new_person", "ref": ref, "first_name": first or None, "last_name": last or None,
                    "office": offices.get(root) or None, "role": role})
        for u in uids:
            was = current.rows.get(u) or {}
            keep = was if was.get("status") == "ours" else {}     # an account keeps the dates it already has
            ops.append({"op": "set_roster", "van_user_id": u, "status": "ours", "person": ref,
                        "effective_from": keep.get("effective_from"), "effective_to": keep.get("effective_to")})
        made += 1
    out = sorted(u for u in seen | set(current.rows) if u not in selected)
    marked = 0
    for u in out:
        status = current.status(u)
        if status == "ours":
            leaving_people.add(current.rows[u]["person_id"])
        if status == "ours" or (rest_not_ours and status != "not_ours"):
            ops.append({"op": "set_roster", "van_user_id": u, "status": "not_ours", "person": None,
                        "effective_from": None, "effective_to": None})
            marked += 1
    for pid in sorted(leaving_people):  # their accounts moved to a new person or were left out
        ops.append({"op": "deactivate_person", "person_id": pid})
    people_n = len(groups)
    words.append(f"{program.name}'s roster: {plural(people_n, 'person', 'people')} on {plural(len(selected), 'account')}"
                 + (f" ({made} added or changed, {kept} as they were)." if kept else "."))
    if marked:
        words.append(f"{plural(marked, 'account')} you didn't pick are marked not yours.")
    saved = current.rule_saved
    rule = rl.normalize(rule) if rule is not None else None
    if rl.is_set(rule):
        ops.append({"op": "set_rule", "rule": rule, "new_accounts": new_accounts, "committee_id": program.committee_id,
                    "data_through": None})
        words.append(f"New accounts later: {rl.describe(rule, store)} "
                     + ("count right away, marked new." if new_accounts == "count" else "wait for you to confirm."))
    elif saved:
        ops.append({"op": "set_rule", "rule": None, "new_accounts": "count", "committee_id": program.committee_id,
                    "data_through": None})
        words.append("No rule for new accounts: the saved one is cleared, so new accounts aren't added on their own.")
    else:
        words.append("No rule for new accounts: they count once you add them.")
    return {"action": "roster", "program": program.name, "van_user_ids": sorted(selected), "ops": ops,
            "would_change": words, "warnings": [], "stands": _stands(store, program.name)}


def plan_reset(store: Store, program: Program) -> dict[str, Any]:
    """Start over: every pick of the program cleared and its rule removed, as one decision one undo puts back. The
    accounts on the record stay as they are, one a person marked not ours included. Writes nothing."""
    current = Roster(store, program)
    picks = [u for u in sorted(current.rows) if u not in current.made]
    ops: list[dict[str, Any]] = [{"op": "clear_roster", "van_user_id": u} for u in picks]
    stay = {current.rows[u]["person_id"] for u in current.made if u in current.rows}
    people = sorted(pid for pid in current.people if pid > 0 and pid not in stay)   # not the rule's stand ins
    ops += [{"op": "deactivate_person", "person_id": pid} for pid in people]
    if current.rule_saved:
        ops.append({"op": "set_rule", "rule": None, "new_accounts": "count", "committee_id": program.committee_id,
                    "data_through": None})
    if not ops:
        raise DecisionError(f"{program.name}'s roster is already empty" if not current.made else
                            f"nothing was picked for {program.name}: every account is from the account record")
    counted = current.ours() - set(current.made)
    words = [f"Start over: {program.name}'s roster is cleared ({len(people)} people, {len(picks)} account "
             "decisions)" + (" and its rule removed." if current.rule_saved else "."),
             f"{plural(len(counted), 'account')} stop counting. "
             + (f"The {plural(len(current.made), 'account')} from the account record stay." if current.made else
                "Nothing counts until you pick the roster again.")]
    return {"action": "reset", "program": program.name, "van_user_ids": sorted(counted), "ops": ops,
            "would_change": words, "warnings": [], "stands": _stands(store, program.name)}


def decisions_of(store: Store, program: str) -> list[dict[str, Any]]:
    """The program's log, oldest first. An import of a file with two programs in it used to be logged once, under both
    names; it's in both logs, marked `shared`."""
    out = []
    for d in store.rows("SELECT * FROM decisions WHERE program = ? OR action = 'import' ORDER BY decision_id", program):
        shared = d["program"] != program
        if not shared or any((c["table"] == "roster" and c["key"][0] == program)
                             or (c["table"] == "people" and (c["after"] or {}).get("program") == program)
                             for c in json.loads(d["changes"])):
            out.append(d | {"shared": shared})
    return out


SHARED = "is an import of more than one program, logged as one by an earlier version, so it can't be undone"


def _refuse_if_built_on(store: Store, program: Program, d: dict[str, Any], later: list[dict[str, Any]],
                        namer: Namer | None = None) -> None:
    """Refuse to undo `d` while a later decision rests on it, naming the latest one to undo first. Undoing it anyway would
    leave an account ours with no person behind it, and its doors would drop out of the count unsaid. A later read of the
    account record that touched the same accounts is checked first: it can't be undone, so neither can `d`."""
    def touched(cs: list[dict[str, Any]]) -> set[tuple[str, str]]:
        return {(c["table"], json.dumps(c["key"])) for c in cs}

    changes = json.loads(d["changes"])
    keys = touched(changes)
    made = {c["key"] for c in changes if c["table"] == "people" and c["before"] is None}
    back_to = {c["before"]["person_id"] for c in changes if c["table"] == "roster" and c["before"]} - {None}

    def person(pid: int) -> str:
        p = store.one("SELECT first_name, last_name FROM people WHERE person_id = ?", pid) or {}
        return _new_name(p.get("first_name"), p.get("last_name"), namer) or f"person {pid}"

    def account(uid: int) -> str:
        return _new_name(*names.clean_name(*account_name(store, uid), program.matching.our_tags), namer) or f"VAN user {uid}"

    for x in later:
        if x["action"] != "accounts":
            continue
        both = [c["key"][1] for c in json.loads(x["changes"]) if c["table"] == "roster" and touched([c]) <= keys]
        if both:
            raise DecisionError(f"the account record put {precincts.and_([account(u) for u in both])} on the roster after "
                                "this, and reading it can't be undone, so this can't be either. Mark an account not ours "
                                "instead")
    for x in reversed(later):
        theirs = json.loads(x["changes"])
        n = x["decision_id"]
        if keys & touched(theirs):
            if x["shared"]:
                raise DecisionError(f"decision {n} changed the same accounts later. It {SHARED}, and neither can this. Make "
                                    "a new decision for the account instead")
            raise DecisionError(f"decision {n} changed the same accounts later; undo it first")
        joined: dict[int, list[str]] = defaultdict(list)       # accounts put under a person this decision made
        for c in theirs:
            if c["table"] == "roster" and c["after"] and c["after"]["person_id"] in made:
                joined[c["after"]["person_id"]].append(account(c["key"][1]))
        if joined:
            words = precincts.and_([f"{precincts.and_(who)} {'was' if len(who) == 1 else 'were'} merged into {person(pid)}"
                                    for pid, who in joined.items()])
            raise DecisionError(f"{words} after this. Undo that merge first (decision {n}), then undo this")
        gone = [c["key"] for c in theirs if c["table"] == "people" and c["key"] in back_to and not c["after"]["active"]]
        if gone:                                                # the person an account would go back to
            raise DecisionError(f"{precincts.and_([person(pid) for pid in gone])} came off the roster after this. Undo that "
                                f"first (decision {n}), then undo this")


def _plan_undo(store: Store, program: Program, decision_id: int | None, namer: Namer | None = None) -> dict[str, Any]:
    standing = [d for d in decisions_of(store, program.name) if d["undone_by"] is None and d["action"] != "undo"]
    open_ = [d for d in standing if d["action"] != "accounts"]
    if decision_id is not None and store.one("SELECT 1 AS x FROM decisions WHERE decision_id = ? AND action = 'accounts'",
                                             int(decision_id)):
        raise DecisionError("that is the account record being read, not a decision; mark an account not ours instead")
    if not open_:
        raise DecisionError(f"no decision to undo for {program.name}")
    d = open_[-1] if decision_id is None else next((x for x in open_ if x["decision_id"] == int(decision_id)), None)
    if d is None:
        raise DecisionError(f"decision {decision_id} isn't one of {program.name}'s open decisions")
    if d["shared"]:
        raise DecisionError(f"decision {d['decision_id']} {SHARED}. Decide the accounts one at a time instead, or name an "
                            "earlier decision to undo")
    _refuse_if_built_on(store, program, d, [x for x in standing if x["decision_id"] > d["decision_id"]], namer)
    accounts = json.loads(d["accounts"] or "[]")
    was = about(store, d["action"], accounts, namer) + "." if namer else \
        " ".join(json.loads(d.get("detail") or "{}").get("words") or [])
    return {"action": "undo", "program": program.name, "van_user_ids": accounts,
            "ops": [{"op": "undo", "decision_id": d["decision_id"]}],
            "would_change": [f"Undo decision {d['decision_id']} ({ACTION_WORDS.get(d['action'], d['action']).lower()}, by "
                             f"{names.signed(d['reviewer'], namer) or 'a reviewer'} on {_on(d['decided_at'][:10])}): put back what it changed."
                             + (f" It was: {was[:200]}" if was else "")],
            "warnings": []}


_LETTERS = str.maketrans("0123456789", "ghijklmnop")


def token(secret: bytes, plan: dict[str, Any], reason: str, reviewer: str) -> str:
    """Ties a confirmation to this exact plan, reason and reviewer, and to how things stood when it was previewed, so one
    preview saves once and an old one doesn't save over a newer answer. Letters only: a run of digits can look like a phone
    number, which the privacy scrub on every tool result would take out, and then the Confirm fails."""
    body = json.dumps([plan["ops"], plan["program"], plan.get("stands"), reason, reviewer], sort_keys=True, default=str).encode()
    return hmac.new(secret, body, hashlib.sha256).hexdigest()[:16].translate(_LETTERS)


def apply_decision(store: Store, plan: dict[str, Any], reason: str, reviewer: str, via: str) -> int:
    """Apply a planned decision in one transaction and log it with what it changed."""
    if not reason.strip() or not reviewer.strip():
        raise DecisionError("every decision needs a reviewer and a reason")
    at = store.now()
    changes: list[dict[str, Any]] = []
    refs: dict[str, int] = {}
    program = plan["program"]
    with store.tx() as db:
        def row(table: str, key: Any) -> dict[str, Any] | None:
            if table == "people":
                r = db.execute("SELECT * FROM people WHERE person_id = ?", (key,)).fetchone()
            elif table == "van_users":
                r = db.execute("SELECT * FROM van_users WHERE van_user_id = ?", (key,)).fetchone()
            elif table == "accounts":
                r = db.execute("SELECT * FROM accounts WHERE program = ? AND van_user_id = ?", tuple(key)).fetchone()
            else:
                r = db.execute("SELECT * FROM roster WHERE program = ? AND van_user_id = ?", tuple(key)).fetchone()
            return dict(r) if r else None

        for op in plan["ops"]:
            if op["op"] == "new_person":
                cur = db.execute("INSERT INTO people (program, first_name, last_name, office, role, created_at) "
                                 "VALUES (?,?,?,?,?,?)", (program, op["first_name"], op["last_name"], op["office"],
                                                          op["role"], at))
                refs[op["ref"]] = int(cur.lastrowid or 0)
                changes.append({"table": "people", "key": refs[op["ref"]], "before": None,
                                "after": row("people", refs[op["ref"]])})
            elif op["op"] == "deactivate_person":
                before = row("people", op["person_id"])
                db.execute("UPDATE people SET active = 0 WHERE person_id = ?", (op["person_id"],))
                changes.append({"table": "people", "key": op["person_id"], "before": before,
                                "after": row("people", op["person_id"])})
            elif op["op"] == "set_roster":
                key = [program, op["van_user_id"]]
                before = row("roster", key)
                person = refs.get(op["person"], op["person"]) if isinstance(op["person"], str) else op["person"]
                db.execute("INSERT OR REPLACE INTO roster (program, van_user_id, status, person_id, effective_from, "
                           "effective_to, note, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                           (program, op["van_user_id"], op["status"], person, op["effective_from"],
                            op["effective_to"], reason[:200], at))
                changes.append({"table": "roster", "key": key, "before": before, "after": row("roster", key)})
            elif op["op"] == "add_account":
                uid = op["van_user_id"]
                db.execute("INSERT INTO accounts (program, van_user_id, person_id, van_name, office, made_by, made_on) "
                           "VALUES (?,?,?,?,?,?,?)",
                           (program, uid, refs[op["person"]], op["van_name"], op["office"], op["made_by"], op["made_on"]))
                changes.append({"table": "accounts", "key": [program, uid], "before": None,
                                "after": row("accounts", [program, uid])})
                before = row("van_users", uid)
                if before is None:      # VAN hasn't shown this account's name yet
                    db.execute("INSERT INTO van_users (van_user_id, first_name, last_name, seen_on) VALUES (?,?,?,?)",
                               (uid, op["first_name"], op["last_name"], op["made_on"]))
                    changes.append({"table": "van_users", "key": uid, "before": None, "after": row("van_users", uid)})
            elif op["op"] == "clear_roster":
                key = [program, op["van_user_id"]]
                before = row("roster", key)
                db.execute("DELETE FROM roster WHERE program = ? AND van_user_id = ?", tuple(key))
                changes.append({"table": "roster", "key": key, "before": before, "after": None})
            elif op["op"] == "set_rule":
                before = _rule_row(db, program)
                if op["rule"] is None:
                    db.execute("DELETE FROM rules WHERE program = ?", (program,))
                else:
                    db.execute("INSERT OR REPLACE INTO rules (program, committee_id, rule, new_accounts, saved_at, "
                               "saved_by, data_through) VALUES (?,?,?,?,?,?,?)",
                               (program, op["committee_id"], json.dumps(op["rule"], sort_keys=True), op["new_accounts"],
                                at, reviewer, op["data_through"]))
                changes.append({"table": "rules", "key": program, "before": before, "after": _rule_row(db, program)})
            elif op["op"] == "undo":
                d = db.execute("SELECT * FROM decisions WHERE decision_id = ?", (op["decision_id"],)).fetchone()
                for c in reversed(json.loads(d["changes"])):
                    _restore(db, c)
                    changes.append({"table": c["table"], "key": c["key"], "before": c["after"], "after": c["before"]})
        detail = {"words": plan["would_change"], "before": plan.get("before") or _said(db, changes, "before"),
                  "after": plan.get("after") or _said(db, changes, "after")}
        cur = db.execute("INSERT INTO decisions (decided_at, reviewer, action, program, accounts, changes, reason, via, "
                         "detail) VALUES (?,?,?,?,?,?,?,?,?)",
                         (at, reviewer, plan["action"], program, json.dumps(plan["van_user_ids"]), json.dumps(changes),
                          reason, via, json.dumps(detail)))
        decision_id = int(cur.lastrowid or 0)
        for op in plan["ops"]:
            if op["op"] == "undo":
                db.execute("UPDATE decisions SET undone_by = ? WHERE decision_id = ?", (decision_id, op["decision_id"]))
    return decision_id


def _said(db, changes: list[dict[str, Any]], side: str) -> list[str]:
    """How things stood before or after a decision, one line per account it touched (or one count for many)."""
    out = []
    for c in changes:
        row = c[side]
        if c["table"] == "rules":
            out.append(f"Prefix: {json.loads(row['rule']).get('prefix')}" if row else "No prefix saved")
        elif c["table"] == "roster":
            uid = c["key"][1]
            name = db.execute("SELECT first_name, last_name FROM van_users WHERE van_user_id = ?", (uid,)).fetchone()
            label = " ".join(x for x in (name or ()) if x) or f"VAN user {uid}"
            if row is None:
                out.append(f"{label}: not on the roster")
            elif row["status"] != "ours":
                out.append(f"{label}: {row['status'].replace('_', ' ')}")
            else:
                p = db.execute("SELECT * FROM people WHERE person_id = ?", (row["person_id"],)).fetchone()
                out.append(f"{label}: ours, {p['first_name']} {p['last_name']}, {p['office'] or 'no office'}"
                           + (f", from {_on(row['effective_from'])}" if row["effective_from"] else ""))
    return out if len(out) <= 6 else [*out[:5], f"and {len(out) - 5} more"]


def _rule_row(db, program: str) -> dict[str, Any] | None:
    r = db.execute("SELECT * FROM rules WHERE program = ?", (program,)).fetchone()
    return dict(r) if r else None


def _restore(db, change: dict[str, Any]) -> None:
    before = change["before"]
    if change["table"] == "rules":
        db.execute("DELETE FROM rules WHERE program = ?", (change["key"],))
        if before is not None:
            db.execute("INSERT INTO rules (program, committee_id, rule, new_accounts, saved_at, saved_by, data_through) "
                       "VALUES (?,?,?,?,?,?,?)", (before["program"], before["committee_id"], before["rule"],
                                                  before["new_accounts"], before["saved_at"], before["saved_by"],
                                                  before["data_through"]))
        return
    if change["table"] == "people":
        if before is None:
            db.execute("UPDATE people SET active = 0 WHERE person_id = ?", (change["key"],))
        else:
            db.execute("UPDATE people SET first_name=?, last_name=?, office=?, role=?, active=? WHERE person_id=?",
                       (before["first_name"], before["last_name"], before["office"], before["role"], before["active"],
                        change["key"]))
        return
    if change["table"] != "roster":         # the account record and VAN's names are only ever read
        raise DecisionError(f"a change to {change['table']} can't be undone")
    program, uid = change["key"]
    if before is None:
        db.execute("DELETE FROM roster WHERE program = ? AND van_user_id = ?", (program, uid))
    else:
        db.execute("INSERT OR REPLACE INTO roster (program, van_user_id, status, person_id, effective_from, "
                   "effective_to, note, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                   (program, uid, before["status"], before["person_id"], before["effective_from"],
                    before["effective_to"], before["note"], before["updated_at"]))
