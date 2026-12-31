"""The Chat tab, with the scripted stand in for the model: answers through the real tools, and a person confirms."""

from __future__ import annotations

import re
import socket
import threading
import time
from html import unescape

import anyio
import httpx
import pytest
from mcp import Client

from ngpvan_mcp import roster as r
from ngpvan_mcp import tools as t
from ngpvan_mcp.accounts import why_counted
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.chat import MAX_STEPS, STARTERS, Chat, Session, _md
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox


@pytest.fixture
def chat(demo_db, programs, audit_path):
    store = Store(demo_db)
    review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    httpd = make_server(review, port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", follow_redirects=False) as c:
        c.get("/p/0")  # the cookie for this browser's chat
        yield c, review, store
    httpd.shutdown()
    httpd.server_close()
    store.close()


@pytest.fixture
def store_chat(programs):
    """The chat on the demo with the account record loaded, no page in front of it."""
    store = Store(demo_store_path("standard"))
    chat = Chat(store, programs, "Gil M.")
    chat.sessions["s"] = Session()
    yield chat, store, programs[0]
    store.close()


def _ask(c: httpx.Client, review: Review, q: str) -> str:
    return c.post("/p/0/chat/ask", data={"csrf": review.csrf, "q": q}, headers={"X-Chat": "1"}).json()["html"]


def test_the_chat_page_has_starters_and_a_banner(chat):
    c, review, _ = chat
    page = c.get("/p/0").text
    assert all(f'data-q="{q}"'.replace("'", "&#x27;") in page for q in STARTERS)
    assert "No roster saved yet" not in page                      # the imported roster is saved
    assert "need a look" not in page and "#hint" not in page
    assert "a scripted stand in" in page


def test_starter_questions_answer_through_the_tools(chat):
    c, review, _ = chat
    html = _ask(c, review, "How did Eastside do yesterday?")
    assert "Tools it called (1)" in html and "program_results" in html and "doors" in html
    assert "Yes, ours" in html and "Review all" not in html                # the card under the answer
    assert "RCF Canvass" not in html      # the office asked about, not the program
    assert "canvasser_pace" in _ask(c, review, "Who's behind pace this week?")
    html = _ask(c, review, "What are people saying at the doors?")
    assert "survey_results" in html and "Mayor support: support" in html
    html = _ask(c, review, "Who knocked but isn't on our roster?")
    assert "find_accounts" in html and "knocked doors but aren&#x27;t on the roster" in html
    assert "might be yours" not in html


@pytest.mark.parametrize("change,says", [
    ("DELETE FROM answer_pulls", ("Survey answers aren&#x27;t loaded", "isn&#x27;t zero", "The reason: no pull has loaded them yet.")),
    ("UPDATE survey_responses SET recorded_by = NULL, contact_id = NULL", ("VAN shows neither who recorded the answers", "isn&#x27;t zero"))])
def test_the_starter_about_the_doors_says_what_isnt_there(chat, change, says):
    """With no survey pull, or nothing to say whose an answer is, the suggested question gets a plain reason and no error."""
    c, review, store = chat
    with store.tx() as db:
        db.execute(change)
    html = _ask(c, review, "What are people saying at the doors?")
    assert "survey_results" in html and all(s in html for s in says), html
    assert "Mayor support" not in html


def test_asked_to_make_an_account_it_gives_the_offices_page_and_makes_nothing(chat):
    c, review, store = chat
    html = _ask(c, review, "Make an account for Rosa Lind at Harbor")
    link = lambda o: f'<a class=pg target=_blank rel=noopener href="{rb.ACCOUNT_PAGE}">{o} \u2197\ufe0e</a>'  # noqa: E731
    assert "I can&#x27;t make it here. Accounts are made on their office&#x27;s account page. The organizer" in html and f"<p>{link('Harbor')}</p>" in html
    assert "data-confirm" not in html and not [q for q in STARTERS if "account for" in q]
    html = _ask(c, review, "Where do new canvassers get an account?")
    assert f"<p>{link('Northside')} {link('Eastside')} {link('Harbor')}</p>" in html
    prompt = review.chat.sessions[c.cookies["ngpvan_chat_0"]].messages[0]["content"]
    assert f"Harbor: {rb.ACCOUNT_PAGE}" in prompt
    out = anyio.run(_preview, review, {"action": "account", "office": "Harbor", "first_name": "Rosa", "last_name": "Lind"})
    assert "doesn't make accounts" in out and f"Harbor: {rb.ACCOUNT_PAGE}" in out


async def _preview(review, args):
    async with Client(review.chat.mcp) as client:
        res = await client.call_tool("record_roster_decision", {"program": rb.NS, "reason": "x", "reviewer": "y"} | args)
        return res.content[0].text


def _because(html: str) -> str:
    return re.sub(r"<[^>]+>", "", unescape(re.search(r"<p class=because>(.*?)</p>", html).group(1)))


def test_the_line_under_the_numbers_is_true_for_the_people_in_them(programs, audit_path):
    store = Store(demo_store_path("standard"))
    chat = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True).chat

    def ask(q):
        return chat.render(0, chat.ask("s", programs[0], q))
    chat.session("s")
    chat.sessions["s"] = Session()
    up = " \u2197\ufe0e"
    out = ask("How did Eastside do yesterday?")
    no = "with no precinct in VAN, which count for the account's office"
    east = f", and the doors are in Eastside's precincts, except 5 {no}"
    assert _because(out) == f"Counted because their accounts were made on Eastside's account page{up}{east}"
    assert f'href="{rb.ACCOUNT_PAGE}"' in out
    assert _because(ask("How did we do yesterday?")) == (
        f"Counted because their accounts were made on the account pages for Northside{up}, Eastside{up} and Harbor{up}, and the doors are in "
        f"your offices' precincts, except 14 {no}")
    p = programs[0]
    r.apply_decision(store, r.plan_decision(store, p, "ours", [48802], office="Eastside"), "walks with us", "Gil M.", via="t")
    assert re.fullmatch(re.escape(
        f"Counted because their accounts were made on Eastside's account page{up}, except Dana Ruiz (added by Gil M., Oct 16), and "
        "the doors are in Eastside's precincts, except ") + rf"\d+ {re.escape(no)}", _because(ask("How did Eastside do yesterday?")))
    store.close()


def test_a_program_with_no_account_record_never_says_an_account_was_made_on_a_page(chat):
    c, review, store = chat
    line = _because(_ask(c, review, "How did Eastside do yesterday?"))
    assert "account page" not in line and re.fullmatch(
        r"Counted because they were put on the roster: .+ \(imported by demo organizer, \w+ \d+\), and the doors are in "
        r"Eastside's precincts, except \d+ with no precinct in VAN, which count for the account's office", line), line
    store_prefix = Store(demo_store_path("prefix"))
    ro = r.Roster(store_prefix, rb.NS)
    got = why_counted(store_prefix, ro, [40201])
    assert got["made_on_account_pages"] == {} and "imported by" in got["added_another_way"][0]["how"] or \
        got["added_another_way"][0]["how"] == "matched by your prefix"
    store_prefix.close()


def test_only_the_account_pages_from_the_settings_become_links():
    page = rb.ACCOUNT_PAGE
    a, up = f'<a class=pg target=_blank rel=noopener href="{page}">', " \u2197\ufe0e"
    assert _md(f"See [the page]({page}).", pages=[page]) == f"<p>See {a}the page{up}</a>.</p>"
    assert _md(f"See {page}.", pages=[page]) == f"<p>See {a}{page}{up}</a>.</p>"
    assert _md(f"**[{page}]({page})**", pages=[page]) == f"<p><b>{a}{page}{up}</a></b></p>"
    for other in ("[x](https://other.example/)", "https://other.example/", f"[x]({page}-else)", "[x](javascript:alert(1))"):
        assert "<a" not in _md(other, pages=[page])


def test_a_roster_change_waits_for_the_tap_then_shows_in_the_roster_tab(chat):
    c, review, store = chat
    html = _ask(c, review, "Add Dana Ruiz to the roster")
    assert "Preview: nothing is saved yet" in html and "Dana Ruiz" in html
    assert r.Roster(store, rb.NS).status(48802) is None          # nothing saved by the dry run
    i = re.search(r'data-confirm="(\d+)"', html).group(1)
    out = c.post("/p/0/chat/confirm", data={"csrf": review.csrf, "i": i, "yes": "1"}, headers={"X-Chat": "1"}).json()
    assert "Confirmed" in out["card"] and "Saved as decision" in out["html"]
    assert r.Roster(store, rb.NS).status(48802) == "ours"
    assert re.search(r"value=48802 checked", c.get("/p/0/roster?part=pick").text)
    again = c.post("/p/0/chat/confirm", data={"csrf": review.csrf, "i": i, "yes": "1"}, headers={"X-Chat": "1"}).json()
    assert "already decided" in again["html"]                     # one tap, one decision
    d = store.one("SELECT * FROM decisions ORDER BY decision_id DESC LIMIT 1")
    assert d["reviewer"] == "Gil M."


def test_cancel_saves_nothing(chat):
    c, review, store = chat
    html = _ask(c, review, "merge Tess2 into Tess")
    i = re.search(r'data-confirm="(\d+)"', html).group(1)
    c.post("/p/0/chat/confirm", data={"csrf": review.csrf, "i": i, "yes": "0"})
    assert r.Roster(store, rb.NS).status(40205) is None


def test_a_model_can_only_dry_run(chat):
    """A model that asks to apply a decision itself gets an error back and nothing changes."""
    _, review, store = chat

    class Pushy:
        def __init__(self) -> None:
            self.turn = 0

        async def chat(self, messages, tools):
            self.turn += 1
            if self.turn == 1:
                return {"content": "", "tool_calls": [{"id": "a", "name": "record_roster_decision", "arguments": {
                    "program": rb.NS, "action": "ours", "van_user_ids": [48802], "reason": "x", "dry_run": False}}]}
            return {"content": messages[-1]["content"], "tool_calls": []}

    review.chat.model = Pushy()
    s = Session()
    anyio.run(review.chat._turn, s, review.programs[0], "add Dana")
    assert "Only the organizer applies a decision" in s.items[-1].text
    assert not any(i.kind == "confirm" for i in s.items)
    assert r.Roster(store, rb.NS).status(48802) is None


def test_another_browser_has_its_own_chat(chat):
    c, review, _ = chat
    _ask(c, review, "Who's behind pace this week?")
    with httpx.Client(base_url=str(c.base_url)) as other:
        assert "canvasser_pace" not in other.get("/p/0").text
    assert "canvasser_pace" in c.get("/p/0").text


def test_a_confirm_in_one_chat_tells_the_other_open_ones(chat):
    c, review, _ = chat
    with httpx.Client(base_url=str(c.base_url)) as other:
        other.get("/p/0")
        _ask(other, review, "How did Eastside do yesterday?")
        html = _ask(c, review, "Add Dana Ruiz to the roster")
        theirs, mine = (review.chat.sessions[x.cookies["ngpvan_chat_0"]] for x in (other, c))
        assert theirs is not mine and "out of date" not in str(theirs.messages)
        c.post("/p/0/chat/confirm", data={"csrf": review.csrf, "i": re.search(r'data-confirm="(\d+)"', html).group(1), "yes": "1"})
    assert "out of date" in theirs.messages[-1]["content"] and "48802" in theirs.messages[-1]["content"]
    assert "I tapped Confirm" in mine.messages[-1]["content"] and "out of date" not in str(mine.messages)


@pytest.mark.parametrize("tool", ["goal_progress", "program_results"])
@pytest.mark.parametrize("q", ["How is Eastside doing on its goal?", "How is Maya doing on the goal?"])
def test_a_count_asked_for_without_dates_doesnt_lose_the_answer(chat, tool, q):
    """The model leaves the dates out, is told, and asks again: the answer stays, with the office's or person's own count."""
    c, review, _ = chat

    class Undated:
        async def chat(self, messages, tools):
            said = [m["content"] for m in messages if m["role"] == "tool"]
            if len(said) == 2:
                return {"content": "Eastside is short of its goal.", "tool_calls": []}
            args = {"start_date": "2026-10-15"} if said else {}
            return {"content": "", "tool_calls": [{"id": f"c{len(said)}", "name": tool, "arguments": args}]}

    review.chat.model = Undated()
    out = _ask(c, review, q)
    assert "Eastside is short of its goal." in out and "didn't answer" not in unescape(out)
    assert "Tools it called (2)" in out and "Counted because" in out


class Held:
    """A model that waits to be let go, and counts how often it is asked."""

    def __init__(self) -> None:
        self.asked, self.go = 0, threading.Event()

    async def chat(self, messages, tools):
        self.asked += 1
        await anyio.to_thread.run_sync(self.go.wait, 30)
        return {"content": f"Answer {self.asked}.", "tool_calls": []}


def _until(check, seconds: float = 10.0):
    end = time.monotonic() + seconds
    while not (got := check()):
        assert time.monotonic() < end, "timed out"
        time.sleep(0.02)
    return got


def test_a_question_outlives_its_connection_and_runs_once(chat):
    c, review, _ = chat
    model = review.chat.model = Held()
    turn = lambda: c.get("/p/0/chat/turn?id=question-1").json()  # noqa: E731
    assert turn() == {"state": "unknown"}
    body = f"csrf={review.csrf}&q=How+many%3F&id=question-1"
    cookie = "; ".join(f"{k}={v}" for k, v in c.cookies.items())
    with socket.create_connection((c.base_url.host, c.base_url.port)) as raw:      # asks, then hangs up mid answer
        raw.sendall(f"POST /p/0/chat/ask HTTP/1.1\r\nHost: localhost\r\nCookie: {cookie}\r\nX-Chat: 1\r\nContent-Type: "
                    f"application/x-www-form-urlencoded\r\nContent-Length: {len(body)}\r\n\r\n{body}".encode())
        _until(lambda: model.asked)
    assert turn() == {"state": "running"}
    form = {"csrf": review.csrf, "q": "How many?", "id": "question-1"}
    again = c.post("/p/0/chat/ask", data=form, headers={"X-Chat": "1"}).json()     # a repeat doesn't run it again
    assert again == {"state": "running"}
    page = c.get("/p/0").text                                                      # nor does a reload lose it
    assert page.count('<div class="msg me">How many?</div>') == 1 and 'data-turn="question-1"' in page
    assert "id=list class=pending" in page
    review.chat.roster_changed(rb.NS, {"action": "ours", "van_user_ids": [48802]})                        # held back until the turn is over
    model.go.set()
    done = _until(lambda: (t := turn())["state"] == "done" and t)
    assert "Answer 1." in done["html"] and "How many?" not in done["html"]
    assert c.post("/p/0/chat/ask", data=form, headers={"X-Chat": "1"}).json() == done and model.asked == 1
    page = c.get("/p/0").text
    assert page.count("How many?") == 1 and page.count("Answer 1.") == 1 and "data-turn=" not in page.split("<script>")[0]
    s = next(s for s in review.chat.sessions.values() if s.items)
    assert [m["role"] for m in s.messages] == ["system", "user", "assistant"] and len(s.later) == 1
    _ask(c, review, "And now?")
    assert "out of date" in s.messages[3]["content"] and not s.later


def test_a_repeated_confirm_saves_once(chat):
    c, review, store = chat
    html = _ask(c, review, "Add Dana Ruiz to the roster")
    i = re.search(r'data-confirm="(\d+)"', html).group(1)
    n = store.one("SELECT count(*) AS n FROM decisions")["n"]
    form = {"csrf": review.csrf, "i": i, "yes": "1", "id": "confirm-1"}
    replies = []
    taps = [threading.Thread(target=lambda: replies.append(httpx.post(
        f"{str(c.base_url).rstrip('/')}/p/0/chat/confirm", data=form, headers={"X-Chat": "1"}, cookies=dict(c.cookies)).json()))
        for _ in range(4)]
    [t.start() for t in taps]
    [t.join() for t in taps]
    done = c.get("/p/0/chat/turn?id=confirm-1").json()
    assert "Confirmed" in done["card"] and "Saved as decision" in done["html"]
    assert all(x in (done, {"state": "running"}) for x in replies)
    assert store.one("SELECT count(*) AS n FROM decisions")["n"] == n + 1
    assert c.get("/p/0").text.count("Saved as decision") == 1


def test_a_page_from_before_a_restart_is_told_so(chat):
    c, _, _ = chat
    r_ = c.post("/p/0/chat/ask", data={"csrf": "old", "q": "x"}, headers={"X-Chat": "1"})
    assert r_.status_code == 403 and r_.json() == {"error": "expired"}


def test_adding_someone_by_name_searches_then_previews_and_only_a_tap_saves(store_chat):
    chat, store, p = store_chat
    ask = lambda q: unescape(chat.render(0, chat.ask("s", p, q)))  # noqa: E731
    out = ask("Add Dana Ruiz to Eastside")
    assert "Is Dana yours?" not in out.replace("&quot;", "").split("</details></div>")[-1]      # the preview is the question now
    assert "Tools it called (2)" in out and "Preview: nothing is saved yet" in out
    assert "Dana Ruiz, in Eastside (canvasser). Its 373 doors so far count for Eastside." in out
    assert r.Roster(store, rb.NS).status(48802) is None
    i = int(re.search(r'data-confirm="(\d+)"', out).group(1))
    assert "Saved as decision" in chat.confirm("s", i, True)[0].text
    assert r.Roster(store, rb.NS).person(48802)["office"] == "Eastside"
    assert "already on your roster, in Eastside" in ask("add dana ruiz to Harbor")


def test_adding_by_name_asks_which_one_warns_and_never_dead_ends(store_chat):
    chat, _, p = store_chat
    ask = lambda q: unescape(chat.render(0, chat.ask("s", p, q)))  # noqa: E731
    out = ask("add Jordan to Eastside")
    assert "Which one?" in out and out.count("<li>") == 3 and "data-confirm" not in out
    assert "already on your roster, in Northside" in ask("Add Jordan Pike to Eastside")       # the prefix set aside
    out = ask("add Alex Mendez to Eastside")
    assert "is on Lakeline Canvass's roster" in out and "stop counting for Lakeline Canvass" in out
    out = ask("add Jordan Pyke to Eastside")
    assert "Can't find someone?" in out and 'href="/p/0/roster?q=Jordan#find"' in out and "data-confirm" not in out


async def test_a_search_never_gives_more_of_a_name_than_was_typed(store_chat, programs):
    _, store, _ = store_chat
    tb = Toolbox(store=store, programs=programs, config=Config(audit_log=None, names="initial"))
    find = lambda n: t.find_accounts(tb, n, program=rb.NS)  # noqa: E731
    assert (await find("Jordan Pike"))["found"] == (await find("NSF_Jordan Pike"))["found"] == 1
    for part in ("Pike", "Jordan Pik"):
        got = await find(part)
        assert got["found"] == 0 and "Can't find someone?" in got["not_found"]


def test_a_model_that_keeps_looking_still_answers(store_chat):
    """Found on the model run: a question about why ran out of steps, and the page had nothing to show."""
    chat, _, p = store_chat

    class Digs:
        async def chat(self, messages, tools, answer_now=False):
            if answer_now:
                return {"content": "The data doesn't say why.", "tool_calls": []}
            return {"content": "", "tool_calls": [{"id": "1", "name": "data_status", "arguments": {}}]}

    chat.model = Digs()
    out = chat.ask("s", p, "why did it go up?")
    assert out[1].kind == "answer" and out[1].text == "The data doesn't say why." and len(out[1].calls) == MAX_STEPS - 1


def test_a_tool_call_with_no_program_is_about_the_program_the_page_is_on(store_chat):
    chat, _, p = store_chat

    class Forgets:
        async def chat(self, messages, tools):
            if messages[-1]["role"] == "tool":
                return {"content": messages[-1]["content"], "tool_calls": []}
            return {"content": "", "tool_calls": [{"id": "1", "name": "find_accounts", "arguments": {"name": "Jordan"}}]}

    chat.model = Forgets()
    out = chat.ask("s", p, "who is Jordan?")[1]
    assert out.calls[0]["arguments"]["program"] == rb.NS and '"found":' in out.text.replace(" ", "")
