"""What Roster and Results work out from every row is kept until the data changes: the pages say the same as if it were
worked out on every click, and a change of any kind shows on the next one."""

from __future__ import annotations

import re
import sqlite3
import threading

import httpx
import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Kept, Store

DANA = 48802                              # walks with Eastside, on an account not reviewed yet


@pytest.fixture
def web(programs):
    store = Store(demo_store_path("standard"))
    review = Review(store, programs, Config(audit_log=None), AuditLog(None), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", timeout=60) as c:
        yield c, review
    httpd.shutdown()
    httpd.server_close()
    store.close()


def _pages(programs):
    for n, p in enumerate(programs):
        for tab in ("roster", "results"):
            yield from (f"/p/{n}/{tab}{f'?office={o}' if o else ''}" for o in (None, *p.offices))


def _decide(c, review, **form):
    form = {"csrf": review.csrf, "reason": "checking", "back": "/p/0/roster", **form}
    page = c.post("/p/0/preview", data=form).text
    token = re.search(r'name="token" value="(\w+)"', page).group(1)
    assert c.post("/p/0/apply", data=form | {"token": token}).status_code == 303


def _doors(c, page="/p/0/results"):
    return int(re.search(r"<p class=big>([\d,]+) doors by", c.get(page).text).group(1).replace(",", ""))


def test_every_page_is_what_it_is_with_nothing_kept(web, programs):
    c, review = web

    def same():
        for url in _pages(programs):
            c.get(url)                                       # so the next one is from what's kept
            seen, kept = c.get(url).text, review.kept
            review.kept = lambda key, make: make()
            worked_out, review.kept = c.get(url).text, kept
            assert seen == worked_out, url

    same()
    _decide(c, review, action="ours", uid=str(DANA), office="Eastside")
    same()
    did = review.store.one("SELECT max(decision_id) AS i FROM decisions")["i"]
    _decide(c, review, action="undo", decision_id=str(did))
    same()


def test_a_click_that_changes_nothing_counts_nothing_again(web, programs, monkeypatch):
    c, review = web
    review.ready()
    monkeypatch.setattr(r.Counter, "classify", lambda *_: pytest.fail("counted again"))
    monkeypatch.setattr("ngpvan_mcp.review.Facts", lambda *_: pytest.fail("loaded again"))
    for url in _pages(programs):
        assert c.get(url).status_code == 200


def test_a_decision_and_its_undo_show_on_the_next_click(web):
    c, review = web
    before, roster = _doors(c), c.get("/p/0/roster").text
    assert "Is Dana yours?" in roster
    _decide(c, review, action="ours", uid=str(DANA), office="Eastside")
    assert _doors(c) > before and "Is Dana yours?" not in c.get("/p/0/roster").text
    did = review.store.one("SELECT max(decision_id) AS i FROM decisions")["i"]
    _decide(c, review, action="undo", decision_id=str(did))
    assert _doors(c) == before and "Is Dana yours?" in c.get("/p/0/roster").text


def test_a_pull_by_another_process_shows_on_the_next_click(web):
    c, review = web
    before = _doors(c)
    gone = next(a.row for a in r.Counter(review.store, review.programs).classify(rb.NS, "2026-10-15", "2026-10-15") if a.counted)
    with sqlite3.connect(review.store.path) as other:
        other.execute("UPDATE contacts SET deleted = 1 WHERE contact_id = ?", (gone["contact_id"],))
    other.close()
    assert _doors(c) == before - 1


def test_nothing_is_kept_from_a_save_that_was_undone(tmp_path):
    store = Store(tmp_path / "x.db")
    kept, names = Kept(store), lambda: [x["name"] for x in store.rows("SELECT name FROM lookups ORDER BY id")]
    store.set_lookups("result", [(1, "Canvassed")])
    assert kept("names", names) == ["Canvassed"]
    with pytest.raises(RuntimeError), store.tx() as db:
        db.execute("INSERT INTO lookups VALUES ('result', 2, 'Not Home')")
        assert kept("names", names) == ["Canvassed", "Not Home"]
        raise RuntimeError("the save failed")
    assert kept("names", names) == ["Canvassed"]
    store.close()


def test_a_change_while_it_was_being_worked_out_is_not_missed(tmp_path):
    store = Store(tmp_path / "x.db")
    kept, count = Kept(store), lambda: store.one("SELECT count(*) AS n FROM lookups")["n"]

    def slow():
        n = count()
        store.set_lookups("result", [(1, "Canvassed")])
        return n

    assert kept("n", slow) == 0
    assert kept("n", count) == 1
    store.close()


def test_two_clicks_at_once_work_it_out_once(tmp_path):
    store = Store(tmp_path / "x.db")
    kept, made, started, go = Kept(store), [], threading.Event(), threading.Event()

    def slow():
        made.append(1)
        started.set()
        go.wait(10)
        return len(made)

    got = []
    threads = [threading.Thread(target=lambda: got.append(kept("n", slow))) for _ in range(4)]
    threads[0].start()
    assert started.wait(10)
    for t in threads[1:]:
        t.start()
    go.set()
    for t in threads:
        t.join(10)
    assert got == [1, 1, 1, 1] and made == [1]
    store.close()


def test_looking_up_an_account_the_data_doesnt_have_adds_none(web):
    c, review = web
    fx = review.facts(review.programs[0])
    had = set(fx.facts)
    assert c.get("/p/0/account/99999").status_code == 200
    assert fx.f(99999).doors == 0 and fx.name(99999) == "VAN user 99999" and fx.role_guess([99999]) == "canvasser"
    assert review.facts(review.programs[0]) is fx and set(fx.facts) == had
