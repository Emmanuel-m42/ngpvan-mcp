"""What the data says about each account, loaded once, for the pages and tools that show accounts.

Nothing here changes the roster or a count, and nothing here guesses
whose an account is or who is behind it. It reads the committee's Contact
History and MiniVAN exports and gives each account its doors, days, lists
and plain facts worth seeing (entries by hand, late syncs, rolled back
knocks), with its standing on the program's roster.
"""

from __future__ import annotations

from collections import Counter as Tally
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from functools import cached_property
from typing import Any

from . import precincts, strays
from . import rules as rl
from .names import Namer, plural, signed
from .programs import Program
from .roster import SAVED, DecisionError, Roster, plan_roster, seen_accounts
from .store import Store



@dataclass
class Day:
    doors: int = 0
    times: list[int] = field(default_factory=list)                 # minutes after midnight, phone knocks


@dataclass
class Account:
    uid: int
    first: str | None = None
    last: str | None = None
    days: dict[str, Day] = field(default_factory=dict)
    doors: int = 0                    # every door knocked, wherever it was
    out_of_target: int = 0            # of those, the ones in a precinct on no office's list
    by_input: Tally = field(default_factory=Tally)
    other_contacts: int = 0
    entered_for_others: int = 0
    self_entered: int = 0
    late_sync: int = 0
    late_sync_max_days: int = 0
    retracted: int = 0
    exports: list[int] = field(default_factory=list)
    lists_made: int = 0

    @property
    def door_days(self) -> list[str]:
        return sorted(d for d, v in self.days.items() if v.doors)

    @property
    def first_day(self) -> str | None:
        return self.door_days[0] if self.door_days else None

    @property
    def last_day(self) -> str | None:
        return self.door_days[-1] if self.door_days else None


def _minute(ts: str | None) -> int | None:
    if not ts or len(ts) < 16:
        return None
    return int(ts[11:13]) * 60 + int(ts[14:16])


def _day_words(d: str | None) -> str:
    if not d:
        return "never"
    x = date.fromisoformat(d)
    return f"{x:%a} {x:%b} {x.day}"


def _join(items: list[str], limit: int = 4) -> str:
    items = [i for i in dict.fromkeys(items) if i]
    if len(items) > limit:
        return ", ".join(items[:limit]) + f" and {len(items) - limit} more"
    return ", ".join(items)


class Facts:
    """Every account one program's pages and tools show, loaded once."""

    def __init__(self, store: Store, program: Program, programs: list[Program], namer: Namer, *,
                 rule: Any = SAVED, new_accounts: str | None = None, selection: dict[int, int] | None = None) -> None:
        self.store, self.p, self.namer = store, program, namer
        self.roster = Roster(store, program, rule=rule, new_accounts=new_accounts, selection=selection)
        self.elsewhere = self.roster.elsewhere
        self.strays = strays.find(store, program, self.roster)
        self.entry_types = set(program.bulk_input_types) | {"Manual"}
        self.facts: dict[int, Account] = {}
        self.seen = seen_accounts(store, program.committee_id)
        self._load()

    # -- loading ---------------------------------------------------------

    def f(self, uid: int) -> Account:
        """What's known of an account: nothing, for one the data doesn't have. Asking never adds one."""
        return self.facts.get(uid) or Account(uid)

    def _add(self, uid: int) -> Account:
        return self.facts.setdefault(uid, Account(uid))

    def _load(self) -> None:
        p, store = self.p, self.store
        ctypes, inputs = store.lookup("contact_type"), store.lookup("input_type")
        for u in store.rows("SELECT * FROM van_users"):
            x = self._add(u["van_user_id"])
            x.first, x.last = u["first_name"], u["last_name"]
        for uid, r in self.roster.rows.items():
            person = self.roster.people.get(r["person_id"]) if r["person_id"] else None
            x = self._add(uid)
            if x.first is None and x.last is None and person:
                x.first, x.last = person["first_name"], person["last_name"]
        where, office_of = store.precincts() if p.precincts else {}, p.office_of_precinct
        rows = store.tuples(
            "SELECT canvassed_by, created_by, canvass_date, created_date, date_canvassed, input_type_id, "
            "contact_type_id, deleted, van_id FROM contacts WHERE committee_id = ?", p.committee_id)
        for by, made_by, day, made_day, when, input_id, ctype, deleted, voter in rows:
            if by is None:
                continue
            x = self._add(int(by))
            if made_by is not None and made_by != by:
                self._add(int(made_by)).entered_for_others += 1
            if not p.is_door(ctypes.get(ctype), inputs.get(input_id)):
                x.other_contacts += 1
                continue
            if deleted:
                x.retracted += 1
                continue
            x.doors += 1
            x.out_of_target += where.get(voter) is not None and where[voter] not in office_of
            x.by_input[inputs.get(input_id, str(input_id))] += 1
            d = x.days.setdefault(day, Day())
            d.doors += 1
            if inputs.get(input_id, "") in self.entry_types:
                if made_by == by:
                    x.self_entered += 1
            else:
                m = _minute(when)
                if m is not None:
                    d.times.append(m)
            if made_day and day and made_day > day:
                x.late_sync += 1
                x.late_sync_max_days = max(x.late_sync_max_days,
                                           (date.fromisoformat(made_day) - date.fromisoformat(day)).days)
        self.exports: dict[int, dict[str, Any]] = {}
        for e in store.rows("SELECT * FROM minivan_exports ORDER BY export_id"):
            e["day"] = (e["date_created"] or "")[:10]
            e["canvassers"] = []
            self.exports[e["export_id"]] = e
            if e["created_by"] is not None:
                self._add(int(e["created_by"])).lists_made += 1
        for c in store.rows("SELECT export_id, van_user_id FROM minivan_canvassers ORDER BY export_id, van_user_id"):
            e = self.exports.get(c["export_id"])
            if e:
                e["canvassers"].append(c["van_user_id"])
                self._add(c["van_user_id"]).exports.append(c["export_id"])
        for uid in self.seen:
            self._add(uid)

    # -- names -------------------------------------------------------------

    def name(self, uid: int) -> str:
        """The account as VAN shows it, through the privacy policy."""
        x = self.f(uid)
        return self.namer(x.first, x.last) or f"VAN user {uid}"

    def raw(self, uid: int) -> str:
        x = self.f(uid)
        return " ".join(p for p in ((x.first or "").strip(), (x.last or "").strip()) if p)

    def person_name(self, person: dict[str, Any]) -> str:
        return self.namer(person["first_name"], person["last_name"]) or f"person {person['person_id']}"

    def made(self, uid: int) -> dict[str, Any] | None:
        """An account's row on the account record, its two names through the privacy policy."""
        m = self.roster.made.get(uid)
        if m is None:
            return None
        first, _, last = m["van_name"].partition(" ")
        return m | {"van_name": self.namer(first, last) or f"VAN user {uid}",
                    "made_by": m["made_by"] and (signed(m["made_by"], self.namer) or "not shown")}

    def who(self, uid: int) -> str:
        """The roster person's name if the account is ours, else the account name."""
        p = self.roster.person(uid)
        return self.person_name(p) if p else self.name(uid)

    # -- what each account shows -------------------------------------------

    def context(self, uid: int) -> list[str]:
        """Facts worth seeing about an account, in plain words."""
        x = self.f(uid)
        out = []
        if x.doors:
            phone = sum(n for k, n in x.by_input.items() if k not in self.entry_types)
            out.append(f"{x.doors} doors on {plural(len(x.door_days), 'day')}, {_day_words(x.first_day)} to "
                       f"{_day_words(x.last_day)}" + ("" if phone == x.doors else f"; {x.doors - phone} entered "
                                                      "by hand or upload, not on a phone"))
        if not any(v.times for v in x.days.values()):
            if x.entered_for_others or x.self_entered or x.other_contacts:
                out.append("no MiniVAN knocks: entries by hand or upload and calls only (a staff account?)")
        if x.entered_for_others:
            out.append(f"entered {plural(x.entered_for_others, 'contact')} under other accounts' names (CreatedBy is this "
                       "account, CanvassedBy is someone else)")
        if x.lists_made:
            out.append(f"made {plural(x.lists_made, 'MiniVAN list')}")
        if x.late_sync:
            out.append(f"{plural(x.late_sync, 'knock')} synced after the day they were knocked (up to "
                       f"{plural(x.late_sync_max_days, 'day')} later); they count on the knock date")
        if x.retracted:
            out.append(f"{plural(x.retracted, 'knock')} rolled back or deleted in VAN; they don't count")
        if x.other_contacts:
            out.append(f"{plural(x.other_contacts, 'contact')} that aren't doors (calls, texts)")
        return out

    def summary(self, uid: int) -> dict[str, Any]:
        x = self.f(uid)
        return {"van_user_id": uid, "name": self.name(uid), "first_day": x.first_day, "last_day": x.last_day,
                "days_knocked": len(x.door_days), "doors": x.doors} | (
                    {precincts.OUT_BUCKET: x.out_of_target} if x.out_of_target else {})

    def status_words(self, uid: int) -> str:
        p = self.roster.person(uid)
        if p and p.get("by_rule"):
            return "ours by the rule" + (", new" if self.roster.is_new(uid) else "")
        if p:
            return f"ours: {self.person_name(p)}"
        claim = self.roster.claim(uid)
        if claim == "held_new":
            return "new, matched the rule, held for you to confirm"
        if claim == "contested":
            return f"matched by your rule and {_join(self.roster.claimed_by[uid])}'s; counts for neither yet"
        if uid in self.elsewhere and self.roster.status(uid) is None:
            return f"on {self.elsewhere[uid]}'s roster"
        return {"not_ours": "not ours", "maybe": "maybe"}.get(
            self.roster.status(uid) or "", "not reviewed yet" if uid in self.strays else "not on the roster")

    def stray(self, uid: int) -> dict[str, Any]:
        """Someone to ask about: what was seen, who they walk with, and the office that makes likely."""
        s = self.strays[uid]
        return strays.as_dict(s, self.name(uid), [self.who(m) for m in s.mates[:3]]) | {
            "last_day": self.f(uid).last_day}

    def list_names(self, uid: int) -> list[str]:
        """The lists an account was sent, by name with the day and number taken out."""
        return [rl.list_pattern(self.exports[e]["name"]) for e in self.f(uid).exports if e in self.exports]

    def office_guess(self, uids: list[int]) -> str | None:
        """The office whose precincts hold most of these accounts' doors, or most of the doors on the lists they made.
        With no precinct tracker, the office named in most of their lists. A default the person can change, never
        used to count."""
        votes: Tally = Tally()
        if self.p.precincts:
            for u in uids:
                votes.update(self._by_place[0].get(u, {}))
            if not votes:
                lists = self._by_place[1]
                votes.update(o for e, x in self.exports.items() if x["created_by"] in uids
                             and (o := lists.get(e, ("", None))[1]))
            if votes:
                return votes.most_common(1)[0][0]
        for u in uids:
            names = self.list_names(u) + [rl.list_pattern(e["name"]) for e in self.exports.values()
                                          if e["created_by"] == u]
            for n in names:
                for o in self.p.offices:
                    if o.lower() in n.lower():
                        votes[o] += 1
        return votes.most_common(1)[0][0] if votes else None

    @cached_property
    def _by_place(self) -> tuple[dict[int, Tally], dict[int, tuple[str, str | None]]]:
        where, office = self.store.precincts(), self.p.office_of_precinct
        doors: dict[int, Tally] = defaultdict(Tally)
        for by, v in self.store.tuples("SELECT canvassed_by, van_id FROM contacts WHERE committee_id = ? AND "
                                       "deleted = 0 AND canvassed_by IS NOT NULL", self.p.committee_id):
            if o := office.get(where.get(v)):
                doors[by][o] += 1
        return doors, precincts.list_offices(self.store, self.p)

    def role_guess(self, uids: list[int]) -> str:
        xs = [self.f(u) for u in uids]
        return "organizer" if not any(x.doors for x in xs) and any(x.lists_made for x in xs) else "canvasser"

    def card(self, uid: int) -> dict[str, Any]:
        x = self.f(uid)
        lists = []
        for e in sorted((self.exports[i] for i in x.exports if i in self.exports), key=lambda e: e["day"])[-10:]:
            lists.append({"list": precincts.list_words(e["name"]).removeprefix("list "), "date": e["day"], "made_by": self.who(e["created_by"])
                          if e["created_by"] is not None else None,
                          "with": [self.who(c) for c in e["canvassers"] if c != uid][:8]})
        person = self.roster.person(uid)
        return self.summary(uid) | {
            "status": self.status_words(uid),
            "account_made": {"name_in_van": m["van_name"], "for_office": m["office"], "by": m["made_by"] or "not recorded",
                             "on": m["made_on"], "doors_count_from": m["made_on"]}
            if (m := self.made(uid)) else "not on the account record",
            **({"worth_asking": self.stray(uid)} if uid in self.strays else {}),
            "person_accounts": [self.summary(a) for a in self.roster.accounts_of.get(person["person_id"], [])]
            if person else None,
            "context": self.context(uid),
            "by_input_type": dict(x.by_input),
            "lists": lists,
        }


def plan_setup(store: Store, program: Program, programs: list[Program], rule: dict[str, Any]) -> dict[str, Any]:
    """Set up the roster by a rule, as the Roster tab saves it: the people already on it kept as they are, every
    account the rule picks added as its own person with an office and role guessed from its lists (changeable),
    and the rule kept for accounts that show up later. Nothing is marked not ours. Writes nothing."""
    rule = rl.normalize(rule)
    if not rl.is_set(rule):
        raise DecisionError("a rule needs the program prefix, like NSF_")
    current = Roster(store, program)
    fx = Facts(store, program, programs, lambda f, la: f"{f or ''} {la or ''}".strip())
    selected: dict[int, int] = {}
    offices: dict[int, str | None] = {}
    roles: dict[int, str] = {}
    for pid, uids in current.accounts_of.items():
        if pid < 0:                     # the saved rule's own picks are picked again below
            continue
        root = min(uids)
        for u in uids:
            selected[u] = root
        offices[root] = current.people[pid]["office"]
        roles[root] = current.people[pid]["role"]
    for u in sorted(rl.match(store, rule, program.committee_id)):
        if u in selected or u in current.elsewhere or current.status(u) is not None:
            continue
        selected[u] = u
        offices[u] = fx.office_guess([u])
        roles[u] = fx.role_guess([u])
    plan = plan_roster(store, program, selected, offices=offices, roles=roles, rest_not_ours=False, rule=rule,
                         new_accounts="count")
    for op in plan["ops"]:
        if op["op"] == "set_rule":
            op["data_through"] = rl.data_through(store, program.committee_id)
    return plan
