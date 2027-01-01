"""The name setting covers every string a model reads: tool results, previews, refusals and the chat's own messages.

The names come from the demo data itself, whatever it holds, so a new field or a new person can't slip past a list
somebody typed here.
"""

from __future__ import annotations

import json
import re

import anyio
import pytest
from mcp import Client

from ngpvan_mcp import roster as r
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_programs, demo_store_path
from ngpvan_mcp.review import Review
from ngpvan_mcp.server import build_server
from ngpvan_mcp.store import Store

DAYS = {"start_date": "2026-10-01", "end_date": "2026-10-16", "program": rb.NS}
WRITE = "record_roster_decision"
REVIEWER = "Priya Lindqvist"


def _decide(store, action, uids=None, **kw):
    p = next(p for p in demo_programs() if p.name == rb.NS)
    return r.apply_decision(store, r.plan_decision(store, p, action, uids, **kw), "seen on the doors", REVIEWER, via="test")


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}", text.lower()))


def _hidden(store: Store, policy: str) -> set[str]:
    """The words of real names the policy keeps back: last names, and first names too when it shows none."""
    first, last = set(), set()          # "Lee" can be both, and a first name shows under "initial"
    for t, f, la in (("van_users", "first_name", "last_name"), ("people", "first_name", "last_name")):
        for x in store.rows(f"SELECT {f} AS f, {la} AS l FROM {t}"):
            first |= _words(re.sub(r"^\w{2,4}_", "", x["f"] or ""))
            last |= _words(x["l"] or "")
    for sql in ("SELECT van_name AS n FROM accounts", "SELECT DISTINCT reviewer AS n FROM decisions"):
        for x in store.rows(sql):
            a, *b = re.sub(r"^\w{2,4}_", "", x["n"]).split()
            if b and b[-1][:1].isupper():
                first |= _words(a)
                last |= _words(" ".join(b))
    # words that are also an office, a program, a list or a name everyone sees: the data says which
    open_ = _words(" ".join([*(x["name"] or "" for x in store.rows("SELECT name FROM minivan_exports")),
                             *(f"{p.name} {' '.join(p.offices)}" for p in demo_programs())]))
    return (last - first if policy == "initial" else first | last) - open_ - ORDINARY


# Account names that are also words the tools say of anything, such as "Canvass Lead"
ORDINARY = {"canvass", "canvasser", "canvassers", "lead", "field", "office", "team", "data", "staff", "phone", "bank", "vote",
            "will", "may", "van", "lakeline", "list", "door", "doors", "day", "the", "north", "admin", "import", "organizer", "user"}


def _calls(store: Store) -> dict[str, list[dict]]:
    """Arguments for every tool, wide enough to reach every person and account."""
    uids = [x["u"] for x in store.rows("SELECT van_user_id AS u FROM van_users ORDER BY 1")]
    walked = [x["u"] for x in store.rows("SELECT DISTINCT canvassed_by AS u FROM contacts WHERE committee_id = ?",
                                         rb.COMMITTEE_ID)]
    ours = [x["u"] for x in store.rows("SELECT van_user_id AS u FROM roster WHERE program = ? AND status = 'ours'", rb.NS)]
    done = [x["d"] for x in store.rows("SELECT decision_id AS d FROM decisions WHERE program = ?", rb.NS)]
    say = {"program": rb.NS, "reason": "seen on the doors", "reviewer": REVIEWER}
    some = [48801, 48802, 60105, *ours[:3], *walked[::9]]
    writes = [say | {"action": a, "van_user_ids": [u]} | more for u in some
              for a, more in (("ours", {"office": "Eastside"}), ("not_ours", {}), ("maybe", {}), ("unmerge", {}),
                              ("dates", {"effective_from": "2026-10-02"}), ("merge", {"into_van_user_id": min(ours)}))]
    writes += [say | {"action": "undo", "decision_id": d} for d in done] + [say | {"action": "rule", "prefix": "NSF_"}]
    return {
        "data_status": [{}],
        "program_results": [DAYS | {"group_by": g} for g in ("none", "office", "person", "day")]
        + [DAYS | {"office": "Harbor"}] + [DAYS | {"person": str(u)} for u in walked[::4]] + [DAYS | {"person": "a"}],
        "goal_progress": [DAYS],
        "canvasser_pace": [DAYS],
        "survey_results": [DAYS] + [DAYS | {"question": "Mayor support", "group_by": g} for g in ("office", "week", "person", "precinct")],
        "activist_codes_applied": [DAYS | {"group_by": g} for g in ("none", "person", "precinct")],
        "conversations_without_answers": [DAYS],
        "compare_canvassers": [DAYS, DAYS | {"question": "Yard sign"}],
        "roster": [{"program": rb.NS}, {"program": rb.LL}],
        "find_accounts": [{"program": rb.NS, "not_on_roster": True, "limit": 40}] + [{"program": rb.NS, "name": str(u)} for u in uids[::6]],
        "accounts_to_review": [{"program": rb.NS, "limit": 10}],
        "account_card": [{"program": rb.NS, "van_user_id": u} for u in {*some, *ours[::3]}],
        WRITE: writes,
    }


@pytest.fixture(params=["initial", "standard", "curated"])
def busy(request):
    """A demo state with decisions of every kind on it, so undo and the history have something to say."""
    store = Store(demo_store_path(request.param))
    if request.param == "standard":
        _decide(store, "ours", [48802], office="Eastside")
        _decide(store, "not_ours", [48801])
        _decide(store, "merge", [48801], into_van_user_id=48802)
    yield store
    store.close()


@pytest.mark.parametrize("policy", ["initial", "none"])
def test_no_tool_says_more_of_a_name_than_the_setting(busy, policy):
    srv = build_server(Config(audit_log=None, names=policy, writes={WRITE: True}), busy, demo_programs(), AuditLog(None))
    calls, hidden = _calls(busy), _hidden(busy, policy)
    assert len(hidden) > 20

    async def run() -> dict[str, str]:
        said: dict[str, str] = {}
        async with Client(srv) as c:
            assert {x.name for x in (await c.list_tools()).tools} == set(calls), "a new tool needs its calls here"
            for tool, many in calls.items():
                for args in many:
                    res = await c.call_tool(tool, args)
                    said[f"{tool} {json.dumps(args)}"] = " ".join(x.text for x in res.content)
        return said

    said = anyio.run(run)
    leaks = {k: sorted(_words(v) & hidden) for k, v in said.items() if _words(v) & hidden}
    assert not leaks, f"{len(leaks)} calls, such as {list(leaks.items())[:12]}"
    odd = [k for k, v in said.items() if re.search(r"\bNone\b", v)]
    assert not odd, odd[:5]          # a name held back is said some other way, never as None


def test_full_still_shows_full_names(busy):
    srv = build_server(Config(audit_log=None, names="full", writes={WRITE: True}), busy, demo_programs(), AuditLog(None))

    async def run() -> str:
        async with Client(srv) as c:
            return (await c.call_tool("account_card", {"program": rb.NS, "van_user_id": 40200})).content[0].text

    assert "NSF_" in anyio.run(run)


@pytest.mark.parametrize("policy", ["initial", "none"])
def test_the_chat_tells_the_model_no_more_than_the_setting_and_the_page_shows_full_names(audit_path, policy):
    store = Store(demo_store_path())
    p = demo_programs()[0]
    review = Review(store, demo_programs(), Config(audit_log=None, names=policy), AuditLog(audit_path), REVIEWER, True)
    chat, hidden = review.chat, _hidden(store, policy) | _words(REVIEWER.split()[1])
    sid, s = chat.session(None)
    chat.ask(sid, p, "How did Eastside do yesterday?")
    chat.ask(sid, p, "Who's behind pace this week?")
    (card,) = chat.review(sid, p, 48802, "ours", "Eastside")
    page = chat.render(0, [card])
    assert "Dana Ruiz" in page                                          # the person deciding sees who it is
    note = chat.confirm(sid, s.items.index(card), True)
    assert "Dana Ruiz" in chat.render(0, note)
    form = {"action": ["not_ours"], "uid": ["48802"], "reason": ["left the program"]}
    preview = review.preview(0, p, form)
    assert "Dana Ruiz" in preview
    tok = re.search(r'name="token" value="(\w+)"', preview).group(1)
    assert review.apply(0, p, form | {"token": [tok]})[0]
    chat.ask(sid, p, "How did we do yesterday?")
    r.apply_decision(store, r.plan_decision(store, p, "ours", [48802], office="Eastside"), "back", REVIEWER, via="test")
    assert f"added by {REVIEWER}" in chat.render(0, chat.ask(sid, p, "How did Eastside do yesterday?")).split("<details")[0]
    seen = json.dumps(s.messages)
    assert "48802" in seen and "out of date" in seen                      # told what changed, by account
    assert not _words(seen) & hidden, sorted(_words(seen) & hidden)
    store.close()
