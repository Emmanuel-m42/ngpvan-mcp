"""Per program settings: which committee, which offices, what counts as a door, and the program prefix.

Read from `[[programs]]` in the TOML config. Nothing here decides whose an
account is: an account counts because it is on the program's account record, or because a person put it on the roster.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


_NOT_DOOR = re.compile(r"phone|call|text|sms|e-?mail|\bmail", re.IGNORECASE)


class ProgramConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Matching:
    """How account names become people's names. Nothing here counts anything."""

    our_tags: tuple[str, ...] = ()                # name prefixes the program's account system uses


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
    def from_mapping(cls, d: dict[str, Any]) -> Program:
        try:
            m = dict(d.get("matching", {}))
            if "our_tags" in m:
                m["our_tags"] = tuple(m["our_tags"])
            tracker = {str(o): tuple(str(x).strip() for x in ps) for o, ps in d.get("precincts", {}).items()}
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


def _check_tracker(name: str, offices: tuple[str, ...], tracker: dict[str, tuple[str, ...]]) -> None:
    """Each precinct is one office's, or a door there couldn't be placed."""
    where: dict[str, str] = {}
    for office, ps in tracker.items():
        if office not in offices:
            raise ProgramConfigError(f"[programs.precincts] names {office!r}, which isn't an office of {name}")
        for x in ps:
            if where.get(x, office) != office:
                raise ProgramConfigError(f"precinct {x} is under both {where[x]} and {office}; give it to one office")
            where[x] = office


def load_programs(entries: list[dict[str, Any]]) -> list[Program]:
    programs = [Program.from_mapping(e) for e in entries]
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
