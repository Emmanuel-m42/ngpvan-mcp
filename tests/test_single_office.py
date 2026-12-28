"""A program with one office: every account its prefix picks is that office's, so its doors have an office to count for."""

from __future__ import annotations

import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp import tools as t
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.evals import engine
from ngpvan_mcp.store import Store


def test_the_counts_match_the_labels_in_every_state_for_both_programs():
    got = engine.never_counted_without_confirmation()
    assert got["all_match"], got
    assert {k: v["counted"] for k, v in got.items() if k.endswith(rb.NS)} == {
        f"standard/{rb.NS}": 16347, f"initial/{rb.NS}": 15009, f"curated/{rb.NS}": 16720}


@pytest.mark.anyio
async def test_a_prefix_account_is_in_the_programs_only_office(programs, config):
    tb = t.Toolbox(Store(demo_store_path("standard")), programs, config)
    got = await t.program_results(tb, "2026-10-15", program=rb.LL)
    office = await t.program_results(tb, "2026-10-15", program=rb.LL, office="Lakeline")
    assert got["counted"]["doors"] == office["counted"]["doors"] > 0


def test_a_program_with_one_office_gives_every_prefix_account_and_its_doors_that_office(programs):
    s = Store(demo_store_path("standard"), read_only=True)
    lakeline = programs[1]
    ro = r.Roster(s, lakeline, rule=rb.LL_RULE)
    assert lakeline.offices == ("Lakeline",) and ro.by_rule
    assert {ro.person(u)["office"] for u in ro.by_rule} == {"Lakeline"}
    doors = [a for a in r.Counter(s, programs).classify(rb.LL, "2026-09-01", "2026-10-31") if a.counted]
    assert {a.row["canvassed_by"] for a in doors} <= ro.by_rule and {a.office for a in doors} == {"Lakeline"}
    s.close()


def test_a_program_with_several_offices_leaves_a_prefix_account_without_one(store, programs):
    ro = r.Roster(store, programs[0], rule={"prefix": "NSF_"})
    assert len(programs[0].offices) > 1 and ro.by_rule
    assert all(ro.person(u)["office"] is None for u in ro.by_rule)
