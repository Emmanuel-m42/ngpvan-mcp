"""A person's name from an account name as people type it.

VAN records the name typed at login, so the same person shows up as
"maya kessler", "NSF_Maya Kessler", "Kessler, Maya" or "NSF_Maya2 Kessler".
These helpers set tags, case, digits, comma order and spacing aside to give
the name a roster person starts with. They never decide that two accounts
are one person; a person joins accounts by hand.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Any

_TAG = re.compile(r"^[A-Za-z]{2,4}_")
_PARENS = re.compile(r"\([^)]*\)")


def plural(n: int, word: str, many: str | None = None) -> str:
    """'1 account', '14 accounts': a count with its word, never 'account(s)'."""
    return f"{n:,} {word if n == 1 else many or word + 's'}"


def whom(g: dict[str, Any]) -> str:
    """A canvasser and their office. Where the precinct alone says whose a door is, a canvasser has no office of their own."""
    who = g["person"] or f"person {g['person_id']}"
    return f"{who}, {g['office']}" if g["office"] else who


_NUMBER = re.compile(r"^\d+\s*[-.:)]\s+(?=[^\d\s])")     # not the first half of a range: "18 - 34" keeps its 18


def plain(name: str) -> str:
    """An answer's name without the number VAN puts in front of it: "1 - Strong support" is Strong support."""
    return _NUMBER.sub("", name.strip()) or name.strip()


def same_key(text: Any) -> str:
    return " ".join(plain(str(text)).lower().replace("’", "'").rstrip("?.!").split())


def same(a: Any, b: Any) -> bool:
    """One name written two ways: capitals, spaces, the question mark and VAN's number aside."""
    return same_key(a) == same_key(b)


Namer = Callable[[str | None, str | None], str | None]
_NOT_A_PERSON = {"account record", "demo organizer", "import"}      # who loaded something, when nobody was named


def signed(text: str, namer: Namer | None) -> str | None:
    """Who made or decided something, typed as one string, as the name setting allows; None when it shows no names. A
    team ("Northstar data team") isn't a person's name, so it stays."""
    words = text.split()
    if namer is None or text in _NOT_A_PERSON or (len(words) > 1 and words[0][:1].isupper() and words[-1].islower()):
        return text
    return namer(" ".join(words[:-1]), words[-1]) if len(words) > 1 else namer(text, None)


def whole(text: str) -> int | None:
    """A plain whole number that could be an ID, else None. (`isdigit` also takes "\u00b2", which `int` doesn't.)"""
    return int(text) if re.fullmatch(r"[0-9]{1,18}", text) else None


def strip_tag(text: str, tags: Iterable[str] = ()) -> str:
    text = text.strip()
    for tag in tags:
        if tag and text.lower().startswith(tag.lower()):
            return text[len(tag):]
    return _TAG.sub("", text)


def tokens(first: str | None, last: str | None, tags: Iterable[str] = ()) -> tuple[list[str], bool]:
    """Lowercase name parts in first, last order, with tags, digits and brackets set aside. The flag says
    the name was typed "Last, First"."""
    first, last = (first or "").strip(), (last or "").strip()
    first, last = strip_tag(first, tags), strip_tag(last, tags)   # before "Last, First" is turned around
    comma = first.endswith(",") or ("," in last and not first)
    raw = f"{last.replace(',', '')} {first.rstrip(',')}" if first.endswith(",") else f"{first} {last}"
    raw = _PARENS.sub(" ", raw)
    parts = [p for p in re.split(r"[^a-z]+", re.sub(r"\d+", " ", raw.lower())) if p]
    return parts, comma


def clean_name(first: str | None, last: str | None, tags: Iterable[str] = ()) -> tuple[str, str]:
    """A person's name from an account name: "NSF_Maya2 kessler" gives ("Maya", "Kessler")."""
    parts, _ = tokens(first, last, tags)
    if not parts:
        return (first or "").strip(), (last or "").strip()
    return parts[0].title(), " ".join(p.title() for p in parts[1:])
