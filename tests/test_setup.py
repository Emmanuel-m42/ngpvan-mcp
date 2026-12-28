"""With no roster there is no count: the tools say so and offer the standard setup, the chat leads with that,
and Start over brings a program back to it."""

from __future__ import annotations

import re
import threading

import anyio
import httpx
import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp import tools as t
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.chat import _uncite
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.evals.agent import CHAT_SYSTEM, SYSTEM
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.server import CHAT_INSTRUCTIONS, INSTRUCTIONS
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox

DAY = "2026-10-15"


def _tb(state: str, programs, writes: bool = False) -> Toolbox:
    cfg = Config(audit_log=None, writes={"record_roster_decision": writes}, names="initial")
    return Toolbox(store=Store(demo_store_path(state), read_only=not writes), programs=programs, config=cfg)


def test_with_no_roster_the_results_tools_give_the_state_and_no_count(programs):
    tb = _tb("fresh", programs)

    async def run():
        return (await t.program_results(tb, DAY, office="Eastside"),
                await t.goal_progress(tb, DAY, office="Eastside"),
                await t.canvasser_pace(tb, "2026-10-12", DAY, program=rb.NS))

    for res in anyio.run(run):
        assert "counted" not in res and "totals" not in res and "behind_pace" not in res
        state = res["roster_not_set_up"]
        assert state["say_first"].startswith("Northstar Field's roster isn't set up yet")
        offer = state["standard_setup"]
        assert offer["prefix"] == "NSF_" and offer["accounts_it_picks"] == 20 and "organizers" not in offer
        assert "Your accounts look like they use the prefix NSF_. Want me to pick those?" in state["next_step"]
        assert "lists" not in state["next_step"]


def test_a_say_first_line_only_when_unreviewed_doors_change_the_picture(programs):
    async def first(state: str):
        return (await t.program_results(_tb(state, programs), DAY, office="Eastside")).get("say_first")

    assert "not reviewed yet" in anyio.run(first, "initial")    # imported roster, new hires waiting
    assert anyio.run(first, "curated") is None                         # after a review pass
    assert anyio.run(first, "standard") is None                        # the accounts were made in the system


def test_setting_up_by_rule_saves_people_with_offices_and_counts(programs):
    tb = _tb("fresh", programs, writes=True)

    async def run():
        offer = (await t.program_results(tb, DAY, office="Eastside"))["roster_not_set_up"]["standard_setup"]
        args = {"prefix": offer["prefix"]}
        dry = await t.record_roster_decision(tb, rb.NS, "rule", "standard setup", "Gil M.", **args)
        assert r.Roster(tb.store, rb.NS).rule is None                  # the dry run saved nothing
        await t.record_roster_decision(tb, rb.NS, "rule", "standard setup", "Gil M.", **args, dry_run=False,
                                       confirm_token=dry["confirm_token"])
        return dry, await t.program_results(tb, DAY, office="Eastside")

    dry, after = anyio.run(run)
    assert "20 people on 20 accounts" in dry["would_change"][0] and "NSF_" in dry["would_change"][1]
    assert after["counted"]["doors"] > 0 and "roster_not_set_up" not in after
    ros = r.Roster(tb.store, rb.NS)
    assert ros.rule is not None and all(rb.true_owner(u) == rb.NS for u in ros.ours())
    assert {p["office"] for p in ros.people.values()} == {"Northside", "Eastside", "Harbor"}
    prefix = r.Roster(Store(demo_store_path("prefix"), read_only=True), rb.NS)
    assert ros.ours() == prefix.ours()                                  # the demo state made the same way


def test_a_rule_needs_the_program_prefix(programs):
    tb = _tb("fresh", programs, writes=True)
    with pytest.raises(t.ToolInputError, match="needs the program prefix"):
        anyio.run(lambda: t.record_roster_decision(tb, rb.NS, "rule", "x", "Gil M."))
    with pytest.raises(t.ToolInputError, match="letter or digit"):
        anyio.run(lambda: t.record_roster_decision(tb, rb.NS, "rule", "x", "Gil M.", prefix="__"))


def test_start_over_is_one_decision_and_one_undo(programs):
    store = Store(demo_store_path("prefix"))
    p = programs[0]
    before = r.Roster(store, rb.NS).ours()
    plan = r.plan_reset(store, p)
    assert plan["would_change"][0].startswith("Start over: Northstar Field's roster is cleared")
    did = r.apply_decision(store, plan, "start over", "Gil M.", via="review_page")
    ro = r.Roster(store, rb.NS)
    assert not ro.ours() and ro.rule is None and not ro.rows
    assert r.Roster(store, rb.LL).ours()                                # another program's roster is untouched
    with pytest.raises(r.DecisionError, match="already empty"):
        r.plan_reset(store, p)
    r.apply_decision(store, r.plan_decision(store, p, "undo", decision_id=did), "undo", "Gil M.", via="review_page")
    assert r.Roster(store, rb.NS).ours() == before


def test_the_chat_names_no_tools_but_eval_runs_still_ask_for_them():
    assert '"(program_results)"' in SYSTEM and "(program_results)" in INSTRUCTIONS
    assert "(program_results)" not in CHAT_SYSTEM and "(program_results)" not in CHAT_INSTRUCTIONS
    text = 'Eastside: 166 doors "(program_results)". Roster only (program_results, find_accounts).'
    assert _uncite(text, ["program_results", "find_accounts"]) == "Eastside: 166 doors. Roster only."


@pytest.fixture
def demo(programs, audit_path):
    store = Store(demo_store_path("prefix"))
    review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", follow_redirects=False) as c:
        c.get("/p/0")
        yield c, review, store
    httpd.shutdown()
    httpd.server_close()
    store.close()


def _ask(c: httpx.Client, review: Review, q: str) -> str:
    return c.post("/p/0/chat/ask", data={"csrf": review.csrf, "q": q}, headers={"X-Chat": "1"}).json()["html"]


def _text(html: str) -> str:
    return re.sub(r"<details.*?</details>", "", html, flags=re.S)       # the answer, not the tool box


def test_start_over_then_the_chat_offers_the_setup_and_a_tap_brings_the_count_back(demo):
    c, review, store = demo
    first = _text(_ask(c, review, "How did Eastside do yesterday?"))
    assert re.search(r": \d+ doors of a ", first) and "(program_results)" not in first
    page = c.get("/p/0/roster?part=pick").text
    assert "Start over" in page
    pv = c.post("/p/0/preview", data={"csrf": review.csrf, "action": "reset", "reason": "start over",
                                       "back": "/p/0/roster"}).text
    assert "Start over: Northstar Field&#x27;s roster is cleared" in pv and "Not VAN." in pv
    fields = dict(re.findall(r'<input type=hidden name="?(\w+)"? value="([^"]*)">', pv[pv.index('action="/p/0/apply"'):]))
    assert c.post("/p/0/apply", data=fields).status_code == 303
    assert not r.Roster(store, rb.NS).ours() and "Start over" not in c.get("/p/0/roster?part=pick").text
    told = [m["content"] for s in review.chat.sessions.values() for m in s.messages if m["role"] == "user"]
    assert any("Earlier tool results are out of date" in m for m in told)   # the open chat won't repeat 166
    empty = _text(_ask(c, review, "How did Eastside do yesterday?"))
    assert "roster isn&#x27;t set up yet" in empty and "Want me to pick those?" in empty
    assert "Your accounts look like they use the prefix NSF_." in empty and "lists" not in empty
    assert not re.search(r"(?<!\d)0 doors", empty)
    card = _ask(c, review, "yes")
    assert "Preview: nothing is saved yet" in card and "20 people on 20 accounts" in card
    assert not r.Roster(store, rb.NS).ours()                             # nothing saved before Confirm
    i = re.search(r'data-confirm="(\d+)"', card).group(1)
    c.post("/p/0/chat/confirm", data={"csrf": review.csrf, "i": i, "yes": "1"}, headers={"X-Chat": "1"})
    assert r.Roster(store, rb.NS).ours() and re.search(r": [1-9]\d* doors of a ",
                                                       _text(_ask(c, review, "How did Eastside do yesterday?")))


def test_page_forms_post_to_their_own_address_even_with_a_field_named_action():
    from ngpvan_mcp.review import APP_JS
    assert "f.getAttribute('action')" in APP_JS and "go(to,{body:data})" in APP_JS and "go(f.action," not in APP_JS
