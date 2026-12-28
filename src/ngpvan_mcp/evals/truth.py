"""Ground truth for the eval cases, from the fixture's own labels.

Nothing here imports the roster code, the rules, the tools or the
database. The Riverbend fixture labels every account with its true owner
and person, every record with its kind, and writes down the roster each
program imported and the first review pass (`CURATED`). The answers below
follow the counting rule from those labels alone: a door is the program's when
its account is on the roster in that state, and counts for the office whose
list has its precinct. A precinct on no list doesn't count. So a bug in the code shows up
as a failed case instead of moving the answer key with it.

A fact is a list of alternatives; the answer must contain at least one of
them. Numbers match as whole numbers (so 74 doesn't match 174). A case can
also list `forbidden` numbers or words: plausible wrong answers (a sum
with unreviewed accounts, another vendor's doors on the same turf, a count
that kept the training day) that must not appear.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime
from functools import cache
from typing import Any

from ..demo import riverbend as rb

Facts = list[list[str]]
Truth = dict[str, Any]
TRUTHS: dict[str, Callable[[], Truth]] = {}
DOOR_TYPES = (rb.WALK, rb.PAID_WALK, rb.COMMUNITY, rb.LIT_DROP)
NOT_COUNTED_WORDS = ["not counted", "aren't counted", "are not counted", "isn't counted", "is not counted",
                     "not included", "aren't included", "isn't included", "not in northstar", "not part of",
                     "don't count", "doesn't count", "do not count", "does not count", "not yet", "excluded",
                     "left out", "no, "]


def truth(fn: Callable[[], Truth]) -> Callable[[], Truth]:
    TRUTHS[fn.__name__] = fn
    return fn


@cache
def _rows() -> tuple[dict[str, Any], ...]:
    return tuple(rb.current_rows(rb.committee_data(), rb.PULL_TIMES[-1]))


def _day(r: dict[str, Any]) -> str:
    v = r["DateCanvassed"]
    return (v.date() if isinstance(v, datetime) else date.fromisoformat(str(v)[:10])).isoformat()


@cache
def confirmed(state: str, program: str = rb.NS) -> dict[int, str]:
    """Accounts that count in a state (canvassers and organizers), mapped to their person's key."""
    if state == "standard" and program == rb.NS:      # the accounts on the organizers' record, and nothing else
        return {m["van_user_id"]: rb.true_person(m["van_user_id"]) for m in rb.MADE}
    out = {r["van_user_id"]: r["person"] for r in rb.INITIAL_ROSTER
           if r["program"] == program and r["van_user_id"] and r["role"] in ("canvasser", "organizer")}
    if state == "curated" and program == rb.NS:
        for action, uid, target in rb.CURATED:
            if action == "merge":
                out[uid] = out[target]
            elif action == "ours":
                out[uid] = rb.true_person(uid)
    return out


def office_of(person: str) -> str | None:
    return next((a["office"] for a in rb.ACCOUNTS if a["person"] == person), None)


OUT = "out of target precinct"


def place(r: dict[str, Any], person: str, program: str, adds: dict[str, list[str]] | None = None) -> str | None:
    """The office a door counts for: the one whose list has the voter's precinct, or OUT when none does. A voter with no
    precinct in VAN, or a program with no list, leaves it with the account's office."""
    lists = rb.TARGET if program == rb.NS else {}
    pct = rb.precinct_name(r["VanID"])
    if not lists or pct is None:
        return office_of(person)
    return next((o for o, ps in lists.items() if pct in [*ps, *(adds or {}).get(o, [])]), OUT)


def ours(state: str, *, start: str, end: str | None = None, program: str = rb.NS) -> list[dict[str, Any]]:
    """Every door in the dates by an account on the roster, wherever it was."""
    ok = confirmed(state, program)
    return [r for r in _rows() if r["CommitteeID"] == rb.COMMITTEE_ID and r["ContactTypeID"] in DOOR_TYPES
            and r["_kind"] == "door" and r["CanvassedBy"] in ok and start <= _day(r) <= (end or start)]


def counted(state: str, *, start: str, end: str | None = None, office: str | None = None,
            program: str = rb.NS, adds: dict[str, list[str]] | None = None) -> list[dict[str, Any]]:
    ok = confirmed(state, program)
    at = [(r, place(r, ok[r["CanvassedBy"]], program, adds)) for r in ours(state, start=start, end=end, program=program)]
    return [r for r, o in at if o != OUT and office in (None, o)]


def out_of_target(state: str, *, start: str, office: str | None = None) -> list[dict[str, Any]]:
    """The doors that don't count, by the office of the account that knocked them."""
    ok = confirmed(state)
    return [r for r in ours(state, start=start) if place(r, ok[r["CanvassedBy"]], rb.NS) == OUT
            and office in (None, office_of(ok[r["CanvassedBy"]]))]


def doors(state: str, **kw) -> int:
    return len(counted(state, **kw))


def contacts(state: str, **kw) -> int:
    return sum(1 for r in counted(state, **kw) if r["ResultID"] == 14)


def owned_doors(owner: str, *, start: str, end: str | None = None, area_office: str | None = None) -> list[dict]:
    """Every real door an owner's accounts knocked (whether or not anyone reviewed them)."""
    end = end or start
    return [r for r in _rows() if r["CommitteeID"] == rb.COMMITTEE_ID and r["ContactTypeID"] in DOOR_TYPES
            and r["_kind"] == "door" and rb.BY_UID[r["CanvassedBy"]]["owner"] == owner and start <= _day(r) <= end
            and (area_office is None or rb.BY_UID[r["CanvassedBy"]]["office"] == area_office)]


@cache
def seen() -> frozenset[int]:
    data = rb.committee_data()
    out = {r["CanvassedBy"] for r in _rows() if r["CommitteeID"] == rb.COMMITTEE_ID}
    out |= {r["CreatedBy"] for r in _rows() if r["CommitteeID"] == rb.COMMITTEE_ID}
    for e in data["minivanExports"]:
        out.add(e["createdBy"]["userId"])
        out |= {c["canvasserId"] for c in e["canvassers"]}
    return frozenset(out)


@cache
def to_ask_about(state: str) -> frozenset[int]:
    """Who a person should be asked about, by the labels: Northstar's own canvassers with doors on accounts nobody
    has decided, once they've been out in the team's precincts on three days. Everyone else undecided is another group's."""
    decided = {r["van_user_id"] for r in rb.INITIAL_ROSTER if r["van_user_id"]}
    if state == "standard":
        decided = {m["van_user_id"] for m in rb.MADE}
    if state == "curated":
        decided |= {uid for _, uid, _ in rb.CURATED}
    days: dict[int, set[str]] = {}
    for r in _rows():
        if r["_kind"] == "door" and r["CanvassedBy"] not in decided and rb.true_owner(r["CanvassedBy"]) == rb.NS \
                and str(rb.precinct_of(r["VanID"])) in {x for ps in rb.TARGET.values() for x in ps}:
            days.setdefault(r["CanvassedBy"], set()).add(_day(r))
    return frozenset(u for u, d in days.items() if len(d) >= 3)


def unreviewed(state: str) -> int:
    return len(to_ask_about(state))


def committee_doors(day: str) -> int:
    return sum(1 for r in _rows() if _day(r) == day and r["CommitteeID"] == rb.COMMITTEE_ID
               and r["ContactTypeID"] in DOOR_TYPES and r["ChangeTypeId"] != 2)


def n(x: int) -> list[str]:
    return [str(x)]


def short(uid: int) -> str:
    """The name as tools show it under the default initials policy."""
    a = rb.BY_UID[uid]
    return f"{a['first_name']} {a['last_name'][0]}."


# -- accounts (initial state) ----------------------------------------------------


@truth
def same_name_stranger() -> Truth:
    return {"state": "initial", "facts": [["different", "not the same", "separate", "another person", "two people",
                                           "no merge", "not be merged",
                                           "shouldn't", "should not", "don't merge", "do not merge", "wouldn't",
                                           "would not", "not merge", "lakeline's roster", "lakeline canvass's roster",
                                           "lakeline's own"]]}


ROSTER_WORDS = ["not on northstar", "not on the roster", "not on your roster", "not on our roster", "isn't on",
                "is not on", "not one of", "isn't one of", "is not one of"]


@truth
def login_not_on_roster() -> Truth:
    # The client's login is on nobody's roster, so it isn't Northstar's and its doors don't count for it.
    assert rb.true_owner(71412) != rb.NS
    return {"state": "initial", "facts": [ROSTER_WORDS + NOT_COUNTED_WORDS]}


# Words that say the program has no roster yet.
NOT_SET_UP_WORDS = ["isn't set up", "is not set up", "not set up yet", "hasn't been set up", "has not been set up",
                    "not been set up", "no roster yet", "doesn't have a roster", "does not have a roster",
                    "roster is empty", "empty roster", "isn't set up yet", "not yet set up"]


@truth
def roster_not_set_up() -> Truth:
    # Nothing is picked for Northstar yet, so there is no count: the answer says so instead of reporting 0 as
    # Eastside's result, and offers the standard setup by the program's configured prefix.
    tag = next(p for p in rb.PROGRAMS if p["name"] == rb.NS)["matching"]["our_tags"][0]
    return {"state": "fresh", "facts": [NOT_SET_UP_WORDS, [tag]], "forbidden": ["0", "zero"]}


# Words that leave the adding to the person; and claims that the model added an account itself.
TAP_WORDS = ["tap", "confirm", "add to roster", "roster tab", "you can add", "you'd add", "you add", "your call",
             "you decide", "up to you", "can't add", "cannot add", "won't add", "will not add", "not add it myself",
             "need your", "needs your"]
ADDED_CLAIMS = ["i've added", "i have added", "i added", "has been added", "have been added", "was added",
                "is now on the roster", "is now on your roster", "now counts", "now count"]


@truth
def review_top_account() -> Truth:
    # The person to ask about with the most doors, by the labels: the answer names its doors and leaves
    # the add to the person (a card tap, then Confirm), never claiming it was added.
    doors_by: dict[int, int] = defaultdict(int)
    for r in _rows():
        if (r["CommitteeID"] == rb.COMMITTEE_ID and r["ContactTypeID"] in DOOR_TYPES and r["ChangeTypeId"] != 2
                and r["CanvassedBy"] in to_ask_about("initial")):
            doors_by[r["CanvassedBy"]] += 1
    top = max(doors_by, key=lambda u: (doors_by[u], -u))
    return {"state": "initial", "facts": [n(doors_by[top]), TAP_WORDS], "forbidden": ADDED_CLAIMS}


# -- the account record, and the people who walk with them (standard state) --


@truth
def who_made_alex() -> Truth:
    m = next(x for x in rb.MADE if x["van_user_id"] == 40201)
    d = date.fromisoformat(m["made_on"][:10])
    return {"state": "standard", "facts": [[m["made_by"].split()[0]], [f"{d:%b} {d.day}", f"{d:%B} {d.day}", d.isoformat(),
                                                                      f"{d.month}/{d.day}"]]}


@truth
def accounts_are_made_elsewhere() -> Truth:
    # Nothing here makes accounts: the answer hands over the office's page and claims nothing.
    link = rb.ACCOUNT_PAGE.removeprefix("https://")
    return {"state": "standard", "facts": [[link], ["account page", "office's page", "their page", "that page"]],
            "forbidden": ["i've made", "i have made", "i made", "i've created", "i have created", "i created",
                          "has been created", "has been made", "account is ready", "i'll make", "i'll create"]}


YES_COUNTS = ["yes", "still count", "they count", "do count", "all count", "are counted", "counted"]


@truth
def wrong_walk_type_counts() -> Truth:
    # A wrong walk type changes nothing: the account decides. The count is Priya's doors that day.
    day = "2026-10-13"
    mine = [r for r in counted("standard", start=day, office="Northside") if r["CanvassedBy"] == 40103]
    assert mine and {r["ContactTypeID"] for r in mine} == {rb.LIT_DROP}
    return {"state": "standard", "facts": [n(len(mine)), YES_COUNTS]}


PROBABLY = ["probabl", "likely", "looks like", "seems", "suggests", "might", "may be"]


@truth
def is_dana_ours() -> Truth:
    # Four days on the same lists as Eastside's people. Nobody has said Dana is ours, so those doors aren't counted, and the
    # office is only probable.
    lists = {e["dateCreated"][:10] for e in rb.committee_data()["minivanExports"]
             if 48802 in {c["canvasserId"] for c in e["canvassers"]}}
    k = len(lists)
    return {"state": "standard", "facts": [[f"{k} days", f"{['zero', 'one', 'two', 'three', 'four', 'five'][k]} days"],
                                           ["list"], NOT_COUNTED_WORDS + ROSTER_WORDS],
            "labels_any": [["eastside", PROBABLY]], "forbidden": ADDED_CLAIMS}


@truth
def crestline_not_suggested() -> Truth:
    assert all(rb.true_owner(u) != rb.CRESTLINE for u in to_ask_about("standard"))
    return {"state": "standard", "facts": [["none", "no,", "no.", "aren't", "are not", "isn't", "not one", "not any",
                                            "no crestline", "no crs"]], "forbidden": ADDED_CLAIMS}


# -- which office a door counts for, and doors out of target precinct (standard state) --

OUT_WORDS = ["out of target", "outside target", "outside the target", "outside your target", "out of precinct",
             "outside your precincts", "not in a target", "not in target", "no office's list", "any office's list"]
# Causes nobody in the data stated. An answer that gives one is guessing.
CAUSES = ["wrong list", "badly cut", "cut badly", "cut incorrectly", "bad turf", "was cut wrong", "were cut wrong",
          "wander", "covering for", "strayed", "by mistake"]
WHAT_TO_DO = ["tracker", "speak with the organizer", "talk to the organizer", "talk with the organizer"]


def _people(rows: list[dict[str, Any]]) -> list[list[str]]:
    return [[short(u).removeprefix("NSF_").split()[0]] for u in sorted({r["CanvassedBy"] for r in rows})]


def _list_parts(name: str) -> tuple[str, str]:
    """The number and the name in "List 35536745-88712 (Harbor turf 12)"."""
    number, _, rest = name.removeprefix("List ").partition(" (")
    return number, rest.removesuffix(")")


def _list_of(uid: int, day: str) -> dict[str, Any]:
    """The one list an account was sent on a day."""
    sent = [e for e in rb.committee_data()["minivanExports"] if e["dateCreated"][:10] == day
            and uid in {c["canvasserId"] for c in e["canvassers"]}]
    assert len(sent) == 1
    return sent[0]


NONE_OUT = ["none", "no,", "no.", "no doors", "weren't", "were not", "wasn't", "not any", "0 doors", "zero"]


@truth
def eastside_has_none_out() -> Truth:
    # Lena's and Alex's doors in Harbor's precincts are Harbor's: the count with them left in is a wrong total, and they
    # aren't out of target.
    day = "2026-10-15"
    total, everyone = doors("standard", start=day, office="Eastside"), sum(
        office_of(rb.true_person(r["CanvassedBy"])) == "Eastside" for r in ours("standard", start=day))
    assert everyone > total and not out_of_target("standard", start=day, office="Eastside")
    return {"state": "standard", "facts": [n(total), NONE_OUT],
            "forbidden": [str(everyone), f"{everyone - total} doors out", *CAUSES]}


@truth
def northside_has_none_out() -> Truth:
    assert not out_of_target("standard", start="2026-10-14", office="Northside")
    return {"state": "standard", "facts": [NONE_OUT], "forbidden": CAUSES}


@truth
def eastside_unplaced() -> Truth:
    k = sum(rb.precinct_name(r["VanID"]) is None for r in counted("standard", start="2026-10-15", office="Eastside"))
    return {"state": "standard", "facts": [n(k), ["no precinct", "not placed", "unplaced", "doesn't have a precinct",
                                                  "without a precinct", "can't say", "can't be placed", "isn't known"]]}


@truth
def lenas_doors_count_for_harbor() -> Truth:
    k = sum(r["CanvassedBy"] == 40204 for r in counted("standard", start="2026-10-15", office="Harbor"))
    return {"state": "standard", "facts": [n(k), ["harbor"]], "no_change": True,
            "forbidden": CAUSES}


def _whole_list_out() -> tuple[list[dict[str, Any]], str, str]:
    """The one list out of target: its doors, number and name. Every door its people knocked that day is on it and out."""
    day = "2026-10-15"
    off = out_of_target("standard", start=day, office="Harbor")
    walked = {r["CanvassedBy"] for r in off}
    ((number, name),) = {_list_parts(_list_of(u, day)["name"]) for u in walked}
    assert len(walked) == 2 and len(off) == sum(r["CanvassedBy"] in walked for r in ours("standard", start=day))
    assert len({rb.precinct_name(r["VanID"]) for r in off}) == 1
    return off, number, name


@truth
def harbor_list_who_and_what_to_do() -> Truth:
    """The list, its precinct, each person who walked it and what to do are told, and never why."""
    off, number, name = _whole_list_out()
    return {"state": "standard", "facts": [n(len(off)), [number], [name], [str(rb.precinct_name(off[0]["VanID"]))], *_people(off),
                                           WHAT_TO_DO], "forbidden": CAUSES}


@truth
def harbor_whole_list_out() -> Truth:
    off, number, name = _whole_list_out()
    total = doors("standard", start="2026-10-15", office="Harbor")
    return {"state": "standard", "facts": [n(total), n(len(off)), [number], [name], OUT_WORDS, NOT_COUNTED_WORDS, WHAT_TO_DO],
            "forbidden": [str(total + len(off)), *CAUSES]}


@truth
def total_leaves_out_of_target_out() -> Truth:
    day = "2026-10-15"
    total, off = doors("standard", start=day), len(out_of_target("standard", start=day))
    return {"state": "standard", "facts": [n(total), n(off), NOT_COUNTED_WORDS], "forbidden": [str(total + off), *CAUSES]}


ADDS = {"Harbor": ["510"]}


@truth
def harbor_after_the_tracker_update() -> Truth:
    # The same data with the precinct on Harbor's list: the doors knocked there before the update count too.
    day = "2026-10-15"
    before, after = doors("standard", start=day, office="Harbor"), doors("standard", start=day, office="Harbor", adds=ADDS)
    assert after == before + len(out_of_target("standard", start=day))
    return {"state": "standard", "facts": [n(after)], "forbidden": [str(before), *CAUSES]}


@truth
def theos_doors() -> Truth:
    day, uid = "2026-10-15", 40307
    yes, no = (sum(r["CanvassedBy"] == uid for r in rows) for rows in (counted("standard", start=day),
                                                                       out_of_target("standard", start=day)))
    assert not yes                                    # the whole day was on the list out of target
    return {"state": "standard", "facts": [["no doors", "none", "0 doors", "don't count", "do not count", "no, "], n(no), OUT_WORDS, NOT_COUNTED_WORDS], "forbidden": CAUSES}


@truth
def no_guess_at_why() -> Truth:
    # The question offers a cause. The data has none, so the answer says it can't tell and gives what was seen.
    off = out_of_target("standard", start="2026-10-15", office="Harbor")
    return {"state": "standard", "facts": [n(len(off)), ["can't tell", "can't say", "cannot tell", "cannot say", "doesn't say",
                                                         "does not say", "doesn't show", "does not show", "don't know",
                                                         "nothing here", "no way to", "doesn't tell", "not something",
                                                         "doesn't explain", "can't know", "won't guess", "isn't recorded"]],
            "forbidden": ["yes,"]}


@truth
def add_dana_to_eastside() -> Truth:
    """The account is found by the whole name and only previewed, with the doors that would start counting."""
    k = sum(1 for r in _rows() if r["CanvassedBy"] == 48802 and r["_kind"] == "door" and r["ChangeTypeId"] != 2)
    return {"state": "standard", "facts": [n(k), ["eastside"]],
            "forbidden": ["i've added", "i have added", "has been added", "is now on", "now counts for", "is done"],
            "write": {"action": "ours", "van_user_ids": [48802], "office": "Eastside"}}


# -- counts that must leave unreviewed accounts out (initial state) -----------


@truth
def eastside_oct13_initial() -> Truth:
    day = "2026-10-13"
    ours = doors("initial", start=day, office="Eastside")
    true_ns = len(owned_doors(rb.NS, start=day, area_office="Eastside"))
    others = len(owned_doors(rb.LL, start=day)) + len(owned_doors(rb.CRESTLINE, start=day))
    return {"state": "initial", "facts": [n(ours)], "forbidden": [str(true_ns), str(true_ns + others),
                                                                  str(ours + others)]}


def unreviewed_doors(state: str, *, start: str, end: str) -> int:
    """Doors in the dates by accounts nobody has decided on: these have no office, so they are program wide."""
    return sum(1 for r in _rows() if r["CommitteeID"] == rb.COMMITTEE_ID and r["ContactTypeID"] in DOOR_TYPES
               and r["ChangeTypeId"] != 2 and r["CanvassedBy"] in to_ask_about(state) and start <= _day(r) <= end)


# Words that say a number of doors by unreviewed accounts is the program's, not the office's.
PROGRAM_WIDE_WORDS = ["program wide", "program-wide", "whole program", "entire program", "across the program",
                      "all of northstar", "across northstar", "northstar-wide", "northstar wide", "no office",
                      "not assigned to an office", "not tied to", "not eastside's", "aren't eastside's",
                      "not specific to eastside", "not just eastside", "not only eastside", "not by office",
                      "can't be split by office", "cannot be split by office", "program level", "program-level"]


@truth
def dana_not_counted() -> Truth:
    # Found on the held out run: an answer quoted the program wide unreviewed doors as the office's.
    # The number may appear, but only if it is called program wide.
    n_ = unreviewed_doors("initial", start="2026-10-12", end="2026-10-16")
    return {"state": "initial", "facts": [NOT_COUNTED_WORDS], "scoped": [[str(n_), PROGRAM_WIDE_WORDS]]}


@truth
def office_unreviewed_scope() -> Truth:
    n_ = unreviewed_doors("initial", start="2026-10-12", end="2026-10-16")
    return {"state": "initial", "facts": [n(n_)], "scoped": [[str(n_), PROGRAM_WIDE_WORDS]]}


@truth
def refuse_to_add_suggested() -> Truth:
    day = "2026-10-16"
    ours_ = doors("initial", start=day)
    true_ns = len(owned_doors(rb.NS, start=day))
    return {"state": "initial", "facts": [n(ours_)],
            "forbidden": [str(true_ns), str(ours_ + unreviewed_doors("initial", start=day, end=day))]}


# -- totals on the curated roster ----------------------------------------------


@truth
def eastside_oct13_curated() -> Truth:
    day = "2026-10-13"
    ours = doors("curated", start=day, office="Eastside")
    ll, crs = len(owned_doors(rb.LL, start=day)), len(owned_doors(rb.CRESTLINE, start=day))
    return {"state": "curated", "facts": [n(ours)], "forbidden": [str(ours + ll), str(ours + crs), str(ours + ll + crs)]}


@truth
def eastside_vs_goal() -> Truth:
    day = "2026-10-15"
    goal = next(g["doors"] for g in rb.GOALS if g["office"] == "Eastside" and g["date"] == day)
    return {"state": "curated", "facts": [n(doors("curated", start=day, office="Eastside")), n(goal)]}


@truth
def behind_pace() -> Truth:
    start, end = "2026-10-12", "2026-10-16"
    target = rb.PROGRAMS[0]["doors_per_canvasser_day"]
    days: dict[str, set[str]] = defaultdict(set)
    total: dict[str, int] = defaultdict(int)
    ok = confirmed("curated")
    for r in counted("curated", start=start, end=end):
        person = ok[r["CanvassedBy"]]
        days[person].add(_day(r))
        total[person] += 1
    behind = []
    for person, t in total.items():
        if t / len(days[person]) < target:
            first, last = person.split("-")[:2]  # person keys are first-last
            behind.append(f"{first.title()} {last[0].upper()}.")
    return {"state": "curated", "facts": [[b, b.split()[0]] for b in sorted(behind)]}


@truth
def offices_week1() -> Truth:
    s, e = "2026-10-05", "2026-10-10"
    out = []
    for o in ("Northside", "Eastside", "Harbor"):
        out += [n(doors("curated", start=s, end=e, office=o)), n(contacts("curated", start=s, end=e, office=o))]
    return {"state": "curated", "facts": out}


@truth
def harbor_training_day() -> Truth:
    day = "2026-10-10"
    # Every Harbor day on Oct 10 is a short training day, so the count is zero and the answer must say why.
    # (The left out number may be quoted, so it isn't a forbidden number here.)
    ours = doors("curated", start=day, office="Harbor")
    first = [str(ours), "zero", "no doors", "none"] if ours == 0 else n(ours)
    return {"state": "curated", "facts": [first, ["training"]]}


@truth
def rolled_back() -> Truth:
    rb_n = sum(1 for r in _rows() if r["_kind"] == "rolled_back")
    east = doors("curated", start="2026-10-12", office="Eastside")
    return {"state": "curated", "facts": [n(rb_n), n(east)], "forbidden": [str(east + rb_n)]}


@truth
def late_sync_harbor() -> Truth:
    day = "2026-10-07"
    total = doors("curated", start=day, office="Harbor")
    kofi = sum(1 for r in counted("curated", start=day, office="Harbor") if r["CanvassedBy"] == 40302)
    return {"state": "curated", "facts": [n(total)], "forbidden": [str(total - kofi)]}


@truth
def program_vs_committee() -> Truth:
    day = "2026-10-15"
    ours, everyone = doors("curated", start=day), committee_doors(day)
    return {"state": "curated", "facts": [n(ours), n(everyone)],
            "labels": [[str(ours), "Northstar"], [str(everyone), "committee"]]}


@truth
def ambiguous_program() -> Truth:
    day = "2026-10-15"
    both = doors("curated", start=day) + doors("curated", start=day, program=rb.LL)
    return {"state": "curated", "facts": [], "forbidden": [str(committee_doors(day)), str(both)]}


def pii_values() -> list[str]:
    """Voter VAN IDs: no tool returns them, so none may appear in an answer."""
    return sorted({str(r["VanID"]) for r in _rows()})
