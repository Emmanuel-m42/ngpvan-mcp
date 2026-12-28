"""Who the review page answers, and that one preview saves once."""

from __future__ import annotations

import pytest

from ngpvan_mcp import tools as t
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.store import Store

DANA = 48802


# -- one preview saves once --------------------------------------------------------


async def test_a_stale_token_is_refused_over_mcp_too(programs):
    tb = t.Toolbox(Store(demo_store_path("standard")), programs, Config(audit_log=None, writes={"record_roster_decision": True}))
    ask = {"program": rb.NS, "van_user_ids": [DANA], "reason": "why", "reviewer": "Gil M."}
    first = await t.record_roster_decision(tb, action="not_ours", **ask)
    go = {"dry_run": False, "confirm_token": first["confirm_token"]}
    assert (await t.record_roster_decision(tb, action="not_ours", **ask, **go))["applied"]
    with pytest.raises(t.ToolInputError, match="dry_run=true first"):
        await t.record_roster_decision(tb, action="not_ours", **ask, **go)
