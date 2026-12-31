"""A roster file for two programs is two decisions, one each, so each program can undo its own."""

from __future__ import annotations

import json
import threading

import httpx
import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.cli import import_rows, pull_main
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.review import Review, make_server
from ngpvan_mcp.store import Store

DANA = 48802
ROWS = [{"program": rb.NS, "first_name": "Dana", "last_name": "Ruiz", "office": "Eastside", "van_user_id": str(DANA)},
        {"program": rb.LL, "first_name": "Jamie", "last_name": "Cole", "office": "Lakeline", "van_user_id": "48801"}]


@pytest.fixture
def s():
    store = Store(demo_store_path("standard"))
    yield store
    store.close()


def _does(s, p, action, uids=None, **kw):
    return r.apply_decision(s, r.plan_decision(s, p, action, uids, **kw), "why", "Gil M.", via="test")


def _combined(s) -> int:
    """An import of two programs logged as one, as earlier versions did."""
    ids = [x["decision_id"] for x in s.rows("SELECT decision_id FROM decisions ORDER BY 1")]
    s.import_roster(ROWS, "Gil M.", "both programs")
    new = [x for x in s.rows("SELECT * FROM decisions ORDER BY decision_id") if x["decision_id"] not in ids]
    keep = new[0]["decision_id"]
    join = lambda k: json.dumps([y for x in new for y in json.loads(x[k])])  # noqa: E731
    with s.tx() as db:
        db.execute("UPDATE decisions SET program = ?, accounts = ?, changes = ? WHERE decision_id = ?",
                   (f"{rb.LL}, {rb.NS}", join("accounts"), join("changes"), keep))
        for x in new[1:]:
            db.execute("DELETE FROM decisions WHERE decision_id = ?", (x["decision_id"],))
    return keep


def test_each_program_undoes_its_own_half(s, programs):
    ns, ll = programs
    assert import_rows(s, "roster", ROWS, "Gil M.", programs) == 2
    mine = s.rows("SELECT * FROM decisions WHERE action = 'import' ORDER BY decision_id DESC LIMIT 2")
    assert {d["program"] for d in mine} == {rb.NS, rb.LL} and all(len(json.loads(d["accounts"])) == 1 for d in mine)
    _does(s, ns, "undo")
    assert r.Roster(s, ns).status(DANA) is None and r.Roster(s, ll).status(48801) == "ours"
    _does(s, ll, "undo")
    assert r.Roster(s, ll).status(48801) is None


def test_an_older_decision_waits_for_the_import_after_it(s, programs):
    ns = programs[0]
    first = _does(s, ns, "not_ours", [DANA])
    import_rows(s, "roster", ROWS, "Gil M.", programs)
    with pytest.raises(r.DecisionError, match="changed the same accounts later; undo it first"):
        r.plan_decision(s, ns, "undo", decision_id=first)
    _does(s, ns, "undo")
    assert r.Roster(s, ns).status(DANA) == "not_ours"          # as it stood before the import
    _does(s, ns, "undo", decision_id=first)
    assert r.Roster(s, ns).status(DANA) is None


def test_an_import_an_older_version_logged_as_one_says_it_cant_be_undone(s, programs):
    ns, ll = programs
    first = _does(s, ns, "not_ours", [DANA])
    both = _combined(s)
    for p in (ns, ll):
        for did in (both, None):           # asked for by number, or as the latest
            with pytest.raises(r.DecisionError, match=f"decision {both} is an import of more than one program.*can't be undone"):
                r.plan_decision(s, p, "undo", decision_id=did)
    with pytest.raises(r.DecisionError, match=f"decision {both}.*can't be undone"):
        r.plan_decision(s, ns, "undo", decision_id=first)
    assert r.Roster(s, ns).status(DANA) == "ours" and r.Roster(s, ll).status(48801) == "ours"
    later = _does(s, ns, "not_ours", [DANA])                      # what to do instead still works, and undoes
    _does(s, ns, "undo", decision_id=later)
    assert r.Roster(s, ns).status(DANA) == "ours"


def test_the_decisions_page_lists_it_with_no_undo(s, programs, audit_path):
    both = _combined(s)
    httpd = make_server(Review(s, programs, Config(audit_log=None), AuditLog(audit_path), "Gil M.", True), port=0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        for n in (0, 1):
            page = httpx.get(f"http://127.0.0.1:{httpd.server_address[1]}/p/{n}/decisions", timeout=120).text
            card = page[page.index(f"id=d{both}"):].split('<div class="card dec"')[0]
            assert "can't be undone" in card.replace("&#x27;", "'") and "<form" not in card
    finally:
        httpd.shutdown()
        httpd.server_close()


HEAD = "program,person,first_name,last_name,office,van_user_id,role\n"


@pytest.mark.parametrize("kind,text,said", [
    ("roster", HEAD + "Yours,a,A,B,North,1,canvasser\nYuors,b,C,D,North,2,canvasser\n",
     "row 2: no program named 'Yuors'. This config has: Yours"),
    ("roster", HEAD + "Yours,a,A,B,North,1,canvasser\nYours,b,C,D,Nroth,2,canvasser\n",
     "row 2: 'Nroth' isn't an office of Yours: North, South"),
    ("roster", HEAD + "Yours,a,A,B,North,1,canvasser\nYours,b,C,D,North,2,boss\n",
     "row 2: role is canvasser or organizer, not 'boss'"),
    ("roster", HEAD + "Yours,a,A,B,North,1,canvasser\nYours,b,C,D,North,2x,canvasser\n", "row 2: van_user_id is a number, not '2x'"),
    ("goals", "program,office,date,doors\nYours,Nroth,2026-10-07,120\n", "row 1: 'Nroth' isn't an office of Yours"),
    ("exclusions", "program,kind,office,date,floor,reason\nYuors,training_day,North,2026-10-10,10,x\n", "no program named 'Yuors'")])
def test_a_wrong_name_is_refused_plainly_and_nothing_is_loaded(tmp_path, capsys, kind, text, said):
    (tmp_path / "c.toml").write_text(f'[store]\npath = "{tmp_path / "db.sqlite"}"\n[[programs]]\nname = "Yours"\n'
                                     'committee_id = 1\noffices = ["North", "South"]\n')
    (tmp_path / "f.csv").write_text(text)
    assert pull_main(["--config", str(tmp_path / "c.toml"), "import", kind, str(tmp_path / "f.csv")]) == 2
    err = capsys.readouterr().err
    assert said in err and "Traceback" not in err
    s = Store(tmp_path / "db.sqlite")
    assert not any(s.rows(f"SELECT 1 AS x FROM {t}") for t in ("people", "roster", "decisions", "goals", "exclusions"))
