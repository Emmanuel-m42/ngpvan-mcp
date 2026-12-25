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

**Precincts** shows the tracker: which precincts are each office's, and how
many of the program's doors were in each.

Results is its own tab; doors out of target precinct are warned about at its
top (`precincts.py`). The picks are a draft held by the page until saved;
nothing is ever written to VAN.
"""

from __future__ import annotations

import json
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
from .names import plural
from .privacy import display_name
from .programs import Program
from .store import ROLES

if TYPE_CHECKING:
    from .review import Review

PARTS = {"pick": "Pick", "save": "Save"}
ROLE_WORDS = {"canvasser": "Canvasser", "organizer": "Organizer", "data_entry": "Data entry"}
SORTS = {"doors": "Doors", "name": "Name", "first": "First day", "last": "Last day"}


def _e(v: Any) -> str:
    import html

    return html.escape("" if v is None else str(v))


OUT = " \u2197\ufe0e"          # an arrow for a link that opens elsewhere, never drawn as an emoji


def page_link(url: str, words: str) -> str:
    """A link to an office's account page, in a new tab."""
    return f'<a class=pg target=_blank rel=noopener href="{_e(url)}">{_e(words)}{OUT}</a>'


def _day(d: str | None) -> str:
    if not d:
        return ""
    x = date.fromisoformat(d)
    return f"{x:%b} {x.day}"


def stray_row(x: dict[str, Any], name: str, buttons: str, link: str = "") -> str:
    """Someone to ask about, on the Roster tab and in the chat: what was seen first, then the question. The office is
    only ever probable, and says from what."""
    last = f", last {_day(x['last_day'])}" if x.get("last_day") else ""
    mates = f": {', '.join(x['walks_with'])}" if x.get("walks_with") else ""
    where = f"<br>{_e((x['office_in_words'] + mates).rstrip('.'))}." if x.get("office_in_words") else (
        f"<br>Walks with{_e(mates.rstrip('.'))}." if mates else "")
    return (f'<div class="rvrow stray" data-k=r{x["van_user_id"]}><div class=rvwho><b>{_e(name)}</b><span>{_e(x["why"])}'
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


def warning_card(w: dict[str, Any], tracker: str) -> str:
    """Doors out of target precinct on one list one day, on the Results tab and in the chat: what was seen and what to
    do. Nothing to tap but the tracker's own page; `tracker` is its address."""
    what = pc.warning_words(w)
    do = _e(pc.what_to_do(w["precincts"])).replace("the tracker", f'the <a data-tab=roster href="{_e(tracker)}">tracker</a>', 1)
    return f'<div class="rvrow outof"><div class=rvwho><span>{_e(what)}</span><small>{do}</small></div></div>'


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


class Flow:
    def __init__(self, rv: Review) -> None:
        self.rv = rv
        self.drafts: dict[str, Draft] = {}

    @property
    def store(self):
        return self.rv.store

    # -- the draft ---------------------------------------------------------------

    def draft(self, p: Program) -> Draft:
        """The draft, started from what's saved: the saved rule, and the saved accounts, with what the person
        added or left out by hand kept apart from what the rule picks."""
        if p.name not in self.drafts:
            ro = r.Roster(self.store, p.name)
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
        return self.drafts[p.name]

    def matched(self, p: Program, d: Draft) -> set[int]:
        """What the rule picks, leaving out accounts on another program's roster."""
        if not rl.is_set(d.filters):
            return set()
        elsewhere = r.Roster(self.store, p.name).elsewhere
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

    # -- what each account shows -------------------------------------------------

    def teams(self, p: Program) -> dict[int, list[int]]:
        out: dict[int, list[int]] = defaultdict(list)
        for row in self.store.rows("SELECT canvassed_by AS u, team_id AS t, count(*) AS n FROM contacts WHERE "
                                   "committee_id = ? AND team_id IS NOT NULL AND deleted = 0 GROUP BY 1, 2 "
                                   "ORDER BY n DESC", p.committee_id):
            out[row["u"]].append(row["t"])
        return out

    # -- the frame ---------------------------------------------------------------

    def frame(self, n: int, p: Program, step: str, body: str, *, msg: str | None = None, foot: str = "") -> str:
        """The Roster tab's import, with its two parts (pick, save), or the Results tab."""
        if step not in PARTS:
            return self.rv.page(f"{p.name}: results", body, n, msg, tab="results")
        keys = list(PARTS)
        seg = "".join(f'<a class="{"on" if k == step else ""}" href="/p/{n}/roster?part={k}">{i + 1}. {_e(w)}</a>'
                      for i, (k, w) in enumerate(PARTS.items()))
        idx = keys.index(step)
        links = f'<small><a href="/p/{n}?status=all">All accounts</a></small>'
        ro = r.Roster(self.store, p.name)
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
        """The Roster tab's pages."""
        parts = (("accounts", f"/p/{n}/roster", "Accounts"), ("import", f"/p/{n}/roster?part=pick", "Import"),
                 ("precincts", f"/p/{n}/roster?part=precincts", "Precincts"),
                 ("decisions", f"/p/{n}/decisions", "Decisions"))
        return '<nav class="segs sub" aria-label="Roster pages">' + "".join(
            f'<a class="{"on" if k == on else ""}" href="{u}">{w}</a>' for k, u, w in parts) + "</nav>"

    # -- accounts --------------------------------------------------------------------

    def accounts(self, n: int, p: Program, q: dict[str, list[str]]) -> str:
        """Each office's account page, who to ask about, and everyone on the roster by office."""
        fx = self.rv.facts(p)
        ro = fx.roster
        out = [self.subnav(n, "accounts"), self._account_pages(p), self._find(n, p, fx, q)]
        if fx.strays:
            out.append(f"<h3>Walking with your people</h3><p class=muted><small>Their accounts were made somewhere else. They "
                       f"count only if you say so.</small></p>{self._strays(n, fx, f'/p/{n}/roster')}")
        how = how_added(self.store, ro)
        people = [x for x in ro.people.values() if ro.accounts_of.get(x["person_id"])]
        if not people:
            out.append(f'<p class=box>No accounts on the record yet, so nothing counts. If yours already exist, <a href="/p/{n}/'
                       'roster?part=pick">import them</a>.</p>')
        for office in [*p.offices, None]:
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
                        label = f"<span class=\"flag made\">Made on {_e(m['office'])}'s page</span>"
                    said = f"by {m['made_by']}, {_day(m['made_on'])}" if m else how.get(u, "added by hand")
                    lines.append(f'<a href="/p/{n}/account/{u}">{_e(m["van_name"] if m else fx.name(u))}</a>, {_e(said)}')
                doors, off = sum(fx.f(u).doors for u in uids), sum(fx.f(u).out_of_target for u in uids)
                role = "" if x["role"] == "canvasser" else f"<span class=flag>{ROLE_WORDS[x['role']]}</span>"
                said = ("" if x["role"] != "canvasser" else f"{doors:,} doors" if doors else "no doors yet")
                rows.append(f'<div class=rvrow><div class=rvwho><b>{_e(fx.person_name(x))}</b> {label}{role}'
                            f'<small>{"<br>".join(lines)}</small></div><small class=num>'
                            f'{said}{f"<br>{off:,} out of target" if off and said else ""}</small></div>')
            out.append(f"<h3 class=off>{_e(office or 'No office yet')} <small>{len(mine)}</small></h3>"
                       f"<div class=rvlist>{''.join(rows)}</div>")
        return self.rv.page("Accounts", "".join(out), n, (q.get("msg") or [None])[0], tab="roster", titled=False)

    def _account_pages(self, p: Program) -> str:
        """How an account gets here: made on its office's page, on the roster, counted. Then each office's page, with
        what the record has for it. This tool makes none."""
        steps = "".join(f"<li><b>{i}. {a}</b>{b}</li>" for i, (a, b) in enumerate((
            ("Made", "An organizer types a name on their office's account page."),
            ("On the roster", "The new account shows up here with its office."),
            ("Counted", "Its doors in your target precincts count, for the office that has the precinct." if p.precincts else
             "Every door it knocks counts for that office.")), 1))
        rows = []
        for office in p.offices:
            mine = [a for a in self.store.accounts(p.name) if a["office"] == office]
            said = f"{plural(len(mine), 'account')}, last made {_day(mine[-1]['made_on'])}" if mine else "No accounts yet"
            url = p.account_pages.get(office)
            rows.append(f"<div class=rvrow><div class=rvwho><b>{_e(office)}</b><small>{said}</small></div>"
                        + (page_link(url, f"Open {office}'s account page") if url else "") + "</div>")
        demo = next(iter(p.account_pages.values()), None) if self.store.demo_today else None
        see = (f'<div class=see><a target=_blank rel=noopener href="{_e(demo)}"><img src="/static/accounts.webp" width=1116 '
               'height=748 alt="The demo account maker: type each new canvasser\'s name, press the button, then hand out '
               'their login and password"></a><div>'
               + page_link(demo, "Click here to see a demo of a tool that creates canvasser accounts automatically")
               + "<small>It has its own made up program, so an account you make there won't show up here.</small></div></div>"
               if demo else "")
        return (f"<div class=\"box how\"><h3>Canvasser accounts are made on each office's page</h3><ol class=flow>{steps}</ol>"
                f"{''.join(rows)}{see}</div>")

    def _find(self, n: int, p: Program, fx: Facts, q: dict[str, list[str]]) -> str:
        """The by hand way in: search every account in the committee's data, tick who's ours, pick the office. Ticks
        stay while the search changes; Preview and Confirm are the ones every decision has."""
        text = ((q.get("q") or [""])[0]).strip()
        ro = fx.roster
        everyone = sorted(fx.seen | set(ro.rows))
        picked = [int(u) for u in dict.fromkeys(q.get("pick", [])) if u.isdigit() and int(u) in everyone
                  and ro.person(int(u)) is None]
        found = search(fx, everyone, text) if text else []
        found = sorted((u for u in found if u not in picked), key=lambda u: (-fx.f(u).doors, u))
        rows = []
        for u in [*picked, *found[:40]]:
            x, person = fx.f(u), ro.person(u)
            theirs = fx.elsewhere.get(u) if ro.status(u) is None else None
            if person:
                stand, cls = f"On your roster, {person['office'] or 'no office yet'}", "made"
            elif theirs:
                stand, cls = f"On {theirs}'s roster", "bad"
            else:
                stand, cls = {"not_ours": "Marked not ours", "maybe": "Marked maybe"}.get(ro.status(u) or "", "Not decided"), "none"
            box = "disabled" if person else f'name=uid value={u} form=adds {"checked" if u in picked else ""}'
            rows.append(acct_row(f"f{u}", box, fx.name(u), f'<span class="flag {cls}">{_e(stand)}</span>',
                                 f"VAN user {u}, {plural(x.doors, 'door')}"
                                 + (f", last {_e(_day(x.last_day))}" if x.last_day else ""),
                                 f'<a class=more href="/p/{n}/account/{u}">details</a>'))
        more = (f"<p class=muted><small>Showing 40 of {len(found)}. Type more to narrow it.</small></p>"
                if len(found) > 40 else "")
        if text and not found:
            pages = " ".join(page_link(u, o) for o, u in p.account_pages.items())
            more = (f"<p class=none>No {'other ' if picked else ''}account matches \u201c{_e(text)}\u201d. If they don't have one "
                    f"yet, it's made on their office's account page.</p>" + (f"<p class=pages>{pages}</p>" if pages else ""))
        opts = "<option value=''>Pick an office</option>" + "".join(f"<option>{_e(o)}</option>" for o in p.offices)
        add = (f'<form id=adds method=post action="/p/{n}/preview">'
               f'{self.rv.hidden(action="ours", reason="found by hand in the search", back=f"/p/{n}/roster")}'
               f"<label><b>Add to</b> <select name=office required aria-label=Office>{opts}</select></label>"
               "<input type=text name=note placeholder=\"Why? (optional)\" autocomplete=off><button class=btn>Preview</button></form>"
               if any("name=uid" in r for r in rows) else "")
        return ("<h3 id=find>Can't find someone?</h3><p class=muted><small>Their account may have been made somewhere else. Find them "
                "here and add them to an office. Once they're on, doors out of target precinct "
                f'are shown on <a data-tab=results href="/p/{n}/results">Results</a>.</small></p>'
                f'<form id=filters method=get action="/p/{n}/roster" class=filterbox><input type=text name=q value="{_e(text)}" '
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
        teams = self.teams(p)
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
            tm = ", ".join(f"team {t}" for t in teams.get(u, [])[:2])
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
                f"VAN user {u}" + (f", {_e(tm)}" if tm else "") + f"</small><br><small>{x.doors:,} doors"
                + (f", {_e(_day(x.first_day))} to {_e(_day(x.last_day))}" if x.first_day else "") + f"; lists: {_e(lists)}",
                f'<label class=joinbox><input type=checkbox name=join value={u} form=join> same person'
                f'</label>{split}<a class=more href="/p/{n}/account/{u}">details</a>'))
        out.append(f"<nav class=segs aria-label=Sort><span>Sort</span>{heads}</nav>")
        out.append(f'<form id=picks method=post action="/p/{n}/flow/select">{self.rv.hidden(op="set_shown", shown=uids, back=here)}'
                   + ("".join(rows) or "<p class=muted>No accounts match.</p>")
                   + "<noscript><button>Save my ticks</button></noscript></form>")
        out.append(f'<form id=join method=post action="/p/{n}/flow/join">{self.rv.hidden(back=here)}'
                   "<noscript><button>Same person</button></noscript></form>"
                   f'<form id=split method=post action="/p/{n}/flow/split">{self.rv.hidden(back=here)}</form>')
        if len(accounts) > 400:
            out.append(f"<p class=muted>Showing 400 of {len(accounts)}; search to narrow.</p>")
        return self.frame(n, p, "pick", "".join(out), msg=(q.get("msg") or [None])[0], foot=self.counter_bar(n, t))

    def precincts(self, n: int, p: Program, q: dict[str, list[str]]) -> str:
        """The tracker, with the program's doors in each precinct, and the doors that are in none of them."""
        if not p.precincts:
            body = ("<p class=box>No precinct tracker. List each office's precincts under <code>[programs.precincts]</code> "
                    "in the settings file, and each door counts for the office whose precinct it's in.</p>")
            return self.rv.page("Precincts", self.subnav(n, "precincts") + body, n, tab="roster")
        span = self.store.one("SELECT min(canvass_date) AS a, max(canvass_date) AS b FROM contacts")
        attrs = [a for a in r.Counter(self.store, self.rv.programs).classify(p.name, span["a"] or "", span["b"] or "")
                 if a.counted or a.bucket == pc.OUT_BUCKET]
        by: Tally = Tally(a.precinct for a in attrs)
        out = [self.subnav(n, "precincts"), "<p class=muted><small>Which precincts are each office's, from the settings "
               "file, and the doors your roster has knocked in each. A door counts for the office whose precinct it's in, "
               "whoever knocked it.</small></p>"]
        for office in p.offices:
            ps = p.precincts.get(office, ())
            rows = "".join(f"<span class=pct><b>{_e(x)}</b><small>{by[x]:,}</small></span>" for x in ps)
            out.append(f"<h4>{_e(office)} <small>{plural(len(ps), 'precinct')}, {sum(by[x] for x in ps):,} doors</small></h4>"
                       f"<div class=pcts>{rows or '<small>None listed.</small>'}</div>")
        off = Tally((a.precinct, a.person["first_name"], a.person["last_name"]) for a in attrs
                    if a.bucket == pc.OUT_BUCKET)
        if off:
            rows = "".join(f"<li>Precinct <b>{_e(x)}</b>: {plural(k, 'door')} by {_e(f)} {_e(la)}</li>"
                           for (x, f, la), k in sorted(off.items()))
            out.append(f"<h4 id=out>Out of target precinct <small>{plural(sum(off.values()), 'door')}</small></h4><p class=muted><small>"
                       "On no office's list, so they don't count. Add a precinct to an office's list in the settings file and its "
                       f"doors count, past ones included.</small></p><ul>{rows}</ul>")
        if by[None]:
            out.append(f"<h4>Not placed <small>{plural(by[None], 'door')}</small></h4><p class=muted><small>VAN has no "
                       "precinct for these voters, or it hasn't been looked up yet. They count for the "
                       "account's office, and nothing is guessed.</small></p>")
        return self.rv.page("Precincts", "".join(out), n, (q.get("msg") or [None])[0], tab="roster")

    def _strays(self, n: int, fx: Facts, here: str) -> str:
        """The people to ask about. Either answer goes through the same preview, Confirm and undo as any decision."""
        rows = []
        for u in fx.strays:
            x = fx.stray(u)

            def tap(action: str, label: str, cls: str, office: str | None = None) -> str:
                return (f'<form method=post action="/p/{n}/preview" class=inline>'
                        f'{self.rv.hidden(action=action, uid=u, office=office, reason=x["why"].rstrip("."), back=here)}'
                        f"<button class={cls}>{label}</button></form>")

            rows.append(stray_row(x, x["name"], tap("ours", "Yes, ours", "btn", x["probable_office"])
                                  + tap("not_ours", "Not ours", "btn2"), f' <a href="/p/{n}/account/{u}">details</a>'))
        return f"<div class=rvlist>{''.join(rows)}</div>"

    def to_review(self, n: int, p: Program, q: dict[str, list[str]]) -> str:
        """The people to ask about, alone on the Roster tab: what the chat's Review all opens."""
        fx = self.rv.facts(p)
        body = (self.subnav(n, "accounts") + '<div class=rvhead><p class=muted><small>They walk with your people, on an '
                "account that isn't on your record. A tap shows a preview; nothing is saved until you Confirm, and any "
                f'decision can be undone.</small></p><a class=btn2 href="/p/{n}/roster">Back to accounts</a></div>'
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
        msg = (q.get("msg") or [None])[0]
        if not self.saved_anything(p):
            body = (f'<p class=warn>No accounts yet, so nothing counts. <a href="/p/{n}/roster">See the accounts</a>.'
                    "</p>")
            return self.frame(n, p, "results", body, msg=msg)
        st = self.store
        span = st.one("SELECT min(canvass_date) AS a, max(canvass_date) AS b FROM contacts WHERE committee_id = ?",
                      p.committee_id)
        attrs = r.Counter(st, self.rv.programs).classify(p.name, span["a"], span["b"])
        counted = [a for a in attrs if a.counted and a.door]
        offices = list(p.offices) + (["no office"] if any(not a.office for a in counted) else [])
        by: dict[str, Tally] = defaultdict(Tally)
        for a in counted:
            by[a.row["canvass_date"]][a.office or "no office"] += 1
        head = "".join(f"<th>{_e(o)}</th>" for o in offices)
        trs = "".join(f"<tr><td>{_e(_day(day))}</td>" + "".join(f"<td>{by[day][o] or ''}</td>" for o in offices)
                      + f"<td><b>{sum(by[day].values())}</b></td></tr>" for day in sorted(by))
        tot = Tally(a.office or "no office" for a in counted)
        where = pc.summary(st, p, attrs, None, lambda x: f"{x['first_name'] or ''} {x['last_name'] or ''}".strip(), limit=None)
        warned = self._warnings(n, where)
        flags, asked = self._open_flags(n, p)
        ro = r.Roster(st, p.name)
        people = len({(a.person or {}).get("person_id") for a in counted})
        out = [f"<div class=box><p class=big>{len(counted):,} doors by {people} people</p><p class=muted><small>"
               f"{_e(_day(span['a']))} to {_e(_day(span['b']))}. Only the roster counts"
               + (f"; new accounts matching your rule ({_e(rl.describe(ro.rule, st))}) count too, marked new"
                  if ro.rule and ro.new_accounts == "count" else "")
               + ".</small></p></div>",
               f"<div class=scroll><table><tr><th>Day</th>{head}<th>All</th></tr>{trs}<tr><td><b>All</b></td>"
               + "".join(f"<td><b>{tot[o]}</b></td>" for o in offices) + f"<td><b>{len(counted)}</b></td></tr>"
               "</table></div>"]
        if where:
            out.insert(1, self._where(n, where))
        out.insert(0, warned + flags + ("<h3>Results</h3>" if warned or flags else ""))
        apart: dict[str, list[r.Attributed]] = defaultdict(list)
        for a in attrs:
            if a.door and a.bucket in ("unreviewed", "held_new", "contested", "maybe"):
                apart[a.bucket].append(a)
        words = {"unreviewed": "walks with your people, not reviewed yet", "held_new": "new, matched your rule, waiting for you",
                 "contested": "another program's rule matches too", "maybe": "marked maybe"}
        if apart:
            items = "".join(f"<li><b>{len(v):,}</b> doors by {plural(len({a.row['canvassed_by'] for a in v}), 'account')}: "
                            f"{_e(words[k])}</li>" for k, v in apart.items())
            out.append(f"<h3>Not counted</h3><ul>{items}</ul>")
        elif not asked:
            out.append("<p class=muted>Nothing is waiting on an answer.</p>")
        new = [u for u in ro.by_rule if ro.is_new(u)]
        if new:
            out.append(f"<p>{plural(len(new), 'new account')} matched your rule and count, marked new: "
                       + ", ".join(f'<a href="/p/{n}/account/{u}">{_e(r._label(st, u))}</a>' for u in sorted(new))
                       + ".</p>")
        out.append(f'<p><a class=btn2 href="/p/{n}/roster">See the roster</a> '
                   f'<a class=btn2 href="/p/{n}/decisions">Decisions and undo</a></p>')
        return self.frame(n, p, "results", "".join(out), msg=msg)

    def _warnings(self, n: int, w: dict[str, Any] | None) -> str:
        """Doors out of target precinct, above everything: one warning a list a day, nothing to answer."""
        if not w or not w["warnings"]:
            return ""
        cards = "".join(warning_card(x, f"/p/{n}/roster?part=precincts") for x in w["warnings"])
        return (f"<h3 class=off>Out of target precinct <small>{plural(w[pc.OUT_BUCKET]['doors'], 'door')}</small></h3>"
                f"<div class=rvlist>{cards}</div>")

    def _open_flags(self, n: int, p: Program) -> tuple[str, int]:
        """The people who walk with us on an account that isn't on the record: what a person has to answer."""
        fx = self.rv.facts(p)
        many = len(fx.strays)
        if not many:
            return "", 0
        return (f"<h3 class=off>Needs your answer <small>{many}</small></h3><h4>Walking with your people, not on your record</h4>"
                + self._strays(n, fx, f"/p/{n}/results")), many

    def _where(self, n: int, w: dict[str, Any]) -> str:
        """Which office a door counts for, and the doors it can't place."""
        off = w[pc.OUT_BUCKET]
        lines = []
        if off["doors"]:
            who = ", ".join(f"{_e(x['person'])} {x['doors']}" for x in off["by"])
            lines.append(f"<b>{off['doors']:,}</b> out of target precinct, not counted: {who}")
        if w["unplaced"]:
            lines.append(f"<b>{w['unplaced']:,}</b> with no precinct in VAN, so not placed. They count for the account's office")
        return ("<h3>By day</h3><p class=muted><small>A door counts for the office whose precinct it's in. "
                f'<a data-tab=roster href="/p/{n}/roster?part=precincts">See the precincts</a></small></p>'
                + (f"<ul>{''.join(f'<li>{x}</li>' for x in lines)}</ul>" if lines else ""))

    # -- posts ---------------------------------------------------------------------

    def post(self, n: int, p: Program, what: str, f: dict[str, list[str]]) -> tuple[str | None, str]:
        """Returns (redirect, json body). Draft changes only; nothing is written to the database."""
        d = self.draft(p)
        one = lambda k: (f.get(k) or [""])[0]  # noqa: E731
        uids = [int(u) for u in f.get("uid", []) if u.isdigit()]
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
                shown = {int(u) for u in f.get("shown", []) if u.isdigit()}
                ticked = {int(u) for u in f.get("pick", []) if u.isdigit()}
                for u in shown - ticked:
                    if u in d.selected:
                        self._drop(d, u)
                        d.unticked.add(u)
                        d.ticked.discard(u)
                for u in ticked - set(d.selected):
                    self._pick(d, u)
        elif what == "join":
            join = sorted({int(u) for u in f.get("join", []) if u.isdigit()})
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
                    if k.startswith("office_") and k[7:].isdigit():
                        d.offices[int(k[7:])] = v[0] or None
                    if k.startswith("role_") and k[5:].isdigit() and v[0] in ROLES:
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
