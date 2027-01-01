"""A line that runs through several names, each with its own number, as a lead and a bullet for each.

"Most important issue, of the 195 with an answer: Health care 34% (66), Schools 11% (22)." is a wall of numbers on a phone.
The chat page draws every line of an answer through here, the model's own as well as a tool's, so a list looks the same
whoever wrote it. The words, the numbers and their order never change; only the punctuation between the items goes.
When in doubt a line stays a sentence."""

from __future__ import annotations

import re

Block = str | list[str]

MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
_DATE = re.compile(rf"\b(?:{MONTHS})[a-z]* \d{{1,2}}(?:, \d{{4}})?(?: to (?:(?:{MONTHS})[a-z]* )?\d{{1,2}})?(?:, \d{{4}})?\b")
_VALUE = re.compile(r"\d|\bnobody answered\b")
_ASIDE = re.compile(r"\s[-\u2013\u2014]\s")      # a dash inside an item is a second thought, not a list
# How the next part of one thought starts, "where the rest have 22%": it isn't the next name on a list. Only in lower
# case, since "No 54%" and "Not voting 4%" are answers people gave.
_GOES_ON = re.compile(r"(?:and|or|but|so|yet|if|as|up|down|from|to|in|on|at|by|for|with|without|of|out|over|under|about|around|above|below|"
                      r"only|just|nearly|almost|roughly|than|versus|vs|compared|where|which|who|when|while|since|because|though|although|"
                      r"including|not|no|nobody|none|that|this|these|those|it|they|there|then|still|also|is|are|was|were|all|plus)\b")
_CLAUSE = re.compile(r"[*`]*(?:[Ww]e|[Yy]ou|[Hh]e|[Ss]he|[Tt]hey|[Ii]t|[Tt]here|[Tt]hat|[Tt]his|I)(?:['\u2019][a-z]+)?\s")     # a sentence of its own
NAME_WORDS = 8      # more words than this before the number is a clause, not a name


def _cuts(text: str, at: str) -> list[str]:
    """`text` cut wherever the pattern matches outside parentheses."""
    parts, start, depth, i, pattern = [], 0, 0, 0, re.compile(at)
    while i < len(text):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth <= 0 and (m := pattern.match(text, i)):
            parts.append(text[start:m.start()])
            start = i = m.end()
            continue
        i += 1
    return [*parts, text[start:]]


def _named(part: str) -> bool:
    """A name and then its own number: "Health care 34% (66)". A date on its own is no number, and neither is 391 doors."""
    text = _DATE.sub("", part.replace("*", "").replace("`", "")).strip()
    value = _VALUE.search(text)
    starts = part.lstrip("*` ")
    return (starts[:1].isalpha() and not _GOES_ON.match(starts) and value is not None
            and len(text[:value.start()].split()) <= NAME_WORDS and not _ASIDE.search(part) and ": " not in part)


def _items(text: str, least: int) -> list[str]:
    """The items `text` lists between commas, or none when it isn't a list all the way through."""
    parts = _cuts(text, r",\s+(?:and\s+)?")
    if len(parts) < 2:          # "Strong support (579) and Lean support (111)" reads fine as it is
        return []
    # "and" joins the last item only when a number stands before it: "Jobs and wages 13%" is one name.
    parts = [y for x in parts for y in _cuts(x, r"(?<=[\d%)*])\s+and\s+(?=[*`]*[^\W\d])")]
    return parts if len(parts) >= least and all(map(_named, parts)) else []


def _opening(items: list[str]) -> tuple[str, list[str]]:
    """The words before the first name, "It mostly asks", when only the first item has any."""
    first = re.match(r"([^\d(*`]*?[a-z]) (?=[*`]*[A-Z])", items[0])
    if (first and not re.search(r"\b(?:in|of|at|for|to) $", first.group(0))
            and not any(re.search(r"[a-z] [A-Z]", x.split("(")[0]) for x in items[1:])):
        return first.group(1) + ":", [items[0][first.end():], *items[1:]]
    return "", items


def _whole(lead: str, items: list[str]) -> bool:
    """Bold or code that opens in one piece and closes in another can't be cut."""
    return not any(x.count("**") % 2 or x.count("`") % 2 for x in (lead, *items))


def _commas(text: str) -> tuple[str, list[str]] | None:
    """The lead and the items of a list between commas: after a colon or a dash, or three or more with neither."""
    for m in re.finditer(r"(:(?:\*\*)?|\s[\u2013\u2014])\s+", text):
        lead = text[:m.start()] + (m.group(1) if m.group(1)[0] == ":" else ":")
        if lead.count("(") == lead.count(")") and (items := _items(text[m.end():], 2)) and _whole(lead, items):
            return lead, items
    if items := _items(text, 3):
        lead, items = _opening(items)
        return (lead, items) if _whole(lead, items) else None
    return None


def _one(sentence: str) -> list[Block] | None:
    """One sentence as its lead, its items and what follows them, or None when it stays a sentence."""
    text = sentence.rstrip()
    text = text[:-1] if text.endswith(".") and not re.search(r"\b[A-Z]\.$", text) else text
    parts = _cuts(text, r";\s+(?:and\s+)?")
    if len(parts) > 2:
        lead, items = "", parts
        # "Too few to compare: Alex 26; Theo 22" has one lead. "Northside: 9 doors; Harbor: 7 doors" has a name in each.
        m = re.match(r"([^(]*?(?:\([^)]*\)[^(]*?)*:(?:\*\*)?)\s+", parts[0])
        if m and not all(re.search(r":(?:\*\*)?\s", x) for x in parts[1:]):
            lead, items = m.group(1), [parts[0][m.end():], *parts[1:]]
        numbers = all(re.search(r"\d", x) and not re.search(r"\s-\s", x) and not _CLAUSE.match(x) for x in items)
        # With nothing before them, each has to open like a name: "We did 300 doors; finish by 8" is a sentence.
        numbers = numbers and (bool(lead) or all(re.match(r"[*`]*[A-Z0-9]", x) for x in items))
        return [*([lead] if lead else []), items] if numbers and _whole(lead, items) else None
    found = [_commas(x) for x in parts]
    if not any(found):
        return None
    if len(parts) == 2 and not found[0]:        # what stands before the semicolon stays in the lead
        lead, items = found[1]
        return [f"{parts[0]}; {lead}" if lead else parts[0], items]
    # A part with no list in it is the second of two here, the end of the sentence, so it gets the period back.
    out: list[Block] = []
    for part, got in zip(parts, found, strict=True):
        out += [*([got[0]] if got[0] else []), got[1]] if got else [part + sentence.rstrip()[len(text):]]
    return out


def bullets(line: str) -> list[Block]:
    """A line as what it shows: its sentences together, and in place of a list, the list. One string when there is none."""
    line = line.strip()
    if bold := re.fullmatch(r"\*\*([^*]+)\*\*", line):         # all of it bold: the lead stays bold, the items don't need it
        blocks = bullets(bold.group(1))
        return [x if isinstance(x, list) else f"**{x}**" for x in blocks] if len(blocks) > 1 else [line]
    out: list[Block] = []
    for sentence in _cuts(line, r"(?<!\b[A-Z]\.)(?:(?<=[.!?])|(?<=[.!?]\*\*))\s+(?=[*`]*[A-Z0-9])"):
        for block in _one(sentence) or [sentence]:
            if isinstance(block, list):
                out.append([x.strip() for x in block])
            elif out and isinstance(out[-1], str):
                out[-1] += " " + block
            else:
                out.append(block)
    return out
