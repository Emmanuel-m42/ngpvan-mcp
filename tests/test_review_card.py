"""Review in the chat: a card of the accounts waiting, where a tap only previews and Confirm saves, a link to the
Roster tab filtered to them, and a page that fits a phone."""

from __future__ import annotations

import re
import threading

import anyio
import httpx
import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp import tools as t
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.chat import _md
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.review import CSS, Review, make_server
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox


def _tb(state: str, programs) -> Toolbox:
    return Toolbox(store=Store(demo_store_path(state), read_only=True), programs=programs,
                   config=Config(audit_log=None, names="initial"))


def test_accounts_to_review_lists_who_to_ask_about_and_changes_nothing(programs):
    tb = _tb("initial", programs)
    res = anyio.run(lambda: t.accounts_to_review(tb, program=rb.NS))
    doors = [a["doors"] for a in res["accounts"]]
    assert res["waiting"] == 5 and len(doors) == 5 and doors == sorted(doors, reverse=True)
    assert all(r.Roster(tb.store, rb.NS).status(a["van_user_id"]) is None for a in res["accounts"])
    east = anyio.run(lambda: t.accounts_to_review(tb, office="Eastside"))
    assert east["accounts"] and all(a["probable_office"] == "Eastside" for a in east["accounts"])
    empty = anyio.run(lambda: t.accounts_to_review(_tb("fresh", programs), program=rb.NS))
    assert empty["roster_not_set_up"] and not empty["accounts"]          # with no roster, the setup comes first


@pytest.fixture
def demo(programs, audit_path):
    store = Store(demo_store_path("standard"))
    review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", follow_redirects=False) as c:
        c.get("/p/0")
        yield c, review, store
    httpd.shutdown()
    httpd.server_close()
    store.close()


def _post(c, review, what: str, **data) -> dict:
    return c.post(f"/p/0/chat/{what}", data={"csrf": review.csrf, **data}, headers={"X-Chat": "1"}).json()


def test_a_card_tap_previews_and_only_confirm_saves(demo):
    c, review, store = demo
    html = _post(c, review, "ask", q="How did Eastside do yesterday?")["html"]
    assert "Dana" not in html[:html.index("<details class=calls>")]                  # the card asks, not the text
    card = html[html.index('class="msg bot review"'):]
    assert "Yes, ours" in card and "Not ours" in card and "Dana Ruiz" in card      # full names on the page
    assert "Walked the same lists as your people on 4 days." in card and "Is Dana yours?" in card
    assert re.search(r"Probably <b class=ofc[^>]*>Eastside</b>, from who they walk with: ", card) and "jamie" not in card.lower()
    whole = _post(c, review, "ask", q="How did we do yesterday?")["html"]          # no office: the whole program
    card = whole[whole.index('class="msg bot review"'):]
    assert "jamie" in card.lower() and "Dana Ruiz" in card and "RCF" not in card and "CRS_" not in card
    assert "Started within 20 minutes of your people, in the same precinct, on 7 days." in card
    uid = re.search(r"name=uid value=(\d+)", card).group(1)
    decisions = store.one("SELECT count(*) AS n FROM decisions")["n"]
    pv = _post(c, review, "review", uid=uid, act="ours")["html"]
    assert "Preview: nothing is saved yet" in pv and "Not VAN." in pv
    assert store.one("SELECT count(*) AS n FROM decisions")["n"] == decisions          # nothing saved by a tap
    assert r.Roster(store, rb.NS).status(int(uid)) is None
    i = re.search(r'data-confirm="(\d+)"', pv).group(1)
    _post(c, review, "confirm", i=i, yes="1")
    assert r.Roster(store, rb.NS).status(int(uid)) == "ours"
    d = store.one("SELECT * FROM decisions ORDER BY decision_id DESC LIMIT 1")
    assert d["reason"] == "reviewed in the chat" and d["reviewer"] == "Gil M."           # in the log, undoable
    other = next(u for u in re.findall(r"name=uid value=(\d+)", card) if u != uid)   # each row has two forms
    _post(c, review, "review", uid=other, act="not_ours")
    assert r.Roster(store, rb.NS).status(int(other)) is None                             # a preview only
    assert "isn&#x27;t a review action" in _post(c, review, "review", uid=other, act="merge")["html"]


def test_the_pick_filter_shows_only_the_unreviewed(demo):
    c, review, _ = demo
    page = c.get("/p/0/roster?part=pick&show=unreviewed").text
    shown = re.findall(r"data-k=a(\d+)", page)
    assert shown and 'value=unreviewed checked' in page
    fx = review.facts(review.programs[0])
    assert all(fx.status_words(int(u)) == "not reviewed yet" and fx.f(int(u)).doors for u in shown)
    assert "<nav class=segs aria-label=Sort>" in page and 'class="on" href=' in page    # segments, not bare links


def test_dana_was_not_made_here_so_review_asks_about_her(demo, programs):
    c, review, store = demo
    assert r.Roster(store, rb.NS).status(48802) is None and r.Roster(store, rb.NS).claim(48802) is None
    assert "data-k=r48802" in c.get("/p/0/roster?part=review").text
    tb = Toolbox(store=store, programs=programs, config=Config(audit_log=None, names="initial"))
    res = anyio.run(lambda: t.accounts_to_review(tb, program=rb.NS, office="Eastside", limit=10))
    assert 48802 in [a["van_user_id"] for a in res["accounts"]]


def test_review_all_opens_just_the_accounts_to_review_and_apply_saves(demo):
    c, review, store = demo
    page = c.get("/p/0/roster?part=review").text
    shown = [int(u) for u in re.findall(r"data-k=r(\d+)", page)]
    fx = review.facts(review.programs[0])
    assert f"<h2>{len(shown)} accounts to review</h2>" in page and "Back to accounts" in page
    assert shown and all(fx.status_words(u) == "not reviewed yet" and fx.f(u).doors for u in shown)
    assert [fx.f(u).doors for u in shown] == sorted((fx.f(u).doors for u in shown), reverse=True)
    form = re.search(r'<form method=post action="/p/0/preview" class=inline>(.*?)</form>', page).group(1)
    data = dict(re.findall(r'name="?(\w+)"? value="([^"]*)"', form))
    assert data["action"] == "ours" and int(data["uid"]) == shown[0] and data["back"] == "/p/0/roster?part=review"
    decisions = store.one("SELECT count(*) AS n FROM decisions")["n"]
    pv = c.post("/p/0/preview", data=data).text
    assert "Not VAN." in pv and store.one("SELECT count(*) AS n FROM decisions")["n"] == decisions   # a preview only
    token = re.search(r'name="token" value="([^"]+)"', pv).group(1)
    done = c.post("/p/0/apply", data=data | {"token": token})
    assert done.status_code in (302, 303) and "part=review" in done.headers["location"]
    assert r.Roster(store, rb.NS).status(shown[0]) == "ours"                                  # saved, undoable
    assert f"data-k=r{shown[0]}" not in c.get("/p/0/roster?part=review").text


def test_a_mention_of_a_tab_links_to_it():
    html = _md("It shows in the Roster tab now; totals are on the Results tab.", n=0)
    assert '<a data-tab=roster href="/p/0/roster">Roster tab</a>' in html
    assert '<a data-tab=results href="/p/0/results">Results tab</a>' in html
    assert "<a " not in _md("It shows in the Roster tab now.")                          # no program, no link


def test_plural_words():
    from ngpvan_mcp.names import plural
    assert plural(1, "account") == "1 account" and plural(14, "account") == "14 accounts"
    assert plural(1, "person", "people") == "1 person" and plural(1200, "door") == "1,200 doors"


def test_a_new_message_scrolls_to_its_top_not_the_page_bottom(demo):
    c, _, _ = demo
    page = c.get("/p/0").text
    assert "scrollHeight" not in page and "function show(el)" in page    # no jump to the bottom
    assert "show(me)" in page and "show(add(log,r.html))" in page          # a question, and a card after a tap


def test_the_page_fits_a_phone_and_keeps_pinch_zoom(demo):
    c, _, _ = demo
    page = c.get("/p/0").text
    assert "width=device-width,initial-scale=1" in page and "user-scalable" not in page and "maximum-scale" not in page
    assert "input,textarea,select{font-size:16px}" in CSS          # iOS zooms in on a focused field under 16px
    assert "min-width:0;width:100%;font:inherit;font-size:16px" in CSS   # the composer shrinks, so Send stays on screen
    assert "prefers-reduced-motion" in page                            # the tab pulse is skipped when asked
