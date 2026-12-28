"""Can't find someone? On the Roster tab: search every account seen in the committee, tick, pick an office, preview."""

from __future__ import annotations

import html
import re
import threading

import httpx
import pytest

from ngpvan_mcp import precincts as pc
from ngpvan_mcp import roster as r
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Store


@pytest.fixture
def web(programs, audit_path):
    store = Store(demo_store_path("standard"))
    review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    # a long wait: these tests are about what a page says and what is saved, not how fast a busy machine is
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", follow_redirects=True, timeout=120) as c:
        yield c, review
    httpd.shutdown()
    httpd.server_close()
    store.close()


def _find(c, **q) -> dict[int, str]:
    page = html.unescape(c.get("/p/0/roster", params=q).text)
    box = page[page.index("<div id=found>"):]
    box = box[:box.index("<section class=panel")]
    return {int(m.group(1)): re.sub(r"<[^>]+>", " ", m.group(0)) for m in re.finditer(
        r"<div class=acct data-k=f(\d+)>.*?</div></div>", box)} | {0: box}


def test_it_finds_an_account_by_any_part_of_its_name_or_id_and_says_where_it_stands(web):
    c, _ = web
    assert set(_find(c)) == {0}                                                  # nothing until they type
    got = _find(c, q="dana")
    assert set(got) == {0, 48802, 72002}
    assert re.search(r"dana ruiz\s+Not decided\s+VAN user 48802, 373 doors, last Oct 16", got[48802])
    assert "On your roster, Eastside" in _find(c, q="nsf_al")[40201] and "disabled" in _find(c, q="nsf_al")[0]
    assert "On Lakeline Canvass's roster" in _find(c, q="mendez alex")[60101]
    assert set(_find(c, q="4880")) == {0, 48801, 48802}
    r.apply_decision(web[1].store, r.plan_decision(web[1].store, web[1].programs[0], "not_ours", [71412]), "x", "Gil M.", via="t")
    assert "Marked not ours" in _find(c, q="0412")[71412]


def test_no_match_says_so_and_points_to_the_account_pages(web):
    box = _find(web[0], q="zzyzx <b>")[0]
    assert "No account matches \u201czzyzx <b>\u201d" in box and "made on their office's account page" in box
    assert box.count(rb.ACCOUNT_PAGE) == 3 and "id=adds" not in box
    assert "zzyzx &lt;b&gt;" in web[0].get("/p/0/roster", params={"q": "zzyzx <b>"}).text


def test_ticks_stay_while_the_search_changes(web):
    got = _find(web[0], q="jamie", pick=["48802", "40201", "999"])
    assert set(got) == {0, 48802, 48801}                 # on the roster already, or never seen: not a tick to keep
    assert re.search(r"value=48802 form=adds checked", got[0]) and not re.search(r"value=48801 form=adds checked", got[0])


def test_adding_several_to_one_office_previews_confirms_and_is_logged(web):
    c, review = web
    form = {"csrf": review.csrf, "action": "ours", "uid": ["48801", "48802"], "office": "Eastside",
            "reason": "found by hand in the search", "note": "missed the page", "back": "/p/0/roster"}
    pv = html.unescape(c.post("/p/0/preview", data=form).text)
    assert "Nothing is saved yet" in pv and "Jamie Quinlan, in Eastside" in pv
    assert "Dana Ruiz, in Eastside (canvasser). Its 373 doors so far count for Eastside." in pv
    assert r.Roster(review.store, rb.NS).status(48802) is None
    done = html.unescape(c.post("/p/0/apply", data=form | {
        "token": re.search(r'name="token" value="(\w+)"', pv).group(1)}).text)
    assert "Dana Ruiz" in done and "dana ruiz</a>, added by Gil M., Oct 16" in done
    d = review.store.one("SELECT * FROM decisions ORDER BY decision_id DESC LIMIT 1")
    assert (d["action"], d["reviewer"], d["reason"]) == ("ours", "Gil M.", "found by hand in the search. missed the page")
    where: dict = {}
    for a in r.Counter(review.store, review.programs).classify(rb.NS, "2026-10-15", "2026-10-15"):
        if a.counted and a.precinct:
            where.setdefault(a.row["canvassed_by"], set()).add(a.office)
    assert where[48801] == {"Northside"}                     # put in Eastside, but knocking in Northside's precincts
    assert where[48802] == {"Eastside"}
    assert "tick at least one person" in c.post("/p/0/preview", data=form | {"uid": []}).text


def test_someone_on_another_programs_roster_is_never_added_silently(web):
    c, review = web
    form = {"csrf": review.csrf, "action": "ours", "uid": "60101", "office": "Eastside", "reason": "x", "back": "/p/0/roster"}
    pv = html.unescape(c.post("/p/0/preview", data=form).text)
    warn = re.search(r"<p class=warn>(.*?)</p>", pv).group(1)
    assert "is on Lakeline Canvass's roster" in warn and (
        "stop counting for Lakeline Canvass and the ones in your target precincts count for Northstar Field.") in warn
    n = int(re.search(r"its ([\d,]+) doors", warn).group(1).replace(",", ""))
    days = ("2026-09-01", "2026-10-31")
    of = lambda name: sum(a.counted for a in r.Counter(review.store, review.programs).classify(name, *days))  # noqa: E731
    before = of(rb.NS), of(rb.LL)
    c.post("/p/0/apply", data=form | {"token": re.search(r'name="token" value="(\w+)"', pv).group(1)})
    in_target = r.doors_by_place(review.store, review.programs[0], 60101, None)
    in_target = n - in_target[pc.OUT_BUCKET]
    assert (of(rb.NS), of(rb.LL)) == (before[0] + in_target, before[1] - n)      # the warning is what happens


def test_the_search_updates_as_they_type_and_keeps_the_ticks():
    sync = pytest.importorskip("playwright.sync_api")
    from ngpvan_mcp.demo.build import demo_programs

    store = Store(demo_store_path("standard"))
    review = Review(store, demo_programs(), Config(audit_log=None), AuditLog(None), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with sync.sync_playwright() as pw:
            pg = pw.webkit.launch().new_page(viewport={"width": 390, "height": 844})
            pg.goto(f"http://127.0.0.1:{httpd.server_address[1]}/p/0/roster")
            pg.locator("#filters input[name=q]").type("dana")
            pg.wait_for_selector("[data-k=f48802]")
            pg.check("[data-k=f48802] input")
            at = pg.evaluate("scrollY")
            pg.locator("#filters input[name=q]").fill("jamie")
            pg.wait_for_selector("[data-k=f48801]")
            assert pg.is_checked("[data-k=f48802] input") and pg.evaluate("scrollY") == at
            assert pg.locator("[data-k=f72002]").count() == 0
            pg.check("[data-k=f48801] input")
            pg.select_option("#adds select", "Eastside")
            pg.click("#adds button")
            pg.wait_for_selector("text=Nothing is saved yet")
            assert "Jamie Quinlan" in pg.inner_text("main") and "Dana Ruiz" in pg.inner_text("main")
            assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        httpd.shutdown()
        httpd.server_close()
        store.close()


def test_a_name_the_chat_cant_find_opens_the_search_on_it():
    sync = pytest.importorskip("playwright.sync_api")
    from ngpvan_mcp.demo.build import demo_programs

    store = Store(demo_store_path("standard"))
    review = Review(store, demo_programs(), Config(audit_log=None), AuditLog(None), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with sync.sync_playwright() as pw:
            pg = pw.webkit.launch().new_page(viewport={"width": 390, "height": 844})
            pg.goto(f"http://127.0.0.1:{httpd.server_address[1]}/p/0")
            pg.fill("[name=q]", "add Jordan Pyke to Eastside")
            pg.click("#ask button:not([type=button])")
            pg.click("text=Search for")
            pg.wait_for_selector("[data-k=f40102]")
            pg.wait_for_timeout(300)
            assert pg.input_value("#filters input[name=q]") == "Jordan"
            tabs, find = (pg.locator(s).bounding_box() for s in (".otabs", "#find"))
            assert tabs["y"] + tabs["height"] <= find["y"] < 400                    # the search, not under the tabs
    finally:
        httpd.shutdown()
        httpd.server_close()
        store.close()


def test_pages_read_while_decisions_are_saved_and_none_is_lost(web):
    c, review = web
    st, p, bad = review.store, review.programs[0], []
    before = st.one("SELECT count(*) AS n FROM decisions")["n"]

    def read():
        for _ in range(4):
            try:
                bad.extend([] if c.get("/p/0/results").status_code == 200 else ["page"])
            except httpx.HTTPError as exc:         # the page's thread died
                bad.append(repr(exc))

    readers = [threading.Thread(target=read) for _ in range(4)]
    [x.start() for x in readers]
    for i in range(20):
        r.apply_decision(st, r.plan_decision(st, p, ("not_ours", "maybe")[i % 2], [48802]), "x", "Gil M.", via="t")
    [x.join() for x in readers]
    assert not bad and st.one("SELECT count(*) AS n FROM decisions")["n"] == before + 20
