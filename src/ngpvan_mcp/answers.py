"""Counting what people said: survey answers and activist codes, by the same rule as doors.

Whose a record is comes first. It's the account VAN shows as its recorder;
when VAN shows none, the account on the knock it was recorded with; when
there is no such knock either, nobody knows, and it's in no count. Then it
counts the way a door does (`roster.Counter`): the account is on the
roster in its dates, it was at a door by the program's own rule, it isn't
from a rolled back knock, a training day or a shared list, and the voter's
precinct is on an office's list, which also says whose office it is.

People are counted, not records. A person is in a question once, by their
latest answer in the dates, so every percentage rests on the people who
answered that one question.

Which answers mean support is never worked out from their names. Only the
program's settings say (`programs.Survey`), and only for one question and
its second ask.
"""

from __future__ import annotations

import math
import re
from collections import Counter as Counted
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from itertools import combinations
from typing import Any

from .names import plain, plural, same
from .names import same_key as _key
from .precincts import NOT_LOOKED_UP, OUT_BUCKET, day_words
from .programs import MEANS, Program
from .roster import Attributed, Counter
from .store import CODES, SURVEY, Store

FEW = 30                                   # under this many people, a percentage says little
LIKELY, SURE = 1.96, 2.576                 # how far apart two shares are when chance alone gives it 1 time in 20, and in 100
APART = 15                                 # points a canvasser's share has to be from the rest to be worth a look
UNKNOWN = "unknown_recorder"
GONE = "gone"                              # taken back or rolled back, and by an account that wouldn't count anyway
BLANK = "blank"                            # would count, but VAN doesn't show the question, the answer or the code
NO_OFFICE = "no office yet"                # the canvasser has none and the voter's precinct gives none: in the program, in no office

# Why a record isn't in the count, in words that fit after "3 answers".
WHY = {
    "removed": "taken back in VAN later",
    "rolled_back": "from a knock that was rolled back",
    "away_from_door": "not recorded at a door (a call, a hand entry or an upload)",
    "excluded_training_day": "from a training day the program leaves out",
    "excluded_shared_list": "from a list the program shared with another group",
    OUT_BUCKET: "from a precinct on no office's list",
    "unreviewed": "by accounts that walk with the program's people and aren't reviewed yet",
    "held_new": "by new accounts waiting for a person to confirm",
    "contested": "by accounts two programs' rules both match",
    "maybe": "by accounts a person marked maybe",
    "outside_dates": "by the program's accounts, outside the dates the roster gives them",
    BLANK: "by the program's accounts, and VAN doesn't show what was recorded",
}
THEIRS = ("not_ours", "other_program", "not_on_roster")


@dataclass
class Said:
    """One record: an answer to a question, or a code applied."""

    row: dict[str, Any]
    bucket: str                            # "counted", or why it isn't
    day: str
    office: str | None = None
    precinct: str | None = None
    looked_up: bool = False                # with no precinct: True when VAN has none for them, False when nobody has looked yet
    person: dict[str, Any] | None = None   # the canvasser, on the roster
    elsewhere: bool = False                # VAN says it came from a call, a hand entry or an upload. A blank says nothing

    @property
    def blank(self) -> bool:
        """VAN doesn't show what was recorded: which question, which answer or which code."""
        return any(self.row[k] is None for k in ("question_id", "answer_id", "code_id") if k in self.row)

    @property
    def voter(self) -> Any:
        return self.row["van_id"] if self.row["van_id"] is not None else ("record", self.row["record_id"])

    @property
    def order(self) -> tuple[str, int]:
        return self.row["date_canvassed"] or self.row["k_at"] or self.day, self.row["record_id"]


@dataclass
class Heard:
    """A program's records of one kind in some dates, and the doors in the same dates."""

    said: list[Said]
    doors: list[Attributed]

    def counted(self) -> list[Said]:
        return [s for s in self.said if s.bucket == "counted"]

    def talks(self) -> list[Attributed]:
        """The counted conversations: doors where somebody was reached."""
        return [a for a in self.doors if a.counted and a.contact]

    def committees(self) -> list[Said]:
        """The records that are the program's committee's for sure, without those taken back."""
        return [s for s in self.said if s.bucket not in ("other_committee", "no_committee", GONE)]

    def traceable(self) -> bool:
        """False when VAN shows neither a recorder nor a knock for any of them, so nobody's count can be worked out."""
        ours = self.committees()
        return not ours or any(s.row["recorded_by"] is not None or s.row["k_id"] is not None for s in ours)


def hear(counter: Counter, p: Program, resource: str, start: str, end: str, doors: list[Attributed] | None = None) -> Heard:
    """Every record in the dates, and whether it counts."""
    doors = counter.classify(p.name, start, end) if doors is None else doors
    roster = counter.roster(p.name)
    training = {(a.row["canvassed_by"], a.row["canvass_date"]) for a in doors if a.bucket == "excluded_training_day"}
    said, to_place = [], []
    for row in counter.store.answers(resource, start, end):
        if row["van_id"] is None:
            row["van_id"] = row["k_van"]       # the person at the knock it was recorded with
        day = row["canvass_date"] or row["k_day"]
        committee = row["committee_id"] if row["committee_id"] is not None else row["k_committee"]
        uid = row["recorded_by"] if row["recorded_by"] is not None else row["k_by"]
        contact, by = (row[k] if row[k] is not None else row[f"k_{k.removesuffix('_id')}"] for k in ("contact_type_id", "input_type_id"))
        at_a_door = p.is_door(counter.contact_types.get(contact), counter.input_types.get(by))
        s = Said(row, "counted", day, elsewhere=not at_a_door and (contact is not None or by is not None))
        said.append(s)
        taken_back = "removed" if row["deleted"] else "rolled_back" if row["k_deleted"] else None
        if committee != p.committee_id:
            s.bucket = "other_committee" if committee is not None else GONE if taken_back else "no_committee"
            continue
        if uid is None:
            s.bucket = GONE if taken_back else UNKNOWN
            continue
        a = counter.whose(p, roster, {"canvassed_by": uid, "canvass_date": day, "van_id": row["van_id"], "deleted": 0})
        s.person = a.person
        if not a.counted:
            s.bucket = GONE if taken_back else a.bucket      # never waiting for a review: reviewing the account wouldn't bring it back
            continue
        s.office = a.office
        if taken_back:
            s.bucket = taken_back
        elif not at_a_door:
            s.bucket = "away_from_door"
        elif (uid, day) in training:
            s.bucket = "excluded_training_day"
        else:
            to_place.append((s, a))
    counter.place(p, [a for _, a in to_place])
    for s, a in to_place:
        s.office, s.precinct, s.looked_up = a.office, a.precinct, a.placement not in (None, NOT_LOOKED_UP)
        if not a.counted:
            s.bucket = a.bucket
        elif s.blank:
            s.bucket = BLANK
        else:
            s.office = s.office or NO_OFFICE
    return Heard(said, doors)


def latest(rows: Iterable[Said], per: Any = lambda s: s.voter) -> list[Said]:
    """One record for each person (or for each person and something else), the last one."""
    last: dict[Any, Said] = {}
    for s in sorted(rows, key=lambda s: s.order):
        last[per(s)] = s
    return list(last.values())


def asked_twice(rows: Iterable[Said]) -> tuple[int, int]:
    """People with two answers to one question on one day, as when a script asks it again after a pitch, and how many of
    them changed their answer."""
    days: dict[Any, list[Said]] = defaultdict(list)
    for s in sorted(rows, key=lambda s: s.order):
        days[(s.voter, s.day)].append(s)
    twice = {k: v for k, v in days.items() if len(v) > 1}
    return len({v for v, _ in twice}), len({k[0] for k, v in twice.items() if v[0].row["answer_id"] != v[-1].row["answer_id"]})


# -- shares and chance --------------------------------------------------------


def percent(k: int, n: int) -> int | None:
    """A whole percentage, halves up."""
    return (200 * k + n) // (2 * n) if n else None


def percent_words(k: int, n: int) -> str:
    x = percent(k, n)
    return "under 1%" if k and not x else f"{x or 0}%"


def beyond_chance(k1: int, n1: int, k2: int, n2: int, how_sure: float = LIKELY) -> bool | None:
    """Are two shares further apart than chance alone would give? None when there are too few people to say."""
    if min(n1, n2) < FEW:
        return None
    if k1 * n2 == k2 * n1:
        return False
    both = (k1 + k2) / (n1 + n2)
    if min(both, 1 - both) * min(n1, n2) < 5:
        return None
    return abs(k1 / n1 - k2 / n2) / math.sqrt(both * (1 - both) * (1 / n1 + 1 / n2)) > how_sure


def far_apart(k1: int, n1: int, k2: int, n2: int) -> bool:
    """Are two shares at least APART points from each other? Worked out from the counts: rounded first, 14.2 can look like 15."""
    return 100 * abs(k1 * n2 - k2 * n1) >= APART * n1 * n2 > 0


# -- weeks ----------------------------------------------------------------------


def monday(day: str) -> str:
    d = date.fromisoformat(day)
    return (d - timedelta(days=d.weekday())).isoformat()


def weeks(start: str, end: str) -> list[tuple[str, str]]:
    """The weeks in some dates, Monday to Sunday, as (their Monday, the days of them inside the dates)."""
    out, first = [], date.fromisoformat(monday(start))
    while first.isoformat() <= end:
        a, b = max(first.isoformat(), start), min((first + timedelta(days=6)).isoformat(), end)
        same = a[:7] == b[:7]
        out.append((first.isoformat(), day_words(a) if a == b else f"{day_words(a)} to {int(b[8:]) if same else day_words(b)}"))
        first += timedelta(days=7)
    return out


# -- names ------------------------------------------------------------------------


@dataclass(frozen=True)
class Named:
    """A question, an answer or a code, by what it's called and VAN's ID for it."""

    id: int
    name: str                              # what to say
    van: str | None                        # VAN's own name, None when VAN's names aren't loaded
    also: tuple[str, ...] = ()             # what else finds it
    label: str | None = None               # codes: what the program calls it
    group: str | None = None

    def is_(self, text: Any) -> bool:
        return str(text).strip() == str(self.id) or any(same(text, x) for x in (self.name, self.van, *self.also) if x)


def find(items: Iterable[Named], text: str) -> list[Named]:
    """What a word could mean: an exact name or ID, else every name with it at the start of a word, so "rent" finds Renter
    and not Parent."""
    items = list(items)
    return [x for x in items if x.is_(text)] or [x for x in items if _key(text) and any(
        re.search(r"(?<!\w)" + re.escape(_key(text)), _key(n)) for n in (x.name, x.van) if n)]


def _told_apart(items: dict[int, Named], used: set[int]) -> None:
    """Two in use with one name carry their IDs, so a line, and whoever asks again with the name it gives, means one of them."""
    times = Counted(_key(x.name) for i, x in items.items() if i in used)
    for i in used & items.keys():
        if times[_key(items[i].name)] > 1:
            items[i] = replace(items[i], name=f"{items[i].name} ({i})")


class Names:
    """The names VAN has for questions, answers and codes, and what the program calls them."""

    def __init__(self, store: Store, p: Program) -> None:
        self.p = p
        self.questions = {q["question_id"]: Named(q["question_id"], q["name"] or f"question {q['question_id']}", q["name"], tuple(
            x for x in (q["medium_name"], q["short_name"]) if x)) for q in store.rows("SELECT * FROM survey_questions")}
        self.answers: dict[int, dict[int, Named]] = defaultdict(dict)
        for a in store.rows("SELECT * FROM survey_answers ORDER BY question_id, place"):
            self.answers[a["question_id"]][a["answer_id"]] = Named(
                a["answer_id"], plain(a["name"] or f"answer {a['answer_id']}"), a["name"],
                tuple(x for x in (a["medium_name"], a["short_name"]) if x))
        self.codes = {}
        known = {c["code_id"]: c for c in store.rows("SELECT * FROM activist_codes")}
        used = {r["code_id"] for r in store.rows("SELECT DISTINCT code_id FROM codes_applied")}
        for i in sorted(known.keys() | used - {None}):
            c = known.get(i) or {"name": None, "medium_name": None, "short_name": None}
            set_ = next((x for k, x in p.codes.items() if k.strip() == str(i) or any(
                n and same(k, n) for n in (c["name"], c["medium_name"], c["short_name"]))), None)
            van = c["name"]
            self.codes[i] = Named(i, set_.label if set_ else van or f"code {i}", van, tuple(
                x for x in (c["medium_name"], c["short_name"]) if x), set_.label if set_ else None, set_.group if set_ else None)
        _told_apart(self.codes, used - {None})
        # An answer VAN gave no name for can still be asked for, and set to mean support, by its ID.
        given: dict[int, set[int]] = defaultdict(set)
        for r in store.rows("SELECT DISTINCT question_id, answer_id FROM survey_responses WHERE answer_id IS NOT NULL ORDER BY 1, 2"):
            given[r["question_id"]].add(r["answer_id"])
            self.answers[r["question_id"]].setdefault(r["answer_id"], Named(r["answer_id"], f"answer {r['answer_id']}", None))
        for i, ids in given.items():
            _told_apart(self.answers[i], ids)
        # Only what is somewhere in the data can be asked for, when anything is.
        asked = {r["question_id"] for r in store.rows("SELECT DISTINCT question_id FROM survey_responses")} - {None}
        for i in asked - self.questions.keys():
            self.questions[i] = Named(i, f"question {i}", None)
        _told_apart(self.questions, asked)
        self.in_data = [self.questions[i] for i in sorted(asked or self.questions)]

    def answer(self, question: int, answer: int) -> Named:
        return self.answers[question].get(answer) or Named(answer, f"answer {answer}", None)

    def is_support_question(self, q: Named) -> bool:
        return bool(self.p.survey.support_question) and q.is_(self.p.survey.support_question)

    def is_second_ask(self, q: Named) -> bool:
        return bool(self.p.survey.second_ask) and q.is_(self.p.survey.second_ask)

    def meaning(self, q: Named, word: str) -> set[int]:
        """The answers to `q` the settings say mean one of `MEANS`. Empty for any other question."""
        if not (self.is_support_question(q) or self.is_second_ask(q)):
            return set()
        return {a.id for a in self.answers[q.id].values() if any(a.is_(x) for x in getattr(self.p.survey, word))}

    def both_meanings(self) -> str | None:
        """An answer the settings put in two lists, by its name in one and its number in the other, so nobody can say which."""
        for q in self.questions.values():
            lists = {word: self.meaning(q, word) for word in MEANS}
            for (one, a), (other, b) in combinations(lists.items(), 2):
                for i in sorted(a & b):
                    return f"{self.answer(q.id, i).name} on {q.name} as both {one} and {other}"
        return None

    def asked_of(self, q: Named) -> str:
        return next((w for k, w in self.p.survey.asked_of.items() if q.is_(k)), "")


# -- conversations, and what was recorded in each ---------------------------------


def recorded_in(talks: list[Attributed], said: Iterable[Said], doors: list[Attributed], with_a_knock: Iterable[dict[str, Any]]
                ) -> dict[int, set[int]]:
    """For each conversation, the questions (or codes) with a record made in it: a record VAN links to that knock, whatever its
    own date (`with_a_knock`, from `Store.recorded_with`), or one it links to none, by the same account about the same person on
    the same day, unless it came from a call, a hand entry or an upload. When such a record shows no account either, it belongs
    to the one conversation with that person that day, if there was only one. A record that doesn't show what was recorded is in
    no conversation, as it's in no count."""
    with_voter: dict[Any, set[int]] = defaultdict(set)
    for a in doors:
        if a.contact:
            with_voter[(a.row["van_id"], a.row["canvass_date"])].add(a.row["contact_id"])
    linked: dict[int, set[int]] = defaultdict(set)
    for r in with_a_knock:
        linked[r["contact_id"]].add(r["what"])
    loose: dict[tuple[Any, ...], set[int]] = defaultdict(set)
    for s in said:
        if not s.row["deleted"] and s.row["contact_id"] is None and not s.elsewhere and not s.blank:
            loose[(s.row["recorded_by"], s.row["van_id"], s.day)].add(s.row.get("question_id", s.row.get("code_id")))
    out = {}
    for a in talks:
        who, day = a.row["van_id"], a.row["canvass_date"]
        got = linked[a.row["contact_id"]] | loose.get((a.row["canvassed_by"], who, day), set())
        if with_voter[(who, day)] <= {a.row["contact_id"]}:
            got |= loose.get((None, who, day), set())
        out[a.row["contact_id"]] = got
    return out


def fits_several(talks: list[Attributed], said: Iterable[Said], doors: list[Attributed]) -> list[Said]:
    """The records `recorded_in` can put with no conversation, though they may belong to one of these: they show no account, and
    they're about a person who had more than one conversation that day, or name a knock that isn't loaded."""
    with_voter = Counted((a.row["van_id"], a.row["canvass_date"]) for a in doors if a.contact)
    ours = {(a.row["van_id"], a.row["canvass_date"]) for a in talks}
    return [s for s in said if s.bucket == UNKNOWN and not s.elsewhere and (at := (s.row["van_id"], s.day)) in ours
            and (with_voter[at] > 1 if s.row["contact_id"] is None else s.row["k_id"] is None)]


def left_out(said: Iterable[Said], word: str, undated: int = 0) -> dict[str, Any]:
    """The records that aren't in a count and why, for the program, and those nobody can place."""
    n: dict[str, int] = defaultdict(int)
    for s in said:
        n[s.bucket] += 1
    out: dict[str, Any] = {k: {word: n[k], "why": why} for k, why in WHY.items() if n[k]}
    if n[UNKNOWN]:
        out[UNKNOWN] = {f"{word}_in_the_whole_committee": n[UNKNOWN], "why": "VAN doesn't show who recorded them, and they go with "
                        "no knock that would say, so they're in no program's count"}
    if theirs := sum(n[k] for k in THEIRS):
        out["other_groups_in_the_committee"] = {word: theirs, "why": "by accounts that aren't the program's"}
    if n["no_committee"]:
        out["no_committee_shown"] = {word: n["no_committee"], "why": "VAN doesn't show which committee they belong to"}
    if undated:
        out["no_date"] = {f"{word}_in_the_whole_committee": undated, "why": "no date of their own, and no knock that would give them "
                          "one, so they're in no count whatever dates are asked about"}
    return out


__all__ = ["CODES", "SURVEY", "Heard", "Named", "Names", "Said", "asked_twice", "beyond_chance", "far_apart", "find", "fits_several",
           "hear", "latest", "left_out",
           "percent", "percent_words", "plain", "plural", "recorded_in", "same", "weeks"]
