"""Who the review page answers, and that one preview saves once."""

from __future__ import annotations

import re
import socket
import threading

import httpx
import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp import tools as t
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.review import Review, make_server, serve
from ngpvan_mcp.store import Store

DANA = 48802
OURS = {"action": "ours", "uid": str(DANA), "office": "Eastside", "reason": "new hire"}
NOT = {"action": "not_ours", "uid": str(DANA), "reason": "left"}


@pytest.fixture
def web(programs, audit_path, request):
    store = Store(demo_store_path("standard"))
    review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True)
    httpd = make_server(review, port=0, **getattr(request, "param", {}))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", timeout=60) as c:
        yield c, review, store
    httpd.shutdown()
    httpd.server_close()
    store.close()


def _token(c, review, form, **kw):
    page = c.post("/p/0/preview", data={"csrf": review.csrf, **form}, **kw)
    return {"csrf": review.csrf, **form, "token": re.search(r'name="token" value="(\w+)"', page.text).group(1)}


def _saved(store, action):
    return store.one("SELECT count(*) AS n FROM decisions WHERE action = ?", action)["n"]


# -- who it answers --------------------------------------------------------------


@pytest.mark.parametrize("path", ["/", "/p/0/roster", "/static/accounts.webp", "/p/0/chat/turn?id=x"])
def test_another_sites_name_is_refused(web, path):
    c, review, _ = web
    got = c.get(path, headers={"Host": "evil.example"})
    assert got.status_code == 403 and review.csrf not in got.text and "--allow-host" in got.text


@pytest.mark.parametrize("name", ["localhost", "127.0.0.1:9000", "[::1]:8765", "LOCALHOST:8765"])
def test_its_own_names_are_answered(web, name):
    assert web[0].get("/p/0/decisions", headers={"Host": name}).status_code == 200


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://localhost:3000", "https://maps.example.org"])
def test_a_post_from_another_site_is_refused_even_with_the_forms_secret(web, origin):
    c, review, store = web
    form = _token(c, review, OURS)
    assert c.post("/p/0/apply", data=form, headers={"Origin": origin}).status_code == 403
    assert _saved(store, "ours") == 0
    port = c.base_url.port
    assert c.post("/p/0/apply", data=form, headers={"Origin": f"http://127.0.0.1:{port}"}).status_code == 303


@pytest.mark.parametrize("web", [{"allow_hosts": ["maps.example.org", "other.example.org"]}], indirect=True)
def test_an_allowed_host_works_through_a_proxy_that_changes_host_or_keeps_it(web):
    c, review, store = web
    port = c.base_url.port
    # a proxy that says it's localhost and passes the browser's Origin on, then one that keeps the name
    for host in (f"localhost:{port}", "maps.example.org"):
        h = {"Host": host, "Origin": "https://maps.example.org"}
        assert c.get("/p/0/roster", headers=h).status_code == 200
        assert c.post("/p/0/preview", data={"csrf": review.csrf, **OURS}, headers=h).status_code == 200
    assert c.post("/p/0/apply", data=_token(c, review, OURS, headers=h), headers=h).status_code == 303
    assert _saved(store, "ours") == 1
    assert c.get("/", headers={"Host": "evil.example"}).status_code == 403
    assert c.post("/p/0/preview", data={"csrf": review.csrf, **NOT}, headers=h | {"Origin": "https://evil.example"}).status_code == 403


def test_an_open_address_is_warned_about(programs, monkeypatch, capsys, audit_path):
    from ngpvan_mcp import review as page

    monkeypatch.setattr(page._Server, "serve_forever", lambda self: None)
    for host, warned in (("127.0.0.1", False), ("0.0.0.0", True)):
        store = Store(demo_store_path())
        serve(store, programs, Config(audit_log=None), AuditLog(audit_path), host=host, port=0, reviewer="me", writable=True)
        err = capsys.readouterr().err
        assert ("no sign in" in err and "--allow-host" in err) is warned
        store.close()


def test_allow_host_takes_names_only(capsys):
    from ngpvan_mcp.cli import review_main

    assert review_main(["--demo", "--allow-host", "https://maps.example.org/"]) == 2
    assert "just the name" in capsys.readouterr().err


# -- headers -----------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/", "/p/0", "/p/0/roster", "/static/accounts.webp", "/p/0/chat/turn?id=x", "/nope"])
def test_every_reply_has_the_safety_headers(web, path):
    h = web[0].get(path).headers
    assert h["X-Content-Type-Options"] == "nosniff" and h["X-Frame-Options"] == "DENY"
    csp = h["Content-Security-Policy"]
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in re.search(r"script-src [^;]+", csp).group(0)


# -- one preview saves once --------------------------------------------------------


@pytest.mark.parametrize("form,action", [(OURS, "ours"), (NOT, "not_ours")])
def test_six_confirms_at_once_save_once(web, form, action):
    c, review, store = web
    ready, got = _token(c, review, form), []
    taps = [threading.Thread(target=lambda: got.append(httpx.post(f"{c.base_url}/p/0/apply", data=ready, timeout=60).status_code))
            for _ in range(6)]
    for x in taps:
        x.start()
    for x in taps:
        x.join()
    assert sorted(got) == [303, 400, 400, 400, 400, 400] and _saved(store, action) == 1


def test_a_stale_preview_doesnt_save_over_a_newer_answer(web):
    c, review, store = web
    ours, not_ours = _token(c, review, OURS), _token(c, review, NOT)
    assert c.post("/p/0/apply", data=not_ours).status_code == 303
    late = c.post("/p/0/apply", data=ours)
    assert late.status_code == 400 and "changed since the preview" in late.text
    assert r.Roster(store, rb.NS).status(DANA) == "not_ours"


def test_a_preview_of_someone_else_still_saves(web):
    c, review, store = web
    dana, jamie = _token(c, review, OURS), _token(c, review, OURS | {"uid": "48801"})
    assert [c.post("/p/0/apply", data=x).status_code for x in (dana, jamie)] == [303, 303]


async def test_a_stale_token_is_refused_over_mcp_too(programs):
    tb = t.Toolbox(Store(demo_store_path("standard")), programs, Config(audit_log=None, writes={"record_roster_decision": True}))
    ask = {"program": rb.NS, "van_user_ids": [DANA], "reason": "why", "reviewer": "Gil M."}
    first = await t.record_roster_decision(tb, action="not_ours", **ask)
    go = {"dry_run": False, "confirm_token": first["confirm_token"]}
    assert (await t.record_roster_decision(tb, action="not_ours", **ask, **go))["applied"]
    with pytest.raises(t.ToolInputError, match="dry_run=true first"):
        await t.record_roster_decision(tb, action="not_ours", **ask, **go)


# -- odd addresses -------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/p/\u00b2", "/p/0/account/\u00b2", "/p/0/account/" + "9" * 30, "/p/0/account/" + "9" * 5000,
                                  "/p/" + "9" * 5000, "/p/0/account/\u0663"])
def test_an_odd_number_in_the_address_is_a_404(web, path):
    with socket.create_connection(("127.0.0.1", web[0].base_url.port), timeout=20) as s:
        s.sendall(f"GET {path} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode("latin-1", "replace") if "\u0663" not in path
                  else b"GET /p/0/account/\xd9\xa3 HTTP/1.0\r\nHost: localhost\r\n\r\n")
        assert s.recv(100).split(b"\r\n")[0].split()[1] == b"404"


@pytest.mark.parametrize("form", [{"action": "undo", "decision_id": "9" * 30, "reason": "x"}, {"action": "ours", "uid": "9" * 30, "reason": "x"},
                                  {"action": "merge", "uid": "\u00b2", "reason": "x"}])
def test_an_odd_number_in_a_form_is_answered(web, form):
    c, review, _ = web
    assert "Can&#x27;t do that" in c.post("/p/0/preview", data={"csrf": review.csrf, **form}).text


def test_an_odd_number_in_a_search_is_ignored(web):
    assert web[0].get("/p/0/roster", params={"pick": ["\u00b2", "9" * 5000], "q": "dana"}).status_code == 200


def test_an_account_with_no_doors_says_so(web):
    c, _, store = web
    none = store.one("SELECT u.van_user_id AS u FROM van_users u JOIN roster r USING (van_user_id) LEFT JOIN contacts c ON "
                     "c.canvassed_by = u.van_user_id WHERE r.program = ? AND c.contact_id IS NULL", rb.NS)["u"]
    page = c.get(f"/p/0/account/{none}").text
    assert "No doors yet." in page and "0 doors on 0 days" not in page
