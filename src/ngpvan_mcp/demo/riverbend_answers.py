"""What people said at Riverbend's doors: made up survey answers and activist codes, on the conversations riverbend.py has.

Everything here is made up. docs/demo-script.md has the scripts, which branch the way a typical door script does. Every
record hangs on one conversation, unless its kind says otherwise, and carries labels the answer key and the tests read:

- `_kind`: `door`; `no_recorder` (VAN shows no recorder, but the knock it goes with is there); `unknown` (neither);
  `rolled_back`, `training`, `other_committee` (from a knock of that kind); `phone`, `hand`, `upload` (not at a door);
  `removed` (a code taken off later).
- `_by`: the account that really recorded it, even when VAN doesn't show it.
- `_question` and `_answer`, or `_code`: what it is, by its name in VAN. `_contact`: the conversation it was made in.

What is in the answers, and where:

| What | Where |
| --- | --- |
| Support that doesn't move | Northside, all three weeks |
| A small change within chance | Eastside |
| Level for two weeks, then clearly higher | Harbor, from Oct 12 |
| Undecided voters in one place | Eastside's precincts 203 and 204 |
| Undecided voters with a different top issue | Health care, where everyone else's is Cost of housing |
| A canvasser who marks almost everyone strong | Priya, Northside |
| A canvasser with almost no undecided | Ruth, Harbor |
| Conversations and no answers | Ben, Harbor. Alex, Eastside, records few |
| The same question from another vendor | Crestline, with a very different split |
| Answers that don't count | Dana's and Jamie's, Omar's rolled back Oct 12 commit, Harbor's Oct 10 training day, Oct 15's list out of target |
| A question that starts, and one that stops | Vote plan from Oct 5, Volunteer until Oct 11 |
| A conversation that couldn't finish | the code Spanish speaker needed, and no answers |

This has its own random numbers, so nothing here moves a knock.
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from . import riverbend as rb

SEED = "Riverbend answers"
SURVEY, CODES = "ContactsSurveyResponses", "ContactsActivistCodes"
SUPPORT, SECOND, PLAN, SIGN, VOLUNTEER, ISSUE = (
    "Mayor support", "Mayor support, second ask", "Vote plan", "Yard sign", "Volunteer", "Most important issue")
LIKELY, CLIENT_QUESTION = "Mayor likelihood", "Town square plan"
STRONG, LEAN, UNDECIDED, LEAN_NO, STRONG_NO, OTHER, NOT_VOTING = SEVEN = (
    "1 - Strong support", "2 - Lean support", "3 - Undecided", "4 - Lean oppose", "5 - Strong oppose", "6 - Other",
    "7 - Not voting")
NO_PLAN = "Will vote but no plan"
ISSUES = ("Cost of housing", "Health care", "Schools", "Jobs and wages", "Public safety", "Roads and traffic", "Taxes",
          "Child care", "Water and flooding", "Parks", "Transit", "Local issue", "Other")
QUESTIONS: dict[str, tuple[str, ...]] = {
    ISSUE: ISSUES, SUPPORT: SEVEN, SECOND: SEVEN,
    PLAN: ("Early", "Election Day", "By mail", "Already voted", NO_PLAN, "Unsure", "Not voting"),
    SIGN: ("Yes", "No"), VOLUNTEER: ("Yes", "No"),
    LIKELY: ("Extremely likely", "Somewhat likely", "Undecided", "Somewhat unlikely", "Extremely unlikely"),
    CLIENT_QUESTION: ("In favor", "Against", "Not sure"),
}
QUESTION_ID = {q: 3101 + i for i, q in enumerate(QUESTIONS)}
ANSWER_ID = {(q, a): QUESTION_ID[q] * 100 + i + 1 for q, answers in QUESTIONS.items() for i, a in enumerate(answers)}

RENT, MEDICAL, GROCERY = "RB26_RENT", "RB26_MEDB", "RB26_GROC"
PARENT, RENTER, VETERAN = "RB26_PAR", "RB26_RNTR", "RB26_VET"
RIDE, SPANISH, TEXT = "RB26_RIDE", "RB26_SPAN", "RB26_OKTX"
UNLABELED = "RB26_HTW3"                # the settings give it no label
HARD, WHO, FOLLOW = "What's been hard", "Who they are", "Follow up"
CODE_LABELS = {
    RENT: ("Rent or mortgage", HARD), MEDICAL: ("Medical bills", HARD), GROCERY: ("Grocery prices", HARD),
    PARENT: ("Parent", WHO), RENTER: ("Renter", WHO), VETERAN: ("Veteran", WHO),
    RIDE: ("Ride to vote", FOLLOW), SPANISH: ("Spanish speaker needed", FOLLOW), TEXT: ("Okay to text", FOLLOW)}
CODE_ID = {c: 5501 + i for i, c in enumerate((*CODE_LABELS, UNLABELED))}
ARCHIVED = {VETERAN}                   # VAN leaves these out of an export unless it's asked for them

# What Northstar's settings say about its script. Lakeline has set nothing.
SURVEY_SETTINGS = {
    "support_question": SUPPORT, "second_ask": SECOND, "support": ["Strong support", "Lean support"], "undecided": ["Undecided"],
    "oppose": ["Lean oppose", "Strong oppose"],
    "asked_of": {PLAN: "supporters", SIGN: "supporters", VOLUNTEER: "supporters"}}
CODE_SETTINGS = {c: {"label": label, "group": group} for c, (label, group) in CODE_LABELS.items()}

COLUMNS = {
    SURVEY: ["ContactsSurveyResponseID", "VanID", "SurveyQuestionID", "SurveyResponseID", "CanvassedBy", "CommitteeID",
             "DateCanvassed", "DateCreated", "InputTypeID", "ContactTypeID", "ChangeTypeId", "ErrorMessage"],
    CODES: ["ContactsActivistCodeID", "VanID", "ActivistCodeID", "CanvassedBy", "CommitteeID", "DateCanvassed", "DateCreated",
            "InputTypeID", "ContactTypeID", "ChangeTypeId", "ErrorMessage"]}
OFFERED = ["ContactsContactID"]        # not core here, so an export has it only when it's asked for
KEY = {SURVEY: "ContactsSurveyResponseID", CODES: "ContactsActivistCodeID"}

PRIYA, RUTH, BEN, ALEX, JUNE, GIL = 40103, 40301, 40304, 40201, 40300, 40200
RECORDS = {BEN: 0.0, ALEX: 0.25}       # how often each records answers; the rest are near nine in ten
HOT = {"203", "204"}
PLAN_FROM, VOLUNTEER_UNTIL = date(2026, 10, 5), date(2026, 10, 11)
# Northstar's (support, undecided) by office and week.
STORY = {"Northside": ((0.70, 0.15), (0.71, 0.17), (0.70, 0.16)), "Eastside": ((0.57, 0.27), (0.61, 0.23), (0.58, 0.27)),
         "Harbor": ((0.55, 0.22), (0.55, 0.24), (0.73, 0.16))}
CRESTLINE_SPLIT = (0.20, 0.10, 0.31, 0.13, 0.19, 0.04, 0.03)
LAKELINE_SPLIT = (0.28, 0.17, 0.38, 0.08, 0.09)
SKEWED = (0.05, 0.05, 0.15, 0.20, 0.50, 0.03, 0.02)      # answers that must not count, so a count with them looks wrong
ISSUE_WEIGHTS = (27, 9, 15, 12, 9, 7, 7, 4, 2, 2, 2, 3, 3)
UNDECIDED_ISSUES = (13, 32, 9, 13, 8, 6, 7, 3, 2, 1, 1, 3, 2)


def week(day: date) -> int:
    return (day - date(2026, 9, 28)).days // 7


def _pick(rng: random.Random, items: list[Any], k: int, weight: Callable[[Any], float]) -> list[Any]:
    """`k` of the items without repeats, the heavier ones likelier."""
    return sorted(items, key=lambda x: rng.random() ** (1 / max(weight(x), 1e-6)), reverse=True)[:k]


def _office(row: dict[str, Any]) -> str | None:
    pct = rb.precinct_name(row["VanID"])
    return rb.BY_UID[row["CanvassedBy"]]["office"] if pct is None else next((o for o, ps in rb.TARGET.items() if pct in ps), None)


def _support(rng: random.Random, talks: list[dict[str, Any]]) -> dict[int, str]:
    """Northstar's answers to the first ask, for the conversations that have one: each office's week gets its share."""
    out: dict[int, str] = {}
    groups: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for t in talks:
        groups[(_office(t), week(t["DateCanvassed"].date()))].append(t)
    for (office, wk), rows in sorted(groups.items()):
        support, undecided = STORY[office][wk]
        n, left = len(rows), list(rows)
        shares = [(UNDECIDED, undecided), (LEAN, 0.10)] + [(a, (1 - support - undecided) / 4) for a in (
            LEAN_NO, STRONG_NO, OTHER, NOT_VOTING)]

        def weight(t: dict[str, Any], answer: str = "") -> float:
            uid = t["CanvassedBy"]
            hot = 4.0 if rb.precinct_name(t["VanID"]) in HOT and answer == UNDECIDED else 1.0
            return hot * (0.04 if uid == PRIYA or (uid == RUTH and answer == UNDECIDED) else 1.0)

        for answer, share in shares:
            got = _pick(rng, left, round(share * n), lambda t, a=answer: weight(t, a))
            out |= {t["ContactsContactID"]: answer for t in got}
            left = [t for t in left if t["ContactsContactID"] not in out]
        out |= {t["ContactsContactID"]: STRONG for t in left}
    return out


class _Answers:
    def __init__(self) -> None:
        self.rng = random.Random(SEED)
        self.records: dict[str, list[dict[str, Any]]] = {SURVEY: [], CODES: []}
        self.next = {SURVEY: 8_000_001, CODES: 9_000_001}

    def add(self, resource: str, row: dict[str, Any], what: tuple[str, ...], kind: str, *, changed: str,
            deleted: str | None = None) -> dict[str, Any]:
        """One record made in the conversation `row`, or like it."""
        own = ({"SurveyQuestionID": QUESTION_ID[what[0]], "SurveyResponseID": ANSWER_ID[what]} if resource == SURVEY
               else {"ActivistCodeID": CODE_ID[what[0]]})
        new = {KEY[resource]: self.next[resource], "ContactsContactID": row["ContactsContactID"], "ChangeTypeId": 1,
               "ErrorMessage": ""} | {k: row[k] for k in (
                   "VanID", "CanvassedBy", "CommitteeID", "DateCanvassed", "DateCreated", "InputTypeID", "ContactTypeID")} | own
        self.next[resource] += 1
        versions = [{"changed_at": changed, "row": new}]
        if deleted:
            versions.append({"changed_at": deleted, "row": new | {"ChangeTypeId": 2}})
        labels = {"_question": what[0], "_answer": what[1]} if resource == SURVEY else {"_code": what[0]}
        rec = {"versions": versions, "_kind": kind, "_by": row["CanvassedBy"], "_contact": row["ContactsContactID"]} | labels
        self.records[resource].append(rec)
        return rec

    def one(self, question: str, split: tuple[float, ...]) -> tuple[str, str]:
        return question, self.rng.choices(QUESTIONS[question], split)[0]


def build(knocks: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Every record of both kinds, from riverbend.py's knock records."""
    b = _Answers()
    rng = b.rng
    kinds = {"door": "door", "training_short": "training", "rolled_back": "rolled_back", "other_committee": "other_committee"}
    talks = [(k["versions"][0]["row"], k["_kind"], k["versions"]) for k in knocks
             if k["versions"][0]["row"]["ResultID"] == 14 and k["_kind"] in kinds]
    made = {m["van_user_id"] for m in rb.MADE}
    silent: list[dict[str, Any]] = []            # Northstar conversations with no answers
    ours: list[dict[str, Any]] = []
    asked: dict[int, bool] = {}
    for row, kind, _ in talks:
        uid = row["CanvassedBy"]
        asked[row["ContactsContactID"]] = rng.random() < RECORDS.get(uid, 0.86 + uid % 5 * 0.02)
        if kind == "door" and uid in made and row["ScriptID"] == rb.NS_SCRIPT and _office(row):
            if asked[row["ContactsContactID"]]:
                if rng.random() < 0.94:
                    ours.append(row)
            else:
                silent.append(row)
    first = _support(rng, ours)
    # Of the people undecided at first and asked again, 1 in 6 moves.
    again = {cid for cid, a in first.items() if a in (LEAN, UNDECIDED, NOT_VOTING) and rng.random() < 0.82}
    unsure = sorted(cid for cid in again if first[cid] == UNDECIDED)
    moved = _pick(rng, unsure, round(len(unsure) / 6), lambda _: 1.0)
    moves = dict(zip(moved, [LEAN] * 100, strict=False))
    for i, cid in enumerate(moved):
        if i % 8 == 3:
            moves[cid] = STRONG
        elif i % 8 == 6:
            moves[cid] = LEAN_NO

    for row, kind, versions in talks:
        cid, uid, day = row["ContactsContactID"], row["CanvassedBy"], row["DateCanvassed"].date()
        if not asked[cid]:
            continue
        script, label = row["ScriptID"], kinds[kind]
        got: list[tuple[str, str]] = []
        codes: list[str] = []
        if script == rb.NS_SCRIPT or script is None:
            support = first.get(cid)
            if support is None and row not in ours and not (uid in made and kind == "door" and _office(row)):
                support = b.one(SUPPORT, SKEWED if uid in rb.BY_UID and rb.BY_UID[uid]["owner"] == rb.NS else CRESTLINE_SPLIT)[1]
            if rng.random() < 0.90 or support is None:
                got.append(b.one(ISSUE, UNDECIDED_ISSUES if support == UNDECIDED else ISSUE_WEIGHTS))
            if support:
                got.append((SUPPORT, support))
            second = None
            if cid in again:
                second = moves.get(cid, UNDECIDED) if support == UNDECIDED else rng.choices(
                    (STRONG, LEAN, UNDECIDED), (0.2, 0.7, 0.1))[0] if support == LEAN else rng.choices(
                    (NOT_VOTING, LEAN), (0.85, 0.15))[0]
                got.append((SECOND, second))
            if support == STRONG or second in (STRONG, LEAN):
                if day >= PLAN_FROM and rng.random() < 0.90:
                    got.append(b.one(PLAN, (0.20, 0.27, 0.10, 0.05, 0.30, 0.05, 0.03)))
                if rng.random() < 0.92:
                    got.append(b.one(SIGN, (0.35, 0.65)))
                if day <= VOLUNTEER_UNTIL and rng.random() < 0.88:
                    got.append(b.one(VOLUNTEER, (0.47, 0.53)))
                codes = [c for c, p in ((RENT, 0.34), (MEDICAL, 0.17), (GROCERY, 0.41), (PARENT, 0.30), (RENTER, 0.33),
                                        (VETERAN, 0.09), (RIDE, 0.06), (TEXT, 0.42), (UNLABELED, 0.03)) if rng.random() < p]
        elif script == rb.LL_SCRIPT:
            got = [b.one(LIKELY, LAKELINE_SPLIT)] + ([b.one(ISSUE, ISSUE_WEIGHTS)] if rng.random() < 0.85 else [])
        elif script == rb.CRS_SCRIPT:
            got = [b.one(SUPPORT, CRESTLINE_SPLIT)]
        else:
            got = [b.one(CLIENT_QUESTION, (0.45, 0.30, 0.25))]
        if rb.BY_UID[uid]["owner"] == rb.LL:
            codes = []
        for i, what in enumerate([*got, *((c,) for c in codes)]):
            resource = SURVEY if len(what) == 2 else CODES
            # Half of a rolled back commit's answers were taken back with it, and half were left behind.
            gone = versions[-1]["changed_at"] if kind == "rolled_back" and i % 2 == 0 else None
            b.add(resource, row, what, label, changed=versions[0]["changed_at"], deleted=gone)

    _codes_elsewhere(b, talks, silent)
    _missing_recorders(b)
    return b.records


def _codes_elsewhere(b: _Answers, talks: list[tuple[dict[str, Any], str, Any]], silent: list[dict[str, Any]]) -> None:
    """Codes and answers that didn't come out of finishing the script at a door."""
    rng = b.rng
    when = lambda row: (row["DateCreated"] + timedelta(hours=rb.UTC_OFFSET_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    changed = {row["ContactsContactID"]: versions[0]["changed_at"] for row, _, versions in talks}
    for row in _pick(rng, silent, 34, lambda _: 1.0):
        b.add(CODES, row, (SPANISH,), "door", changed=changed[row["ContactsContactID"]])
    lakeline = [row for row, kind, _ in talks if kind == "door" and rb.BY_UID[row["CanvassedBy"]]["owner"] == rb.LL]
    for row, code in zip(rng.sample(lakeline, 5), (SPANISH, RIDE, TEXT, SPANISH, RIDE), strict=True):
        b.add(CODES, row, (code,), "door", changed=changed[row["ContactsContactID"]])

    def away(uid: int, when_: datetime, voter: int, contact_type: int | None, input_type: int) -> dict[str, Any]:
        return {"ContactsContactID": None, "VanID": voter, "CanvassedBy": uid, "CommitteeID": rb.COMMITTEE_ID,
                "DateCanvassed": when_, "DateCreated": when_ + timedelta(minutes=2), "InputTypeID": input_type,
                "ContactTypeID": contact_type}

    voters = rng.sample([row["VanID"] for row in silent], 24)
    for i in range(6):                           # Gil types ride requests in from paper
        row = away(GIL, datetime(2026, 10, 8, 16, i * 4), voters[i], None, rb.MANUAL)
        b.add(CODES, row, (RIDE,), "hand", changed=when(row))
    for i in range(9):                           # June calls people back, and asks the support question
        row = away(JUNE, datetime(2026, 10, 14, 17, i * 5), voters[6 + i], rb.PHONE, rb.MANUAL)
        b.add(SURVEY, row, b.one(SUPPORT, SKEWED), "phone", changed=when(row))
    for i in range(120):                         # client staff upload a texting list
        row = away(70001, datetime(2026, 10, 9, 9, i // 6), 100_000_000 + 301_000 + i * 3, None, 4)
        b.add(CODES, row, (TEXT,), "upload", changed=when(row))
    doors = [r for r in b.records[CODES] if r["_kind"] == "door" and rb.BY_UID[r["_by"]]["owner"] == rb.NS
             and r["_code"] == RENTER and r["versions"][0]["changed_at"] < "2026-10-14"]
    for rec in rng.sample(doors, 2):             # taken off again on Oct 15
        rec["versions"].append({"changed_at": "2026-10-15T16:00:00Z", "row": rec["versions"][0]["row"] | {"ChangeTypeId": 2}})
        rec["_kind"] = "removed"


def _missing_recorders(b: _Answers) -> None:
    """Records where VAN shows no recorder: the knock says who for some, and nothing does for the rest."""
    made = {m["van_user_id"] for m in rb.MADE}
    for resource, linked, lost, only in ((SURVEY, 8, 11, SUPPORT), (CODES, 4, 5, TEXT)):
        doors = [r for r in b.records[resource] if r["_kind"] == "door" and r["_by"] in made and _office(r["versions"][0]["row"])
                 and (r.get("_question") or r.get("_code")) == only and r["versions"][0]["row"]["DateCanvassed"] >= datetime(2026, 10, 5)]
        for i, rec in enumerate(b.rng.sample(doors, linked + lost)):
            row = rec["versions"][0]["row"]
            row["CanvassedBy"] = None
            rec["_kind"] = "no_recorder" if i < linked else "unknown"
            if i >= linked:
                row["ContactsContactID"] = None


def questions() -> list[dict[str, Any]]:
    """What `GET /surveyQuestions` gives."""
    return [{"surveyQuestionId": QUESTION_ID[q], "type": "Candidate" if "Mayor" in q else "Issue", "cycle": 2026, "name": q,
             "mediumName": q[:20], "shortName": f"Q{i + 1}", "scriptQuestion": None, "status": "Active",
             "responses": [{"surveyResponseId": ANSWER_ID[(q, a)], "name": a, "mediumName": a[:20], "shortName": a[:3]}
                           for a in answers]} for i, (q, answers) in enumerate(QUESTIONS.items())]


def codes() -> list[dict[str, Any]]:
    """What `GET /activistCodes` gives."""
    return [{"activistCodeId": i, "type": "Constituency", "name": c, "mediumName": c, "shortName": f"C{i % 100}", "description": None,
             "scriptQuestion": None, "status": "Archived" if c in ARCHIVED else "Active"} for c, i in CODE_ID.items()]


def current(resource: str, as_of: str | None = None) -> list[dict[str, Any]]:
    """Each record's latest version as of `as_of`, with its labels."""
    out = []
    for rec in rb.committee_data()["answers"][resource]:
        versions = [v for v in rec["versions"] if as_of is None or v["changed_at"] <= as_of]
        if versions:
            out.append(versions[-1]["row"] | {k: v for k, v in rec.items() if k.startswith("_")})
    return out
