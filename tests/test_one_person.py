"""A question about one person, or one office, is answered about them alone: the numbers, why they count, the warnings and the
cards, whatever wider counts the model looked at on the way."""

from __future__ import annotations

import json

import pytest

from ngpvan_mcp import tools as t
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.server import NAMES_PEOPLE, THEY
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox, ToolInputError

DAY, LENA, THEO = "2026-10-15", 40204, 40307


@pytest.fixture
def store():
    s = Store(demo_store_path("standard"))
    yield s
    s.close()


@pytest.fixture
def tb(store, programs):
    return Toolbox(store=store, programs=programs, config=Config(audit_log=None, names="initial"))


async def _one(tb, person, **kw):
    return await t.program_results(tb, DAY, program=rb.NS, person=person, **kw)


async def test_one_persons_doors_are_told_by_the_office_that_got_them(tb):
    for asked in ("Lena", "lena v.", "Lena Voss", str(LENA)):
        x = await _one(tb, asked)
        rows = [d for d in tr.counted("standard", start=DAY) if d["CanvassedBy"] == LENA]
        assert x["person"] == "Lena V." and x["counted"]["doors"] == len(rows) == 83
        assert x["answer_lines"][1] == "43 count for Eastside and 40 count for Harbor."
        assert x["counted_because"]["made_on_account_pages"] == {"Eastside": 1}
        assert x["counted_because"]["doors_in_precincts_of"] == ["Eastside", "Harbor"]
        assert x["precincts"]["warnings"] == [] and "ask_about" not in x["roster_review"]
        said = json.dumps(x)
        assert "Theo" not in said and "Omar" not in said and "Dana" not in said
    assert (await _one(tb, "Lena", office="Harbor"))["counted"]["doors"] == 83          # an office named beside them hides nothing


async def test_a_person_with_doors_out_of_target_has_their_lists_warning_and_no_other(tb):
    x = await _one(tb, "Theo Brandt")
    assert x["answer_lines"] == ["Theo B. on Oct 15: no doors counted.",
                                 "62 doors were out of target precinct, so they don't count."]
    (w,) = x["precincts"]["warnings"]
    assert w["what"].startswith("All 120 doors on list 35536745-88712 (Harbor turf 12) are in precinct 510, out of target.")
    assert x["precincts"]["out_of_target_precinct"]["doors"] == 62


async def test_someone_not_on_the_roster_counts_for_nothing_and_is_the_one_asked_about(tb):
    x = await _one(tb, "Dana Ruiz")
    assert x["counted"]["doors"] == 0 and "isn't on the roster" in x["answer_lines"][0]
    assert [a["van_user_id"] for a in x["roster_review"]["ask_about"]] == [48802] and "counted_because" not in x


async def test_a_name_that_fits_several_or_nobody_is_asked_about(tb):
    with pytest.raises(ToolInputError, match="matches 2 accounts.*Ask which one"):
        await _one(tb, "Jordan L.")
    with pytest.raises(ToolInputError, match="No account in the committee matches"):
        await _one(tb, "Zebulon")
    with pytest.raises(ToolInputError, match="No account in the committee matches"):
        await _one(tb, "Lena Vargas")          # a last name nobody has isn't taken for someone else


async def test_every_tool_that_names_people_says_how_to_refer_to_them(tb, programs):
    from mcp import Client

    from ngpvan_mcp.server import build_server
    async with Client(build_server(Config(audit_log=None), tb.store, programs, AuditLog(None))) as client:
        for name, args in {"program_results": {"start_date": DAY}, "roster": {}, "find_accounts": {"name": "Lena"},
                           "accounts_to_review": {}, "account_card": {"van_user_id": LENA}, "canvasser_pace": {"start_date": DAY},
                           "goal_progress": {"start_date": DAY}}.items():
            assert name in NAMES_PEOPLE
            got = json.loads((await client.call_tool(name, args | {"program": rb.NS})).content[0].text)
            assert next(iter(got.items())) == ("how_to_refer_to_people", THEY)
