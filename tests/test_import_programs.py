"""A roster file for two programs is two decisions, one each, so each program can undo its own."""

from __future__ import annotations

import json

import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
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
