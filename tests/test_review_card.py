"""Review in the chat: a card of the accounts waiting, where a tap only previews and Confirm saves, a link to the
Roster tab filtered to them, and a page that fits a phone."""

from __future__ import annotations

import anyio

from ngpvan_mcp import roster as r
from ngpvan_mcp import tools as t
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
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


def test_plural_words():
    from ngpvan_mcp.names import plural
    assert plural(1, "account") == "1 account" and plural(14, "account") == "14 accounts"
    assert plural(1, "person", "people") == "1 person" and plural(1200, "door") == "1,200 doors"
