"""The four tools about what people said: survey answers, activist codes, conversations with no answers, and canvassers
side by side.

`answers.py` does the counting; this file finds what was asked for and says it.
Every line names its question and how many people its percentage rests on.
Nothing here is about one voter, and nothing says why a number is what it is.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from fractions import Fraction
from typing import Any

from . import answers as an
from . import precincts as pc
from .answers import CODES, FEW, SURVEY, Named, Said, percent, percent_words
from .names import plural, whom
from .programs import MEANS
from .tools import (Toolbox, ToolInputError, _freshness, _not_set_up, _person_name, _range, _review, _set_up, _span, _src,
                    not_loaded_why, resolve)

GROUPS = ("none", "office", "week", "person", "precinct")
NOT_HERE = "Not in this data: whether anyone was called back, and who any voter is. The list of people is in VAN."
TURNOVER = ("Nothing here says why it changed. Each week is different people on different turf, so a change can be who was "
            "reached and not anyone changing their mind.")
LOOK = "This is what was recorded and not why, so it's something to look at and not a finding."
NO_OFFICE, NO_PRECINCT, NOT_LOOKED_UP = an.NO_OFFICE, "no precinct in VAN", "a precinct not looked up"
NO_LISTS = "no precinct list set"           # the settings give the program none, so nobody's precinct is used
NOWHERE = (NO_PRECINCT, NOT_LOOKED_UP, NO_LISTS)
Pick = Callable[[Said], bool]


# -- what every one of them starts with -----------------------------------------


class _Ask:
    """One call: the program, the dates, and what counts in them."""

    def __init__(self, tb: Toolbox, tool: str, start: str, end: str | None, program: str | None, office: str | None) -> None:
        self.tb, self.tool = tb, tool
        self.p, self.office = resolve(tb, program, office)
        self.start, self.end = _range(start, end)
        self.when = _span(self.start, self.end)
        self.who = self.office or self.p.name

    def cannot(self, *resources: str) -> dict[str, Any] | None:
        """The result when there's nothing to count from: no roster yet, or the answers or codes were never loaded."""
        if not _set_up(self.tb, self.p):
            return _not_set_up(self.tb, self.p, self.office, self.start, self.end, self.tool)
        for resource in resources:
            if self.tb.store.answer_pull(resource)["ok"]:
                continue
            what = "Survey answers" if resource == SURVEY else "Activist codes"
            return self.head() | {
                "not_loaded": {"say_first": f"{what} aren't loaded, so there is no number to give. That isn't zero.",
                               "why": not_loaded_why(self.tb, resource)},
                "freshness": self.freshness(resource), "source": _src(self.tool)}
        self.counter = self.tb.counter()
        self.names = an.Names(self.tb.store, self.p)
        if self.tool in ("survey_results", "compare_canvassers") and (both := self.names.both_meanings()):
            raise ToolInputError(f"{self.p.name}'s settings have {both}, so neither can be counted until that's fixed in [programs.survey].",
                                 "the settings give one answer two meanings")
        self.doors = self.counter.classify(self.p.name, self.start, self.end)
        return None

    def hear(self, resource: str) -> an.Heard:
        return an.hear(self.counter, self.p, resource, self.start, self.end, self.doors)

    def head(self) -> dict[str, Any]:
        return {"program": self.p.name, "office": self.office, "dates": {"from": self.start, "to": self.end}}

    def freshness(self, *resources: str) -> dict[str, Any]:
        out = _freshness(self.tb)
        for resource in resources:
            pull, word = self.tb.store.answer_pull(resource), "survey_answers" if resource == SURVEY else "activist_codes"
            if pull["ok"]:
                out[f"{word}_loaded_through_utc"] = pull["ok"]["window_to"]
                if pull["ok"]["message"]:
                    table = "survey_questions" if resource == SURVEY else "activist_codes"
                    out[f"{word}_names"] = f"{pull['ok']['message']}, so " + (
                        "the names are from an earlier pull, and anything newer shows by VAN's number"
                        if self.tb.store.one(f"SELECT 1 AS x FROM {table} LIMIT 1") else "they show by VAN's number")
                if pull["failed"] and (pull["failed"]["finished_at"] or "") > (pull["ok"]["finished_at"] or ""):
                    out[f"{word}_last_pull_failed"] = pull["failed"]["message"]
        return out

    def tail(self, *resources: str) -> dict[str, Any]:
        """What each result ends with. The question about each account nobody reviewed is program_results' to ask."""
        review = {k: v for k, v in _review(self.tb, self.p).items() if k != "ask_about"}
        return {"roster_review": review, "freshness": self.freshness(*resources), "source": _src(self.tool)}

    def here(self, rows: Iterable[Said]) -> list[Said]:
        return [s for s in rows if self.office in (None, s.office)]

    # `to` names the question or code these are the answers or codes for, so the count isn't taken for everything saved.
    def unreviewed_line(self, said: Iterable[Said], word: str, to: str = "") -> list[str]:
        n = sum(s.bucket == "unreviewed" for s in said)
        return [f"{plural(n, word)}{to} by accounts not reviewed yet, across all of {self.p.name}, "
                f"{'isn' if n == 1 else 'aren'}'t in this."] if n else []

    def unknown_line(self, said: Iterable[Said], word: str, to: str = "") -> list[str]:
        n = sum(s.bucket == an.UNKNOWN for s in said)
        return [f"{plural(n, word)}{to} in the whole committee {'doesn' if n == 1 else 'don'}'t show who recorded "
                f"{'it' if n == 1 else 'them'}, so {'it is' if n == 1 else 'they are'} in no program's count."] if n else []

    def no_committee_line(self, said: Iterable[Said], word: str, to: str = "") -> list[str]:
        n = sum(s.bucket == "no_committee" for s in said)
        return [f"{plural(n, word)}{to} {'doesn' if n == 1 else 'don'}'t show which committee {'it is' if n == 1 else 'they are'} from, so "
                f"{'it is' if n == 1 else 'they are'} in no program's count."] if n else []

    def waiting_line(self, rows: Iterable[Said]) -> list[str]:
        """The same is said of doors (`precincts.waiting_words`)."""
        n = len({s.voter for s in rows if s.precinct is None and not s.looked_up}) if self.p.precincts else 0
        return [f"{plural(n, 'person', 'people')} {'counts' if n == 1 else 'count'} for the canvasser's office for now: "
                "their precinct hasn't been looked up yet, so a later pull may change that."] if n else []

    def away_line(self, said: Iterable[Said], word: str, done: str, to: str = "", more: bool = True) -> list[str]:
        n = sum(s.bucket == "away_from_door" for s in self.here(said))
        return [f"{'Another ' if more else ''}{plural(n, word)}{to} {'was' if n == 1 else 'were'} {done} by the same accounts away "
                f"from a door (a call, a hand entry or an upload), and {'isn' if n == 1 else 'aren'}'t in this."] if n else []

    def left_out(self, said: Iterable[Said], word: str, undated: int) -> dict[str, Any]:
        out = an.left_out(said, word, undated)
        return {"these_cover": f"more than {self.office}: all of {self.p.name}, or the whole committee where it says so"} | out if (
            out and self.office) else out

    def about(self, heard: an.Heard, q: Named) -> list[Said]:
        """The answers to one question, and those that don't show which question they are for, in case they're to this one."""
        return [s for s in heard.said if s.row["question_id"] == q.id or s.row["question_id"] is None and s.bucket == an.BLANK]

    def blank_line(self, said: Iterable[Said], word: str) -> list[str]:
        n = sum(s.bucket == an.BLANK for s in self.here(said))
        what = "which question or which answer" if word == "answer" else "which code"
        return [f"{plural(n, word)} by {self.who}'s canvassers {'doesn' if n == 1 else 'don'}'t show {what}, so "
                f"{'it is' if n == 1 else 'they are'} in no count."] if n else []

    def undated(self, resource: str, wanted: set[int] | None = None) -> int:
        """The records that fit no dates at all, for some questions or codes or for every one."""
        return sum(n for what, n in self.tb.store.undated(resource, self.p.committee_id).items() if wanted is None or what in wanted)

    @staticmethod
    def undated_line(n: int, word: str, to: str = "") -> list[str]:
        return [f"{plural(n, word)}{to} in the whole committee {'has' if n == 1 else 'have'} no date, and no knock that would give "
                f"{'it' if n == 1 else 'them'} one, so {'it is' if n == 1 else 'they are'} in no count whatever dates are asked about."
                ] if n else []

    def person(self, x: dict[str, Any] | None) -> str:
        return (_person_name(self.tb, x) or f"person {x['person_id']}") if x else "nobody known"

    def group_key(self, by: str, s: Said) -> Any:
        # People with no precinct stay with their own office, so there is a group of them for each one.
        return {"office": s.office, "person": (s.person or {}).get("person_id"),
                "precinct": (s.precinct or (NO_LISTS if not self.p.precincts else NO_PRECINCT if s.looked_up else NOT_LOOKED_UP), s.office),
                "week": an.monday(s.day)}[by]

    def group_head(self, by: str, key: Any, s: Said) -> dict[str, Any]:
        if by == "person":
            return {"person": self.person(s.person), "person_id": key, "office": (s.person or {}).get("office")}
        if by == "precinct":
            return dict(zip(("precinct", "office"), key, strict=True))
        return {by: key}


def _precinct(g: dict[str, Any], people: str = "") -> str:
    return f"{people}{g['precinct']}" if g["precinct"] in NOWHERE else f"Precinct {g['precinct']}"


def _office(name: str) -> str:
    """An office at the start of a line."""
    return f"In {name}" if name == NO_OFFICE else name


def _offices(ask: _Ask, rows: Iterable[Said]) -> list[str]:
    """The program's offices, then any other the roster has someone in, then the answers in no office yet."""
    more = {s.office for s in rows if s.office} - {*ask.p.offices}
    return [*ask.p.offices, *sorted(more, key=lambda o: (o == NO_OFFICE, o))]


def _by(group_by: str) -> str:
    group_by = {"canvasser": "person"}.get(group_by, group_by)
    if group_by not in GROUPS:
        raise ToolInputError("group_by must be none, office, week, person or precinct")
    return group_by


def _several(text: str, hits: list[Named], kind: str, then: str = "") -> ToolInputError:
    names = "; ".join(f"{x.name} ({x.van}, {x.id})" if x.label and x.van else x.name if x.name.endswith(f" ({x.id})") else
                      f"{x.name} ({x.id})" for x in hits[:12])
    return ToolInputError(f"{text!r} could be {len(hits)} {kind}s: {names}. Ask which one{then}", f"could be {len(hits)} {kind}s")


def _mostly_asked(ask: _Ask, hits: list[Named]) -> Named | None:
    """Of several questions, the one far more of the program's people answered than all the others together, if there is one."""
    asked = Counter(q for _, q in {(s.voter, s.row["question_id"]) for s in ask.hear(SURVEY).counted()})
    first = max(hits, key=lambda q: asked[q.id], default=None)
    rest = sum(asked[q.id] for q in hits if q is not first)
    return first if first and asked[first.id] >= max(FEW, 5 * rest) else None


def _find_question(ask: _Ask, text: str) -> Named:
    names = ask.names
    hits = an.find(names.in_data, text) or an.find(names.questions.values(), text)
    if len(hits) == 1:
        return hits[0]
    # "The mayor question" is the one the settings name, or else the one the program asks. Every answer says which it was.
    first = [q for q in hits if names.is_support_question(q)]
    if main := first[0] if len(first) == 1 else _mostly_asked(ask, first or hits):
        return main
    if hits:
        raise _several(text, hits, "question")
    if codes := an.find(names.codes.values(), text):
        raise ToolInputError(f"No survey question is called {text!r}, but there is an activist code {codes[0].name}. Use "
                             "activist_codes_applied for it", "no question with that name, but a code has it")
    known = "; ".join(q.name for q in names.in_data[:20]) or "none"
    raise ToolInputError(f"No survey question is called {text!r}. The questions in this data: {known}", "no question with that name")


def _word(text: str) -> str | None:
    """The words the settings give a meaning to."""
    return {"support": "support", "supporter": "support", "supporters": "support", "supportive": "support", "supporting": "support",
            "undecided": "undecided", "undecideds": "undecided", **dict.fromkeys(
                ("oppose", "opposes", "opposed", "opposing", "opposition", "opponent", "opponents"), "oppose")}.get(" ".join(text.lower().removesuffix("voters").split()))


def _support_question(ask: _Ask, why: str) -> Named:
    set_ = ask.p.survey.support_question
    if not set_:
        raise ToolInputError(f"Nobody has set which question and answers mean {why} for {ask.p.name} ([programs.survey] in the "
                             "settings), so name the question: " + "; ".join(q.name for q in ask.names.in_data[:20]),
                             f"nobody has set which question means {why}")
    return _find_question(ask, set_)


def _find_answers(ask: _Ask, q: Named, text: str) -> tuple[str, set[int]]:
    """What to call the answers asked for, and which they are: one answer, or a word the settings define."""
    names, word = ask.names, _word(text)
    if word and (got := names.meaning(q, word)):
        return word, got
    hits = an.find(names.answers[q.id].values(), text)
    if len(hits) == 1:
        return hits[0].name, {hits[0].id}
    if word in ("support", "oppose"):
        raise ToolInputError(f"Nobody has set which answers to {q.name} mean {word}, so ask about its answers by name: "
                             + "; ".join(a.name for a in names.answers[q.id].values()), f"nobody has set which answers mean {word}")
    if hits:
        raise _several(text, hits, "answer", f", or leave answer out to get every answer to {q.name}")
    raise ToolInputError(f"{q.name} has no answer called {text!r}. Its answers: "
                         + "; ".join(a.name for a in names.answers[q.id].values()), "no answer with that name")


def _question_of(ask: _Ask, text: str) -> Named:
    """The question an answer alone points to."""
    word = _word(text)
    if word:
        return _support_question(ask, word)
    hits = [q for q in ask.names.in_data if an.find(ask.names.answers[q.id].values(), text)]
    exact = [q for q in hits if any(a.is_(text) for a in ask.names.answers[q.id].values())]
    hits = exact or hits
    if first := [q for q in hits if ask.names.is_support_question(q)]:
        main = first[0] if len(first) == 1 else _mostly_asked(ask, first)
        if main and all(q in first or ask.names.is_second_ask(q) for q in hits):
            return main
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise ToolInputError(f"No question has an answer called {text!r}. Name the question: "
                             + "; ".join(q.name for q in ask.names.in_data[:20]), "no question has that answer")
    raise ToolInputError(f"{text!r} is an answer to {len(hits)} questions: {'; '.join(q.name for q in hits)}. Ask which one",
                         f"an answer to {len(hits)} questions")


# -- survey_results ------------------------------------------------------------------


def _tally(ask: _Ask, q: Named, rows: list[Said]) -> dict[str, Any]:
    """The people who answered, and how many gave each answer, in the script's order."""
    n, by = len(rows), Counter(s.row["answer_id"] for s in rows)
    order = [*ask.names.answers[q.id], *(i for i in by if i not in ask.names.answers[q.id])]
    out: dict[str, Any] = {"people_who_answered": n, "answers": []}
    for i in order:
        if by[i]:
            a = ask.names.answer(q.id, i)
            means = next((w for w in MEANS if i in ask.names.meaning(q, w)), None)
            out["answers"].append({"answer": a.name, "van_name": a.van, "people": by[i], "percent": percent(by[i], n)}
                                  | ({"means": means} if means else {}))
    for word in MEANS:
        if means_ := ask.names.meaning(q, word):
            k = sum(by[i] for i in means_)
            out[word] = {"people": k, "percent": percent(k, n), "answers": [ask.names.answer(q.id, i).name for i in order if i in means_]}
    if 0 < n < FEW:
        out["note"] = f"Only {plural(n, 'person', 'people')} answered, too few to read much into."
    return out


def _base(ask: _Ask, q: Named, n: int) -> str:
    """Who a percentage is out of: "311 supporters asked", or "1,080 people who answered"."""
    word = ask.names.asked_of(q)
    if n == 1:
        word = word.removesuffix("s")
    return f"{n:,} {word} asked" if word else f"{plural(n, 'person', 'people')} who answered"


def _share(k: int, n: int, of: str) -> str:
    return f"{percent_words(k, n)} ({k:,} of {of})"


def _few(n: int) -> str:
    return " That's too few people to read much into." if n < FEW else ""


def _yes(ask: _Ask, q: Named) -> int | None:
    """The Yes of a yes or no question. How many said yes is what people ask about, even when most said no."""
    names = {a.name.strip().casefold(): i for i, a in ask.names.answers[q.id].items() if a.van}
    return names["yes"] if {"yes", "no"} <= set(names) and len(names) <= 3 else None


def _top_line(ask: _Ask, q: Named, rows: list[Said]) -> str:
    """One line for one question: support, undecided and oppose where the settings say what those are, the yes of a yes or no
    question, else its top answer."""
    n, by = len(rows), Counter(s.row["answer_id"] for s in rows)
    if means := [(w, m) for w in MEANS if (m := ask.names.meaning(q, w))]:
        said = ", ".join(f"{w} {_share(k, n, _base(ask, q, n)) if not i else f'{percent_words(k, n)} ({k:,})'}"
                         for i, (w, m) in enumerate(means) for k in [sum(by[x] for x in m)])
        return f"{q.name}: {said}.{_few(n)}"
    if (yes := _yes(ask, q)) is not None:
        return f"{q.name}: yes {_share(by[yes], n, _base(ask, q, n))}.{_few(n)}"
    k = max(by.values())
    top = [ask.names.answer(q.id, i).name for i, m in by.items() if m == k]
    return (f"{q.name}: most common answer{f's {_some(top, 3)}, each' if len(top) > 1 else f' {top[0]},'} "
            f"{_share(k, n, _base(ask, q, n))}.{_few(n)}")


def _all_line(ask: _Ask, q: Named, rows: list[Said]) -> str:
    """Every answer to one question, most people first."""
    n, by = len(rows), Counter(s.row["answer_id"] for s in rows)
    parts = [f"{ask.names.answer(q.id, i).name} {percent_words(k, n)} ({k:,})" for i, k in by.most_common()]
    return ", ".join(parts)


def _measure(ask: _Ask, q: Named, rows: list[Said], answer: str | None) -> list[tuple[str, set[int]]]:
    """What to follow through groups and weeks: the answer asked for, else support, else yes, else the most common answer."""
    if answer:
        return [_find_answers(ask, q, answer)]
    if means := [(w, m) for w in MEANS if (m := ask.names.meaning(q, w))]:
        return means
    if not rows:
        return []
    if (yes := _yes(ask, q)) is not None:
        return [(ask.names.answer(q.id, yes).name, {yes})]
    top = Counter(s.row["answer_id"] for s in rows).most_common(1)[0][0]
    return [(ask.names.answer(q.id, top).name, {top})]


def _count(rows: Iterable[Said], ids: set[int]) -> int:
    return sum(s.row["answer_id"] in ids for s in rows)


def _first_and_last(ask: _Ask, q: Named, heard: an.Heard) -> dict[str, Any]:
    """The question's first and last day with an answer, when the program (or the office asked about) was talking to people
    before or after them."""
    days = {s.day for s in ask.here(heard.counted()) if s.row["question_id"] == q.id}
    talked = {a.row["canvass_date"] for a in heard.talks() if ask.office in (None, a.office)}
    out = {}
    if days and any(d < min(days) for d in talked):
        out["first_answer"] = min(days)
    if days and any(d > max(days) for d in talked):
        out["last_answer"] = max(days)
    return out


def _movement(ask: _Ask, q: Named, all_rows: list[Said], what: str, ids: set[int]) -> dict[str, Any]:
    """One answer's share by week, for the program and each office, and whether first to last is more than chance."""
    weeks = an.weeks(ask.start, ask.end)
    weekly = an.latest(all_rows, lambda s: (s.voter, an.monday(s.day)))
    series = []
    offices = _offices(ask, weekly)
    for office in [ask.office] if ask.office else [None, *(offices if len(offices) > 1 else ())]:
        rows = [[s for s in weekly if an.monday(s.day) == m and office in (None, s.office)] for m, _ in weeks]
        k, n = [_count(x, ids) for x in rows], [len(x) for x in rows]
        pct = [percent(a, b) for a, b in zip(k, n, strict=True)]
        one: dict[str, Any] = {"of": office or ask.p.name, "people": k, "people_who_answered": n, "percent": pct}
        steps = [None if a is None or b is None else b - a for a, b in zip(pct, pct[1:], strict=False)]
        if steps:
            one["change_in_points_from_the_week_before"] = steps
            if pct[0] is not None and pct[-1] is not None:
                one["change_in_points_first_to_last"] = pct[-1] - pct[0]
            sure = an.beyond_chance(k[0], n[0], k[-1], n[-1])
            one["first_to_last"] = ("too few people to say" if sure is None else "more than chance alone would give" if sure
                                    else "no more than chance alone could give")
        if few := [label for (_, label), x in zip(weeks, n, strict=True) if 0 < x < FEW]:
            one["weeks_with_too_few_people_to_read_much_into"] = few
        series.append(one)
    return {"answer": what, "weeks": [label for _, label in weeks], "series": series,
            **({"note": TURNOVER} if len(weeks) > 1 else {})}


def _week_lines(q: Named, moves: dict[str, Any]) -> list[str]:
    weeks, lines = moves["weeks"], []
    for i, one in enumerate(moves["series"]):
        shares = ", ".join(f"{w} {'nobody answered' if not n else f'{percent_words(k, n)} ({k:,} of {n:,})'}" for w, k, n in zip(
            weeks, one["people"], one["people_who_answered"], strict=True))
        line = f"{_office(one['of'])}, {f'{q.name}, ' if not i else ''}{moves['answer']} by week: {shares}."
        if (d := one.get("change_in_points_first_to_last")) is not None:
            moved = f"{'Up' if d > 0 else 'Down'} {plural(abs(d), 'point')} first to last" if d else "No change first to last"
            line += f" {moved}, {one['first_to_last']}."
        if few := [f"{w} ({n:,})" for w, n in zip(weeks, one["people_who_answered"], strict=True) if 0 < n < FEW]:
            line += f" Too few people to read much into: {pc.and_(few)}."
        lines.append(line)
    return lines + ([moves["note"]] if "note" in moves else [])


def _group_rows(ask: _Ask, q: Named, rows: list[Said], by: str, measures: list[tuple[str, set[int]]],
                group: Iterable[Said] = ()) -> list[dict[str, Any]]:
    """The same people split up, so the groups add to the total. `group` is the people asked about by their answer to another
    question: each is where that answer puts them, with an answer to this one or not."""
    asked_about = {s.voter: s for s in group}
    without = [s for who, s in asked_about.items() if who not in {r.voter for r in rows}]
    buckets: dict[Any, list[Said]] = defaultdict(list)
    missing: Counter = Counter()
    head: dict[Any, dict[str, Any]] = {o: {"office": o} for o in ([ask.office] if ask.office else ask.p.offices)} if by == "office" else {}
    for s in rows:
        at = asked_about.get(s.voter, s)
        key = ask.group_key(by, at)
        buckets[key].append(s)
        head.setdefault(key, ask.group_head(by, key, at))
    for s in without:
        key = ask.group_key(by, s)
        missing[key] += 1
        head.setdefault(key, ask.group_head(by, key, s))
    out = []
    for key, h in head.items():
        mine = buckets[key]
        one = h | {"people_who_answered": len(mine)} | {
            what: {"people": _count(mine, ids), "percent": percent(_count(mine, ids), len(mine))} for what, ids in measures}
        if by == "office":
            one["answers"] = {a["answer"]: a["people"] for a in _tally(ask, q, mine)["answers"]}
        if missing:
            one["people_without_an_answer"] = missing[key]
        if 0 < len(mine) < FEW:
            one["too_few_to_read_much_into"] = True
        out.append(one)
    if by == "office":
        return out
    # Canvassers go by how many people they talked to, never by what those people said.
    first = measures[0][0] if measures and by != "person" else None
    return sorted(out, key=lambda g: (-(g[first]["people"] if first else 0), -g["people_who_answered"], [str(x) for x in list(g.values())[:2]]))


def _group_lines(groups: list[dict[str, Any]], by: str, measures: list[tuple[str, set[int]]], show: int = 6) -> list[str]:
    lines = []
    for g in groups[:show]:
        name = {"office": lambda: _office(g["office"]), "person": lambda: whom(g),
                "precinct": lambda: f"{_precinct(g, 'People with ')}, {g['office']}"}[by]()
        n = g["people_who_answered"]
        said = ", ".join(f"{what} {percent_words(g[what]['people'], n)} ({g[what]['people']:,}{f" of {plural(n, 'person', 'people')}" if not i else ''})"
                         for i, (what, _) in enumerate(measures))
        lines.append(f"- {name}: {said if n else 'nobody answered'}" + (", too few people to read much into" if 0 < n < FEW else ""))
    if len(groups) > show:
        lines.append(f"- and {len(groups) - show} more")
    return lines


async def survey_results(tb: Toolbox, start_date: str, end_date: str | None = None, program: str | None = None,
                         office: str | None = None, question: str | None = None, answer: str | None = None,
                         group_by: str = "none", among_question: str | None = None, among_answer: str | None = None) -> dict[str, Any]:
    by = _by(group_by)
    ask = _Ask(tb, "survey_results", start_date, end_date, program, office)
    if stop := ask.cannot(SURVEY):
        return stop
    question, answer, among_question, among_answer = ((x or "").strip() or None for x in (question, answer, among_question, among_answer))
    if among_question and not among_answer:
        raise ToolInputError("among_question needs among_answer: which answer the people gave")
    if among_answer and not question and not answer:
        raise ToolInputError("Name the question to look at among those people. The questions: "
                             + "; ".join(q.name for q in ask.names.in_data[:20]))
    q = _find_question(ask, question) if question else _question_of(ask, answer) if answer else None
    if q is None and by != "none":
        raise ToolInputError("Name the question to split up. The questions: " + "; ".join(x.name for x in ask.names.in_data[:20]))
    heard = ask.hear(SURVEY)
    if not heard.traceable():
        return ask.head() | {"can_not_say": {
            "say_first": f"VAN shows neither who recorded the answers nor which knock they go with, so there is no telling which of "
                         f"the {plural(len(heard.committees()), 'answer')} in the committee are {ask.p.name}'s. That isn't zero.",
            "answers_in_the_whole_committee": len(heard.committees())},
            "left_out": ask.left_out(heard.said, "answers", ask.undated(SURVEY))} | ask.tail(SURVEY)
    if q is None:
        return _overview(ask, heard)
    return _one_question(ask, heard, q, answer, by, among_question, among_answer)


def _overview(ask: _Ask, heard: an.Heard) -> dict[str, Any]:
    """Every question the program asked, a line each. The ones it hardly asks share the last line, with no percentages to
    mistake for the program's."""
    found, lines, hardly = [], [], []
    counted, shown = heard.counted(), []
    # The question about support first, then as the program's settings and VAN number them.
    order = sorted(ask.names.in_data, key=lambda q: (not ask.names.is_support_question(q), not ask.names.is_second_ask(q), q.id))
    for q in order:
        rows = ask.here(an.latest(s for s in counted if s.row["question_id"] == q.id))
        shown += rows
        of_all, more = _asks_instead(ask, heard, q)
        if rows and more:
            hardly.append({"question": q.name, "people_who_answered": of_all})
        elif rows:
            lines.append(_top_line(ask, q, rows))
            tally = _tally(ask, q, rows)
            found.append({"question": q.name, "people_who_answered": tally["people_who_answered"],
                          **({"asked_of": word} if (word := ask.names.asked_of(q)) else {}),
                          **({w: tally[w] for w in MEANS if w in tally}),
                          "answers": {a["answer"]: a["people"] for a in tally["answers"]}})
    if hardly:
        lines.append(f"Hardly asked by {ask.p.name}, so there is nothing to read in {'it' if len(hardly) == 1 else 'them'}"
                     f"{' (all offices together)' if ask.office else ''}: {_with_people(hardly)}.")
    people, undated = len({s.voter for s in shown}), ask.undated(SURVEY)
    lines.insert(0, f"{ask.who}{ask.when}: {plural(people, 'person', 'people')} answered at least one question." if people else
                 f"{ask.who}{ask.when}: no survey answers counted.")
    codes = [c.label or c.name for c in ask.names.codes.values()]
    return ask.head() | {
        "answer_lines": lines + ask.waiting_line(shown) + ask.away_line(heard.said, "answer", "recorded", more=bool(people))
        + ask.blank_line(heard.said, "answer") + ask.unreviewed_line(heard.said, "answer") + ask.unknown_line(heard.said, "answer")
        + ask.no_committee_line(heard.said, "answer") + ask.undated_line(undated, "answer"),
        "counted": {"people": people, "questions": found} | ({"hardly_asked": hardly} if hardly else {}),
        **({"also_recorded": {"activist_codes": codes[:30], "next_step": "these are boxes canvassers check, not questions; "
                              "activist_codes_applied counts them"}} if codes else {}),
        "left_out": ask.left_out(heard.said, "answers", undated),
        "note": "One line a question. Name a question for all its answers, or to split it by office, week, person or precinct.",
        "not_in_the_data": NOT_HERE} | ask.tail(SURVEY)


def _asks_instead(ask: _Ask, heard: an.Heard, q: Named) -> tuple[int, list[dict[str, Any]]]:
    """How many of the program's people answered a question, and when that's hardly anyone, the questions it does ask: two
    programs in a committee can ask about one race in two ways, and a few of one's people answer the other's. Every office
    counts here whichever was asked about, since one office's few answers say nothing about what the program asks. Never for
    a question only some people get."""
    asked: dict[int, set[Any]] = defaultdict(set)
    for s in heard.counted():
        asked[s.row["question_id"]].add(s.voter)
    n = len(asked[q.id])
    if n >= FEW or ask.names.is_second_ask(q) or ask.names.asked_of(q):
        return n, []
    most = sorted(((len(asked[x.id]), x.name) for x in ask.names.in_data), reverse=True)
    return n, [{"question": name, "people_who_answered": k} for k, name in most[:3] if k >= max(FEW, 5 * n)]


def _with_people(questions: list[dict[str, Any]]) -> str:
    return pc.and_([f"{x['question']} ({plural(x['people_who_answered'], 'person', 'people')})" for x in questions])


def _one_question(ask: _Ask, heard: an.Heard, q: Named, answer: str | None, by: str, among_question: str | None,
                  among_answer: str | None) -> dict[str, Any]:
    names = ask.names
    said = ask.about(heard, q)
    every = [s for s in said if s.bucket == "counted"]
    picked = _find_answers(ask, q, answer) if answer else None
    group: list[Said] = []                 # the people asked about, by their answer to another question
    group_words, everyone_asked = "", False
    if among_answer:
        q2 = _find_question(ask, among_question) if among_question else _question_of(ask, among_answer)
        if q2.id == q.id:
            raise ToolInputError(f"question and among_question are both {q.name}; among_question is for another question")
        word, ids = _find_answers(ask, q2, among_answer)
        if names.is_support_question(q2) and word == "support" == _word(names.asked_of(q)):
            # Only supporters were asked, and some became one at the second ask: the first ask alone would lose those.
            among_answer, everyone_asked = None, True
    if among_answer:
        others = an.latest(s for s in heard.counted() if s.row["question_id"] == q2.id)
        group = [s for s in ask.here(others) if s.row["answer_id"] in ids]
        group_words = f"{word} on {q2.name}"
        same_day = {(s.voter, s.day): s for s in an.latest(every, lambda s: (s.voter, s.day))}
        rows = [same_day[k] for s in group if (k := (s.voter, s.day)) in same_day]
        without = [s for s in group if (s.voter, s.day) not in same_day]
    else:
        rows, without = ask.here(an.latest(every)), []
    people = group or rows                 # everyone the counts are about
    n = len(rows)
    tally = _tally(ask, q, rows)
    counted: dict[str, Any] = {"question": q.name, "van_question_id": q.id, "asked_of": names.asked_of(q) or None} | tally
    base = _base(ask, q, n) if not among_answer else f"the {n:,} with an answer"
    lines = []
    if among_answer:
        counted["among"] = {"question": q2.name, "answer": word, "people": len(group), "with_an_answer": n, "with_no_answer": len(without),
                            "an_answer_is": "one from the same day as the other"}
        lines.append(f"{ask.who}{ask.when}: {plural(len(group), 'person', 'people')} answered {group_words}. {n:,} of them "
                     f"{'has' if n == 1 else 'have'} an answer to {q.name} from the same day, {len(without):,} "
                     f"{'doesn' if len(without) == 1 else 'don'}'t.")
    prefix = "" if among_answer else f"{ask.who}{ask.when}, "
    if not n:
        lines.append(f"{q.name}: nobody in that group has an answer from the same day." if among_answer else
                     f"{ask.who}{ask.when}: no answers to {q.name} counted.")
    else:
        if picked:
            word_, ids_ = picked
            k = _count(rows, ids_)
            counted["asked_about"] = {"answer": word_, "people": k, "percent": percent(k, n)}
            lines.append(f"{prefix}{q.name}: {word_} {_share(k, n, base)}.")
        elif words := [w for w in MEANS if w in tally]:
            bits = [f"{w} {f'{percent_words(k, n)} ({k:,})' if i else _share(k, n, base)}" for i, (w, k) in enumerate(
                (w, tally[w]["people"]) for w in words)]
            lines.append(f"{prefix}{q.name}: {', '.join(bits)}.")
            if means := ", and ".join(f"{w} means {pc.and_(tally[w]['answers'])}" for w in ("support", "oppose") if w in tally):
                lines.append(f"{means[0].upper()}{means[1:]}, as {ask.p.name}'s settings say.")
            lines.append(f"Every answer: {_all_line(ask, q, rows)}.")
        else:
            lines.append(f"{prefix}{q.name}, of {base}: {_all_line(ask, q, rows)}.")
        if n < FEW:
            lines.append(f"{plural(n, 'person', 'people')} is too few to read much into.")
    if everyone_asked:
        lines.append(f"Only supporters are asked {q.name}, so this is everyone who was asked"
                     + (", with the people who came around at the second ask." if ask.p.survey.second_ask else "."))
    first: dict[str, Any] = {}
    of_all, more = _asks_instead(ask, heard, q) if not among_answer else (0, [])
    if more:
        counted["asks_instead"] = more
        first["next_step"] = (f"{ask.p.name} hardly asks {q.name}, so this isn't what its people were asked. If one of these is about the "
                              f"same thing, call survey_results with it before answering: {'; '.join(x['question'] for x in more)}")
        part = f", {n:,} of them in {ask.office}" if ask.office and of_all else ""
        lines.insert(0, f"{ask.p.name} hardly asks {q.name}: {plural(of_all, 'person', 'people') if of_all else 'nobody'} answered it{part}. "
                        f"It mostly asks {_with_people(more)}.")
    result = ask.head() | first | {"answer_lines": lines, "counted": counted}
    here = {s.voter for s in rows}
    twice, changed = an.asked_twice(s for s in every if s.voter in here)
    if twice and not among_answer:
        counted["asked_twice_the_same_day"] = {"people": twice, "changed_their_answer": changed}
        lines.append(f"{plural(twice, 'person', 'people')} {'has' if twice == 1 else 'have'} two answers to it from the same day. Each "
                     f"counts once, by the last one; {changed:,} changed.")
    if by == "week" and among_answer:
        raise ToolInputError("group_by week can't be used with among_answer; ask for each week's dates")
    if by == "week":
        moves = [_movement(ask, q, every, what, ids) for what, ids in _measure(ask, q, rows, answer)]
        result["weeks"] = moves
        # Support and opposition are both told; undecided is what's left between them.
        told = [m for m in moves if m["answer"] != "undecided"] or moves[:1]
        for i, m in enumerate(told):
            lines.extend(x for x in _week_lines(q, m) if i + 1 == len(told) or x != TURNOVER)
        if rest := [m["answer"] for m in moves if m not in told]:
            result["weeks_note"] = f"{pc.and_(rest)} by week is in weeks too."
        lines[:] = [x for x in lines if not x.startswith("Every answer:")]
    elif by != "none" and n:
        measures = _measure(ask, q, rows, answer)
        # Asked for one of support, undecided and oppose, each row still has all three: one says little without the others.
        rest = [(w, m) for w in MEANS if w != measures[0][0] and (m := names.meaning(q, w))] if measures[0][0] in MEANS and answer else []
        result["groups"] = _group_rows(ask, q, rows, by, measures + rest, group)
        lines[:] = [x for x in lines if not x.startswith("Every answer:")]
        lines.extend(_group_lines(result["groups"], by, measures))
    if names.is_second_ask(q) and not among_answer:
        lines.extend(_second_ask(ask, heard, q, counted))
    if names.is_support_question(q) and not answer and by == "none" and not among_answer and (
            second := next((x for x in names.in_data if names.is_second_ask(x)), None)):
        result["note"] = f"This is the first ask. {second.name} is its own question and is never added to it."
    if edge := _first_and_last(ask, q, heard):
        counted |= edge
        days = [f"{w} answer {pc.day_words(edge[k])}" for k, w in (("first_answer", "first"), ("last_answer", "last")) if k in edge]
        lines.append(f"{q.name}: {pc.and_(days)}.")
    if n and not ask.p.survey.support_question:
        result["support_not_set"] = f"Nobody has set which answers mean support for {ask.p.name}, so each answer stands alone."
    if code := next((c for c in names.codes.values() if any(an.same(q.name, x) for x in (c.name, c.van) if x)), None):
        lines.append(f"These are answers to the question {q.name}. The code {code.name} is recorded separately; "
                     "activist_codes_applied counts it.")
    to, undated = f" to {q.name}", ask.undated(SURVEY, {q.id})
    lines += (ask.waiting_line(people) + ask.away_line(said, "answer", "recorded", to, bool(n)) + ask.blank_line(said, "answer")
              + ask.unreviewed_line(said, "answer", to) + ask.unknown_line(said, "answer", to) + ask.no_committee_line(said, "answer", to)
              + ask.undated_line(undated, "answer", to))
    return result | {"left_out": ask.left_out(said, "answers", undated), "not_in_the_data": NOT_HERE} | ask.tail(SURVEY)


WENT = (("moved_to_support", "support", "moved to support"), ("moved_to_oppose", "oppose", "moved to oppose"),
        ("stayed_undecided", "undecided", "stayed undecided"))


def _second_ask(ask: _Ask, heard: an.Heard, q: Named, counted: dict[str, Any]) -> list[str]:
    """What became of the people undecided at first: asked again or not, and where they went, on the same day."""
    names = ask.names
    firsts = [x for x in names.in_data if names.is_support_question(x)]
    q1 = firsts[0] if len(firsts) == 1 else _mostly_asked(ask, firsts)
    if q1 is None or not names.meaning(q1, "undecided"):
        return []
    rows = heard.counted()
    first = ask.here(an.latest(s for s in rows if s.row["question_id"] == q1.id))
    unsure = [s for s in first if s.row["answer_id"] in names.meaning(q1, "undecided")]
    then = {(s.voter, s.day): s for s in an.latest((s for s in rows if s.row["question_id"] == q.id), lambda s: (s.voter, s.day))}
    again = [then[k] for s in unsure if (k := (s.voter, s.day)) in then]
    n = len(again)
    # Only what the settings give a meaning to is called support, opposition or still undecided. The rest gave another answer.
    went = {key: _count(again, ids) for key, word, _ in WENT if (ids := names.meaning(q, word))}
    other, elsewhere = n - sum(went.values()), {"moved_to_support", "stayed_undecided"} <= went.keys()
    counted["undecided_at_first"] = {"people": len(unsure), "asked_again": n} | went | {
        "went_elsewhere" if elsewhere else "gave_another_answer": other} | (
        {"percent_moved_to_support": percent(went["moved_to_support"], n)} if "moved_to_support" in went else {}) | (
        {"too_few_to_read_much_into": True} if 0 < n < FEW else {})
    if not unsure:
        return []
    if not n:
        return [f"Of the {plural(len(unsure), 'person', 'people')} undecided on {q1.name}, nobody was asked again the same day."]
    parts = [f"{went[key]:,} {words}" + (f" ({percent_words(went[key], n)})" if key == "moved_to_support" else "")
             for key, _, words in WENT if key in went]
    parts.append(f"{other:,} {'went elsewhere' if elsewhere else 'gave another answer'}")
    return [f"Of the {plural(len(unsure), 'person', 'people')} undecided on {q1.name}, {n:,} {'was' if n == 1 else 'were'} asked again the "
            f"same day{f': {pc.and_(parts)}' if went else ''}." + (f" {plural(n, 'person', 'people')} is too few to read much into." if n < FEW else "")]


# -- activist_codes_applied --------------------------------------------------------------


def _find_codes(ask: _Ask, text: str) -> Named:
    hits = an.find(ask.names.codes.values(), text)
    if len(hits) == 1:
        return hits[0]
    if any(an.same(text, g) for g in {c.group for c in ask.p.codes.values() if c.group}):
        raise ToolInputError(f"{text!r} is a group of codes; pass it as group", "a group of codes, not a code")
    if hits:
        raise _several(text, hits, "code")
    if q := an.find(ask.names.in_data, text):
        raise ToolInputError(f"No activist code is called {text!r}, but there is a survey question {q[0].name}. Use survey_results "
                             "for it", "no code with that name, but a question has it")
    known = "; ".join(c.name for c in list(ask.names.codes.values())[:20]) or "none"
    raise ToolInputError(f"No activist code is called {text!r}. The codes in this data: {known}", "no code with that name")


def _find_group(ask: _Ask, text: str) -> str:
    groups = list(dict.fromkeys(c.group for c in ask.p.codes.values() if c.group))
    hits = [g for g in groups if an.same(text, g)] or [g for g in groups if text.strip().lower() in g.lower()]
    if len(hits) == 1:
        return hits[0]
    if not groups:
        raise ToolInputError(f"{ask.p.name}'s settings put no codes in groups ([programs.codes]), so ask for a code")
    raise ToolInputError(f"{'Several groups match' if hits else 'No group is called'} {text!r}. The groups: {'; '.join(groups)}",
                         "no single group matches")


def _code_tally(rows: list[Said]) -> dict[str, Any]:
    """People once each, and the codes they carry: each code once a person, so the second is never fewer."""
    people, codes = len({s.voter for s in rows}), len({(s.voter, s.row["code_id"]) for s in rows})
    return {"people": people, "codes_applied": codes} | ({"times_applied": len(rows)} if len(rows) != codes else {})


async def activist_codes_applied(tb: Toolbox, start_date: str, end_date: str | None = None, program: str | None = None,
                                 office: str | None = None, code: str | None = None, group: str | None = None,
                                 group_by: str = "none") -> dict[str, Any]:
    by = _by(group_by)
    ask = _Ask(tb, "activist_codes_applied", start_date, end_date, program, office)
    if stop := ask.cannot(CODES):
        return stop
    one = _find_codes(ask, code) if (code or "").strip() else None
    kind = _find_group(ask, group) if (group or "").strip() else None
    if one and kind:
        raise ToolInputError("Give a code or a group, not both")
    heard = ask.hear(CODES)
    if not heard.traceable():
        return ask.head() | {"can_not_say": {
            "say_first": f"VAN shows neither who applied the codes nor which knock they go with, so there is no telling which of the "
                         f"{plural(len(heard.committees()), 'code')} in the committee are {ask.p.name}'s. That isn't zero.",
            "codes_in_the_whole_committee": len(heard.committees())},
            "left_out": ask.left_out(heard.said, "codes", ask.undated(CODES))} | ask.tail(CODES)
    codes = ask.names.codes
    wanted = {i for i, c in codes.items() if (one is None or c.id == one.id) and (kind is None or c.group == kind)}
    said = [s for s in heard.said if s.row["code_id"] in wanted or s.row["code_id"] is None and (s.bucket == an.BLANK or not (one or kind))]
    rows = [s for s in said if s.bucket == "counted"]
    if ask.office:          # each person is in one office, by their latest code, asked for alone or split by office
        home = {s.voter: s.office for s in an.latest(rows)}
        rows = [s for s in rows if home[s.voter] == ask.office]
    talked = len({a.row["van_id"] for a in heard.talks() if ask.office in (None, a.office)})
    total = _code_tally(rows)
    counted: dict[str, Any] = total | {"people_talked_to_in_these_dates": talked}
    each = []
    for i in sorted({s.row["code_id"] for s in rows} | (wanted if one or kind else set())):
        c, t = codes[i], _code_tally([s for s in rows if s.row["code_id"] == i])
        each.append({"code": c.name, "van_name": c.van, "van_code_id": i, "group": c.group or None, "people": t["people"]}
                    | ({"times_applied": t["times_applied"]} if "times_applied" in t else {})
                    | ({} if c.label else {"no_label": "The settings give this code no label, so this is VAN's name for it. What it "
                                                       "means isn't known here."}))
    each.sort(key=lambda c: -c["people"])
    counted["codes"] = each
    if one or kind:
        counted["asked_for"] = {k: each[0][k] for k in ("code", "no_label") if k in each[0]} if one else {"group": kind}
    # In the lines and not only the note: an assistant asked for a percentage gave both counts and left the division to the reader.
    lines, talk = [], (f"In the same dates, {ask.who} talked to {plural(talked, 'person', 'people')}. That isn't how many were asked: "
                       "nothing is saved for a box nobody checked, so there's no percentage.")
    label = lambda c: c["code"] if "no_label" not in c else f"{c['code']} (VAN's name; it has no label)"  # noqa: E731
    more = "One person can carry several, so the codes add up to more than the people."
    if one:
        lines.append(f"{ask.who}{ask.when}, code {label(each[0])}: " + (
            f"{plural(total['people'], 'person', 'people')}" + (f", applied {total['times_applied']:,} times" if "times_applied" in total else "")
            if rows else "nobody has it from these dates") + ".")
    elif not rows:
        lines.append(f"{ask.who}{ask.when}: no {f'{kind} ' if kind else ''}codes applied at doors.")
    else:
        head = f"{ask.who}{ask.when}{f', {kind}' if kind else ''}: {plural(total['people'], 'person', 'people')} with " \
               f"{plural(total['codes_applied'], 'code')} applied."
        lines.append(head + (f" {more}" if total["codes_applied"] > total["people"] else ""))
        groups = [kind] if kind else [*dict.fromkeys(c.group for c in ask.p.codes.values() if c.group), None]
        by_group = []
        for g in groups:
            mine = [c for c in each if c["group"] == g]
            if not mine:
                continue
            t = _code_tally([s for s in rows if (codes[s.row["code_id"]].group or None) == g])
            listed = ", ".join(f"{label(c)} {c['people']:,}" for c in mine)
            if g:
                by_group.append({"group": g} | t)
                lines.append(f"{g}: {plural(t['people'], 'person', 'people')}, {plural(t['codes_applied'], 'code')}. {listed}."
                             if not kind else f"{listed}.")
            else:
                lines.append(f"{'In no group: ' if len(groups) > 1 else ''}{listed}.")
        if by_group:
            counted["groups"] = by_group
    lines.append(talk)
    result = ask.head() | {"answer_lines": lines, "counted": counted}
    if by != "none" and rows:
        result["groups"] = _code_groups(ask, rows, by)
        lines[1:1] = _code_group_lines(result["groups"], by) + _shared_line(rows, by)
    lines += ask.waiting_line(rows)
    if away := [s for s in ask.here(said) if s.bucket == "away_from_door"]:
        counted["applied_away_from_a_door"] = _code_tally(away)
        lines += ask.away_line(said, "code", "applied", more=bool(rows))
    if gone := sum(s.bucket == "removed" and ask.office in (None, s.office) for s in said):
        counted["removed_later"] = gone
        lines.append(f"{plural(gone, 'code')} {'was' if gone == 1 else 'were'} taken off later, so {'it isn' if gone == 1 else 'they aren'}'t "
                     "in this.")
    if one and (q := next((q for q in ask.names.in_data if any(an.same(q.name, x) for x in (one.name, one.van) if x)), None)):
        lines.append(f"This is the code {one.name}. Answers to the question {q.name} are recorded separately; survey_results counts them.")
    to, undated = f" for {one.name if one else kind}" if one or kind else "", ask.undated(CODES, wanted if one or kind else None)
    lines += ask.blank_line(said, "code") + ask.unreviewed_line(said, "code", to) + ask.unknown_line(said, "code", to)
    lines += ask.no_committee_line(said, "code", to) + ask.undated_line(undated, "code", to)
    return result | {
        "left_out": ask.left_out(said, "codes", undated),
        "note": "VAN keeps nothing for a box nobody checked, so there is no telling how many people were asked and no percentage of "
                "them. People talked to is only for scale.",
        "not_in_the_data": NOT_HERE} | ask.tail(CODES)


def _code_groups(ask: _Ask, rows: list[Said], by: str) -> list[dict[str, Any]]:
    """The same people split up. A person is in one group by their latest code, but for weeks: once in each week."""
    if by == "week":
        out = []
        for m, label in an.weeks(ask.start, ask.end):
            out.append({"week": label} | _code_tally([s for s in rows if an.monday(s.day) == m]))
        return out
    home = {s.voter: s for s in an.latest(rows)}
    buckets: dict[Any, list[Said]] = defaultdict(list)
    head: dict[Any, dict[str, Any]] = {o: {"office": o} for o in ([ask.office] if ask.office else ask.p.offices)} if by == "office" else {}
    for s in rows:
        at = home[s.voter]
        key = ask.group_key(by, at)
        buckets[key].append(s)
        head.setdefault(key, ask.group_head(by, key, at))
    out = [h | _code_tally(buckets[k]) for k, h in head.items()]
    return out if by == "office" else sorted(out, key=lambda g: (-g["people"], [str(x) for x in list(g.values())[:2]]))


def _shared_line(rows: list[Said], by: str) -> list[str]:
    """Said when a group has codes somebody else applied, so they aren't read as all its own."""
    if by not in ("person", "office"):
        return []
    from_: dict[Any, set[Any]] = defaultdict(set)
    for s in rows:
        from_[s.voter].add(s.person["person_id"] if by == "person" else s.office)
    n = sum(len(x) > 1 for x in from_.values())
    who, latest = ("canvasser", "whoever applied the latest one") if by == "person" else ("office", "the office of the latest one")
    return [f"{plural(n, 'person', 'people')} {'has' if n == 1 else 'have'} codes from more than one {who}. Each is counted once, with all "
            f"their codes, under {latest}."] if n else []


def _code_group_lines(groups: list[dict[str, Any]], by: str, show: int = 8) -> list[str]:
    lines = []
    for g in groups[:show]:
        name = (whom(g) if by == "person" else f"{_precinct(g)}, {g['office']}" if by == "precinct" else
                _office(g[by]))
        name = name[0].upper() + name[1:]
        lines.append(f"- {name}: {plural(g['people'], 'person', 'people')}"
                     + (f", {plural(g['codes_applied'], 'code')}" if g["codes_applied"] != g["people"] else ""))
    return lines + ([f"- and {len(groups) - show} more"] if len(groups) > show else [])


# -- conversations_without_answers ----------------------------------------------------------


async def conversations_without_answers(tb: Toolbox, start_date: str, end_date: str | None = None, program: str | None = None,
                                        office: str | None = None, question: str | None = None) -> dict[str, Any]:
    ask = _Ask(tb, "conversations_without_answers", start_date, end_date, program, office)
    if stop := ask.cannot(SURVEY):
        return stop
    q = _find_question(ask, question) if (question or "").strip() else None
    heard = ask.hear(SURVEY)
    if not heard.traceable():
        return ask.head() | {"can_not_say": {"say_first": "VAN shows neither who recorded the answers nor which knock they go with, so "
                                             "there is no telling which conversations have one."}} | ask.tail(SURVEY)
    talks = [a for a in heard.talks() if ask.office in (None, a.office)]
    kept = tb.store.recorded_with
    answers = an.recorded_in(talks, heard.said, ask.doors, kept(SURVEY, ask.start, ask.end))
    codes_loaded = bool(tb.store.answer_pull(CODES)["ok"])
    said_codes = ask.hear(CODES).said if codes_loaded else []
    codes = an.recorded_in(talks, said_codes, ask.doors, kept(CODES, ask.start, ask.end)) if codes_loaded else {}
    has = {cid: (q.id in got if q else bool(got)) for cid, got in answers.items()}
    people: dict[int, list[Any]] = defaultdict(list)
    for a in talks:
        people[a.person["person_id"]].append(a)
    rows = []
    for pid, mine in people.items():
        none = [a.row["contact_id"] for a in mine if not has[a.row["contact_id"]]]
        n, k = len(mine), len(mine) - len(none)
        coded = Counter(ask.names.codes[c].name if c in ask.names.codes else "a code VAN doesn't show" for cid in none for c in codes.get(cid, ()))
        rows.append({"person": ask.person(mine[0].person), "person_id": pid, "office": mine[0].person["office"], "conversations": n,
                     "with_an_answer": k, "with_no_answer": len(none), "percent_with_an_answer": percent(k, n)}
                    | ({"with_no_answer_but_a_code": sum(bool(codes.get(cid)) for cid in none), "those_codes": dict(coded.most_common(5))}
                       if codes_loaded else {})
                    | ({"too_few_to_read_much_into": True} if n < FEW else {}))
    rows.sort(key=lambda x: (x["with_an_answer"] > 0, -x["conversations"] if not x["with_an_answer"] else x["percent_with_an_answer"]))
    n, k = len(talks), sum(has.values())
    what = f"an answer to {q.name}" if q else "a survey answer"
    counted = {"conversations": n, "with_an_answer": k, "with_no_answer": n - k, "percent_with_an_answer": percent(k, n),
               "question": q.name if q else None}
    if codes_loaded:
        counted["with_no_answer_but_a_code"] = sum(bool(codes.get(cid)) for cid, ok in has.items() if not ok)
    lines = [f"{ask.who}{ask.when}: {_share(k, n, plural(n, 'conversation'))} {'has' if n == 1 else 'have'} {what}."
             + (" That's too few conversations to read much into." if n < FEW else "") if n else
             f"{ask.who}{ask.when}: no conversations counted."]

    def line(x: dict[str, Any]) -> str:
        c = x.get("with_no_answer_but_a_code")
        said = (f"{plural(x['conversations'], 'conversation')}, none with {what}" if not x["with_an_answer"] else
                f"{percent_words(x['with_an_answer'], x['conversations'])} ({x['with_an_answer']:,} of {plural(x['conversations'], 'conversation')})")
        return f"- {whom(x)}: {said}{', too few to read much into' if x['conversations'] < FEW else ''}." + (
            f" {c:,} of those with no answer {'has' if c == 1 else 'have'} a code ({', '.join(f'{w} {m}' for w, m in x['those_codes'].items())})."
            if c else "")

    def far_below(x: dict[str, Any]) -> bool:
        mine, of = x["with_an_answer"], x["conversations"]
        return of >= FEW and mine * n < k * of and an.far_apart(mine, of, k, n)

    # Nobody's share says much under 30 conversations, none at all included, so those come last and are called too few.
    apart = sorted((x for x in rows if not x["with_an_answer"] or far_below(x)), key=lambda x: x["conversations"] < FEW)
    lines += [line(x) for x in apart[:8]] + ([f"- and {len(apart) - 8} more"] if len(apart) > 8 else [])
    others = [x for x in rows if x not in apart]
    rest = sorted((Fraction(x["with_an_answer"], x["conversations"]) for x in others if x["conversations"] >= FEW))
    if apart and rest:
        of = f" with {FEW} or more conversations" if len(rest) < len(others) else ""
        low, high = (percent_words(x.numerator, x.denominator) for x in (rest[0], rest[-1]))
        lines.append(f"The other {plural(len(rest), 'person', 'people')}{of} {'has' if len(rest) == 1 else 'each have'} {what} for "
                     f"{low}{f' to {high}' if high != low else ''} of theirs.")
    if apart and (small := [f"{x['person']} ({x['conversations']})" for x in others if x["conversations"] < FEW]):
        lines.append(f"Too few conversations to read much into: {_some(small)}.")
    if n > k:
        lines.append(LOOK)
    undated, undated_codes = ask.undated(SURVEY, {q.id} if q else None), ask.undated(CODES) if codes_loaded else 0
    to = f" to {q.name}" if q else ""
    several = len(an.fits_several(talks, (s for s in heard.said if q is None or s.row["question_id"] == q.id), ask.doors))
    if several:
        lines.append(f"{plural(several, 'answer')}{to} {'doesn' if several == 1 else 'don'}'t show who recorded {'it' if several == 1 else 'them'}, "
                     f"or at which of the conversations with the same person that day, so {'it is' if several == 1 else 'they are'} in none of them.")
    if waiting := sum(a.placement == pc.NOT_LOOKED_UP for a in talks):
        lines.append(pc.waiting_words(waiting, "conversation"))
    blank = [s for s in ask.here(heard.said) if s.bucket == an.BLANK and (q is None or s.row["question_id"] in (None, q.id))]
    lines += ask.blank_line(blank, "answer") + ask.blank_line(said_codes, "code")
    lines += ask.undated_line(undated, "answer", to)
    return ask.head() | {
        "answer_lines": lines, "counted": counted, "people": rows,
        "note": "Conversations are counted doors where someone was reached. An answer is looked for in the same conversation. " + LOOK,
        "left_out": {"doors_that_do_not_count": "program_results has them"}
        | {k: v for k, v in (("answers_that_fit_several_conversations", several), ("answers_with_a_blank", len(blank)),
                             ("answers_with_no_date", undated),
                             ("codes_with_no_date", undated_codes)) if v},
        } | ask.tail(*((SURVEY, CODES) if codes_loaded else (SURVEY,)))


# -- compare_canvassers ------------------------------------------------------------------------


async def compare_canvassers(tb: Toolbox, start_date: str, end_date: str | None = None, program: str | None = None,
                             office: str | None = None, question: str | None = None) -> dict[str, Any]:
    ask = _Ask(tb, "compare_canvassers", start_date, end_date, program, office)
    if stop := ask.cannot(SURVEY):
        return stop
    q = _find_question(ask, question) if (question or "").strip() else _support_question(ask, "support")
    heard = ask.hear(SURVEY)
    if not heard.traceable():
        return ask.head() | {"can_not_say": {"say_first": "VAN shows neither who recorded the answers nor which knock they go with, so "
                                             "nobody's answers can be compared."}} | ask.tail(SURVEY)
    said = ask.about(heard, q)
    all_offices = an.latest(s for s in said if s.bucket == "counted")
    rows = ask.here(all_offices)
    means = [(w, m) for w in MEANS if (m := ask.names.meaning(q, w))]
    measures = means or [
        (ask.names.answer(q.id, i).name, {i}) for i, _ in Counter(s.row["answer_id"] for s in all_offices).most_common(2)]
    everyone, split = [], []
    for o in [ask.office] if ask.office else _offices(ask, rows):
        mine: dict[int, list[Said]] = defaultdict(list)
        for s in rows:
            if s.office == o:
                mine[s.person["person_id"]].append(s)
        got = [{"person": ask.person(mine[pid][0].person), "person_id": pid, "office": o} | x
               for pid, x in _side_by_side(mine, measures).items()]
        if o == NO_OFFICE:          # nobody to be beside, so only their own numbers
            got = [{k: x[k] for k in ("person", "person_id", "office", "people_who_answered")}
                   | {w: {k: x[w][k] for k in ("people", "percent")} for w, _ in measures} | {"standing": NOBODY} for x in got]
        everyone += got
        if differ := [x for x in got if x["standing"] == DIFFERS]:
            split.append((o, sorted(differ, key=lambda x: -(x[measures[0][0]]["percent"] or 0))))
    apart = sorted((x for x in everyone if x["standing"] == APART), key=lambda x: -max(abs(x[w]["points_from_the_rest"] or 0) for w, _ in measures))
    others = sorted((x for x in everyone if x["standing"] != APART), key=lambda x: (x["office"], -x["people_who_answered"]))
    alone, small, nobody = ([x for x in others if x["standing"] == word] for word in (ALONE, SMALL, NOBODY))
    # Plenty of people on both sides, and too few behind the gap to tell it from chance: hardly anyone gave that answer, or hardly
    # anyone gave another.
    rare = [x for x in alone if x["people_who_answered"] >= FEW and x["rest_who_answered"] >= FEW]
    alone = [x for x in alone if x not in rare]
    # Somebody's answers can be from two offices, when the voters' precincts say so. They are still one canvasser.
    who = {x["person_id"] for x in apart}
    usual = {x["person_id"] for x in others if x["standing"] == USUAL} - who
    times = Counter(x["person_id"] for x in everyone if x["standing"] != NOBODY)
    with_n = lambda group: _some([f"{x['person']}{f' in {x['office']}' if times[x['person_id']] > 1 and x['office'] != NO_OFFICE else ''} ({x['people_who_answered']:,})"  # noqa: E731
                                  for x in group])
    head = f"{ask.who}{ask.when}, {q.name}: "
    if not rows:
        lines = [f"{head}no answers counted."]
    else:
        if apart:
            first = (f"{plural(len(who), 'canvasser')} {'has' if len(who) == 1 else 'have'} answers that stand apart from the rest of the same "
                     "office.")
        elif split:
            first = f"the canvassers in {pc.and_([o for o, _ in split])} differ, and nothing shows whose answers are unusual."
        elif usual:
            first = f"{'of those who can be compared, ' if alone or rare or nobody else ''}nobody's answers stand apart from the rest of the same office."
        elif rare:
            first = "nobody can be compared. The gaps between them rest on too few people to rule out chance."
        else:
            first = f"nobody can be compared. That takes answers from {FEW} people, and from {FEW} more by others in the same office."
        lines = [head + first]
        for x in apart:
            bits = [f"{w} {_share(x[w]['people'], x['people_who_answered'], plural(x['people_who_answered'], 'person', 'people'))}, where the "
                    f"rest have {_share(x[w]['rest_people'], x['rest_who_answered'], '{:,}'.format(x['rest_who_answered']))}"
                    for w, _ in measures if x[w]["stands_apart"]]
            lines.append(f"- {x['person']}, {x['office']}: {'; '.join(bits)}.")
        for o, differ in split:
            lines.append(f"- {o}: {_differ_words(differ, [x for x in small if x['office'] == o], measures)}."
                         + (" They differ, and nothing shows whose answers are unusual." if apart else ""))
        if apart or split:
            lines.append("Different turf gives different answers, so this is something to look at and not a finding.")
        if usual:
            lines.append(f"{plural(len(usual), 'other canvasser') if apart else plural(len(usual), 'canvasser')} with {FEW} or more people "
                         f"{'is' if len(usual) == 1 else 'are'} within the usual range.")
    to, undated = f" to {q.name}", ask.undated(SURVEY, {q.id})
    if alone:
        lines.append(f"Too few answers to compare them with the rest of their office: {with_n(alone)}.")
    if rare:
        lines.append(f"A gap to the rest of their office that rests on too few people to rule out chance: {with_n(rare)}.")
    if nobody:
        lines.append(f"In no office yet, so there is nobody to compare them with: {with_n(nobody)}.")
    if small:
        lines.append(f"Too few people to compare: {with_n(small)}.")
    return ask.head() | {
        "answer_lines": lines + ask.waiting_line(rows) + ask.away_line(said, "answer", "recorded", to, bool(rows)) + ask.blank_line(said, "answer")
        + ask.unreviewed_line(said, "answer", to) + ask.unknown_line(said, "answer", to) + ask.no_committee_line(said, "answer", to)
        + ask.undated_line(undated, "answer", to),
        "counted": {"question": q.name, "people_who_answered": len(rows), "compared": [w for w, _ in measures]} | (
            {"answers_that_mean": {w: [ask.names.answer(q.id, i).name for i in sorted(ids)] for w, ids in means}} if means else {}),
        "stand_apart": apart, "everyone_else": others,
        "how_compared": f"Each canvasser beside the others in the same office. Someone stands apart with {FEW} or more people, a share at "
                        f"least {an.APART} points from the rest, and a gap chance alone would give less than 1 time in 100. The rest are the "
                        "canvassers who don't stand apart themselves, so one person doesn't make another look apart. Nobody is singled out "
                        "unless more of the office's canvassers agree with each other than stand apart: of two who differ, nothing shows which "
                        f"one is unusual. Canvassers with under {FEW} people are among those who agree only when their own shares are close to "
                        f"the rest's and they have {FEW} people between them.",
        "left_out": ask.left_out(said, "answers", undated)} | ask.tail(SURVEY)


def _some(names: list[str], show: int = 8) -> str:
    return pc.and_(names[:show] + ([f"{len(names) - show} more"] if len(names) > show else []))


def _differ_words(differ: list[dict[str, Any]], small: list[dict[str, Any]], measures: list[tuple[str, set[int]]]) -> str:
    """An office whose canvassers differ with nobody to call usual: each one's share of what they differ on, and the rest's."""
    n, parts = sum(x["people_who_answered"] for x in small), []
    for w in [w for w, _ in measures if any(x[w]["differs"] for x in differ)]:
        said = [f"{x['person']} {_share(x[w]['people'], x['people_who_answered'], format(x['people_who_answered'], ','))}" for x in differ]
        if n >= FEW:
            said.insert(0, f"those with under {FEW} people {_share(sum(x[w]['people'] for x in small), n, format(n, ','))} together")
        parts.append(f"{w}, {_some(said)}")
    return "; ".join(parts)


APART, USUAL = "stands apart from the rest", "within the usual range"
SMALL, ALONE = "too few people to compare", "too few answers to compare with the rest of the office"
NOBODY = "in no office yet, so nobody to compare with"
DIFFERS = "the office's canvassers differ, and nothing shows whose answers are unusual"


def _side_by_side(mine: dict[int, list[Said]], measures: list[tuple[str, set[int]]]) -> dict[int, dict[str, Any]]:
    """Everyone in one office beside the rest, and where each one stands.

    Those who stand apart are found together: each of them is far from the canvassers who don't stand apart, and none of those is
    far from the others. The furthest is set aside first (with anyone exactly as far) and everyone is compared again. Whoever was
    far only because of somebody set aside since comes back, so one canvasser with many answers doesn't make a usual one look
    apart. Where that never settles, or as many stand apart as agree, who the unusual one is would be anyone's guess."""
    tally = {pid: (len(rows), {word: _count(rows, ids) for word, ids in measures}) for pid, rows in mine.items()}
    aside: frozenset[int] = frozenset()
    seen, differs, settled = {aside}, set(), False
    while True:
        got, far = {}, {}
        for pid in mine:
            got[pid], far[pid] = _beside(tally, pid, aside)
            differs |= far[pid].keys()
        back = {pid for pid in aside if not far[pid]}
        out = {pid: max(far[pid].values()) for pid in mine if pid not in aside and far[pid]}
        if settled := not back and not out:
            break
        aside = aside - back if back else aside | {pid for pid, gap in out.items() if gap == max(out.values())}
        if aside in seen:
            break
        seen.add(aside)
    agree = [pid for pid in mine if got[pid]["standing"] == USUAL]
    few = [pid for pid, (n, _) in tally.items() if n < FEW and not any(
        an.far_apart(x["people"], n, x["rest_people"], got[pid]["rest_who_answered"]) for x in (got[pid][w] for w in differs))]
    if sum(tally[pid][0] for pid in few) >= FEW:
        agree += few
    if not settled or aside and len(aside) >= len(agree):
        got = {pid: _beside(tally, pid, frozenset())[0] for pid in mine}
        for pid in mine:
            if tally[pid][0] >= FEW:
                got[pid]["standing"] = DIFFERS
                for w, _ in measures:
                    got[pid][w] |= {"stands_apart": False, "differs": w in differs}
    return got


def _beside(tally: dict[int, tuple[int, dict[str, int]]], pid: int, aside: frozenset[int]) -> tuple[dict[str, Any], dict[str, Fraction]]:
    """One canvasser beside everyone in the office who isn't set aside, and how far apart they are where that's enough to say."""
    (n, mine), rest = tally[pid], [x for other, x in tally.items() if other != pid and other not in aside]
    of = sum(x for x, _ in rest)
    one: dict[str, Any] = {"people_who_answered": n, "rest_who_answered": of}
    far: dict[str, Fraction] = {}
    unsure = of < FEW
    for word, k in mine.items():
        m = sum(x[word] for _, x in rest)
        a, b = percent(k, n), percent(m, of)
        gap = an.far_apart(k, n, m, of)
        sure = an.beyond_chance(k, n, m, of, an.SURE)
        if gap and sure:
            far[word] = abs(Fraction(k, n) - Fraction(m, of))
        unsure = unsure or gap and sure is None
        one[word] = {"people": k, "percent": a, "rest_people": m, "rest_percent": b,
                     "points_from_the_rest": None if a is None or b is None else a - b, "stands_apart": word in far}
    one["standing"] = SMALL if n < FEW else APART if far else ALONE if unsure else USUAL
    return one, far
