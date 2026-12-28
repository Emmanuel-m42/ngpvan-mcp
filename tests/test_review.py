"""The review page, through a real HTTP server on a free port."""

from __future__ import annotations

import re
import threading

import httpx
import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Store

from .conftest import read_audit


@pytest.fixture
def page(demo_db, programs, audit_path, request):
    writable = getattr(request, "param", True)
    store = Store(demo_db, read_only=not writable)
    review = Review(store, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", writable)
    httpd = make_server(review, port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_address[1]}", follow_redirects=False) as c:
        yield c, review, store
    httpd.shutdown()
    httpd.server_close()
    store.close()


def _form(html: str, action: str) -> dict[str, list[str]]:
    """The hidden fields of the first form posting to `action`."""
    block = html[html.index(f'action="{action}"'):]
    block = block[: block.index("</form>")]
    out: dict[str, list[str]] = {}
    for name, value in re.findall(r'<input type=hidden name="?([\w]+)"? value="([^"]*)">', block):
        out.setdefault(name, []).append(value)
    return out


@pytest.mark.parametrize("path", ["/", "/p/0", "/p/0/chat", "/p/0/roster", "/p/0/roster?part=pick&f=1&team=3101&tag=NSF_",
                                  "/p/0/roster?part=save", "/p/0/results", "/p/0?status=all",
                                  "/p/0?q=dana", "/p/0/account/48802", "/p/0/account/60105",
                                  "/p/0/decisions", "/p/1", "/p/1/roster"])
def test_every_page_renders(page, path):
    c, _, _ = page
    resp = c.get(path)
    assert resp.status_code == 200 and "<html>" in resp.text
    assert "X-Frame-Options" in resp.headers


def test_full_names_on_the_page_and_no_coordinates(page):
    c, _, _ = page
    text = c.get("/p/0/account/48802").text
    assert "dana ruiz" in text.lower() and "41.88" not in text


def test_unknown_pages_are_404(page):
    c, _, _ = page
    assert c.get("/p/9").status_code == 404 and c.get("/nope").status_code == 404
    for gone in ("/p/0/rule", "/p/0/merges", "/p/0/groups", "/p/0/roster?part=check"):   # the suggestion pages
        assert c.get(gone).status_code == 404, gone


def test_the_account_page_shows_facts_and_no_guesses(page):
    c, _, _ = page
    text = c.get("/p/0/account/40205").text
    assert "Lists it was sent" in text and "Decide" in text
    for gone in ("Lookalikes", "Maybe a second account", "Evidence", "looks_like_yours", "probably_not_yours"):
        assert gone not in text, gone
    table = c.get("/p/0?status=all").text
    assert "Suggestion" not in table and "possible second account" not in table


def test_a_post_without_the_form_secret_is_refused(page):
    c, _, store = page
    resp = c.post("/p/0/apply", data={"action": "ours", "uid": "48802", "office": "Eastside", "reason": "x"})
    assert resp.status_code == 403
    assert store.one("SELECT count(*) AS n FROM roster WHERE van_user_id = 48802")["n"] == 0


def test_preview_then_apply_merges_and_logs(page, audit_path):
    c, review, store = page
    tess = store.one("SELECT person_id FROM roster WHERE van_user_id = 40202")["person_id"]
    data = {"csrf": review.csrf, "action": "merge", "uid": "40205", "person_id": str(tess),
            "reason": "replacement account after a lost password"}
    preview = c.post("/p/0/preview", data=data)
    assert preview.status_code == 200 and "Not VAN." in preview.text
    assert store.one("SELECT count(*) AS n FROM roster WHERE van_user_id = 40205")["n"] == 0  # preview writes nothing
    resp = c.post("/p/0/apply", data=_form(preview.text, "/p/0/apply"))
    assert resp.status_code == 303 and "applied" in resp.headers["location"]
    assert store.one("SELECT person_id FROM roster WHERE van_user_id = 40205")["person_id"] == tess
    d = store.one("SELECT * FROM decisions ORDER BY decision_id DESC LIMIT 1")
    assert d["via"] == "review_page" and d["reviewer"] == "Gil M."
    assert read_audit(audit_path)[-1]["tool"] == "review_page:merge"


def test_apply_refuses_a_token_from_another_decision(page):
    c, review, store = page
    data = {"csrf": review.csrf, "action": "ours", "uid": "48802", "office": "Eastside", "reason": "new hire"}
    fields = _form(c.post("/p/0/preview", data=data).text, "/p/0/apply")
    fields["office"] = ["Harbor"]
    resp = c.post("/p/0/apply", data=fields)
    assert resp.status_code == 400 and "preview it again" in resp.text
    assert store.one("SELECT count(*) AS n FROM roster WHERE van_user_id = 48802")["n"] == 0


def test_undo_from_the_decision_log(page, programs):
    c, review, store = page
    ns = next(p for p in programs if p.name == rb.NS)
    did = r.apply_decision(store, r.plan_decision(store, ns, "not_ours", [71412]), "client login", "Gil M.", via="test")
    fields = {"csrf": review.csrf, "action": "undo", "decision_id": str(did), "reason": "wrong account"}
    preview = c.post("/p/0/preview", data=fields)
    assert f"Undo decision {did}" in preview.text
    assert c.post("/p/0/apply", data=_form(preview.text, "/p/0/apply")).status_code == 303
    assert store.one("SELECT count(*) AS n FROM roster WHERE van_user_id = 71412")["n"] == 0


@pytest.mark.parametrize("page", [False], indirect=True)
def test_read_only_page_previews_but_never_applies(page):
    c, review, store = page
    data = {"csrf": review.csrf, "action": "ours", "uid": "48802", "office": "Eastside", "reason": "new hire"}
    preview = c.post("/p/0/preview", data=data)
    assert "Decisions are off" in preview.text and 'action="/p/0/apply"' not in preview.text
    assert c.post("/p/0/apply", data=data).status_code == 400


def test_the_command_refuses_writes_on_a_real_database(capsys, tmp_path):
    from ngpvan_mcp.cli import review_main

    config = tmp_path / "cfg.toml"
    config.write_text(f'[audit]\npath = "{tmp_path / "a.jsonl"}"\n')
    assert review_main(["--config", str(config), "--writes"]) == 2
    assert "record_roster_decision = true" in capsys.readouterr().err


def test_the_program_page_opens_the_chat_and_old_flow_addresses_move(page):
    c, _, _ = page
    resp = c.get("/p/0")
    assert resp.status_code == 200 and 'class="on" data-tab=chat href="/p/0">Chat' in resp.text and "ngpvan_chat_0=" in resp.headers["set-cookie"]
    assert c.get("/p/0/flow/start").headers["location"] == "/p/0/roster?part=pick"
    assert c.get("/p/0/flow/results").headers["location"] == "/p/0/results"
