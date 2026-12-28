"""A chat belongs to one program, and with real data it's today and nothing says demo."""

from __future__ import annotations

import re
import threading
from datetime import date, timedelta
from html import unescape

import httpx
import pytest

from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.chat import STARTERS, _md
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Store


@pytest.fixture
def web(programs, audit_path):
    store = Store(demo_store_path("standard"))
    review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", timeout=60) as c:
        yield c, review, store
    httpd.shutdown()
    httpd.server_close()
    store.close()


def _ask(c, review, n, q):
    return c.post(f"/p/{n}/chat/ask", data={"csrf": review.csrf, "q": q}, headers={"X-Chat": "1"}).json()["html"]


def test_each_program_has_its_own_chat(web):
    c, review, _ = web
    c.get("/p/0")
    c.get("/p/1")
    assert "Northstar Field on Oct 15" in _ask(c, review, 0, "How did we do yesterday?")
    lakeline = _ask(c, review, 1, "How did we do yesterday?")
    assert "Lakeline Canvass on Oct 15" in lakeline and "Northstar Field on" not in lakeline.split("<details")[0]
    assert "Northstar Field on" not in c.get("/p/1").text and "Lakeline Canvass on" not in c.get("/p/0").text
    c.post("/p/1/chat/clear", data={"csrf": review.csrf})
    assert "Northstar Field on Oct 15" in c.get("/p/0").text        # a new chat in one leaves the other's


def test_real_data_is_asked_about_as_of_today_and_never_called_a_demo(programs, audit_path):
    store = Store(demo_store_path("standard"))
    store.demo_today = None
    review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    chat, p = review.chat, programs[0]
    sid, s = chat.session(None)
    chat.ask(sid, p, "How did Eastside do yesterday?")
    chat.ask(sid, p, "Tell me a story")
    page = unescape(re.sub(r"<(script|style).*?</\1>", "", review.chat_page(0, p, sid), flags=re.DOTALL))
    page = re.sub(r"<details.*?</details>", "", page, flags=re.DOTALL)
    today = date.today()
    assert f"It's {today.day} {today:%b} {today.year}." in page
    assert not re.search(r"\bdemo\b|made up|Tess|2026-10-16", page.replace("/demos/", ""), re.IGNORECASE)
    prompt = s.messages[0]["content"]
    assert f"Today is {today.isoformat()}" in prompt and "2026-10-16" not in prompt
    call = next(m for m in s.messages if m.get("tool_calls"))["tool_calls"][0]["arguments"]
    assert call["start_date"] == (today - timedelta(days=1)).isoformat()
    store.close()


def test_a_chat_left_open_overnight_learns_the_new_day(web, programs):
    chat = web[1].chat
    sid, s = chat.session(None)
    chat.ask(sid, programs[0], "How did we do yesterday?")
    web[2].demo_today = "2026-10-17"
    chat.ask(sid, programs[0], "How did we do yesterday?")
    assert "Today is 2026-10-17" in s.messages[0]["content"] and [m["role"] for m in s.messages].count("system") == 1


def test_the_demo_reads_as_before(web):
    page = unescape(web[0].get("/p/0").text)
    assert "It's 16 Oct 2026 in this demo." in page and "on made up data, and I never see" in page
    assert all(f'data-q="{q}"' in page for q in STARTERS)


@pytest.mark.parametrize("text,html", [
    ("Everyone is on the Roster tab.", '<p>Everyone is on the <a data-tab=roster href="/p/0/roster">Roster tab</a>.</p>'),
    ("From roster, see the Roster tab.", '<p>From <code class=tool>roster</code>, see the <a data-tab=roster href="/p/0/roster">Roster tab</a>.</p>'),
    ("Use `roster` here", "<p>Use <code class=tool>roster</code> here</p>")])
def test_a_tool_called_roster_doesnt_break_the_roster_link(text, html):
    assert _md(text, ["roster"], 0) == html


