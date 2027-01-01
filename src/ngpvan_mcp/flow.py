"""The Roster tab on the review page: the accounts organizers made, and the way in for the rest.

**Accounts** (`/p/<n>/roster`) is where a roster starts. Organizers make each
canvasser's account on their office's own page, which this links to
(`account_page` in the settings); this tool makes none. It reads the record
of them (`accounts.py`), and each one's doors count from the day it was made,
for the office whose precinct they're in. Nobody picks anything. Below, anyone who walks with these
people on an account that isn't on the record (`strays.py`), with what was seen
and Yes, ours or Not ours (`?part=review` shows them alone), then everyone on
the roster by office.

**Import** is for a program whose VAN accounts already exist, in two parts:

1. **Pick** (`?part=pick`): the program prefix, for accounts named with one,
   like NSF_. Anyone else, you add by hand. The prefix found most
   in the account names is offered as a suggestion; every account whose
   name starts with the prefix is picked. Below, every account as a
   checklist with the prefix's picks ticked; untick anyone wrong, tick
   anyone missing. When one person has two accounts, tick "same person" on
   each and tap Same person to join them; "Not the same" splits one off
   again.
2. **Save**: the people, an office and role for each (guessed from where
   their doors are, changeable), whether the rule keeps picking accounts that show up
   later, then the usual preview and apply: one decision, logged, undone in
   one step.

The precinct tracker is the program's own spreadsheet, not a page here: each
warning links to it when the settings have its address (`tracker_link`).

Results is its own tab; doors out of target precinct are warned about at its
top (`precincts.py`). The picks are a draft held by the page until saved;
nothing is ever written to VAN.
"""

from __future__ import annotations

import json
import re
import threading
from collections import Counter as Tally
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlencode

from . import precincts as pc
from . import roster as r
from . import rules as rl
from .accounts import how_added
from .facts import Facts
from .names import plural, whole
from .privacy import display_name
from .programs import Program
from .store import ROLES

if TYPE_CHECKING:
    from .review import Review

PARTS = {"pick": "Pick", "save": "Save"}
ROLE_WORDS = {"canvasser": "Canvasser", "organizer": "Organizer"}
SORTS = {"doors": "Doors", "name": "Name", "first": "First day", "last": "Last day"}


def _e(v: Any) -> str:
    import html

    return html.escape("" if v is None else str(v))


OUT = " \u2197\ufe0e"          # an arrow for a link that opens elsewhere, never drawn as an emoji


def page_link(url: str, words: str) -> str:
    """A link to an office's account page or the tracker, in a new tab."""
    return f'<a class=pg target=_blank rel=noopener href="{_e(url)}">{_e(words)}{OUT}</a>'


def _day(d: str | None) -> str:
    if not d:
        return ""
    x = date.fromisoformat(d)
    return f"{x:%b} {x.day}"


def wear(p: Program, office: str | None) -> str:
    """The attribute that gives a block an office's colour: a bar down its side, or its title. None leaves it plain."""
    return f' data-oc style="--oc:{p.color(office)}"' if office in p.offices else ""


def inked(p: Program, text: str) -> str:
    """Text as HTML, with each of the program's offices it names in that office's colour."""
    if not p.offices:
        return _e(text)
    names = "|".join(re.escape(o) for o in sorted(p.offices, key=len, reverse=True))
    return "".join(f"<b class=ofc{wear(p, x)}>{_e(x)}</b>" if i % 2 else _e(x)
                   for i, x in enumerate(re.split(rf"(?<!\w)({names})(?!\w)", text)))


def stray_row(p: Program, x: dict[str, Any], name: str, buttons: str, link: str = "") -> str:
    """Someone to ask about, on the Roster tab and in the chat: what was seen first, then the question. The office is
    only ever probable, and says from what; its colour is down the side."""
    last = f", last {_day(x['last_day'])}" if x.get("last_day") else ""
    mates = f": {', '.join(x['walks_with'])}" if x.get("walks_with") else ""
    where = f"<br>{inked(p, x['office_in_words'])}{_e(mates.rstrip('.'))}." if x.get("office_in_words") else (
        f"<br>Walks with{_e(mates.rstrip('.'))}." if mates else "")
    return (f'<div class="rvrow stray" data-k=r{x["van_user_id"]}{wear(p, x.get("probable_office"))}><div class=rvwho><b>{_e(name)}</b><span>{_e(x["why"])}'
            f'</span><small>{x["doors"]:,} doors{_e(last)}, not counted.{where}{link}</small></div>'
            f'<div class=rvask><b>{_e(x["ask"])}</b><div class=rvacts>{buttons}</div></div></div>')


def search(fx: Facts, uids: list[int], text: str) -> list[int]:
    """Accounts by VAN name, any part of it in any order, or VAN user ID. Usernames aren't in the data loaded."""
    words = text.lower().split()
    return [u for u in uids if all(w in fx.name(u).lower() for w in words) or text in str(u)] if words else uids


def acct_row(key: str, box: str, name: str, badges: str, small: str, acts: str) -> str:
    """One account with a tick, on Import and in the Accounts search."""
    return (f'<div class=acct data-k={key}><label><input type=checkbox {box}><span><b>{_e(name)}</b> {badges}<br><small>'
            f"{small}</small></span></label><div class=acts>{acts}</div></div>")


def warning_card(p: Program, w: dict[str, Any], ro: r.Roster) -> str:
    """Doors out of target precinct on one list one day, on the Results tab and in the chat: what was seen and what to
    do. Nothing to tap but the tracker, the program's spreadsheet, or just the word when its address isn't known. The
    colour down the side is the office of the people who knocked, when they're all from one."""
    tracker = p.tracker_link
    theirs = {(ro.person(x["van_user_id"]) or {}).get("office") for x in w["people"]}
    do = _e(pc.what_to_do(w["precincts"]))
    if tracker:
        do = do.replace("the tracker", f"the {page_link(tracker, 'tracker')}", 1)
    return f'<div class="rvrow outof"{wear(p, theirs.pop() if len(theirs) == 1 else None)}><div class=rvwho><span>{inked(p, pc.warning_words(w))}</span><small>{do}</small></div></div>'


def panel(title: str, body: str, color: str = "") -> str:
    """A block with its title on a bar in the picked office's colour, or in `color` (from wear). `title` and `body` are
    HTML."""
    return f"<section class=panel{color}><h3>{title}</h3>{body}</section>"


def at(n: int, page: str, office: str | None = None) -> str:
    """Roster's or Results' address, with the picked office in it."""
    return f"/p/{n}/{page}" + (f"?{urlencode({'office': office})}" if office else "")


@dataclass
class Draft:
    """One program's roster in progress: the rule, what the person ticked or unticked by hand, the picked
    accounts (each mapped to the account standing for its person), and the settings for saving."""

    selected: dict[int, int] = field(default_factory=dict)
    filters: dict[str, Any] = field(default_factory=rl.empty)
    ticked: set[int] = field(default_factory=set)
    unticked: set[int] = field(default_factory=set)
    rule_on: bool = True
    new_accounts: str = "count"
    rest_not_ours: bool = True
    offices: dict[int, str | None] = field(default_factory=dict)
    roles: dict[int, str] = field(default_factory=dict)


# doors that don't count until somebody answers for the account, by why
WAITING = {"unreviewed": "walks with your people, not reviewed yet", "held_new": "new, matched your rule, waiting for you",
           "contested": "another program's rule matches too", "maybe": "marked maybe"}


class Flow:
    def __init__(self, rv: Review) -> None:
        self.rv = rv
        self.drafts: dict[str, Draft] = {}
        self.lock = threading.Lock()        # held while a draft is changed

    @property
    def store(self):
        return self.rv.store

    # -- the draft ---------------------------------------------------------------

    def draft(self, p: Program) -> Draft:
        """The draft, started from what's saved: the saved rule, and the saved accounts, with what the person
        added or left out by hand kept apart from what the rule picks."""
        d = self.drafts.get(p.name)         # once: a save on another thread can drop it at any time
        if d is None:
            ro = r.Roster(self.store, p)
            d = Draft()
            for pid, uids in ro.accounts_of.items():
                root = min(uids)
                for u in uids:
                    d.selected[u] = root
                person = ro.people.get(pid) or {}
                if person.get("office"):
                    d.offices[root] = person["office"]
                if person.get("role"):
                    d.roles[root] = person["role"]
            if ro.rule_saved:
                d.filters = dict(ro.rule_saved["rule"])
                d.new_accounts = ro.rule_saved["new_accounts"]
            d.rest_not_ours = not ro.made     # with an account record, the rest are other groups' or strays to ask about
            matched = self.matched(p, d)
            d.ticked = set(d.selected) - matched
            d.unticked = {u for u in matched if ro.status(u) == "not_ours"}
            self.drafts[p.name] = d
        return d

    def matched(self, p: Program, d: Draft) -> set[int]:
        """What the rule picks, leaving out accounts on another program's roster."""
        if not rl.is_set(d.filters):
            return set()
        elsewhere = r.Roster(self.store, p).elsewhere
        return {u for u in rl.match(self.store, d.filters, p.committee_id) if u not in elsewhere}

    def apply_rule(self, p: Program, d: Draft) -> None:
        """Picks follow the rule, except what the person ticked or unticked by hand."""
        want = (self.matched(p, d) - d.unticked) | d.ticked
        for u in list(d.selected):
            if u not in want:
                self._drop(d, u)
        for u in sorted(want):
            d.selected.setdefault(u, u)

    def facts(self, p: Program, d: Draft) -> Facts:
        rule = d.filters if rl.is_set(d.filters) else None
        return Facts(self.store, p, self.rv.programs, lambda f, la: display_name(f, la, "full"), rule=rule,
                     selection=dict(d.selected))

    def totals(self, fx: Facts, d: Draft) -> dict[str, int]:
        return {"accounts": len(d.selected), "people": len(set(d.selected.values())),
                "doors": sum(fx.f(u).doors for u in d.selected)}

    def saved_anything(self, p: Program) -> bool:
        return bool(self.store.roster(p.name) or rl.saved(self.store, p.name))

    # -- the frame ---------------------------------------------------------------

    def office(self, p: Program, q: dict[str, list[str]]) -> str | None:
        """The office picked in the address. None is all of them, and so is a name that isn't one of the program's."""
        o = (q.get("office") or [""])[0]
        return o if o in p.offices else None

    @staticmethod
    def likely(p: Program, fx: Facts) -> dict[int, str | None]:
        """The people to ask about, each with the office they probably belong to, if one is likely."""
        return {u: s.office if s.office in p.offices else None for u, s in fx.strays.items()}

    def offices(self, n: int, p: Program, page: str, office: str | None, fx: Facts) -> dict[str, Any]:
        """The office tabs over Roster and Results: plain links, one an office, with how many people it has to review."""
        waiting = Tally(self.likely(p, fx).values())
        tabs = []
        for o in (None, *p.offices):
            k = waiting[o] if o else 0
            on = " class=\"otab on\" aria-current=page" if o == office else " class=otab"
            tabs.append(f'<a{on} data-k="o{_e(o)}" data-office="{_e(o)}" title="{_e(o or "All offices")}" style="--c:{p.color(o)}" '
                        f'href="{_e(at(n, page, o))}"><span>{_e(o or "All offices")}</span>'
                        + (f"<b>{k}<i> to review</i></b>" if k else "") + "</a>")
        return {"bar": f'<nav class=otabs aria-label=Offices><div class=orow>{"".join(tabs)}</div></nav>',
                "color": p.color(office), "office": office}

    @staticmethod
    def hidden(n: int, page: str, k: int, one: str, many: str) -> str:
        """What an office's tab leaves out because no office is known for it, so nothing goes missing quietly."""
        return (f'<p class=muted><small>{k} {f"{one} isn" if k == 1 else f"{many} aren"}\'t shown here. '
                f'<a href="{at(n, page)}">See All offices</a>.</small></p>' if k else "")

    def frame(self, n: int, p: Program, step: str, body: str, *, msg: str | None = None, foot: str = "") -> str:
        """The Roster tab's import, with its two parts (pick, save)."""
        keys = list(PARTS)
        seg = "".join(f'<a class="{"on" if k == step else ""}" href="/p/{n}/roster?part={k}">{i + 1}. {_e(w)}</a>'
                      for i, (k, w) in enumerate(PARTS.items()))
        idx = keys.index(step)
        links = f'<small><a href="/p/{n}?status=all">All accounts</a></small>'
        ro = r.Roster(self.store, p)
        if ro.rule_saved or set(ro.rows) - set(ro.made):   # one decision, previewed first and undone in one step
            links += (f'<form method=post action="/p/{n}/preview" class=inline>'
                      f'{self.rv.hidden(action="reset", reason="start over", back=f"/p/{n}/roster")}'
                      "<button class=btn2>Start over</button></form>")
        nxt = (f'<a class=btn href="/p/{n}/roster?part={keys[idx + 1]}">Next: {_e(PARTS[keys[idx + 1]])}</a>'
               if idx < len(keys) - 1 else "")
        nxt = f"<div class=navbtns>{links}{nxt}</div>"
        intro = ("<p class=muted><small>For accounts that already exist in VAN. The ones made on your offices\' "
                 f'<a href="/p/{n}/roster">account pages</a> need no picking.</small></p>')
        return self.rv.page("Import existing accounts",
                            f"{self.subnav(n, 'import')}{intro}<nav class=seg>{seg}</nav>{body}{nxt}{foot}", n, msg,
                            tab="roster")

    def subnav(self, n: int, on: str) -> str:
        """Small links to the Roster tab's other pages, and back. `data-keep`: back to the office picked last."""
        parts = (("accounts", f"/p/{n}/roster", "Back to accounts"), ("import", f"/p/{n}/roster?part=pick", "Import"),
                 ("decisions", f"/p/{n}/decisions", "Decisions"))
        return "<nav class=sub aria-label=\"Roster pages\">" + "".join(
            f'<a{" data-keep" if k == "accounts" else ""} href="{u}">{w}</a>' for k, u, w in parts if k != on) + "</nav>"

    # -- accounts --------------------------------------------------------------------

    def accounts(self, n: int, p: Program, q: dict[str, list[str]]) -> str:
        """Who to ask about, each office's account page, and everyone on the roster by office: all of them, or the picked
        office's."""
        fx = self.rv.facts(p)
        ro = fx.roster
        picked = self.office(p, q)
        likely = self.likely(p, fx)
        ask = [u for u in fx.strays if picked is None or likely[u] == picked]
        out = [self.subnav(n, "accounts")]
        if ask:
            out.append(panel("Walking with your people", "<p class=muted><small>Their accounts were made somewhere else. They "
                             f"count only if you say so.</small></p>{self._strays(n, fx, at(n, 'roster', picked), ask)}"))
        how = how_added(self.store, ro)
        people = [x for x in ro.people.values() if ro.accounts_of.get(x["person_id"])]
        if picked:
            out.append(self.hidden(n, "roster", sum(o is None for o in likely.values()),
                                   "person walking with your people, with no likely office,",
                                   "people walking with your people, with no likely office,"))
            out.append(self.hidden(n, "roster", sum(x["office"] not in p.offices for x in people),
                                   "person on the roster with no office yet", "people on the roster with no office yet"))
        out += [self._account_pages(p, picked), self._find(n, p, fx, q, picked)]
        if not people:
            out.append(f'<p class=box>No accounts on the record yet, so nothing counts. If yours already exist, <a href="/p/{n}/'
                       'roster?part=pick">import them</a>.</p>')
        for office in [picked] if picked else [*p.offices, None]:
            mine = sorted((x for x in people if (x["office"] or None) == office),
                          key=lambda x: (x["role"] == "canvasser", (x["first_name"] or "").lower()))
            if not mine:
                continue
            rows = []
            for x in mine:
                uids = sorted(ro.accounts_of[x["person_id"]])
                lines, label = [], ""
                for u in uids:
                    m = ro.made.get(u)
                    if m:
                        label = f"<span class=\"flag made\"{wear(p, m['office'])}>Made on {_e(m['office'])}'s page</span>"
                    said = (f"by {m['made_by']}, " if m["made_by"] else "") + _day(m["made_on"]) if m else how.get(u, "added by hand")
                    lines.append(f'<a href="/p/{n}/account/{u}">{_e(m["van_name"] if m else fx.name(u))}</a>, {_e(said)}')
                doors, off = sum(fx.f(u).doors for u in uids), sum(fx.f(u).out_of_target for u in uids)
                role = "" if x["role"] == "canvasser" else f"<span class=flag>{ROLE_WORDS[x['role']]}</span>"
                said = ("" if x["role"] != "canvasser" else f"{doors:,} doors" if doors else "no doors yet")
                rows.append(f'<div class=rvrow><div class=rvwho><b>{_e(fx.person_name(x))}</b> {label}{role}'
                            f'<small>{"<br>".join(lines)}</small></div><small class=num>'
                            f'{said}{f"<br>{off:,} out of target" if off and said else ""}</small></div>')
            out.append(panel(f"{_e(office or 'No office yet')} <small>{len(mine)}</small>", f"<div class=rvlist>{''.join(rows)}</div>",
                             wear(p, office)))
        return self.rv.page("Accounts", "".join(out), n, (q.get("msg") or [None])[0], tab="roster", titled=False,
                            offices=self.offices(n, p, "roster", picked, fx))

    def _account_pages(self, p: Program, picked: str | None = None) -> str:
        """How an account gets here: made on its office's page, on the roster, counted. Then each office's page, with
        what the record has for it. With an office picked, the same for that one. This tool makes none."""
        steps = "".join(f"<li><b>{i}. {a}</b>{b}</li>" for i, (a, b) in enumerate((
            ("Made", "An organizer types a name on their office's account page."),
            ("On the roster", "The new account shows up here with its office."),
            ("Counted", "Its doors in your target precincts count, for the office that has the precinct." if p.precincts else
             "Every door it knocks counts for that office.")), 1))
        rows = []
        for office in [picked] if picked else p.offices:
            mine = [a for a in self.store.accounts(p.name) if a["office"] == office]
            said = f"{plural(len(mine), 'account')}, last made {_day(mine[-1]['made_on'])}" if mine else "No accounts yet"
            url = p.account_pages.get(office)
            rows.append(f"<div class=rvrow{wear(p, office)}><div class=rvwho><b>{_e(office)}</b><small>{said}</small></div>"
                        + (page_link(url, f"Open {office}'s account page") if url else "") + "</div>")
        demo = (p.account_pages.get(picked) if picked else next(iter(p.account_pages.values()), None)) if self.store.demo_today else None
        see = (f'<div class=see><a target=_blank rel=noopener href="{_e(demo)}"><img src="/static/accounts.webp" width=1116 '
               'height=748 alt="The demo account maker: type each new canvasser\'s name, press the button, then hand out '
               'their login and password"></a><div>'
               + page_link(demo, "Click here to see a demo of a tool that creates canvasser accounts automatically")
               + "<small>It has its own made up program, so an account you make there won't show up here.</small></div></div>"
               if demo else "")
        head = f"{_e(picked)}'s canvasser accounts are made on its own page" if picked else "Canvasser accounts are made on each office's page"
        return (f"<div class=\"box how\"><h3>{head}</h3><ol class=flow>{steps}</ol>"
                f"{''.join(rows)}{see}</div>")

    def _find(self, n: int, p: Program, fx: Facts, q: dict[str, list[str]], office: str | None = None) -> str:
        """The by hand way in: search every account in the committee's data, tick who's ours, pick the office. It finds
        everyone whichever office's tab is picked, since a missing person is on none; that office is only filled in. Ticks
        stay while the search changes; Preview and Confirm are the ones every decision has."""
        text = ((q.get("q") or [""])[0]).strip()
        ro = fx.roster
        everyone = sorted(fx.seen | set(ro.rows))
        picked = [int(u) for u in dict.fromkeys(q.get("pick", [])) if whole(u) is not None and int(u) in everyone
                  and ro.person(int(u)) is None]
        found = search(fx, everyone, text) if text else []
        found = sorted((u for u in found if u not in picked), key=lambda u: (-fx.f(u).doors, u))
        rows = []
        for u in [*picked, *found[:40]]:
            x, person = fx.f(u), ro.person(u)
            theirs = fx.elsewhere.get(u) if ro.status(u) is None else None
            worn = ""
            if person:
                stand, cls = f"On your roster, {person['office'] or 'no office yet'}", "made"
                worn = wear(p, person["office"])
            elif theirs:
                stand, cls = f"On {theirs}'s roster", "bad"
            else:
                stand, cls = {"not_ours": "Marked not ours", "maybe": "Marked maybe"}.get(ro.status(u) or "", "Not decided"), "none"
            box = "disabled" if person else f'name=uid value={u} form=adds {"checked" if u in picked else ""}'
            rows.append(acct_row(f"f{u}", box, fx.name(u), f'<span class="flag {cls}"{worn}>{_e(stand)}</span>',
                                 f"VAN user {u}, {plural(x.doors, 'door')}"
                                 + (f", last {_e(_day(x.last_day))}" if x.last_day else ""),
                                 f'<a class=more href="/p/{n}/account/{u}">details</a>'))
        more = (f"<p class=muted><small>Showing 40 of {len(found)}. Type more to narrow it.</small></p>"
                if len(found) > 40 else "")
        if text and not found:
            pages = " ".join(page_link(u, o) for o, u in p.account_pages.items())
            more = (f"<p class=none>No {'other ' if picked else ''}account matches \u201c{_e(text)}\u201d. If they don't have one "
                    f"yet, it's made on their office's account page.</p>" + (f"<p class=pages>{pages}</p>" if pages else ""))
        opts = "<option value=''>Pick an office</option>" + "".join(
            f"<option{' selected' if o == office else ''}>{_e(o)}</option>" for o in p.offices)
        add = (f'<form id=adds method=post action="/p/{n}/preview">'
               f'{self.rv.hidden(action="ours", reason="found by hand in the search", back=at(n, "roster", office))}'
               f"<label><b>Add to</b> <select name=office required aria-label=Office>{opts}</select></label>"
               "<input type=text name=note placeholder=\"Why? (optional)\" autocomplete=off><button class=btn>Preview</button></form>"
               if any("name=uid" in r for r in rows) else "")
        return ("<h3 id=find>Can't find someone?</h3><p class=muted><small>Their account may have been made somewhere else. Find them "
                "here and add them to an office. Once they're on, doors out of target precinct "
                f'are shown on <a data-tab=results href="{_e(at(n, "results", office))}">Results</a>.</small></p>'
                f'<form id=filters method=get action="/p/{n}/roster" class=filterbox>'
                + (f'<input type=hidden name=office value="{_e(office)}">' if office else "")
                + f'<input type=text name=q value="{_e(text)}" '
                'placeholder="A name, part of one, or a VAN user ID" aria-label="Search accounts" autocomplete=off '
                "autocapitalize=off><noscript><button>Search</button></noscript></form>"
                f"<div id=found>{''.join(rows)}{more}{add}</div>")

    def counter_bar(self, n: int, t: dict[str, int], next_step: str = "save") -> str:
        return (f'<div class=sticky><span id=tally><b>{t["accounts"]}</b> picked, <b>{t["doors"]:,}</b> doors</span> '
                "<button class=btn2 form=join id=joinbtn hidden>Same person</button>"
                f'<a class=btn href="/p/{n}/roster?part={next_step}">{_e(PARTS[next_step])}</a></div>')

    # -- 1. pick -------------------------------------------------------------------

    def pick(self, n: int, p: Program, q: dict[str, list[str]]) -> str:
        d = self.draft(p)
        fx = self.facts(p, d)
        matched = self.matched(p, d)
        accounts = sorted(fx.seen | set(d.selected))
        text = ((q.get("q") or [""])[0]).strip()
        accounts = search(fx, accounts, text)
        show = (q.get("show") or ["all"])[0]
        if show == "picked":
            accounts = [u for u in accounts if u in d.selected]
        elif show == "not":
            accounts = [u for u in accounts if u not in d.selected]
        elif show == "unreviewed":   # by what's saved: what the chat's Review all opens
            saved = self.rv.facts(p)
            accounts = [u for u in accounts if fx.f(u).doors and saved.status_words(u) == "not reviewed yet"]
        sort = (q.get("sort") or ["doors"])[0]
        key = {"doors": lambda u: (-fx.f(u).doors, u), "name": lambda u: (fx.name(u).lower(), u),
               "first": lambda u: (fx.f(u).first_day or "9", u), "last": lambda u: (fx.f(u).last_day or "", u)}
        accounts.sort(key=key.get(sort, key["doors"]))
        if sort == "last":
            accounts.reverse()
        here_q = ([("q", text)] if text else []) + [("show", show), ("sort", sort)]
        here = f"/p/{n}/roster?" + urlencode([("part", "pick")] + here_q)
        t = self.totals(fx, d)
        groups: dict[int, list[int]] = defaultdict(list)
        for u, root in d.selected.items():
            groups[root].append(u)

        out = [self._rule_form(n, p, d, here, matched, fx)]
        out.append(f'<h3 id=everyone>Everyone in the data</h3><p class=muted><small>Tick anyone else who\'s yours '
                   "and untick anyone who isn't. "
                   "When one person has two accounts, tick <b>same person</b> on each and tap Same person below."
                   f'</small></p><form id=filters method=get action="/p/{n}/roster" '
                   'class=filterbox><input type=hidden name=part value=pick>'
                   f'<input type=hidden name=sort value="{_e(sort)}">'
                   f'<input type=text name=q value="{_e(text)}" placeholder="Search a name or VAN user ID">'
                   "<div class=segs role=radiogroup aria-label=Show><span>Show</span>" + "".join(
                       f'<label class="{"on" if show == k else ""}"><input type=radio name=show value={k} '
                       f'{"checked" if show == k else ""}>{w}</label>'
                       for k, w in (("all", "All"), ("picked", "Picked"), ("not", "Not picked"),
                                    ("unreviewed", "Not reviewed")))
                   + "</div><noscript><button>Show</button></noscript></form>")
        uids = list(accounts)
        on = sum(1 for u in accounts if u in d.selected)
        out.append(f"<div class=bulk><span><b>{len(accounts)}</b> shown, <span id=oncount>{on}</span> picked.</span> "
                   + self._post(n, "select", "Pick all shown", op="add", uid=uids, back=here)
                   + self._post(n, "select", "Unpick all shown", op="remove", uid=uids, back=here, cls="btn2")
                   + "</div>")
        heads = "".join(f'<a class="{"on" if k == sort else ""}" href="{_e(self._with(here, sort=k))}">{w}</a>'
                        for k, w in SORTS.items())
        rows = []
        for u in accounts[:400]:
            x = fx.f(u)
            ls = Tally(fx.list_names(u)).most_common(2)
            lists = ", ".join(f"{k} ({v})" for k, v in ls) or ("made lists" if x.lists_made else "no lists")
            why = ""
            if u in fx.elsewhere:
                why = f'<span class="flag bad">{_e(fx.elsewhere[u])}</span>'
            elif u in matched and u in d.selected:
                why = "<span class=flag>your rule</span>"
            elif u in matched:
                why = "<span class=flag>unticked</span>"
            elif u in d.selected:
                why = "<span class=flag>added</span>"
            mates = [v for v in groups.get(d.selected.get(u), []) if v != u]
            joined = (f'<span class=flag>same person as {_e(", ".join(fx.name(v) for v in sorted(mates)))}</span>'
                      if mates else "")
            split = (f'<button class=btn2 form=split name=uid value={u}>Not the same</button>' if mates else "")
            rows.append(acct_row(
                f"a{u}", f'name=pick value={u} {"checked" if u in d.selected else ""}', fx.name(u), why + joined,
                f"VAN user {u}</small><br><small>{x.doors:,} doors"
                + (f", {_e(_day(x.first_day))} to {_e(_day(x.last_day))}" if x.first_day else "") + f"; lists: {_e(lists)}",
                f'<label class=joinbox><input type=checkbox name=join value={u} form=join> same person'
                f'</label>{split}<a class=more href="/p/{n}/account/{u}">details</a>'))
        out.append(f"<nav class=segs aria-label=Sort><span>Sort</span>{heads}</nav>")
        out.append(f'<form id=picks method=post action="/p/{n}/flow/select">{self.rv.hidden(op="set_shown", shown=uids[:400], back=here)}'
                   + ("".join(rows) or "<p class=muted>No accounts match.</p>")
                   + "<noscript><button>Save my ticks</button></noscript></form>")
        out.append(f'<form id=join method=post action="/p/{n}/flow/join">{self.rv.hidden(back=here)}'
                   "<noscript><button>Same person</button></noscript></form>"
                   f'<form id=split method=post action="/p/{n}/flow/split">{self.rv.hidden(back=here)}</form>')
        if len(accounts) > 400:
            out.append(f"<p class=muted>Showing 400 of {len(accounts)}; search to narrow.</p>")
        return self.frame(n, p, "pick", "".join(out), msg=(q.get("msg") or [None])[0], foot=self.counter_bar(n, t))

    def _strays(self, n: int, fx: Facts, here: str, only: list[int] | None = None) -> str:
        """The people to ask about. Either answer goes through the same preview, Confirm and undo as any decision."""
        rows, p = [], self.rv.programs[n]
        for u in fx.strays if only is None else only:
            x = fx.stray(u)

            def tap(action: str, label: str, cls: str, office: str | None = None) -> str:
                return (f'<form method=post action="/p/{n}/preview" class=inline>'
                        f'{self.rv.hidden(action=action, uid=u, office=office, reason=x["why"].rstrip("."), back=here)}'
                        f"<button class={cls}>{label}</button></form>")

            rows.append(stray_row(p, x, x["name"], tap("ours", "Yes, ours", "btn", x["probable_office"])
                                  + tap("not_ours", "Not ours", "btn2"), f' <a href="/p/{n}/account/{u}">details</a>'))
        return f"<div class=rvlist>{''.join(rows)}</div>"

    def to_review(self, n: int, p: Program, q: dict[str, list[str]]) -> str:
        """The people to ask about, alone on the Roster tab: what the chat's Review all opens."""
        fx = self.rv.facts(p)
        body = ('<div class=rvhead><p class=muted><small>They walk with your people, on an '
                "account that isn't on your record. A tap shows a preview; nothing is saved until you Confirm, and any "
                f'decision can be undone.</small></p><a class=btn2 data-keep href="/p/{n}/roster">Back to accounts</a></div>'
                + (self._strays(n, fx, f"/p/{n}/roster?part=review") if fx.strays else
                   "<p class=box>Nobody to ask about.</p>"))
        return self.rv.page(f"{plural(len(fx.strays), 'account')} to review", body, n, (q.get("msg") or [None])[0],
                            tab="roster")

    def _rule_form(self, n: int, p: Program, d: Draft, here: str, matched: set[int], fx: Facts) -> str:
        """The one rule: the Program prefix. The prefix found most in the account names is offered as a
        suggestion (nothing is picked until the person uses or types one, and nothing saved until Save)."""
        prefix = d.filters["prefix"]
        found = {x["prefix"]: x for x in rl.prefixes_found(self.store, p.committee_id, p.door_contact_types)}
        tip = rl.suggest(self.store, p.committee_id, p.door_contact_types, p.matching.our_tags)
        use = ""
        if tip and rl._core(tip) != rl._core(prefix):
            x = found.get(tip)
            what = f" ({plural(x['accounts'], 'account')}, {x['doors']:,} doors)" if x else ""
            use = (f'<p class=suggest><small>Suggested: <b>{_e(tip)}</b>{what}</small> <button class=btn2 '
                   f'name=prefix value="{_e(tip)}">Use {_e(tip)}</button></p>')
        doors = sum(fx.f(u).doors for u in matched)
        picks = (f"Your prefix picks <b>{len(matched)}</b> {'account' if len(matched) == 1 else 'accounts'}, "
                 f"<b>{doors:,}</b> doors." if prefix else "Type your program prefix to start.")
        return (f'<form id=rule method=post action="/p/{n}/flow/rule">{self.rv.hidden(back=here)}'
                '<label class=prefix><b>Program prefix</b><input type=text name=prefix autocomplete=off '
                f'autocapitalize=characters spellcheck=false value="{_e(prefix)}" '
                f'placeholder="{_e(tip or "NSF_")}"></label>'
                "<p class=muted><small>Every account whose name starts with it is picked; any case, with or without "
                f"the underscore.</small></p>{use}"
                f"<p class=box id=rulecount>{picks}</p><noscript><button>Update</button></noscript></form>")

    # -- 2. save -------------------------------------------------------------------

    def save(self, n: int, p: Program, q: dict[str, list[str]]) -> str:
        d = self.draft(p)
        fx = self.facts(p, d)
        t = self.totals(fx, d)
        groups: dict[int, list[int]] = defaultdict(list)
        for u, root in d.selected.items():
            groups[root].append(u)
        out = [f"<div class=box><p class=big>{plural(t['people'], 'person', 'people')}, {plural(t['accounts'], 'account')}, "
               f"{t['doors']:,} doors</p>"
               "<p class=muted><small>Doors so far, from every knock on these accounts.</small></p></div>"]
        if not groups:
            out.append(f'<p class=warn>Nothing picked yet. <a href="/p/{n}/roster?part=pick">Pick your canvassers</a>.</p>')
            return self.frame(n, p, "save", "".join(out))
        office_opts = lambda cur: "<option value=''>no office</option>" + "".join(  # noqa: E731
            f"<option {'selected' if o == cur else ''}>{_e(o)}</option>" for o in p.offices)
        role_opts = lambda cur: "".join(f"<option {'selected' if x == cur else ''}>{_e(x)}</option>"  # noqa: E731
                                        for x in ROLES)
        rows = []
        for root, uids in sorted(groups.items(), key=lambda kv: (-sum(fx.f(u).doors for u in kv[1]), kv[0])):
            office = d.offices.get(root, fx.office_guess(uids))
            role = d.roles.get(root) or fx.role_guess(uids)
            accts = ", ".join(f"{fx.name(u)}" for u in sorted(uids))
            rows.append(f"<div class=person><b>{_e(fx.person_name(fx.roster.people[-root]))}</b> <small>"
                        f"{sum(fx.f(u).doors for u in uids):,} doors; {plural(len(uids), 'account')}: {_e(accts)}</small><br>"
                        f"<select name=office_{root}>{office_opts(office)}</select> "
                        f"<select name=role_{root}>{role_opts(role)}</select></div>")
        rule = d.filters if rl.is_set(d.filters) else None
        rule_words = (f"Your rule: {_e(rl.describe(rule))}." if rule
                      else "No program prefix was typed, so there is nothing to keep.")
        radios = "".join(
            f'<label><input type=radio name=new_accounts value={v} {"checked" if d.new_accounts == v else ""}> {w}</label>'
            for v, w in (("count", "<b>Count them right away</b>, marked new so a mistake is easy to catch"),
                         ("hold", "<b>Hold them</b> until I confirm each one")))
        out.append(f'<form method=post action="/p/{n}/flow/settings">{self.rv.hidden(next="preview")}'
                   "<h3>Offices and roles</h3><p class=muted><small>Guessed from where each person's doors are, "
                   "or the lists they were sent; change any.</small></p>" + "".join(rows)
                   + "<h3>Accounts that show up later</h3>"
                   + f"<p><small>{rule_words}</small></p>"
                   + (f'<label><input type=checkbox name=rule value=1 {"checked" if d.rule_on else ""}> Keep picking '
                      f"accounts that show up later by this rule</label><div class=opts>{radios}</div>" if rule else "")
                   + '<h3>Everyone else</h3><label><input type=checkbox name=rest value=1 '
                   + ("checked" if d.rest_not_ours else "") + "> Mark the accounts I didn't pick as not mine (you can "
                   "change any later)</label>"
                   '<p><label>Reason <input type=text name=reason required value="our roster for the program"></label></p>'
                   "<button class=btn>Preview and save</button></form>")
        return self.frame(n, p, "save", "".join(out), msg=(q.get("msg") or [None])[0])

    def plan(self, p: Program) -> dict[str, Any]:
        d = self.draft(p)
        fx = self.facts(p, d)
        groups: dict[int, list[int]] = defaultdict(list)
        for u, root in d.selected.items():
            groups[root].append(u)
        offices = {root: d.offices.get(root, fx.office_guess(uids)) for root, uids in groups.items()}
        roles = {root: d.roles.get(root) or fx.role_guess(uids) for root, uids in groups.items()}
        rule = d.filters if d.rule_on and rl.is_set(d.filters) else None
        return r.plan_roster(self.store, p, dict(d.selected), offices=offices, roles=roles,
                             rest_not_ours=d.rest_not_ours, rule=rule, new_accounts=d.new_accounts)

    # -- results ----------------------------------------------------------------

    def results(self, n: int, p: Program, q: dict[str, list[str]]) -> str:
        """Doors out of target, who to ask about, then doors by day: every office's, or the picked office's."""
        picked = self.office(p, q)
        fx = self.rv.facts(p)
        body = self._results(n, p, fx, picked) if self.saved_anything(p) else (
            f'<p class=warn>No accounts yet, so nothing counts. <a href="{_e(at(n, "roster", picked))}">See the accounts</a>.</p>')
        return self.rv.page(f"{p.name}: results", body, n, (q.get("msg") or [None])[0], tab="results",
                            offices=self.offices(n, p, "results", picked, fx))

    def doors(self, p: Program) -> tuple[dict[str, Any], list[r.Attributed]]:
        """The first and last day in the data, and every door Results tells about, whichever office is picked: the ones
        that count, the ones out of target precinct, and the ones waiting on an answer."""
        def count() -> tuple[dict[str, Any], list[r.Attributed]]:
            span = self.store.one("SELECT min(canvass_date) AS a, max(canvass_date) AS b FROM contacts WHERE committee_id = ?",
                                  p.committee_id) or {}
            told = {pc.OUT_BUCKET, *WAITING}
            out = [a for a in r.Counter(self.store, self.rv.programs).classify(p.name, span["a"], span["b"])
                   if a.door and (a.counted or a.bucket in told)]
            for a in out:                   # kept for as long as the data stands, so only what Results reads
                a.row = {k: a.row[k] for k in ("canvassed_by", "canvass_date")}
            return span, out
        return self.rv.kept(("doors", p.name), count)

    def _results(self, n: int, p: Program, fx: Facts, picked: str | None) -> str:
        st = self.store
        span, attrs = self.doors(p)
        counted = [a for a in attrs if a.counted and (picked is None or a.office == picked)]
        offices = [picked] if picked else list(p.offices) + (["no office"] if any(not a.office for a in counted) else [])
        by: dict[str, Tally] = defaultdict(Tally)
        for a in counted:
            by[a.row["canvass_date"]][a.office or "no office"] += 1
        head = "".join(f"<th{wear(p, o)}>{_e(o)}</th>" for o in offices)
        trs = "".join(f"<tr><td>{_e(_day(day))}</td>" + "".join(f"<td>{by[day][o] or ''}</td>" for o in offices)
                      + ("" if picked else f"<td><b>{sum(by[day].values())}</b></td>") + "</tr>" for day in sorted(by))
        tot = Tally(a.office or "no office" for a in counted)
        where = pc.summary(st, p, attrs, picked, lambda x: f"{x['first_name'] or ''} {x['last_name'] or ''}".strip(), limit=None)
        warned = self._warnings(p, fx.roster, where)
        likely = self.likely(p, fx)
        flags = self._open_flags(n, fx, picked, [u for u in fx.strays if picked is None or likely[u] == picked])
        ro = fx.roster
        people = len({(a.person or {}).get("person_id") for a in counted})
        out = [f"<div class=box><p class=big>{len(counted):,} doors by {people} people</p><p class=muted><small>"
               f"{_e(_day(span['a']))} to {_e(_day(span['b']))}. Only the roster counts"
               + (f"; new accounts matching your rule ({_e(rl.describe(ro.rule, st))}) count too, marked new"
                  if ro.rule and ro.new_accounts == "count" else "")
               + ".</small></p></div>",
               f"<div class=scroll><table><tr><th>Day</th>{head}{'' if picked else '<th>All</th>'}</tr>{trs}<tr><td><b>All</b></td>"
               + "".join(f"<td><b>{tot[o]}</b></td>" for o in offices) + ("" if picked else f"<td><b>{len(counted)}</b></td>")
               + "</tr></table></div>"]
        if where:
            out.insert(1, self._where(n, where))
        apart: dict[str, list[r.Attributed]] = defaultdict(list)
        no_office: set[int] = set()
        for a in attrs:
            if a.bucket in WAITING:
                theirs = likely.get(a.row["canvassed_by"])
                if picked in (None, theirs):
                    apart[a.bucket].append(a)
                elif theirs is None:
                    no_office.add(a.row["canvassed_by"])
        left = ""
        if picked:
            left = (self.hidden(n, "results", len(no_office), "account not counted, with no likely office,",
                                "accounts not counted, with no likely office,")
                    + self.hidden(n, "results", sum(a.bucket == pc.OUT_BUCKET and a.account_office not in p.offices for a in attrs),
                                  "door out of target precinct, by someone with no office yet,",
                                  "doors out of target precinct, by people with no office yet,"))
        out.insert(0, warned + flags + left + ("<h3>Results</h3>" if warned or flags else ""))
        if apart:
            items = "".join(f"<li><b>{len(v):,}</b> doors by {plural(len({a.row['canvassed_by'] for a in v}), 'account')}: "
                            f"{_e(WAITING[k])}</li>" for k, v in apart.items())
            out.append(f"<h3>Not counted</h3><ul>{items}</ul>")
        elif not flags and not left:
            out.append("<p class=muted>Nothing is waiting on an answer.</p>")
        new = [u for u in ro.by_rule if ro.is_new(u)]
        if new and not picked:
            out.append(f"<p>{plural(len(new), 'new account')} matched your rule and count, marked new: "
                       + ", ".join(f'<a href="/p/{n}/account/{u}">{_e(r._label(st, u))}</a>' for u in sorted(new))
                       + ".</p>")
        out.append(f'<p><a class=btn2 href="{_e(at(n, "roster", picked))}">See the roster</a> '
                   f'<a class=btn2 href="/p/{n}/decisions">Decisions and undo</a></p>')
        return "".join(out)

    def _warnings(self, p: Program, ro: r.Roster, w: dict[str, Any] | None) -> str:
        """Doors out of target precinct, above everything: one warning a list a day, nothing to answer."""
        if not w or not w["warnings"]:
            return ""
        cards = "".join(warning_card(p, x, ro) for x in w["warnings"])
        return panel(f"Out of target precinct <small>{plural(w[pc.OUT_BUCKET]['doors'], 'door')}</small>",
                     f"<div class=rvlist>{cards}</div>")

    def _open_flags(self, n: int, fx: Facts, picked: str | None, ask: list[int]) -> str:
        """The people who walk with us on an account that isn't on the record: what a person has to answer."""
        return panel(f"Needs your answer <small>{len(ask)}</small>", "<h4>Walking with your people, not on your record</h4>"
                     + self._strays(n, fx, at(n, "results", picked), ask)) if ask else ""

    def _where(self, n: int, w: dict[str, Any]) -> str:
        """Which office a door counts for, and the doors it can't place."""
        off = w[pc.OUT_BUCKET]
        lines = []
        if off["doors"]:
            who = ", ".join(f"{_e(x['person'])} {x['doors']}" for x in off["by"])
            lines.append(f"<b>{off['doors']:,}</b> out of target precinct, not counted: {who}")
        if w["unplaced"]:
            lines.append(f"<b>{w['unplaced']:,}</b> with no precinct in VAN, so not placed. They count for the account's office")
        if k := w.get(pc.NOT_LOOKED_UP):
            lines.append(f"<b>{k:,}</b> whose precinct hasn't been looked up yet. They count for the account's office for now, "
                         "and a later pull may change that")
        return ("<h3>By day</h3><p class=muted><small>A door counts for the office whose precinct it's in.</small></p>"
                + (f"<ul>{''.join(f'<li>{x}</li>' for x in lines)}</ul>" if lines else ""))

    # -- posts ---------------------------------------------------------------------

    def post(self, n: int, p: Program, what: str, f: dict[str, list[str]]) -> tuple[str | None, str]:
        """Returns (redirect, json body). Draft changes only; nothing is written to the database."""
        d = self.draft(p)
        one = lambda k: (f.get(k) or [""])[0]  # noqa: E731
        uids = [int(u) for u in f.get("uid", []) if whole(u) is not None]
        msg = None
        if what == "select":
            op = one("op")
            if op == "add":
                for u in uids:
                    self._pick(d, u)
            elif op == "remove":
                for u in uids:
                    self._drop(d, u)
                    d.unticked.add(u)
                    d.ticked.discard(u)
            elif op == "set_shown":
                shown = {int(u) for u in f.get("shown", []) if whole(u) is not None}
                ticked = {int(u) for u in f.get("pick", []) if whole(u) is not None}
                for u in shown - ticked:
                    if u in d.selected:
                        self._drop(d, u)
                        d.unticked.add(u)
                        d.ticked.discard(u)
                for u in ticked - set(d.selected):
                    self._pick(d, u)
        elif what == "join":
            join = sorted({int(u) for u in f.get("join", []) if whole(u) is not None})
            if len(join) < 2:
                raise ValueError("Tick same person on two or more accounts to join them.")
            for u in join:
                self._pick(d, u)
            roots = {d.selected[u] for u in join}
            root = min(roots)
            for v, rt in list(d.selected.items()):
                if rt in roots:
                    d.selected[v] = root
            msg = f"Joined {len(join)} accounts as one person. Not the same splits one off again."
        elif what == "split":
            for u in uids:
                if u in d.selected:
                    self._drop(d, u)
                    d.selected[u] = u
        elif what == "rule":
            d.filters = rl.from_form(f)
            self.apply_rule(p, d)
        elif what == "settings":
            if one("next") == "preview":
                d.rule_on = one("rule") == "1"
                d.rest_not_ours = one("rest") == "1"
                if one("new_accounts") in rl.NEW_ACCOUNTS:
                    d.new_accounts = one("new_accounts")
                for k, v in f.items():
                    if k.startswith("office_") and whole(k[7:]) is not None:
                        d.offices[int(k[7:])] = v[0] or None
                    if k.startswith("role_") and whole(k[5:]) is not None and v[0] in ROLES:
                        d.roles[int(k[5:])] = v[0]
                return None, ""
        if f.get("_json"):
            return None, json.dumps(self.totals(self.facts(p, d), d))
        back = self.rv.back(n, f)
        return (f"{back}{'&' if '?' in back else '?'}msg={quote(msg)}" if msg else back), ""

    @staticmethod
    def _pick(d: Draft, u: int) -> None:
        d.selected.setdefault(u, u)
        d.ticked.add(u)
        d.unticked.discard(u)

    @staticmethod
    def _drop(d: Draft, u: int) -> None:
        root = d.selected.pop(u, None)
        if root == u:  # the person's standing account left: the next one stands for the rest
            rest = sorted(v for v, rt in d.selected.items() if rt == u)
            for v in rest:
                d.selected[v] = rest[0]

    def _post(self, n: int, what: str, label: str, *, cls: str = "btn", **fields: Any) -> str:
        return (f'<form method=post action="/p/{n}/flow/{what}" class=inline>{self.rv.hidden(**fields)}'
                f"<button class={cls}>{_e(label)}</button></form>")

    @staticmethod
    def _with(url: str, **kw: str) -> str:
        from urllib.parse import parse_qsl, urlparse

        u = urlparse(url)
        q = [(k, v) for k, v in parse_qsl(u.query) if k not in kw] + list(kw.items())
        return u.path + "?" + urlencode(q)
