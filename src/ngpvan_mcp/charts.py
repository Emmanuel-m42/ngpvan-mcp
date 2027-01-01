"""A chart of what a tool returned: a pie card for each question, bars for codes, doors, precincts and canvassers, lines for weeks.

Drawn from the tool's own result, never by the model, so a chart can't show a number the data doesn't have. The review
page puts it over the answer, and a client that shows MCP Apps (Claude is one) gets the same one with the result.
"""

from __future__ import annotations

import html
import logging
import math
import re
import traceback
from calendar import month_abbr
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any, NamedTuple

from .answer_tools import NO_OFFICE, NOWHERE
from .answers import FEW, percent, percent_words
from .names import plural, whom
from .precincts import OUT_BUCKET, and_, day_words
from .programs import MEANS
from .tools import _a_day, _span

log = logging.getLogger(__name__)

SHOWN = 6                       # rows before the rest fold away
PIES = 6                        # offices side by side as pies; more than this are bars
NEAR = 2                        # points: shares this close have no highest one
NAMED = 8                       # weeks a line can have with every share printed on it
SAY = {"support": "Support", "undecided": "Undecided", "oppose": "Opposition"}      # each of MEANS as a headline has it
HIGHEST = {"support": "Highest support", "undecided": "Most undecided", "oppose": "Most opposed"}

# On the question about support, blue is support, amber undecided and red opposition, the strongest darkest. No other question's
# answers are ever red. An answer that means none of the three is gray, and so are the ones folded away.
HUES = {"support": ("#1a73e8", "#64b5f6", "#a9d3fa"), "undecided": ("#f9ab00", "#fbc850", "#fde0a0"), "oppose": ("#d93025", "#e57373", "#f2aaa5")}
ANSWERS = ("#1a73e8", "#f9ab00", "#7e57c2", "#64b5f6", "#188038", "#ec407a", "#8d6e63", "#00897b", "#9e9d24", "#546e7a")
GRAYS, REST = ("#98a1b2", "#b9c0cc", "#d3d8e0"), "#c3c9d3"

CSS = """
.chart{--ink:#1d2330;--dim:#5b6475;--line:#e2e5ea;--track:#e8ebf0;--main:#0f766e;--soft:#8fc4be;--amber:#e0a030;--gray:#aeb6c4;--blue:#1a73e8;--red:#d93025;--gold:#9a6700;margin:0 0 10px;color:var(--ink)}
.chart p.ch{margin:0;font-size:18px;line-height:1.3;font-weight:700}.chart p.cf{margin:2px 0 10px;color:var(--dim);font-size:13px}
.chart h4{margin:12px 0 6px;font-size:13px}.chart h4 small{font-weight:400}.chart ol.cb{list-style:none;margin:0;padding:0}
.chart li{margin:0 0 9px}.chart .cl{display:flex;align-items:baseline;gap:8px;font-size:14px;line-height:1.3}.chart .cl span{flex:1;min-width:0}
.chart .cl small,.chart p.cn{color:var(--dim);font-size:12px}.chart .cl small{white-space:nowrap}.chart .cl b{min-width:34px;text-align:right}
.chart .ct{display:flex;height:10px;margin-top:3px;border-radius:3px;overflow:hidden}.chart .whole .ct{background:var(--track)}
.chart .ct i{display:block;height:100%;background:var(--soft)}.chart .ct i.top{background:var(--main)}.chart .ct i.slow{background:var(--amber)}
.chart i.support{background:#1a73e8!important}.chart i.undecided{background:#f9ab00!important}.chart i.oppose{background:#d93025!important}.chart i.rest{background:#b9c0cc!important}.chart i.one{background:#1a73e8!important}.chart i.plain{background:#98a1b2!important}
.chart b.support{color:var(--blue)}.chart b.undecided{color:var(--gold)}.chart b.oppose{color:var(--red)}.chart i.other{background:var(--gray)}.chart .few{opacity:.6}
.chart p.ch span{display:block}
.chart details{border:0;background:none;margin:0;padding:0}.chart summary{font-size:13px;font-weight:600;color:var(--main);padding:2px 0 8px;cursor:pointer}
.chart p.key{display:flex;flex-wrap:wrap;gap:4px 14px;margin:0 0 8px;font-size:12px;color:var(--dim)}.chart .key i{display:inline-block;width:10px;
height:10px;border-radius:2px;margin-right:5px}
.chart .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:10px}
.chart .by{grid-template-columns:repeat(auto-fit,minmax(min(100%,188px),1fr))}
.chart .pc{border:1px solid var(--line);border-radius:10px;padding:10px 12px}.chart .pt{display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin:0 0 8px}
.chart .pt:last-child{margin:0}.chart .pt h4{margin:0;font-size:14px;min-width:0}.chart .pt small{color:var(--dim);font-size:12px;white-space:nowrap}
.chart .tiles{display:flex;gap:8px;margin:0 0 12px}.chart .tiles div{flex:1;min-width:0;border-top:4px solid;padding:5px 0 0}
.chart .tiles b,.chart .tiles span,.chart .tiles small{display:block;color:var(--ink)}.chart .tiles b{font-size:24px;line-height:1.15}.chart .tiles span{font-size:13px;font-weight:600}
.chart .tiles small{color:var(--dim);font-size:12px}
.chart .pie{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:center;justify-content:center}.chart .pie svg{flex:0 1 34%;min-width:96px;max-width:170px;height:auto}
.chart .pl{flex:1 1 172px;min-width:0;max-width:340px}.chart table{width:100%;border-collapse:collapse;margin:0;font-size:13px;color:var(--ink)}
.chart table th,.chart table td{padding:4px 0;border:0;background:none;color:inherit;font-weight:400;text-align:left;vertical-align:baseline;line-height:1.25}
.chart table td{width:42px;text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}.chart table td+td{font-weight:600}.chart tbody tr+tr>*,.chart details tbody tr>*{border-top:1px solid var(--line)}
.chart thead th{color:var(--dim);font-size:11px;padding-top:0;border-bottom:1px solid var(--line)}.chart thead th+th{text-align:right}
.chart tbody th i{float:left;width:10px;height:10px;border-radius:2px;margin:3px 0 0}.chart tbody th span{display:block;margin-left:17px;overflow-wrap:break-word}
.chart .pl details{margin-top:4px}.chart .pl summary{padding:2px 0}.chart .dim{opacity:.3}.chart tr.dim{opacity:.6}
.chart .wk{border-top:1px solid var(--line);padding:8px 0 7px;margin:0}.chart .wk svg{display:block;width:100%;max-width:420px;height:auto}
.chart .wk p{margin:1px 0 0;font-size:13px}.chart .wk p i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}.chart .wk p small{color:var(--dim)}
.chart .wk polyline{fill:none;stroke-width:3}.chart .wk g{stroke:#1a73e8;fill:#1a73e8}.chart .wk g.undecided{stroke:#f9ab00;fill:#f9ab00}.chart .wk g.oppose{stroke:var(--red);fill:var(--red)}.chart .wk g.plain{stroke:#98a1b2;fill:#98a1b2}
.chart .wk g.chance polyline{stroke-width:2;opacity:.45}.chart .wk g.chance circle{opacity:.6}.chart .wk circle.few{fill:none;stroke-width:2}.chart .wk text{font-size:12px;fill:var(--dim);stroke:none;text-anchor:middle}.chart .wk .v{fill:var(--ink);font-weight:600}
"""


@dataclass(frozen=True)
class Chart:
    html: str
    lines: tuple[str, ...]      # the result's answer_lines
    covers: tuple[str, ...]     # those of them this chart shows
    words: frozenset[str]       # the names on it that a heading over its lines can have: the program, its offices, the question
    days: frozenset[str]        # its first and last day, "oct 12"


class Drawn(NamedTuple):
    """One result, drawn. `covers` says whether a line of the answer is one this chart shows."""

    head: str | list[str]
    base: str
    body: str
    covers: Callable[[str], bool]
    cut: bool | None = None     # whether the chart lacks rows the server left out; None goes by the result's own word


def _e(v: Any) -> str:
    return html.escape(str(v))


def chart(tool: str, result: dict[str, Any]) -> Chart | None:
    """The chart for one tool's result, or None when there is nothing to compare: one number, nobody asked, no roster."""
    draw = {"survey_results": _survey, "activist_codes_applied": _codes, "conversations_without_answers": _no_answers,
            "compare_canvassers": _compare, "program_results": _doors, "goal_progress": _goal, "canvasser_pace": _pace}.get(tool)
    if draw is None or not result.get("answer_lines"):
        return None
    drawn = draw(result)
    if drawn is None:
        return None
    head, base = drawn.head, drawn.base
    if result.get("truncated") if drawn.cut is None else drawn.cut:
        base += " Some rows were left out to keep the result small, so not all of them are here."
    who = f"{result.get('person') or result.get('office') or result['program']}{_span(result['dates']['from'], result['dates']['to'])}"
    title = _e(head) if isinstance(head, str) else "".join(f"<span>{_e(x)}</span>" for x in head)
    drew = f"<div class=chart><p class=ch>{title}</p><p class=cf>{_e(f'{who}. {base.strip()}'.strip())}</p>{drawn.body}</div>"
    names = [result["program"], result.get("office"), (result.get("counted") or {}).get("question"),
             *(g.get("office") for g in result.get("groups") or result.get("totals") or [])]
    return Chart(drew, tuple(result["answer_lines"]), tuple(x for x in result["answer_lines"] if drawn.covers(x)),
                 frozenset(re.findall(r"[^\W\d_]+", " ".join(str(x) for x in names if x).casefold())) - {"no", "not", "out", "outside", "off", "yet"},
                 frozenset(f"{month_abbr[int(d[5:7])]} {int(d[8:10])}".casefold() for d in (result["dates"]["from"], result["dates"]["to"])))


def chart_or_none(tool: str, result: dict[str, Any]) -> Chart | None:
    """The chart, or None when drawing it fails: a fault in a picture never costs anyone the answer. The log says where, and
    nothing from the data."""
    try:
        return chart(tool, result)
    except Exception as exc:
        at = traceback.extract_tb(exc.__traceback__)[-1]
        log.error("No chart for %s: %s in %s, line %s", tool, type(exc).__name__, at.name, at.lineno)
        return None


def card(tool: str, result: dict[str, Any]) -> str:
    """What an MCP App shows for a result: its chart, or its first line when there is nothing to compare."""
    if drawn := chart_or_none(tool, result):
        return drawn.html
    lines = result.get("answer_lines") or []
    return f"<div class=chart><p class=cf>{_e(lines[0])}</p></div>" if lines else ""


# -- the pieces ------------------------------------------------------------------


def _row(label: str, value: str | list[tuple[str, str]], parts: list[tuple[str, float]], people: str = "", few: bool = False) -> str:
    """A bar and its value, or two values that each have the colour of their end of the bar."""
    bars = "".join(f'<i class="{kind}" style="width:{min(max(w, 0), 100):.1f}%"></i>' for kind, w in parts if w > 0)
    said = f"<b>{_e(value)}</b>" if isinstance(value, str) else "".join(f"<b class={kind}>{_e(share)}</b>" for kind, share in value)
    return (f"<li{' class=few' if few else ''}><div class=cl><span>{_e(label)}</span>{f'<small>{_e(people)}</small>' if people else ''}"
            f"{said}</div><div class=ct>{bars}</div></li>")


def _list(rows: list[str], more: str, whole: bool = False, shown: int = SHOWN) -> str:
    """The rows, with the ones past `shown` folded. `whole` gives each bar a track, for a share of everyone asked."""
    if len(rows) <= shown + 1:
        shown = len(rows)
    kind = ' class="cb whole"' if whole else " class=cb"
    out = f"<ol{kind}>{''.join(rows[:shown])}</ol>"
    if rest := rows[shown:]:
        out += f"<details><summary>{len(rest)} more{f' {_e(more)}' if more else ''}</summary><ol{kind}>{''.join(rest)}</ol></details>"
    return out


def _key(*kinds: tuple[str, str]) -> str:
    return "<p class=key>" + "".join(f"<span><i class={kind}></i>{_e(words)}</span>" for kind, words in kinds) + "</p>"


def _asked(q: dict[str, Any]) -> str:
    n = q["people_who_answered"]
    return f"{n:,} {q['asked_of']} asked" if q.get("asked_of") else f"{plural(n, 'person', 'people')} who answered"


def _of_whom(c: dict[str, Any]) -> str:
    """The question and the people its shares are of: everyone who answered, or only the ones asked about by another answer."""
    n, among = c["people_who_answered"], c.get("among")
    if not among:
        return f"{c['question']}: {_asked(c)}."
    left = among["with_no_answer"]
    return (f"{c['question']}: {n:,} of the {plural(among['people'], 'person', 'people')} who said {among['answer']} on {among['question']} "
            f"{'has' if n == 1 else 'have'} an answer from the same day, {left:,} {'doesn' if left == 1 else 'don'}'t.")


def _among_line(c: dict[str, Any], line: str) -> bool:
    return "among" in c and f" on {c['among']['question']}. " in line


def _yes(answers: Iterable[str]) -> str | None:
    """The Yes of a yes or no question."""
    names = {a.strip().casefold(): a for a in answers}
    return names["yes"] if {"yes", "no"} <= set(names) and len(names) <= 3 else None


# -- the pie cards -------------------------------------------------------------------


@dataclass(frozen=True)
class Slice:
    label: str
    people: int
    color: str
    dim: bool = False           # there, but not the answer asked about
    asked: bool = False         # one the card is about, so it keeps its row when nobody gave it


def _meaning(q: dict[str, Any]) -> dict[str, list[str]]:
    """The script's answers for each of `MEANS` the settings name, whether or not anyone gave them."""
    return {w: q[w]["answers"] for w in MEANS if w in q}


def _kind(word: str, means: dict[str, list[str]]) -> str:
    """The colour of a bar or a line: support, undecided and opposition have their own on a question the settings name them for,
    one answer has the colour of what it means, and one that means none of them is gray. Any other question has one colour."""
    return next((w for w, them in means.items() if word == w or word in them), "plain" if means else "one")


def _slices(answers: dict[str, int], means: dict[str, list[str]]) -> list[Slice]:
    """The answers with their colours. A question about support keeps its script's order, so support is one side of the pie
    and opposition the other; anything else goes most people first."""
    if means:
        # From the whole script, so "Lean oppose" is the same red on a question where nobody chose "Strong oppose".
        color = {a: HUES[w][min(i if w != "oppose" else len(them) - 1 - i, 2)] for w, them in means.items() for i, a in enumerate(them)}
        color |= {a: GRAYS[min(i, 2)] for i, a in enumerate(a for a in answers if a not in color)}
        return [Slice(a, k, color[a]) for a, k in answers.items()]
    order = sorted(answers, key=lambda a: -answers[a])
    if yes := _yes(answers):
        return [Slice(a, answers[a], ANSWERS[0] if a == yes else GRAYS[min(i, 2)]) for i, a in enumerate(sorted(order, key=lambda a: a != yes))]
    return [Slice(a, answers[a], ANSWERS[i] if i < len(ANSWERS) else REST) for i, a in enumerate(order)]


def _pie(title: str, slices: list[Slice], n: int, more: str = "answers", shown: int = SHOWN) -> str:
    """A donut beside its table: each answer, how many people gave it, and its share. The ones past `shown` fold away in the
    table and are one gray slice."""
    slices = [x for x in slices if x.people or x.asked]
    if len(slices) <= shown + 1:
        shown = len(slices)
    first, rest = slices[:shown], [Slice(x.label, x.people, REST, x.dim) for x in slices[shown:]]
    ring = [*first, *([Slice(f"{len(rest)} more {more}", sum(x.people for x in rest), REST, all(x.dim for x in rest))] if rest else [])]
    paths, at = "", 0.0
    for x in (x for x in ring if x.people):
        share = x.people / n
        words = f"<title>{_e(x.label)}: {percent_words(x.people, n)}</title>"
        cls = " class=dim" if x.dim else ""
        paths += (f'<circle{cls} cx=90 cy=90 r=67 fill=none stroke="{x.color}" stroke-width=34>{words}</circle>' if share > 0.9999 else
                  f'<path{cls} fill="{x.color}" d="{_arc(at, at + share)}">{words}</path>')
        at += share
    row = lambda x: (f"<tr{' class=dim' if x.dim else ''}><th scope=row><i style=\"background:{x.color}\"></i><span>{_e(x.label)}</span></th>"  # noqa: E731
                     f"<td>{x.people:,}</td><td>{percent_words(x.people, n)}</td></tr>")
    fold = (f"<details><summary>{len(rest)} more {_e(more)}</summary><table><tbody>{''.join(map(row, rest))}</tbody></table></details>" if rest else "")
    return (f'<div class="pie{" few" if n < FEW else ""}"><svg viewBox="0 0 180 180" role=img aria-label="{_e(title)}">{paths}</svg>'
            f"<div class=pl><table><thead><tr><th scope=col>Response</th><th scope=col>People</th><th scope=col>Share</th></tr></thead>"
            f"<tbody>{''.join(map(row, first))}</tbody></table>{fold}</div></div>")


def _arc(a: float, b: float) -> str:
    """One slice of the donut, from share `a` to share `b` clockwise from the top, with a hair of space at each side."""
    def at(r: float, share: float) -> str:
        return f"{90 + r * math.sin(2 * math.pi * share):.2f} {90 - r * math.cos(2 * math.pi * share):.2f}"
    big, out, in_ = int(b - a > 0.5), min(0.0024, (b - a) / 4), min(0.004, (b - a) / 4)
    return (f"M{at(84, a + out)}A84 84 0 {big} 1 {at(84, b - out)}L{at(50, b - in_)}A50 50 0 {big} 0 {at(50, a + in_)}Z")


def _tiles(q: dict[str, Any]) -> str:
    """Support, undecided and opposition, each as big as the others."""
    n = q["people_who_answered"]
    said = [w for w in MEANS if w in q]
    return "<div class=tiles>" + "".join(
        f'<div style="border-color:{HUES[w][0]}"><b>{percent_words(q[w]["people"], n)}</b><span>{w.capitalize()}</span><small>{q[w]["people"]:,}</small></div>'
        for w in said) + "</div>" if said else ""


def _card(title: str, people: str, body: str) -> str:
    return f"<section class=pc><div class=pt><h4>{_e(title)}</h4><small>{_e(people)}</small></div>{body}</section>"


def _of(q: dict[str, Any]) -> str:
    n = q["people_who_answered"]
    return f"{n:,} {q['asked_of']}" if q.get("asked_of") else plural(n, "person", "people")


# -- survey_results ----------------------------------------------------------------


_SHARE = re.compile(r"([^,:()]+?) (under 1%|\d+%)")     # an answer's name and its share


def _all_there(c: dict[str, Any]) -> bool:
    """Whether every answer is in the list: a long one can be cut to keep a result small, and a pie of the rest would lie."""
    gave = {a["answer"]: a["people"] for a in c["answers"]}
    return sum(gave.values()) == c["people_who_answered"] and _means_there(c, gave)


def _means_there(q: dict[str, Any], gave: dict[str, int]) -> bool:
    """Whether the lists of what means support, undecided and opposition are whole: the colours come from them."""
    return all(q[w]["people"] == sum(gave.get(a, 0) for a in them) for w, them in _meaning(q).items())


def _total(c: dict[str, Any], word: str) -> dict[str, Any] | None:
    """Everyone who gave an answer, or one that means support, undecided or opposition, wherever they were. None when the list of
    answers was cut short and doesn't have it."""
    if word in _meaning(c):
        return c[word]
    if (c.get("asked_about") or {}).get("answer") == word:
        return c["asked_about"]
    nobody = {"people": 0} if 0 < c["people_who_answered"] == sum(a["people"] for a in c["answers"]) else None
    return next((a for a in c["answers"] if a["answer"] == word), nobody)


def _overall(c: dict[str, Any], words: Iterable[str]) -> str:
    said = [f"{w} {percent_words(t['people'], c['people_who_answered'])}" for w in words if (t := _total(c, w))]
    return f" Overall: {', '.join(said)}." if said else ""


def _say(word: str, means: Iterable[str]) -> str:
    """Support, undecided and oppose as a headline has them, when the settings name them. An answer that is only called
    "oppose" is that answer and nothing more."""
    return SAY[word] if word in means else word


def _survey(x: dict[str, Any]) -> Drawn | None:
    c = x["counted"]
    if "questions" in c:
        return _overview(c)
    if not c.get("answers"):
        return None
    if x.get("weeks"):
        return None if x.get("truncated") else _weeks(c, x["weeks"])       # each list in it can be cut at another week
    if x.get("groups"):
        return _groups(c, x["groups"], bool(x.get("truncated")))
    return _answers(c)


def _overview(c: dict[str, Any]) -> Drawn | None:
    """A card a question, like a wall of pies: the ones about support first, with support and opposition over the pie."""
    if not c["questions"] or not all(_means_there(q, q["answers"]) and sum(q["answers"].values()) == q["people_who_answered"] for q in c["questions"]):
        return None
    cards = []
    for q in c["questions"]:
        n, means = q["people_who_answered"], _meaning(q)
        cards.append(_card(q["question"], _of(q), _tiles(q) + _pie(q["question"], _slices(q["answers"], means), n, shown=8 if means else 4)))
    names = [q["question"] for q in c["questions"]]
    # A yes nobody said isn't among the answers, so no pie has it and its line stays in sight.
    unsaid = tuple(f"{q['question']}: yes " for q in c["questions"] if "yes" not in {a.strip().casefold() for a in q["answers"]})
    return Drawn(f"{plural(c['people'], 'person', 'people')} answered a question", "",
            f"<div class=cards>{''.join(cards)}</div>{_faded(q['people_who_answered'] for q in c['questions'])}",
            lambda line: line.startswith(tuple(f"{q}: " for q in names)) and not line.startswith(unsaid) or " answered at least one question" in line)


def _answers(c: dict[str, Any]) -> Drawn | None:
    q, n, answers = c["question"], c["people_who_answered"], c["answers"]
    if len(answers) < 2 or not _all_there(c):
        return None
    means, picked = _meaning(c), c.get("asked_about")
    share = lambda a: percent_words(a["people"], n)  # noqa: E731
    yes, most = _yes(a["answer"] for a in answers), max(a["people"] for a in answers)
    top = [a["answer"] for a in answers if a["people"] == most]
    slices, tiles = _slices({a["answer"]: a["people"] for a in answers}, means), ""
    base = _of_whom(c)
    if picked:
        asked = picked["answer"]
        head = f"{_say(asked, means)}: {share(picked)}"
        if asked in means:      # support says little without the opposition beside it, so asking for one shows all three
            tiles = _tiles(c)
        elif picked["people"]:
            slices = [replace(x, dim=x.label != asked) for x in slices]
        if not means and picked["people"]:
            # First and in the first colour, never folded away; the answer that had that colour takes its old one.
            own = next(x.color for x in slices if not x.dim)
            slices = sorted((replace(x, color=ANSWERS[0] if not x.dim else own if x.color == ANSWERS[0] else x.color) for x in slices), key=lambda x: x.dim)
    elif means:
        head, tiles = q, _tiles(c)
        if "among" not in c:
            base = f"{_asked(c)}."
    elif yes:
        head = f"{share(next(a for a in answers if a['answer'] == yes))} said yes"
    else:
        head = _most(top, percent_words(most, n))
    if n < FEW:
        base = _of_whom(c) + (f" {head}." if picked else "")        # the answer asked about is told whatever the headline is
        head = f"Only {plural(n, 'person', 'people')} answered"
    said = re.compile(rf"(?:^|, ){re.escape(q)}(?:, of | ?: )")
    return Drawn(head, base, tiles + _pie(q, slices, n, shown=8 if means else SHOWN),
                 lambda line: bool((at := said.search(line)) and "%" in line[at.end():]) or line.startswith(("Every answer: ", *MEAN))
                 or _among_line(c, line))


def _most(top: list[str], share: str) -> str:
    return (f"{top[0]} comes up most: {share}" if len(top) == 1 else f"{and_(top)} come up most: {share} each" if len(top) < 4 else
            f"{len(top)} answers tie for most: {share} each")


def _level(c: dict[str, Any], word: str) -> list[str]:
    """The most common answer, with any as common. The tool follows one of them through offices and weeks; the chart says so."""
    if "asked_about" in c or _meaning(c) or _yes(a["answer"] for a in c["answers"]) or not (top := _total(c, word)):
        return [word]
    return [word, *(a["answer"] for a in c["answers"] if a["people"] == top["people"] and a["answer"] != word)]


MEAN = ("Support means ", "Oppose means ")


def _faded(people: Iterable[int]) -> str:
    """The note a chart has when one of its rows or cards is faint. Nobody at all isn't few: that row says so itself."""
    return f"<p class=cn>Faded ones have under {FEW} people, too few to read much into.</p>" if any(0 < n < FEW for n in people) else ""


def _nowhere(g: dict[str, Any]) -> bool:
    """A group that isn't a place: people with no precinct, one in each office, or the canvassers with no office yet."""
    return g.get("precinct") in NOWHERE or g.get("office") == NO_OFFICE


def _precinct(g: dict[str, Any], office: bool = True) -> str:
    name = g["precinct"]
    return (f"Precinct {name}" if name[:1].isdigit() else name[0].upper() + name[1:]) + (f", {g['office']}" if office else "")


def _place(g: dict[str, Any]) -> str:
    return "No office yet" if g["office"] in (NO_OFFICE, None) else g["office"]


def _knocker(g: dict[str, Any]) -> str:
    """Somebody from another office who knocked in this one's precincts is shown with where they're from."""
    if "knocked_here_from" not in g:
        return whom(g)
    return whom(g | {"office": g["knocked_here_from"] and f"from {g['knocked_here_from']}"})


def _groups(c: dict[str, Any], groups: list[dict[str, Any]], truncated: bool) -> Drawn | None:
    """The same question side by side: a pie for each office, and a bar for each precinct or canvasser."""
    by = next((k for k in ("person", "precinct", "office") if k in groups[0]), None)
    words = [k for k, v in groups[0].items() if isinstance(v, dict) and "percent" in v]
    if by is None or not words or len(groups) < 2:
        return None
    n = c["people_who_answered"]
    few = lambda g: g["people_who_answered"] < FEW  # noqa: E731
    share = lambda g, w: percent_words(g[w]["people"], g["people_who_answered"])  # noqa: E731
    means = _meaning(c)
    # What the headline is about: the answer asked for, else support and opposition alike.
    about = [c["asked_about"]["answer"]] if "asked_about" in c else [w for w in words if w != "undecided"] or words[:1]
    first, level = about[0], _level(c, about[0])
    unnamed = lambda g: few(g) or _nowhere(g)  # noqa: E731
    # Canvassers aren't ranked: the turf they were given has as much to do with their answers as they do. Most people first.
    order = sorted(groups, key=(lambda g: -g["people_who_answered"]) if by == "person" else
                   lambda g: (unnamed(g), few(g), -g[first]["people"] / (g["people_who_answered"] or 1)))
    cut = sum(g["people_who_answered"] for g in groups) != n        # the groups add up to the total, so some were left out
    label = {"person": whom, "office": _place, "precinct": _precinct}[by]
    # With only some of the groups here, or one that can be read, there is no highest to name: the headline is the total.
    overall = by == "person" or cut or sum(not unnamed(g) for g in groups) < 2
    if overall:
        head = ([f"{_say(w, means)}: {percent_words(t['people'], n)} overall" for w in about if (t := _total(c, w))] if len(level) == 1 else
                _most(level, percent_words(_total(c, first)["people"], n))) or f"{plural(n, 'person', 'people')} answered"
    else:
        place = {"office": _place, "precinct": lambda g: _precinct(g, office=False)}[by]
        head = [_highest(w, [(place(g), g[w]["people"], g["people_who_answered"]) for g in groups if not _nowhere(g)],
                         {"precinct": "precincts", "office": "offices"}[by], w in means) for w in about]
    if n < FEW:
        head, overall = f"Only {plural(n, 'person', 'people')} answered", False
    note = _faded(g["people_who_answered"] for g in order)
    base = f"{_of_whom(c)}{' Most people first.' if by == 'person' else ''}" + _overall(
        c, [w for w in (*words, *level[1:]) if not (overall and w in (*about, *level))])
    if truncated and not cut:       # everyone is here, so only a group with nobody in it can have been left out
        base += f" The result was cut short to keep it small. Any {'canvasser' if by == 'person' else by} missing here had nobody who answered."
    covered = lambda line: ((not cut and line.startswith("- ") and not (truncated and "nobody answered" in line)) or line.startswith(MEAN) or _among_line(c, line)  # noqa: E731
                            or _in(line, c["question"], [base, *([head] if isinstance(head, str) else head)]))
    # A card has support, undecided and opposition, or the most common answers. Asked about one other answer, it's a bar for each
    # office, so that answer is the one in sight.
    if by == "office" and len(groups) <= PIES and ("asked_about" not in c or first in means) and set(means) <= set(words):
        if not means and not _all_there(c):
            return None
        return Drawn(head or c["question"], base, f"<div class='cards by'>{''.join(_office(c, g, words) for g in order)}</div>{note}",
                     covered, cut)
    rows, left = [], 0
    # The shares in words: both of two, and of all three the ones at the ends of the bar, unless it was undecided that was asked about.
    told = [w for w in MEANS if w in words and w in means]
    told = told if len(told) == 2 else ["support", "oppose"] if len(told) == 3 and first != "undecided" else []
    for g in order:
        k = g["people_who_answered"]
        if not k:       # no share at all, which isn't a share of 0%
            rows.append(_row(label(g), "", [], "nobody answered", True))
            continue
        parts = [(_kind(w, means), 100 * g[w]["people"] / k) for w in sorted(words, key=lambda w: MEANS.index(w) if w in means else 0)]
        if len(words) > 1 and (rest := k - sum(g[w]["people"] for w in words)):
            left += rest
            parts.insert(-1 if "oppose" in means and "oppose" in words else len(parts), ("rest", 100 * rest / k))       # opposition is always at the far end
        of = f"{g[first]['people']:,} of {k:,}" if len(words) == 1 else f"of {k:,}"
        rows.append(_row(label(g), [(w, share(g, w)) for w in told] or share(g, first), parts, of, few(g)))
    if len(level) > 1:      # the headline names more than one answer, and the bars are only one of them
        base += f" The bars are for {first}."
    key = _key(*[(w, w.capitalize()) for w in means if w in words], *([("rest", "The rest")] if left else [])) if len(words) > 1 else ""
    return Drawn(head or c["question"], base, key + _list(rows, {"person": "canvassers", "precinct": "precincts", "office": "offices"}[by], whole=True) + note,
                 covered, cut)


def _in(line: str, question: str, shown: list[str]) -> bool:
    """Whether a line about the whole program only has shares the chart's own words have, each beside the same answer."""
    said = _SHARE.findall(line.split(f", {question}", 1)[1]) if f", {question}" in line else []
    told = " ".join(shown).replace(":", "").casefold().replace(SAY["oppose"].casefold(), "oppose")
    return bool(said) and all(f"{name.strip()} {share}".casefold() in told for name, share in said)


def _highest(word: str, of: list[tuple[str, int, int]], places: str, meant: bool = True) -> str:
    """Where an answer's share is highest, for the headline, from each place's people who gave it and people who answered.
    Shares within `NEAR` points of the highest are named together, and when that is all of them there is no highest. A place
    where too few answered is never named. `meant` is whether the settings say the answer is support, undecided or opposition."""
    name, top = (SAY[word], HIGHEST[word]) if meant else (word, f"{word}: highest in")
    top += ":" if meant else ""
    every = [(who, percent(k, n) if n else -1, percent_words(k, n), n < FEW) for who, k, n in of]      # nobody answered: no share, so never "everywhere"
    counted = [x for x in every if not x[3]]
    most = max(p for _, p, _, _ in counted)
    near = sorted((x for x in counted if most - x[1] <= NEAR), key=lambda x: (-x[1], x[2] == "0%"))
    low = near[-1][1]
    shares = near[0][2] if low == most else f"{near[-1][2]} to {near[0][2]}"        # "under 1%" where a few people gave it, never 0%
    if len(counted) > 1 and len(near) == len(counted):
        return f"{name}: {shares} {'everywhere' if all(low <= x[1] <= most for x in every) else f'where {FEW} or more answered'}"
    if len(near) == 2:      # both named, so their two shares are left to the chart
        names = [x[0] for x in near]
        both = "Precincts " + and_([x[9:] for x in names]) if all(x.startswith("Precinct ") for x in names) else and_(names)
        return f"{top} {both}"
    where = near[0][0] if len(near) == 1 else f"{len(near)} {places}"
    return f"{top} {where}, {shares}"


def _office(c: dict[str, Any], g: dict[str, Any], words: list[str]) -> str:
    """One office's card. Support, undecided and opposition are a slice each, from the office's own row and not added up from a
    list that can be cut short, and what means none of them is one more."""
    n, gave, means = g["people_who_answered"], g["answers"], _meaning(c)
    if not n:
        return _card(_place(g), "nobody answered", "")
    if means:
        sums = {w: g[w]["people"] for w in means}
        slices = [Slice(w.capitalize(), k, HUES[w][0], asked=True) for w, k in sums.items()] + [Slice("The rest", n - sum(sums.values()), GRAYS[1])]
    else:       # each answer has the same colour in every office: its place in the whole program
        every = {a["answer"]: a["people"] for a in c["answers"]}
        slices = [replace(x, people=gave.get(x.label, 0), asked=x.label in words) for x in _slices(every | {w: 0 for w in words if w not in every}, {})]
    return _card(_place(g), plural(n, "person", "people"), _pie(_place(g), slices, n, shown=4))


def _weeks(c: dict[str, Any], moves: list[dict[str, Any]]) -> Drawn | None:
    """A chart for the program and each office: support and opposition as a line each, or the one answer asked for."""
    means = _meaning(c)
    told = [m for m in moves if m["answer"] != "undecided" or "undecided" not in means] or moves[:1]
    # From the first week anybody answered to the last: an empty week at either end is said and not drawn.
    there = [i for i, n in enumerate(told[0]["series"][0]["people_who_answered"]) if n]
    if len(there) < 2:
        return None
    early, late = there[0], len(told[0]["weeks"]) - 1 - there[-1]
    here = slice(there[0], there[-1] + 1)
    told = [m | {"weeks": m["weeks"][here], "series": [s | {k: s[k][here] for k in ("people", "people_who_answered", "percent")} for s in m["series"]]}
            for m in told]
    weeks, said = told[0]["weeks"], [p for m in told for s in m["series"] for p in s["percent"] if p is not None]
    # One scale for every line, so a steeper line is a bigger change.
    low, high = max(min(said) - 4, 0), min(max(said) + 4, 100)
    high = max(high, low + 20)
    head, total = [], []
    for m in told:      # the whole program's change when it's a clear one, then the office with the biggest clear one
        whole, *offices = m["series"]
        moved = sorted((s for s in offices if _sure(s)), key=lambda s: -abs(s["change_in_points_first_to_last"]))
        said = [_points(whole)] if _sure(whole) else []
        said += [f"{_points(s)} in {_place({'office': s['of']})}" for s in moved[:1]]
        if not _compared(whole):      # nobody in the first or last week asked about: no word on a change
            t = _total(c, m["answer"])
            head.append(_say(m["answer"], means) + (f": {percent_words(t['people'], c['people_who_answered'])} overall" if t else " by week"))
            total.append(m["answer"])
            continue
        unclear = "too few people to say if it changed" if whole.get("first_to_last", "").startswith("too few") else "no clear change"
        head.append(f"{_say(m['answer'], means)}: {', '.join(said) or unclear}")
    body = "".join(_lines([(m["answer"], m["series"][i]) for m in told], weeks, low, high, means) for i in range(len(told[0]["series"])))
    if any(0 < n < FEW for m in told for s in m["series"] for n in s["people_who_answered"]):
        body += f"<p class=cn>An open dot is a week with under {FEW} people, too few to read much into.</p>"
    if any(p is None for m in told for s in m["series"] for p in s["percent"]):
        body += "<p class=cn>Where a week has no dot, nobody answered.</p>"
    names = [s["of"] for s in told[0]["series"]]
    faint = [s["first_to_last"] for m in told for s in m["series"] if _compared(s) and not _sure(s)]
    why = [words for start, words in (("no more", "moved no more than chance could give"), ("too few", "has too few people to say")) if any(x.startswith(start) for x in faint)]
    ends = [f"the {end} {'week' if k == 1 else f'{k} weeks'}" for end, k in (("first", early), ("last", late)) if k]
    asked = [w for m in told if m["answer"] not in means for w in _level(c, m["answer"])]      # one answer's own share comes before the three
    base = f"{c['question']} by week." + _overall(c, [w for w in (*asked, *means) if w not in total])
    if why:
        base += f" A faint line {' or '.join(why)}."
    if ends:
        base += f" Not drawn: {and_(ends)}, when nobody answered."
    drawn = tuple(f"{m['answer']} by week: " for m in told)
    return Drawn(head, base, body, lambda line: line.startswith(MEAN) or _in(line, c["question"], [*head, base])
                 or line.startswith(tuple(f"{n}, " for n in names)) and any(x in line for x in drawn))


def _sure(s: dict[str, Any]) -> bool:
    return s.get("first_to_last", "").startswith("more than chance")


def _compared(s: dict[str, Any]) -> bool:
    """Whether the first week asked about was set against the last: nobody answering in one of them leaves nothing to compare."""
    return s.get("change_in_points_first_to_last") is not None


def _points(s: dict[str, Any]) -> str:
    by = s.get("change_in_points_first_to_last")
    return "" if by is None else "no change" if not by else f"{'up' if by > 0 else 'down'} {plural(abs(by), 'point')}"


def _lines(both: list[tuple[str, dict[str, Any]]], weeks: list[str], low: float, high: float, means: dict[str, list[str]]) -> str:
    n, tall = len(weeks), 26 if len(both) == 1 else 64
    x = lambda i: 46 + i * (228 / (n - 1))  # noqa: E731
    y = lambda p: 20 + tall - tall * (p - low) / (high - low)  # noqa: E731
    dated = {0, n - 1} if n > 4 else set(range(n))
    drawn = words = ""
    for word, s in both:
        kind = _kind(word, means)
        at = [(i, p) for i, p in enumerate(s["percent"]) if p is not None]
        # Every share is printed while they fit, and past that each line's first and last.
        named = {at[0][0], at[-1][0]} if at and n > NAMED else set(range(n))
        say = lambda i, s=s: percent_words(s["people"][i], s["people_who_answered"][i]).replace("under ", "<" if n > 4 else "under ")  # noqa: E731
        marks = "".join(f'<circle{" class=few" if s["people_who_answered"][i] < FEW else ""} cx="{x(i):.0f}" cy="{y(p):.1f}" r="4"/>'
                        + (f'<text class=v x="{x(i):.0f}" y="{y(p) - 9:.1f}">{_e(say(i))}</text>' if i in named else "") for i, p in at)
        drawn += (f'<g class="{kind}{" chance" if _compared(s) and not _sure(s) else ""}"><polyline points="{" ".join(f"{x(i):.0f},{y(p):.1f}" for i, p in at)}"/>{marks}</g>')
        by, few = s.get("change_in_points_first_to_last"), s.get("first_to_last", "").startswith("too few")
        why = "" if _sure(s) or by is None else "too few people to say" if few else "could be chance" if by else ""
        words += f'<p><i class="{kind}"></i>{_e(_say(word, means))} {_points(s)}{f" <small>({why})</small>" if why else ""}</p>'
    dates = "".join(f'<text x="{x(i):.0f}" y="{tall + 40}">{_e(w)}</text>' for i, w in enumerate(weeks) if i in dated)
    return f'<div class=wk><div class=cl><span><b>{_e(both[0][1]["of"])}</b></span></div>{words}<svg viewBox="0 0 320 {tall + 44}" aria-hidden=true>{drawn}{dates}</svg></div>'


# -- activist_codes_applied --------------------------------------------------------


def _codes(x: dict[str, Any]) -> Drawn | None:
    c = x["counted"]
    codes = c.get("codes") or []
    groups = x.get("groups") or []
    if groups:
        by = next((k for k in ("person", "precinct", "office", "week") if k in groups[0]), None)
        if by is None or len(groups) < 2:
            return None
        most = max(g["people"] for g in groups) or 1
        label = lambda g: _precinct(g) if by == "precinct" else whom(g) if by == "person" else _place(g) if by == "office" else g[by]  # noqa: E731
        rows = [_row(label(g), f"{g['people']:,}", [("top" if by == "week" else "", 100 * g["people"] / most)],
                     plural(g["codes_applied"], "code") if g["codes_applied"] != g["people"] else "") for g in groups]
        body = _list(rows, {"person": "canvassers", "precinct": "precincts", "office": "offices", "week": "weeks"}[by], shown=12 if by == "week" else SHOWN)
        covered = lambda line: line.startswith("- ")  # noqa: E731
    elif sum(q["people"] > 0 for q in codes) < 2:
        return None
    else:
        most = max(q["people"] for q in codes)
        kinds = list(dict.fromkeys(q["group"] for q in codes))
        kinds.sort(key=lambda g: (g is None, -max(q["people"] for q in codes if q["group"] == g)))
        body, sums = "", {t["group"]: f"{plural(t['people'], 'person', 'people')}, {plural(t['codes_applied'], 'code')}" for t in c.get("groups") or []}
        for g in kinds:
            if len(kinds) > 1:
                body += f"<h4>{_e(g or 'In no group')}{f' <small>{_e(sums[g])}</small>' if g in sums else ''}</h4>"
            body += _list([_row(q["code"] + (" (no label)" if "no_label" in q else ""), f"{q['people']:,}", [("top", 100 * q["people"] / most)])
                           for q in codes if q["group"] == g], "codes")
        names = tuple(f"{g}: " for g in kinds if g) + ("In no group: ",)
        first = codes[0]["code"]
        covered = lambda line: line.startswith(names) or line.startswith(f"{first} ")  # noqa: E731
    # Asked about one code or one group, the headline names it. That's in the result by itself: the codes listed can be cut short.
    asked = c.get("asked_for") or {}
    what = asked["code"] + (" (no label)" if "no_label" in asked else "") if "code" in asked else asked.get("group")
    people = plural(c["people"], "person", "people")
    applied = f", {plural(c['codes_applied'], 'code')} applied" if "codes_applied" in c else ""
    whole = not x.get("truncated")
    return Drawn(f"{what}: {people}" if what else f"{people} with a code", f"Counted in people{applied}. One person can carry several codes.", body,
                 lambda line: whole and covered(line) or bool(applied) and "applied." in line and line.startswith(x.get("office") or x["program"]))


# -- the two about canvassers --------------------------------------------------------


def _no_answers(x: dict[str, Any]) -> Drawn | None:
    c, people = x["counted"], x.get("people") or []
    if len(people) < 2:
        return None
    rows = [_row(whom(p), percent_words(p["with_an_answer"], p["conversations"]),
                 [("top", 100 * p["with_an_answer"] / p["conversations"])], f"of {p['conversations']:,}", bool(p.get("too_few_to_read_much_into")))
            for p in people]
    what = f"an answer to {c['question']}" if c.get("question") else "a survey answer"
    return Drawn(f"{percent_words(c['with_an_answer'], c['conversations'])} of conversations have {what}",
                 f"{plural(c['conversations'], 'conversation')}. Lowest first.", _list(rows, "canvassers", whole=True),
                 lambda line: "conversations) have " in line and "too few" not in line or not x.get("truncated") and line.startswith("The other "))


def _compare(x: dict[str, Any]) -> Drawn | None:
    """Who stands apart, each over the rest of their office. Nobody does: no chart, the sentence says it."""
    apart = sorted(x.get("stand_apart") or [], key=lambda p: -p["people_who_answered"])         # never by what people told them
    if not apart:
        return None
    means, body = x["counted"].get("answers_that_mean", {}), ""         # everyone has a name here: without one it's "person 12"
    for p in apart:
        for word in (w for w, v in p.items() if isinstance(v, dict) and v.get("stands_apart")):
            v = p[word]
            body += (f"<h4>{_e(p['person'])}, {_e(p['office'])} <small>{_e(word)}</small></h4><ol class='cb whole'>"
                     + _row(p["person"], percent_words(v["people"], p["people_who_answered"]), [(_kind(word, means), v["percent"])], f"of {p['people_who_answered']:,}")
                     + _row(f"The rest of {p['office']}", percent_words(v["rest_people"], p["rest_who_answered"]), [("other", v["rest_percent"])], f"of {p['rest_who_answered']:,}") + "</ol>")
    who = list({p["person_id"]: p["person"] for p in apart}.values())       # one canvasser can stand apart in two offices
    names = "Some canvassers" if x.get("truncated") else and_(who) if len(who) < 4 else plural(len(who), "canvasser")
    theirs = tuple(f"- {p['person']}, {p['office']}: " for p in apart)      # an office whose canvassers just differ isn't drawn, so its line stays
    return Drawn(f"{names} {'stands' if names == who[0] else 'stand'} apart from the rest of their office",
                 f"{x['counted']['question']}: {plural(x['counted']['people_who_answered'], 'person', 'people')} who answered.", body,
                 lambda line: line.startswith(theirs) or "answers that stand apart" in line and not x.get("truncated"))


# -- doors ---------------------------------------------------------------------------


def _doors(x: dict[str, Any]) -> Drawn | None:
    """Doors by office, canvasser or day. One total is one line already, so it gets no chart."""
    groups, c = x.get("groups") or [], x["counted"]
    if x.get("person"):         # one person's doors by office: only the offices they knocked for
        groups = [g for g in groups if g["doors"] or "date" in g]
    if len(groups) < 2 or not c["doors"]:
        return None
    by = next(k for k in ("person", "date", "office") if k in groups[0])
    most = max(g["doors"] for g in groups) or 1
    rate = lambda g: f"{plural(g['contacts'], 'contact')}, {percent_words(g['contacts'], g['doors'])}" if g["doors"] else ""  # noqa: E731
    label = {"person": _knocker, "office": _place, "date": lambda g: day_words(g["date"])}[by]
    rows = [_row(label(g), f"{g['doors']:,}", [("top", 100 * g["doors"] / most)], rate(g))
            for g in (groups if by == "date" else sorted(groups, key=lambda g: -g["doors"]))]
    head = f"{plural(c['doors'], 'door')}"
    goal = x.get("goal") or {}
    whole = goal.get("share_of_goal") is not None and goal.get("covers_every_counted_door")
    if whole:
        head += f", {_goal_share(c['doors'], goal['door_goal'])} of the {goal['door_goal']:,} goal"
    people = f", from {plural(c['people'], 'person', 'people')}" if "people" in c else ""        # one person's doors say whose they are
    return Drawn(head, f"{plural(c['contacts'], 'contact')} ({c['contact_rate']:.1%} of doors){people}.",
                 _list(rows, {"person": "", "date": "days", "office": "offices"}[by], shown=14 if by == "date" else SHOWN),
                 lambda line: bool(whole) and " doors of a " in line and " contacts (" in line)


def _goal_share(doors: int, goal: int) -> str:
    """A share of a door goal, rounded the way the result's own lines are, so the chart never has another percentage."""
    share = f"{round(doors / goal, 3):.0%}"
    return "under 1%" if doors and share == "0%" else share


def _goal(x: dict[str, Any]) -> Drawn | None:
    """Each office against its own goal: a full bar is the whole goal."""
    totals = [g for g in x.get("totals") or [] if g.get("door_goal")]
    if len(totals) < 2:
        return None
    done, goal = sum(g["doors_on_days_with_a_goal"] for g in totals), sum(g["door_goal"] for g in totals)
    if x.get("truncated") and goal != (x.get("goal") or {}).get("door_goal"):       # an office was cut, so these don't add up to the goal
        return None
    rows = [_row(g["office"], _goal_share(g["doors_on_days_with_a_goal"], g["door_goal"]), [("top", 100 * g["doors_on_days_with_a_goal"] / g["door_goal"])],
                 f"{g['doors_on_days_with_a_goal']:,} of {g['door_goal']:,}") for g in totals]
    return Drawn(f"{_goal_share(done, goal)} of the door goal", f"{done:,} of {goal:,} doors. A full bar is the office's whole goal.",
                 _list(rows, "offices", whole=True), lambda line: False, cut=False)


def _pace(x: dict[str, Any]) -> Drawn | None:
    """Who is under the program's own pace, each against it, and the rest as one bar."""
    slow, rest, target = x.get("behind_pace") or [], x.get("on_pace") or [], x.get("pace_target_doors_per_day_worked")
    # Counting from a list that was cut would contradict the sentence, which has everyone who knocked.
    if not slow or not target or f" {len(slow)} of the {plural(len(slow) + len(rest), 'person', 'people')} who knocked " not in x["answer_lines"][0]:
        return None
    a_day = lambda doors, days: f"{_a_day(doors, days, target)} a day"  # noqa: E731
    rows = [_row(whom(p), a_day(p["doors"], p["days_worked"]), [("slow", 100 * p["doors_per_day_worked"] / target)],
                 f"{plural(p['doors'], 'door')}, {plural(p['days_worked'], 'day')}") for p in slow]
    body = _list(rows, "canvassers", whole=True)
    if rest:
        doors, days = sum(p["doors"] for p in rest), sum(p["days_worked"] for p in rest)
        body += f"<ol class='cb whole'>{_row(f'The other {len(rest)}', a_day(doors, days), [('top', 100 * doors / days / target)])}</ol>"
    if out := [f"{whom(p)} ({plural(p[OUT_BUCKET], 'door')})" for p in slow if p.get(OUT_BUCKET)]:
        # The tool has a line for the first 8 under the pace, so whoever's line folds away is named here.
        out = [*out[:8], *([f"{len(out) - 8} more"] if len(out) > 8 else [])]
        body += f"<p class=cn>Not counted, because they were out of target precinct: {_e(and_(out))}.</p>"
    return Drawn(f"{len(slow)} of {plural(len(slow) + len(rest), 'canvasser')} under {target} doors a day", f"A full bar is {target} doors a day, the program's own goal.",
                 body, lambda line: line.startswith(("- ", "The other ")) or " who knocked was under it" in line or " who knocked were under it" in line, cut=False)
