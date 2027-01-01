"""Per program settings: which committee, which offices, what counts as a door, and the program prefix.

Read from `[[programs]]` in the TOML config. Nothing here decides whose an
account is: an account counts because it is on the program's account record, or because a person put it on the roster.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Any

from .names import same_key


_NOT_DOOR = re.compile(r"phone|call|text|sms|e-?mail|\bmail", re.IGNORECASE)


class ProgramConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Matching:
    """How account names become people's names. Nothing here counts anything."""

    our_tags: tuple[str, ...] = ()                # name prefixes the program's account system uses


# What an answer to the support question can mean. Each is a list in the settings and nowhere else.
MEANS = ("support", "undecided", "oppose")


@dataclass(frozen=True)
class Survey:
    """What a program says about its script's questions, by VAN's names or IDs. Nothing is worked out from a name."""

    support_question: str = ""                    # the one question support and opposition are about
    second_ask: str = ""                          # the same question asked again after a pitch, when VAN has it as its own
    support: tuple[str, ...] = ()                 # the answers that mean support, on those two questions
    undecided: tuple[str, ...] = ()               # the answers that mean undecided, on those two questions
    oppose: tuple[str, ...] = ()                  # the answers that mean they oppose, on those two questions
    asked_of: dict[str, str] = field(default_factory=dict)   # who a question is asked of, in a word: "supporters"


@dataclass(frozen=True)
class CodeLabel:
    """What a program calls one of VAN's activist codes, and the group it puts it in."""

    label: str
    group: str = ""


# The office tabs' colours, in the order of the offices, and the All offices tab's. White words read on every one.
PALETTE = ("#2f63b8", "#b5532a", "#6b4aa8", "#14708a", "#a83262", "#7a6410", "#1f7a4d", "#9a3fa0", "#8c3b2e", "#54606e")
ALL_COLOR = "#2b3a4a"


@dataclass(frozen=True)
class Program:
    name: str
    committee_id: int
    offices: tuple[str, ...]
    door_contact_types: tuple[str, ...] = ("Walk",)
    contacted_results: tuple[str, ...] = ("Canvassed",)
    door_input_types: tuple[str, ...] = ("MiniVAN",)
    bulk_input_types: tuple[str, ...] = ("Bulk",)
    doors_per_canvasser_day: int | None = None
    matching: Matching = field(default_factory=Matching)
    precincts: dict[str, tuple[str, ...]] = field(default_factory=dict)   # the tracker: each office's precincts
    account_pages: dict[str, str] = field(default_factory=dict)   # where each office's organizers make accounts
    tracker_link: str = ""                        # the tracker spreadsheet's address: only ever a link, never read
    office_colors: dict[str, str] = field(default_factory=dict)   # each office's tab on the review page
    survey: Survey = field(default_factory=Survey)
    codes: dict[str, CodeLabel] = field(default_factory=dict)     # VAN's name or ID of a code to what the program calls it

    def color(self, office: str | None) -> str:
        """An office's colour: the one in the settings, else the next in the palette that no office was given."""
        if office not in self.offices:
            return ALL_COLOR
        free = [c for c in PALETTE if c not in self.office_colors.values()] or list(PALETTE)
        return self.office_colors.get(office) or free[
            [o for o in self.offices if o not in self.office_colors].index(office) % len(free)]

    @property
    def office_of_precinct(self) -> dict[str, str]:
        return {x: o for o, ps in self.precincts.items() for x in ps}

    def is_door(self, contact_type: str | None, input_type: str | None) -> bool:
        """Was this contact a door? Yes for the walk types the program lists, and for anything knocked on a
        walking app (MiniVAN) that isn't a call or a message, so a wrong walk type never loses a door."""
        if contact_type in self.door_contact_types:
            return True
        return input_type in self.door_input_types and not _NOT_DOOR.search(contact_type or "")

    @classmethod
    def from_mapping(cls, d: dict[str, Any], folder: str | Path = ".") -> Program:
        """`folder` is where the settings file is: a tracker file's path starts there."""
        try:
            m = dict(d.get("matching", {}))
            if "our_tags" in m:
                m["our_tags"] = tuple(m["our_tags"])
            tracker = {str(o): tuple(str(x).strip() for x in ps) for o, ps in d.get("precincts", {}).items()}
            for o, path in dict(d.get("tracker_files", {})).items():
                tracker[str(o)] = tuple(dict.fromkeys((*tracker.get(str(o), ()), *read_tracker(Path(folder) / str(path)))))
            _check_tracker(str(d["name"]), tuple(d.get("offices", [])), tracker)
            return cls(
                name=str(d["name"]),
                committee_id=int(d["committee_id"]),
                offices=tuple(d.get("offices", [])),
                door_contact_types=tuple(d.get("door_contact_types", ("Walk",))),
                contacted_results=tuple(d.get("contacted_results", ("Canvassed",))),
                door_input_types=tuple(d.get("door_input_types", ("MiniVAN",))),
                bulk_input_types=tuple(d.get("bulk_input_types", ("Bulk",))),
                doors_per_canvasser_day=d.get("doors_per_canvasser_day"),
                matching=Matching(**m),
                precincts=tracker,
                account_pages=_pages(str(d["name"]), tuple(d.get("offices", [])), d.get("account_page")),
                tracker_link=_tracker_link(str(d["name"]), d.get("tracker_link")),
                office_colors=_colors(str(d["name"]), tuple(d.get("offices", [])), d.get("office_colors")),
                survey=_survey(str(d["name"]), d.get("survey", {})),
                codes=_codes(str(d["name"]), d.get("codes", {})),
            )
        except KeyError as exc:
            raise ProgramConfigError(f"every [[programs]] entry needs {exc.args[0]}") from None
        except TypeError as exc:
            raise ProgramConfigError(f"unknown setting in [programs.matching]: {exc}") from None


def _pages(name: str, offices: tuple[str, ...], given: Any) -> dict[str, str]:
    """`account_page`: one address for every office, or a table of one an office. Optional."""
    pages = dict.fromkeys(offices, given) if isinstance(given, str) else dict(given or {})
    for office, url in pages.items():
        if office not in offices:
            raise ProgramConfigError(f"account_page names {office!r}, which isn't an office of {name}")
        if not re.fullmatch(r"https?://[^\s\"'<>()]+", str(url)):
            raise ProgramConfigError(f"account_page for {office} is a web address, starting with https://")
    return pages


def contrast_with_white(color: str) -> float:
    """How well white words read on a colour like #2f63b8, as WCAG measures it: 4.5 or more is readable."""
    parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in parts)
    return 1.05 / (0.2126 * red + 0.7152 * green + 0.0722 * blue + 0.05)


def _colors(name: str, offices: tuple[str, ...], given: Any) -> dict[str, str]:
    """`office_colors`: a colour for an office's tab. Optional; the rest get one from the palette."""
    colors = {str(o): str(c).lower() for o, c in dict(given or {}).items()}
    for office, color in colors.items():
        if office not in offices:
            raise ProgramConfigError(f"office_colors names {office!r}, which isn't an office of {name}")
        if not re.fullmatch(r"#[0-9a-f]{6}", color):
            raise ProgramConfigError(f"the colour for {office} is written like #2f63b8")
        if contrast_with_white(color) < 4.5:
            raise ProgramConfigError(f"the colour for {office}, {color}, is too light for the white words on it; pick a darker one")
    return colors


def _survey(name: str, given: Any) -> Survey:
    """`[programs.survey]`: what a program says about its script. Optional; without it nothing is called support."""
    where = f"[programs.survey] of {name}"
    if not isinstance(given, dict):
        raise ProgramConfigError(f"{where} is a table of settings")
    if unknown := set(given) - {"support_question", "second_ask", "asked_of", *MEANS}:
        raise ProgramConfigError(f"{where} has no setting called {', '.join(sorted(unknown))}")
    for key in ("support_question", "second_ask"):
        if not isinstance(given.get(key, ""), str):
            raise ProgramConfigError(f"{key} in {where} is a question's name, in quotes")
    for key in MEANS:
        if not isinstance(given.get(key, []), list) or not all(isinstance(x, str) for x in given.get(key, [])):
            raise ProgramConfigError(f'{key} in {where} is a list of answers in quotes, like ["Strong support"]')
    asked = given.get("asked_of", {})
    if not isinstance(asked, dict) or not all(isinstance(x, str) for x in asked.values()):
        raise ProgramConfigError(f'asked_of in {where} gives questions a word each, like "Yard sign" = "supporters"')
    means = {word: tuple(given.get(word, [])) for word in MEANS}
    out = Survey(given.get("support_question", "").strip(), given.get("second_ask", "").strip(), asked_of=dict(asked), **means)
    if (any(means.values()) or out.second_ask) and not out.support_question:
        raise ProgramConfigError(f"{where} needs support_question, the question its other settings are about")
    for one, other in combinations(MEANS, 2):
        if both := {same_key(x) for x in means[one]} & {same_key(x) for x in means[other]}:
            raise ProgramConfigError(f"{where} has {', '.join(sorted(both))} as both {one} and {other}")
    return out


def _codes(name: str, given: Any) -> dict[str, CodeLabel]:
    """`[programs.codes]`: a plain label for each of VAN's codes, and a group if it has one. Optional."""
    if not isinstance(given, dict):
        raise ProgramConfigError(f"[programs.codes] of {name} is a table, a line for each code")
    out = {}
    for code, x in given.items():
        x = {"label": x} if isinstance(x, str) else x
        if not isinstance(x, dict) or not x.get("label") or set(x) - {"label", "group"} or not all(
                isinstance(v, str) for v in x.values()):
            raise ProgramConfigError(f'{code} in [programs.codes] of {name} is written like {{ label = "Ride to vote", '
                                     'group = "Follow up" }')
        out[str(code)] = CodeLabel(x["label"].strip(), x.get("group", "").strip())
    if len({c.label.lower() for c in out.values()}) != len(out):
        raise ProgramConfigError(f"two codes in [programs.codes] of {name} have the same label")
    return out


def _tracker_link(name: str, url: Any) -> str:
    if url and not re.fullmatch(r"https://[^\s\"'<>()]+", str(url)):
        raise ProgramConfigError(f"tracker_link for {name} is the spreadsheet's web address, starting with https://")
    return str(url or "")


_TOTAL = re.compile(r"\s*(?:grand |sub ?)?totals?\b", re.IGNORECASE)


def read_tracker(path: Path) -> tuple[str, ...]:
    """The precincts in one office's tab of the tracker, saved from the spreadsheet as a CSV. The column is found by its
    heading, Precinct, which may have title rows above it. Precincts stay text, so 0101 keeps its zero. Rows with no
    precinct and total rows are skipped. The spreadsheet itself is never fetched."""
    try:
        with path.expanduser().open(newline="", encoding="utf-8-sig") as fh:
            rows = [[c.strip() for c in row] for row in csv.reader(fh)]
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise ProgramConfigError(f"can't read the tracker file {path} as a CSV ({type(exc).__name__})") from None
    heads = ((i, [c.lower() for c in row].index("precinct")) for i, row in enumerate(rows) if "precinct" in (c.lower() for c in row))
    top, col = next(heads, (None, 0))
    if top is None:
        raise ProgramConfigError(f"the tracker file {path} has no column headed Precinct")
    got = [row[col] for row in rows[top + 1:] if len(row) > col and row[col] and row[col].lower() != "precinct"
           and not any(_TOTAL.match(c) for c in (row[col], next(c for c in row if c)))]
    if not got:
        raise ProgramConfigError(f"the tracker file {path} lists no precincts")
    return tuple(dict.fromkeys(got))


def _check_tracker(name: str, offices: tuple[str, ...], tracker: dict[str, tuple[str, ...]]) -> None:
    """Each precinct is one office's, or a door there couldn't be placed."""
    where: dict[str, str] = {}
    for office, ps in tracker.items():
        if office not in offices:
            raise ProgramConfigError(f"the precinct tracker names {office!r}, which isn't an office of {name}")
        for x in ps:
            if where.get(x, office) != office:
                raise ProgramConfigError(f"precinct {x} is under both {where[x]} and {office}; give it to one office")
            where[x] = office


def load_programs(entries: list[dict[str, Any]], folder: str | Path = ".") -> list[Program]:
    programs = [Program.from_mapping(e, folder) for e in entries]
    names = [p.name for p in programs]
    if len(set(names)) != len(names):
        raise ProgramConfigError("program names must be unique")
    seen: dict[str, str] = {}
    for p in programs:
        for office in p.offices:
            if office in seen and seen[office] != p.name:
                raise ProgramConfigError(f"office {office!r} is in both {seen[office]} and {p.name}")
            seen[office] = p.name
    return programs
