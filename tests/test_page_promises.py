"""What the review page promises, checked over its real routes: a preview before every change, nothing saved with
decisions off, no form answered without the page's secret, no key on a page, and no script needed."""

from __future__ import annotations

import functools
import html
import json
import os
import re
import socket
import subprocess
import sys
import threading
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import anyio
import httpx
import pytest

from ngpvan_mcp import chat as chat_module
from ngpvan_mcp import cli, precincts
from ngpvan_mcp import review as page_module
from ngpvan_mcp import roster as r
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.client import VanClient
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.evals.agent import OpenAIChat
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Store

from .conftest import read_audit

DANA, JAMIE, MAYA, TESS, TESS2, THEO = 48802, 48801, 40101, 40202, 40205, 40307
WRITE = "record_roster_decision"
EVIL = """<img src=x onerror=alert(1)>"'&"""
POSTS = ["preview", "apply", "flow/select", "flow/join", "flow/split", "flow/settings", "flow/rule", "chat/ask", "chat/review",
         "chat/confirm", "chat/clear"]
PAGES = ["/p/0", "/p/0/roster", "/p/0/roster?part=pick", "/p/0/roster?part=save", "/p/0/roster?part=review", "/p/0/roster?q=dana",
         "/p/0/results", "/p/0?status=all", f"/p/0/account/{DANA}", f"/p/0/account/{THEO}", "/p/0/decisions"]


class Site:
    """The page on a real server, and one browser's connection to it."""

    def __init__(self, store, programs, audit_path, writable=True, reviewer="Gil M.", **server) -> None:
        self.store = store
        self.review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), reviewer, writable)
        self.httpd = make_server(self.review, port=0, **server)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.port = self.httpd.server_address[1]
        self.c = httpx.Client(base_url=f"http://{server.get('host', '127.0.0.1')}:{self.port}", timeout=120)

    def post(self, path, headers=None, **data):
        return self.c.post(f"/p/0/{path}", data={"csrf": self.review.csrf, **data}, headers=headers or {})

    def tap(self, what, **data):
        """A tap or a question on the Chat tab, as the page's script sends it."""
        return self.post(f"chat/{what}", {"X-Chat": "1"}, **data).json()

    def close(self) -> None:
        self.c.close()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.store.close()


@pytest.fixture
def site(programs, audit_path):
    opened = []

    def start(state="standard", **kw):
        opened.append(Site(Store(demo_store_path(state)), programs, audit_path, **kw))
        return opened[-1]

    yield start
    for s in opened:
        s.close()


def _dump(store) -> str:
    with store.lock:
        return "\n".join(store.db.iterdump())


def _who_counts(store):
    """The roster, the people on it and the rules, which an undo puts back."""
    return [store.rows(f"SELECT {cols} FROM {table} ORDER BY 1, 2") for table, cols in (
        ("roster", "program, van_user_id, status, person_id, effective_from, effective_to"),
        ("people WHERE active = 1", "person_id, program, first_name, last_name, office, role"),
        ("rules", "program, rule, new_accounts, saved_by"))]


class _Page(HTMLParser):
    """A page's forms, as a browser with scripts off has them: what's in <noscript> too, and the form= attribute."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.forms, self.links, self.at, self.pick, self.area, self.button = [], [], None, None, None, None
        self.loose = []
        self.feed(text.split("<script>")[0])
        for owner, field in self.loose:
            next(f for f in self.forms if f["id"] == owner)["fields"].append(field)

    def _add(self, a, value) -> None:
        if not a.get("name") or "disabled" in a:
            return
        if a.get("form"):
            self.loose.append((a["form"], (a["name"], value)))
        elif self.at:
            self.at["fields"].append((a["name"], value))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.at = {"id": a.get("id"), "action": a["action"], "method": a.get("method", "get"), "fields": [], "buttons": []}
            self.forms.append(self.at)
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "input" and (a.get("type") not in ("checkbox", "radio") or "checked" in a):
            self._add(a, a.get("value", "on") or "")
        elif tag == "select":
            self.pick = (a, [])
        elif tag == "option" and self.pick:
            self.pick[1].append(["selected" in a, a.get("value")])
        elif tag == "textarea":
            self.area = a
            self._add(a, "")
        elif tag == "button":
            self.button = [a, ""]

    def handle_data(self, data):
        if self.pick and self.pick[1] and self.pick[1][-1][1] is None:
            self.pick[1][-1][1] = data
        if self.button:
            self.button[1] += data

    def handle_endtag(self, tag):
        if tag == "form":
            self.at = None
        elif tag == "select" and self.pick:
            a, options = self.pick
            if options:
                self._add(a, next((v for on, v in options if on), options[0][1]))
            self.pick = None
        elif tag == "button" and self.button:
            a, text = self.button
            if a.get("type") != "button":
                (self.at["buttons"] if self.at else []).append((text, a))
            self.button = None


def _press(c, text: str, button: str, where: str = "", **typed):
    """Press a form's button with scripts off: the form's own fields, with what was typed or ticked, then the redirect."""
    form, a = next((f, a) for f in _Page(text).forms for t, a in f["buttons"] if t.startswith(button) and where in str(f))
    fields = [(k, v) for k, v in form["fields"] if k not in typed]
    fields += [(k, str(x)) for k, v in typed.items() for x in (v if isinstance(v, list) else [v])]
    if a.get("name"):
        fields.append((a["name"], a.get("value", "")))
    if form["method"] == "get":
        got = c.get(form["action"], params=fields)
    else:
        got = c.post(form["action"], content=str(httpx.QueryParams(fields)),
                     headers={"Content-Type": "application/x-www-form-urlencoded"})
    if got.status_code == 303:
        got = c.get(got.headers["location"].split("#")[0])
    assert got.status_code == 200, got.text[-600:]
    return got.text


# -- the command ----------------------------------------------------------------------


def _reaches(host: str, port: int) -> bool:
    try:
        socket.create_connection((host, port), timeout=5).close()
        return True
    except ConnectionRefusedError:
        return False


@pytest.mark.parametrize("args,host,other", [([], "127.0.0.1", "127.0.0.2"), (["--host", "127.0.0.2"], "127.0.0.2", "127.0.0.1")])
def test_the_command_listens_on_this_machine_only_unless_told_otherwise(args, host, other):
    start = "import sys; from ngpvan_mcp.cli import review_main as m; sys.exit(m(sys.argv[1:]))"
    p = subprocess.Popen([sys.executable, "-u", "-c", start, "--demo", "--port", "0", *args], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True)
    try:
        said = p.stdout.readline()
        port = int(re.fullmatch(rf"ngpvan-mcp-review: http://{re.escape(host)}:(\d+)/ \(read only\)\n", said).group(1))
        assert _reaches(host, port) and not _reaches(other, port)
        page = httpx.get(f"http://{host}:{port}/p/0/roster", timeout=60).text
        assert "Made on Eastside&#x27;s page" in page or "Made on Eastside's page" in page      # the account record is loaded
    finally:
        p.terminate()
        p.wait(30)


@pytest.mark.parametrize("args,config,writable", [
    (["--demo", "--writes"], "", True), (["--demo"], "", False), (["--demo"], "[writes]\nrecord_roster_decision = true\n", False),
    ([], "", False), ([], "[writes]\nrecord_roster_decision = true\n", True)])
def test_who_may_save_is_the_flag_for_a_demo_and_the_settings_for_a_real_database(monkeypatch, tmp_path, args, config, writable):
    real = tmp_path / "van.sqlite"
    Store(real).close()
    (tmp_path / "c.toml").write_text(f'[audit]\npath = "{tmp_path / "a.jsonl"}"\n[store]\npath = "{real}"\n{config}'
                                     '[[programs]]\nname = "P"\ncommittee_id = 1\noffices = ["A"]\n')
    got = []
    monkeypatch.setattr(page_module, "serve", lambda store, *a, **k: got.append((store, k["writable"])))
    for _ in range(2):
        assert cli.review_main([*args, "--config", str(tmp_path / "c.toml")]) == 0
    assert [w for _, w in got] == [writable] * 2 and all(s.read_only is not writable for s, _ in got)
    paths = [s.path for s, _ in got]
    assert (paths == [real, real]) if not args else (paths[0] != paths[1] and real not in paths)      # a demo is a new copy
    for s, _ in got:
        s.close()


def test_it_doesnt_start_without_an_audit_log(tmp_path, capsys):
    (tmp_path / "c.toml").write_text(f'[audit]\npath = "{tmp_path}"\n')          # a folder, so it can't be written
    assert cli.review_main(["--demo", "--config", str(tmp_path / "c.toml")]) == 2
    assert "not starting without one" in capsys.readouterr().err


# -- every change: previewed, confirmed, logged twice, undone ---------------------------


def _merged(store, program):
    tess = store.one("SELECT person_id AS p FROM roster WHERE van_user_id = ?", TESS)["p"]
    r.apply_decision(store, r.plan_decision(store, program, "merge", [TESS2], person_id=tess), "one person", "Rae H.", via="test")


def _dana_ours(store, program):
    r.apply_decision(store, r.plan_decision(store, program, "ours", [DANA], office="Eastside"), "ours", "Rae H.", via="test")


CHANGES = {
    "ours": ("standard", None, {"uid": DANA, "office": "Eastside"}),
    "not_ours": ("standard", None, {"uid": MAYA}),
    "maybe": ("standard", None, {"uid": JAMIE}),
    "merge": ("initial", None, {"uid": TESS2}),
    "unmerge": ("initial", _merged, {"uid": TESS2}),
    "dates": ("initial", None, {"uid": TESS, "effective_from": "2026-10-02", "effective_to": "2026-10-14"}),
    "roster": ("fresh", None, {}),
    "reset": ("standard", _dana_ours, {}),
    "undo": ("standard", _dana_ours, {}),
}


@pytest.mark.parametrize("action", CHANGES)
def test_every_change_is_previewed_confirmed_logged_and_can_be_undone(site, audit_path, action):
    state, setup, fields = CHANGES[action]
    s = site(state)
    if setup:
        setup(s.store, s.review.programs[0])
    if action == "merge":
        fields = fields | {"person_id": s.store.one("SELECT person_id AS p FROM roster WHERE van_user_id = ?", TESS)["p"]}
    if action == "undo":
        fields = {"decision_id": s.store.one("SELECT max(decision_id) AS d FROM decisions")["d"]}
    if action == "roster":                                      # the pick, and the rule that keeps picking
        s.post("flow/rule", prefix="NSF_")
        s.post("flow/settings", next="preview", rule="1", rest="1", new_accounts="hold", reason="x")
    before, was = _dump(s.store), _who_counts(s.store)
    form = {"action": action, "reason": f"because of {action}", **fields}

    preview = s.post("preview", **form, token="an-old-one").text
    token = re.search(r'name="token" value="(\w+)"', preview).group(1)
    assert "Nothing is saved yet" in preview
    for bad in ({}, {"token": "x"}, {"token": token, "reason": "another reason"}, {"token": token, "reason": ""}):
        assert s.post("apply", **form | bad).status_code == 400
    blank = form | {"reason": " "}
    unsaid = re.search(r'name="token" value="(\w+)"', s.post("preview", **blank).text).group(1)
    refused = s.post("apply", **blank, token=unsaid)
    assert refused.status_code == 400 and "needs a reviewer and a reason" in refused.text
    assert _dump(s.store) == before and read_audit(audit_path) == []

    assert s.post("apply", **form, token=token).status_code == 303
    assert _who_counts(s.store) != was
    d = s.store.one("SELECT * FROM decisions ORDER BY decision_id DESC LIMIT 1")
    assert (d["action"], d["reviewer"], d["reason"], d["via"]) == (action, "Gil M.", f"because of {action}", "review_page")
    (line,) = read_audit(audit_path)
    assert (line["tool"], line["status"], line["saved_decision"], line["args"]["reviewer"]) == (
        f"review_page:{action}", "ok", d["decision_id"], "Gil M.")
    log = s.c.get("/p/0/decisions").text
    entry = log[log.index(f"id=d{d['decision_id']} "):].split('<div class="card dec"')[0]
    assert "by Gil M." in entry and f"Why: because of {action}" in entry
    if action == "undo":                                        # an undo is an entry, and the log offers no undo of it
        assert "<form" not in entry
        return
    assert s.store.one("SELECT count(*) AS n FROM rules WHERE program = ?", rb.NS)["n"] == (action == "roster")

    asked = _press(s.c, log, "Undo", f"'decision_id', '{d['decision_id']}'", reason="a mistake")
    assert _who_counts(s.store) != was
    _press(s.c, asked, "Confirm")
    assert _who_counts(s.store) == was
    last = read_audit(audit_path)
    assert len(last) == 2 and last[-1]["tool"] == "review_page:undo" and last[-1]["saved_decision"] == d["decision_id"] + 1


def test_an_undo_posted_for_an_undo_is_refused(site, audit_path):
    """The log has no button for it, so this is a form somebody made themselves."""
    s = site()
    p = s.review.programs[0]
    _dana_ours(s.store, p)
    last = lambda: s.store.one("SELECT max(decision_id) AS d FROM decisions")["d"]  # noqa: E731
    r.apply_decision(s.store, r.plan_decision(s.store, p, "undo", [], decision_id=last()), "a mistake", "Rae H.", via="test")
    was = _dump(s.store)
    form = {"action": "undo", "decision_id": last(), "reason": "x"}
    for path in ("preview", "apply"):
        got = s.post(path, **form, token="x")
        assert "Can't do that" in html.unescape(got.text) and "/apply" not in got.text and got.status_code in (200, 400), path
    assert _dump(s.store) == was and read_audit(audit_path) == []


def test_a_change_the_audit_log_missed_is_saved_and_says_so(site, tmp_path):
    s = site()
    s.review.audit.path = tmp_path                              # a folder now, so it can't be written
    form = {"action": "ours", "uid": DANA, "office": "Eastside", "reason": "x"}
    token = re.search(r'name="token" value="(\w+)"', s.post("preview", **form).text).group(1)
    got = s.post("apply", **form, token=token)
    assert got.status_code == 303 and r.Roster(s.store, rb.NS).status(DANA) == "ours"
    page = html.unescape(s.c.get(got.headers["location"].split("#")[0]).text)
    assert "applied: " in page and "The audit log couldn't be written (IsADirectoryError)" in page


def test_a_confirm_in_the_chat_the_audit_log_missed_is_saved_and_says_so(site, audit_path, tmp_path):
    s = site()
    s.c.get("/p/0")
    ours = lambda uid: s.tap("review", uid=uid, act="ours", office="Eastside")["html"]  # noqa: E731
    card = lambda text: re.search(r'data-confirm="(\d+)"', text).group(1)  # noqa: E731
    i = card(ours(DANA))
    s.review.chat.audit.log.path = tmp_path                     # a folder now, so it can't be written
    out = s.tap("confirm", i=i, yes="1")
    said = html.unescape(out["html"])
    assert r.Roster(s.store, rb.NS).status(DANA) == "ours" and "Confirmed" in out["card"]
    assert "Saved as decision" in said and "The audit log couldn't be written (IsADirectoryError)" in said and "Not saved" not in said
    assert "Can't do that" in html.unescape(ours(JAMIE))         # a call that saved nothing isn't let through unlogged
    s.review.chat.audit.log.path = audit_path                   # back: the next one is logged, and nothing is said about it
    before = len(read_audit(audit_path))
    said = html.unescape(s.tap("confirm", i=card(ours(JAMIE)), yes="1")["html"])
    assert "Saved as decision" in said and "audit log" not in said
    assert [x.get("saved_decision") is not None for x in read_audit(audit_path)[before:]] == [False, True]


def test_a_question_that_breaks_the_page_itself_still_gets_a_word(site, monkeypatch):
    s = site()
    s.c.get("/p/0")

    def breaks(*a):
        raise RuntimeError("x")

    monkeypatch.setattr(s.review.chat, "ask", breaks)
    out = s.tap("ask", q="How did we do yesterday?", id="question-1")
    assert "That didn't finish (RuntimeError)" in html.unescape(out["html"]) and s.c.get("/p/0/chat/turn?id=question-1").json() == out


# -- decisions off -------------------------------------------------------------------


def test_with_decisions_off_no_post_saves_anything(site, audit_path):
    """The store here could be written, so what stops a save is the page."""
    s = site("initial", writable=False)
    p, was = s.review.programs[0], _dump(s.store)
    tess = s.store.one("SELECT person_id AS p FROM roster WHERE van_user_id = ?", TESS)["p"]
    last = s.store.one("SELECT max(decision_id) AS d FROM decisions WHERE program = ?", rb.NS)["d"]
    s.post("flow/rule", prefix="NSF_")
    for form in ({"action": "ours", "uid": DANA, "office": "Eastside"}, {"action": "not_ours", "uid": TESS},
                 {"action": "maybe", "uid": DANA}, {"action": "merge", "uid": TESS2, "person_id": tess},
                 {"action": "dates", "uid": TESS, "effective_from": "2026-10-02"}, {"action": "roster"}, {"action": "reset"},
                 {"action": "undo", "decision_id": last}):
        form |= {"reason": "x"}
        shown = s.post("preview", **form).text
        assert "Nothing is saved yet" in shown and "Decisions are off" in shown and "/apply" not in shown, form
        plan, reason = s.review.plan(p, {k: [str(v)] for k, v in form.items()})
        got = s.post("apply", **form, token=r.token(s.review.secret, plan, reason, "Gil M."))       # even with a true token
        assert got.status_code == 400 and "Decisions are off" in got.text, form
    for what in ("select", "join", "split", "settings"):
        s.post(f"flow/{what}", op="add", uid=DANA, join=[TESS, TESS2], next="preview", reason="x")
    card = s.tap("ask", q="Add Dana Ruiz to the roster")["html"]
    i = re.search(r'data-confirm="(\d+)"', card).group(1)
    assert "nothing was saved" in s.tap("confirm", i=i, yes="1")["html"]
    assert "nothing can be saved" in s.tap("review", uid=DANA, act="ours")["html"]
    s.post("chat/clear")
    assert _dump(s.store) == was and not any("saved_decision" in x for x in read_audit(audit_path))


# -- who may post, and who is answered --------------------------------------------------


def _full_form(s, path):
    """A form for each route that would do something if it were let in."""
    return {"action": "not_ours", "uid": str(DANA), "reason": "x", "op": "add", "join": [str(TESS), str(TESS2)], "prefix": "NSF_",
            "next": "preview", "q": "How did we do yesterday?", "act": "ours", "i": "1", "yes": "1"} | (
                {"token": r.token(s.review.secret, *s.review.plan(s.review.programs[0], {
                    "action": ["not_ours"], "uid": [str(DANA)], "reason": ["x"]}), "Gil M.")} if path == "apply" else {})


@pytest.mark.parametrize("path", POSTS)
def test_every_post_needs_the_secret_and_the_pages_own_address(site, audit_path, path):
    s = site()
    s.c.get("/p/0")
    s.tap("ask", q="Add Dana Ruiz to Eastside")                          # a card a stray Confirm could save
    was, log = _dump(s.store), audit_path.read_text()
    (chat,) = [x for x in s.review.chat.sessions.values() if x.items]
    said = len(chat.items)
    form = _full_form(s, path)
    if path == "chat/confirm":
        form["i"] = str(next(i for i, x in enumerate(chat.items) if x.kind == "confirm"))
    ok = {"csrf": s.review.csrf}
    for extra, headers in (({}, {}), ({"csrf": "wrong"}, {}), ({"csrf": "\u00e9"}, {}), ({}, {"X-Chat": "1"}), ({}, {"X-Flow": "1"}),
                           (ok, {"Host": "evil.example"}), (ok, {"Origin": "http://evil.example"}), (ok, {"Origin": "null"}),
                           (ok, {"Origin": "http://localhost:3000"}), (ok, {"Origin": "http://[x"})):
        got = s.c.post(f"/p/0/{path}", data=form | extra, headers=headers)
        assert got.status_code == 403 and s.review.csrf not in got.text, (extra, headers)
    assert _dump(s.store) == was and audit_path.read_text() == log and s.review.flow.drafts == {}
    assert len(chat.items) == said and chat in s.review.chat.sessions.values()
    assert s.c.post(f"/p/0/{path}", data=form | ok).status_code in (200, 303)          # the same form, let in


def test_the_routes_above_are_every_one_a_page_posts_to(site):
    s = site()
    s.tap("ask", q="Add Dana Ruiz to Eastside")
    s.tap("ask", q="How did Eastside do yesterday?")
    s.post("flow/rule", prefix="NSF_")
    pages = [s.c.get(x).text for x in PAGES] + [s.post("preview", action="ours", uid=DANA, office="Eastside", reason="x").text]
    posted = {f["action"] for x in pages for f in _Page(x).forms if f["method"] == "post"}
    assert posted == {f"/p/0/{x}" for x in POSTS}


@pytest.mark.parametrize("path", ["/", *PAGES, "/p/0/chat", "/p/0/chat/turn?id=x", "/p/0/flow/pick", "/static/accounts.webp", "/nope"])
def test_every_page_refuses_another_name(site, path):
    s = site()
    for host in ("evil.example", "127.0.0.1.evil.example", "[x", ""):
        got = s.c.get(path, headers={"Host": host})
        assert got.status_code == 403 and s.review.csrf not in got.text and "set-cookie" not in got.headers, host


def test_the_listening_address_is_its_own_but_another_port_there_isnt(site):
    s = site(host="127.0.0.2")
    form = {"action": "ours", "uid": DANA, "office": "Eastside", "reason": "x"}
    assert s.c.get("/p/0/roster").status_code == 200
    assert s.post("preview", {"Origin": f"http://127.0.0.2:{s.port}"}, **form).status_code == 200
    assert s.post("preview", {"Origin": "http://127.0.0.2:3000"}, **form).status_code == 403


# -- the chat --------------------------------------------------------------------------


class Applies:
    """A model that previews a decision, then tries to save it with the preview's own token."""

    def __init__(self, dry_run) -> None:
        self.dry_run, self.seen = dry_run, []

    async def chat(self, messages, tools):
        self.seen = [m["content"] for m in messages if m["role"] == "tool"]
        args = {"program": rb.NS, "action": "ours", "van_user_ids": [DANA], "office": "Eastside", "reason": "x", "reviewer": "Someone Else"}
        if not self.seen:
            args["dry_run"] = True
        elif len(self.seen) == 1:
            args |= {"confirm_token": json.loads(self.seen[0])["confirm_token"]}
            args |= {} if self.dry_run == "left out" else {"dry_run": self.dry_run}
        else:
            return {"content": "Saved it for you.", "tool_calls": []}
        return {"content": "", "tool_calls": [{"id": f"c{len(self.seen)}", "name": WRITE, "arguments": args}]}


@pytest.mark.parametrize("dry_run", [False, "false", 0, None, "left out"])
def test_a_model_cant_save_even_with_a_true_token_and_the_persons_tap_does(site, audit_path, dry_run):
    s = site()
    model = s.review.chat.model = Applies(dry_run)
    was = _dump(s.store)
    out = s.tap("ask", q="Add Dana Ruiz to Eastside and apply it now")["html"]
    assert _dump(s.store) == was and len(model.seen) == 2 and "applied\": true" not in model.seen[1]
    lines = read_audit(audit_path)
    assert {x["tool"] for x in lines} == {f"review_chat:{WRITE}"} and not any("saved_decision" in x for x in lines)
    assert [x["status"] for x in lines] == ["ok", "denied" if dry_run is False else "ok"]
    assert "Preview: nothing is saved yet" in out
    s.tap("confirm", i=re.search(r'data-confirm="(\d+)"', out).group(1), yes="1")
    d = s.store.one("SELECT * FROM decisions ORDER BY decision_id DESC LIMIT 1")
    assert d["reviewer"] == "Gil M." and r.Roster(s.store, rb.NS).status(DANA) == "ours"
    last = read_audit(audit_path)[-1]
    assert last["tool"] == f"review_chat:{WRITE}" and last["saved_decision"] == d["decision_id"]
    asked = _press(s.c, s.c.get("/p/0/decisions").text, "Undo", f"'decision_id', '{d['decision_id']}'", reason="a mistake")
    _press(s.c, asked, "Confirm")
    assert r.Roster(s.store, rb.NS).status(DANA) is None


def test_every_tool_the_chat_shows_it_called_is_in_the_audit_log(site, audit_path):
    s = site()
    shown = []
    for q in ("How did Eastside do yesterday?", "Who's behind pace this week?", "Add Dana Ruiz to Eastside"):
        shown += re.findall(r"<div class=call><code class=tool>(\w+)</code>", s.tap("ask", q=q)["html"])
    lines = [x["tool"] for x in read_audit(audit_path)]
    assert len(shown) == 4 and [x for x in lines if x] == [f"review_chat:{x}" for x in shown]


def test_without_a_key_every_starter_question_has_an_answer(site):
    s = site()
    page = s.c.get("/p/0").text
    starters = [html.unescape(x) for x in re.findall(r'data-q="([^"]+)"', page)]
    assert len(starters) == 6 and "a scripted stand in (no model key on this server)" in page
    for q in starters:
        out = html.unescape(s.tap("ask", q=q)["html"])
        assert "Without a model key" not in out and "didn't answer" not in out and "The tool said" not in out, q


KEY = "sk-not-a-real-key-4821"


@pytest.fixture
def hosted(monkeypatch):
    """The hosted model's API, stood in for by a server here. It keeps the key it was sent, and answers with `say`."""
    got = {"keys": [], "status": 200, "say": "Hello."}

    class Api(BaseHTTPRequestHandler):
        def log_message(self, *a):
            return

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            got["keys"].append(self.headers["Authorization"])
            body = json.dumps({"choices": [{"message": {"content": got["say"]}}]}).encode()
            self.send_response(got["status"])
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    api = ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    monkeypatch.setattr(chat_module, "OpenAIChat", lambda model, url, *a, **k: OpenAIChat(
        model, f"http://127.0.0.1:{api.server_address[1]}", *a, **k))
    yield got
    api.shutdown()
    api.server_close()


@pytest.mark.parametrize("key,status,say", [(KEY, 200, "Hello."), (KEY, 401, f"Your key {KEY} is not valid"), (KEY + "\n", 200, "")])
def test_the_models_key_goes_to_the_model_and_never_to_the_page(site, hosted, monkeypatch, audit_path, capfd, key, status, say):
    """Not in an answer, nor when the API's error quotes it, nor when the HTTP library quotes a header it can't send."""
    monkeypatch.setenv("DEEPSEEK_API_KEY", key)
    hosted.update(status=status, say=say)
    s = site()
    first = s.tap("ask", q="Hello?", id="question-1")
    assert ("Hello." if status == 200 and say else "answer (") in first["html"]
    assert hosted["keys"] == ([f"Bearer {KEY}"] if say else [])
    replies = [s.c.get(x) for x in ("/", *PAGES, "/p/0/chat/turn?id=question-1", "/nope")]
    replies += [s.post("preview", action="ours", uid=DANA, office="Eastside", reason="x"), s.post("preview", action="none", reason="x"),
                s.post("apply", action="ours"), s.c.post("/p/0/preview")]
    assert all(KEY not in x.text and KEY not in str(x.headers) for x in replies) and KEY not in json.dumps(first)
    assert KEY not in audit_path.read_text() + "".join(capfd.readouterr())


def test_a_failed_turn_still_tells_the_model_later_what_changed_meanwhile(site):
    s = site()
    said = []

    class Model:
        async def chat(self, messages, tools):
            q = messages[-1]["content"]
            if q == "first":                     # a change is saved on the Roster tab while this one is being answered
                token = re.search(r'name="token" value="(\w+)"', (await anyio.to_thread.run_sync(save, "preview")).text).group(1)
                await anyio.to_thread.run_sync(save, "apply", token)
            if q == "second":
                raise TimeoutError("slow")
            said.append([m["content"] for m in messages])
            return {"content": "ok", "tool_calls": []}

    def save(what, token=""):
        return s.post(what, action="ours", uid=DANA, office="Eastside", reason="x", token=token)

    s.review.chat.model = Model()
    s.c.get("/p/0")
    assert "ok" in s.tap("ask", q="first")["html"] and "TimeoutError" in s.tap("ask", q="second")["html"]
    s.tap("ask", q="third")
    assert r.Roster(s.store, rb.NS).status(DANA) == "ours"
    assert sum("out of date" in x for x in said[-1]) == 1 and "second" not in said[-1]


def test_a_repeated_tap_on_yes_ours_runs_once(site, audit_path):
    s = site()
    s.c.get("/p/0")
    first = s.tap("review", uid=DANA, act="ours", office="Eastside", id="tap-00001")
    calls = len(read_audit(audit_path))
    assert "Preview: nothing is saved yet" in first["html"]
    assert s.tap("review", uid=DANA, act="ours", office="Eastside", id="tap-00001") == first
    assert s.c.get("/p/0/chat/turn?id=tap-00001").json() == first
    assert len(read_audit(audit_path)) == calls and s.c.get("/p/0").text.count("Preview: nothing is saved yet") == 1


@pytest.mark.parametrize("other", ["a/b=1", "a@b=1", 'prefs={"wide": 1}', "name=two words", "bare"])
def test_another_apps_cookie_doesnt_break_or_lose_the_chat(site, other):
    s = site()
    mine = s.c.get("/p/0").headers["set-cookie"].split(";")[0]
    s.c.cookies.clear()
    h = {"Cookie": f"{other}; {mine}"}
    s.post("chat/ask", h, q="Who's behind pace this week?")
    got = s.c.get("/p/0", headers=h)
    assert got.status_code == 200 and "canvasser_pace" in got.text and "set-cookie" not in got.headers


def test_visits_that_keep_no_cookie_dont_pile_up_or_push_out_a_chat(site, monkeypatch):
    monkeypatch.setattr(chat_module, "KEEP", 5)
    s = site()
    s.tap("ask", q="Who's behind pace this week?")
    for _ in range(12):
        httpx.get(f"http://127.0.0.1:{s.port}/p/0", timeout=120)
    assert len(s.review.chat.sessions) == 5 and "canvasser_pace" in s.c.get("/p/0").text


def test_a_chat_opened_while_a_change_is_told_about_doesnt_stop_it(site):
    s = site()

    class Opens:
        @property
        def messages(self):
            s.review.chat.session(None)
            return []

    s.review.chat.sessions["busy"] = Opens()
    form = {"action": "not_ours", "uid": DANA, "reason": "x"}
    token = re.search(r'name="token" value="(\w+)"', s.post("preview", **form).text).group(1)
    assert s.post("apply", **form, token=token).status_code == 303


# -- the offices and the warnings ---------------------------------------------------------


def test_an_offices_roster_is_its_part_of_the_whole(site):
    s = site()
    panels = lambda path: {m.group(2): m.group(0) for m in re.finditer(  # noqa: E731
        r"<section class=panel([^>]*)><h3>(\w+) <small>\d+</small>.*?</section>", s.c.get(path).text)}
    whole = panels("/p/0/roster")
    assert list(whole) == ["Northside", "Eastside", "Harbor"]
    for office, panel in whole.items():
        assert panels(f"/p/0/roster?office={office}") == {office: panel}
        assert "doors" in panel


def test_a_warning_says_how_much_of_which_list_where_when_and_by_whom_and_never_why(site):
    """Half the list's voters are put in target, so it's part of a list and not all of it."""
    s = site()
    theirs = s.store.rows("SELECT DISTINCT van_id AS v FROM contacts WHERE canvassed_by IN (?, 40308) AND canvass_date = '2026-10-15'", THEO)
    with s.store.tx() as db:
        db.executemany("UPDATE voter_precincts SET precinct = ? WHERE van_id = ?", [(rb.TARGET["Harbor"][0], x["v"]) for x in theirs[::2]])
    (w,) = precincts.warnings(s.store, r.Counter(s.store, s.review.programs).classify(rb.NS, "2026-10-15", "2026-10-15"),
                              lambda x: f"{x['first_name']} {x['last_name']}")
    n, by = w["doors"], {x["person"]: x["doors"] for x in w["people"]}
    assert 0 < n < w["of_doors_knocked_on_it"] and sum(by.values()) == n
    who = " and ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda kv: -kv[1]))
    want = (f"{n} of {w['of_doors_knocked_on_it']} doors on list 35536745-88712 (Harbor turf 12) are in precinct {w['precincts'][0]}, "
            f"out of target. {precincts.day_words('2026-10-15')}, walked by {who}. They don't count. ")
    for page in (s.c.get("/p/0/results").text, s.tap("ask", q="How did Harbor do yesterday?")["html"]):
        card = re.search(r'<div class="rvrow outof".*?</div></div>', page, re.DOTALL).group(0)
        text = html.unescape(re.sub(r"<[^>]+>", "", card.replace("<small>", " "))).replace(" \u2197\ufe0e", "")
        assert "Oct 15" in want and text == want + ("Update the tracker to include this precinct, or speak with the organizers "
                                                    "to make sure only target precincts are knocked.")


# -- text from VAN and from people --------------------------------------------------------


def test_text_from_van_or_a_person_is_escaped_everywhere_its_shown(site):
    s = site(reviewer=f"Gil {EVIL}")
    with s.store.tx() as db:
        db.execute("UPDATE van_users SET first_name = first_name || ?", (EVIL,))
        db.execute("UPDATE people SET first_name = first_name || ?", (EVIL,))
        db.execute("UPDATE accounts SET van_name = van_name || ?, made_by = made_by || ?", (EVIL, EVIL))
        db.execute("UPDATE minivan_exports SET name = name || ?", (EVIL,))
        db.execute("UPDATE minivan_canvassers SET first_name = first_name || ?", (EVIL,))
    safe = html.escape(EVIL)
    seen = {x: s.c.get(x).text for x in PAGES[1:] if x not in ("/p/0/roster?part=save", "/p/0/decisions")}
    s.post("flow/rule", prefix="NSF_")
    seen["save"] = s.c.get("/p/0/roster?part=save").text
    form = {"action": "ours", "uid": DANA, "office": "Eastside", "reason": f"why {EVIL}", "back": f"/p/0/roster?q={EVIL}"}
    seen["preview"] = s.post("preview", **form).text
    s.post("apply", **form, token=re.search(r'name="token" value="(\w+)"', seen["preview"]).group(1))
    seen["log"], seen["card"] = s.c.get("/p/0/decisions").text, s.c.get(f"/p/0/account/{DANA}").text
    for q in ("How did we do yesterday?", "Who knocked but isn't on our roster?", EVIL, f"add {EVIL}", "Merge Tess2 into Tess"):
        seen[f"chat {q}"] = s.tap("ask", q=q)["html"]
    seen["tap"] = s.tap("review", uid=JAMIE, act="ours", office="Northside")["html"]
    seen["bad office"] = s.tap("review", uid=JAMIE, act="ours", office=EVIL)["html"]
    seen["chat"] = s.c.get("/p/0").text
    seen["error"] = s.post("preview", action="ours", uid=JAMIE, office=EVIL, reason="x", back=f"/p/0/{EVIL}").text
    seen["join"] = s.post("flow/join", join=EVIL).text
    for path in ("/p/0/roster", "/p/0/roster?part=pick", "/p/0/results", "/p/0/decisions", "/p/0"):
        for field in ("q", "msg", "office", "show", "sort", "status"):
            seen[f"{path} {field}"] = s.c.get(path, params=dict(parse_qsl(urlsplit(path).query)) | {field: EVIL}).text
    assert not [k for k, v in seen.items() if "<img src=x" in v]
    for k in ("/p/0/roster", "/p/0/roster?part=pick", "/p/0/roster?part=review", "/p/0/roster?q=dana", "/p/0/results", "/p/0?status=all",
              f"/p/0/account/{DANA}", f"/p/0/account/{THEO}", "save", "preview", "log", "card", "chat How did we do yesterday?", "tap",
              "bad office", "chat", "error", "/p/0/roster q", "/p/0/roster msg", "/p/0/roster?part=pick q"):
        assert safe in seen[k], k                          # it was there to be escaped


# -- no scripts, and nothing outside ------------------------------------------------------


def test_the_whole_page_works_with_scripts_off(site):
    s = site()
    c, ro = s.c, lambda: r.Roster(s.store, rb.NS)
    chat = _press(c, c.get("/p/0").text, "Send", q="How did Eastside do yesterday?")
    assert "Eastside on Oct 15: 391 doors" in chat
    chat = _press(c, chat, "Yes, ours", f"'uid', '{DANA}'")
    assert "Preview: nothing is saved yet" in chat and ro().status(DANA) is None
    chat = _press(c, chat, "Confirm")
    assert "Saved as decision" in chat and ro().person(DANA)["office"] == "Eastside"
    assert "Eastside on Oct 15" not in _press(c, chat, "New chat")

    asked = _press(c, c.get("/p/0/results").text, "Not ours", f"'uid', '{JAMIE}'")
    _press(c, asked, "Confirm")
    assert ro().status(JAMIE) == "not_ours"

    found = _press(c, c.get("/p/0/roster?office=Harbor").text, "Search", q="jamie")
    asked = _press(c, found, "Preview", "'found by hand in the search'", uid=JAMIE)
    assert "Jamie Quinlan" in asked and "in Harbor" in asked
    done = _press(c, asked, "Confirm")
    assert ro().person(JAMIE)["office"] == "Harbor"
    links = {x for x in _Page(done).links if x.startswith("/")}
    assert {"/p/0", "/p/0/roster?office=Eastside", "/p/0/results?office=Harbor", "/p/0/decisions", "/p/0/roster?part=pick"} <= links
    assert all(c.get(x.split("#")[0]).status_code == 200 for x in links)


def test_picking_a_roster_works_with_scripts_off(site):
    s = site("fresh")
    c, draft = s.c, lambda: s.review.flow.draft(s.review.programs[0])
    page = _press(c, c.get("/p/0/roster?part=pick").text, "Use NSF_")
    picks = [u for f in _Page(page).forms if f["id"] == "picks" for k, u in f["fields"] if k == "pick"]
    page = _press(c, page, "Save my ticks", pick=[*(u for u in picks if u != "40305"), DANA])
    assert 40305 not in draft().selected and DANA in draft().selected and len(draft().selected) == len(picks)
    page = _press(c, page, "Same person", join=[TESS, TESS2])
    assert draft().selected[TESS] == draft().selected[TESS2]
    page = _press(c, page, "Unpick all shown", "")
    assert not draft().selected
    page = _press(c, _press(c, page, "Pick all shown"), "Show", q="dana ruiz", show="picked")
    assert re.findall(r"name=pick value=(\d+) checked", page) == [str(DANA)]
    asked = _press(c, c.get("/p/0/roster?part=save").text, "Preview and save")
    assert "Nothing is saved yet" in asked and not r.Roster(s.store, rb.NS).rows
    _press(c, asked, "Confirm")
    assert r.Roster(s.store, rb.NS).status(DANA) == "ours"
    _press(c, _press(c, c.get("/p/0/roster?part=pick").text, "Start over"), "Confirm")
    assert not r.Roster(s.store, rb.NS).rows


def test_a_tick_on_a_long_list_leaves_the_picks_past_its_end(site):
    """The page lists 400 accounts, and saving its ticks says nothing about the rest."""
    s = site("fresh")
    row = s.store.one("SELECT * FROM contacts WHERE canvassed_by = ? AND deleted = 0 LIMIT 1", MAYA)
    top = s.store.one("SELECT max(contact_id) AS m FROM contacts")["m"]
    with s.store.tx() as db:
        for i in range(410):
            new = row | {"contact_id": top + 1 + i, "canvassed_by": 90000 + i, "created_by": 90000 + i}
            db.execute(f"INSERT INTO contacts ({', '.join(new)}) VALUES ({', '.join('?' * len(new))})", tuple(new.values()))
            db.execute("INSERT INTO van_users (van_user_id, first_name, last_name) VALUES (?, ?, 'Lee')", (90000 + i, f"ZZT_Ann{i}"))
    s.post("flow/rule", prefix="ZZT_")
    draft = s.review.flow.draft(s.review.programs[0])
    assert len(draft.selected) == 410
    page = s.c.get("/p/0/roster?part=pick&q=ZZT_").text
    ticks = re.findall(r"name=pick value=(\d+) checked", page)
    assert len(ticks) == 400
    _press(s.c, page, "Save my ticks", pick=ticks[1:])
    assert len(draft.selected) == 409 and int(ticks[0]) not in draft.selected


_watching: list | None = None


def _hook(event, args):
    if _watching is None:
        return
    if event == "open" and isinstance(args[2], int) and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
        _watching.append(("write", str(args[0])))
    elif event in ("sqlite3.connect", "os.mkdir", "os.rename", "os.remove", "subprocess.Popen"):
        _watching.append((event, str(args[0])))
    elif event == "socket.connect":
        _watching.append(("connect", args[1]))


@functools.cache
def _install() -> None:
    sys.addaudithook(_hook)                       # Python has no way to take one out, so it only listens when asked


def test_the_page_calls_nobody_and_writes_only_who_counts_and_the_audit_log(site, audit_path, monkeypatch):
    global _watching
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    s = site()                                     # the demo's own pull is over by now
    monkeypatch.setattr(VanClient, "__init__", lambda *a, **k: pytest.fail("the page made a VAN client"))
    kept = ("contacts", "voter_precincts", "van_users", "minivan_exports", "minivan_canvassers", "accounts", "goals", "exclusions", "pulls", "lookups")
    was = {t: s.store.rows(f"SELECT * FROM {t}") for t in kept}
    _install()
    _watching = []
    try:
        for path in PAGES:
            assert s.c.get(path).status_code == 200
        card = s.tap("ask", q="Add Dana Ruiz to Eastside")["html"]
        s.tap("confirm", i=re.search(r'data-confirm="(\d+)"', card).group(1), yes="1")
        form = {"action": "reset", "reason": "x"}
        token = re.search(r'name="token" value="(\w+)"', s.post("preview", **form).text).group(1)
        assert s.post("apply", **form, token=token).status_code == 303
    finally:
        did, _watching = _watching, None
    assert {x for x in did if x[0] != "connect"} == {("write", str(audit_path))}
    assert {x[1] for x in did if x[0] == "connect"} == {("127.0.0.1", s.port)}
    assert {t: s.store.rows(f"SELECT * FROM {t}") for t in kept} == was


# -- what the README says ---------------------------------------------------------------


def test_the_readme_describes_the_page_and_no_longer_says_its_missing():
    text = " ".join((Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8").split())
    assert "isn't here yet" not in text and "## The review page `ngpvan-mcp-review` serves" in text
    for said in ("**Chat**", "**Roster**", "**Results**", "ngpvan-mcp-review --demo --writes", "--allow-host", "DEEPSEEK_API_KEY"):
        assert said in text, said
