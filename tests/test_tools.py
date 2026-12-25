"""Each tool against the demo database, with expected values from the fixture's labels (evals/truth.py)."""

from __future__ import annotations

import json
import re

import pytest

from ngpvan_mcp import tools as t
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.evals import truth as tr

WEEKS = ("2026-10-05", "2026-10-16")


@pytest.mark.parametrize("state", ["initial", "curated"])
async def test_program_results_matches_the_labels(state, tb, ctb):
    box = ctb if state == "curated" else tb
    r = await t.program_results(box, *WEEKS, program="Northstar")
    assert r["counted"]["doors"] == tr.doors(state, start=WEEKS[0], end=WEEKS[1])
    assert r["counted"]["contacts"] == tr.contacts(state, start=WEEKS[0], end=WEEKS[1])
    assert r["roster_review"]["not_yet_reviewed"] == tr.unreviewed(state)
    assert "doors counted" in r["how_counted"] and "context" in r["how_counted"]
    assert "accounts on the roster" in r["how_counted"] and "not yet reviewed" in r["how_counted"]


async def test_curation_adds_doors_only_through_decisions(tb, ctb):
    before = await t.program_results(tb, *WEEKS, program=rb.NS)
    after = await t.program_results(ctb, *WEEKS, program=rb.NS)
    assert after["counted"]["doors"] > before["counted"]["doors"]
    assert after["not_counted"]["unreviewed"] < before["not_counted"]["unreviewed"]


async def test_an_office_view_keeps_program_wide_doors_apart_and_says_so(tb):
    r = await t.program_results(tb, "2026-10-12", "2026-10-16", office="Eastside")
    wide = r["not_counted_program_wide"]
    assert wide["unreviewed"] == tr.unreviewed_doors("initial", start="2026-10-12", end="2026-10-16")
    assert r["not_counted"]["unreviewed"] == 0  # unreviewed accounts have no office, so none are Eastside's
    assert "not Eastside's" in wide["note"] and "program wide and not Eastside's" in r["how_counted"]
    whole = await t.program_results(tb, "2026-10-12", "2026-10-16", program=rb.NS)
    assert "not_counted_program_wide" not in whole and whole["not_counted"]["unreviewed"] == wide["unreviewed"]


async def test_office_implies_the_program(ctb):
    r = await t.program_results(ctb, "2026-10-15", office="eastside")
    assert r["program"] == rb.NS and r["office"] == "Eastside"
    assert r["counted"]["doors"] == tr.doors("curated", start="2026-10-15", office="Eastside")


async def test_no_program_with_two_on_the_server_is_refused(tb):
    with pytest.raises(t.ToolInputError, match="Ask the person which program"):
        await t.program_results(tb, "2026-10-15")


async def test_office_of_another_program_is_refused(tb):
    with pytest.raises(t.ToolInputError, match="office of Northstar Field"):
        await t.program_results(tb, "2026-10-15", program="Lakeline", office="Eastside")
    with pytest.raises(t.ToolInputError, match="no office named"):
        await t.program_results(tb, "2026-10-15", office="Westside")


async def test_bad_dates_and_group_by(tb):
    with pytest.raises(t.ToolInputError, match="YYYY-MM-DD"):
        await t.program_results(tb, "Oct 15", program=rb.NS)
    with pytest.raises(t.ToolInputError, match="before"):
        await t.program_results(tb, "2026-10-15", "2026-10-14", program=rb.NS)
    with pytest.raises(t.ToolInputError, match="group_by"):
        await t.program_results(tb, "2026-10-15", program=rb.NS, group_by="vendor")


async def test_committee_total_is_context_not_the_program_count(ctb):
    r = await t.program_results(ctb, "2026-10-15", program=rb.NS)
    assert r["committee_context"]["committee_doors_everyone"] == tr.committee_doors("2026-10-15")
    assert r["committee_context"]["committee_doors_everyone"] > r["counted"]["doors"]


async def test_by_person_puts_a_persons_accounts_together_and_keeps_same_names_apart(ctb):
    r = await t.program_results(ctb, "2026-09-28", "2026-10-16", program=rb.NS, group_by="canvasser")
    tess = next(g for g in r["groups"] if g["person"] == "Tess L.")
    assert tess["van_user_ids"] == [40202, 40205]
    assert tess["doors"] == sum(1 for x in tr.counted("curated", start="2026-09-28", end="2026-10-16")
                                if x["CanvassedBy"] in (40202, 40205))
    chris = [g for g in r["groups"] if g["person"] == "Chris D."]
    assert len(chris) == 1 and 60105 not in chris[0]["van_user_ids"]  # Lakeline's Chris D. is someone else
    rosa = next(g for g in r["groups"] if g["person"] == "Rosa F.")
    assert rosa["doors"] == 0 and rosa["van_user_ids"] == []


async def test_by_day_and_office(ctb):
    r = await t.program_results(ctb, "2026-10-12", "2026-10-14", program=rb.NS, group_by="day")
    assert [g["date"] for g in r["groups"]] == ["2026-10-12", "2026-10-13", "2026-10-14"]
    assert sum(g["doors"] for g in r["groups"]) == r["counted"]["doors"]
    r = await t.program_results(ctb, *WEEKS, program=rb.NS, group_by="office")
    for g in r["groups"]:
        assert g["doors"] == tr.doors("curated", start=WEEKS[0], end=WEEKS[1], office=g["office"])


async def test_goal_progress(ctb):
    r = await t.goal_progress(ctb, "2026-10-15", office="Eastside")
    total = r["totals"][0]
    assert total["doors"] == tr.doors("curated", start="2026-10-15", office="Eastside")
    assert total["door_goal"] == next(g["doors"] for g in rb.GOALS if g["office"] == "Eastside")
    assert r["roster_review"]["not_yet_reviewed"] == tr.unreviewed("curated")


async def test_canvasser_pace(ctb):
    r = await t.canvasser_pace(ctb, "2026-10-12", "2026-10-16", program=rb.NS)
    behind = {x["person"] for x in r["behind_pace"]}
    assert {"Tess L.", "Kofi A."} <= behind  # the two slow canvassers in the fixture
    assert all(x["doors_per_day_worked"] < r["pace_target_doors_per_day_worked"] for x in r["behind_pace"])


async def test_roster_lists_people_and_their_accounts(ctb):
    r = await t.roster(ctb, program=rb.NS, office="Eastside")
    tess = next(p for p in r["people"] if p["person"] == "Tess L.")
    assert {a["van_user_id"] for a in tess["accounts"]} == {40202, 40205}
    assert all(p["office"] == "Eastside" for p in r["people"])


async def test_find_accounts_by_name_and_not_on_roster(tb):
    r = await t.find_accounts(tb, name="Dana R.", program=rb.NS)
    dana = next(a for a in r["accounts"] if a["van_user_id"] == 48802)
    assert not dana["counts"] and dana["standing"] == "not reviewed yet" and dana["doors"] > 0
    assert "NSF_Sam R." in dana["lists_made_by"]
    # an exact VAN name finds the account even though the initials policy shows less of it
    login = await t.find_accounts(tb, name="rcf canvass 0412", program=rb.NS)
    assert [a["van_user_id"] for a in login["accounts"]] == [71412] and not login["accounts"][0]["counts"]
    assert login["accounts"][0]["name"] == "RCF C."
    # a part of a hidden last name finds nothing
    assert (await t.find_accounts(tb, name="dana ru", program=rb.NS))["found"] == 0
    left = await t.find_accounts(tb, program=rb.NS, not_on_roster=True, limit=40)
    assert left["accounts"] and not [a for a in left["accounts"] if a["counts"] or not a["doors"]]
    assert 48802 in {a["van_user_id"] for a in left["accounts"]}
    doors = [a["doors"] for a in left["accounts"]]
    assert doors == sorted(doors, reverse=True)
    assert "counts only when it is on the roster" in left["note"]
    with pytest.raises(t.ToolInputError, match="give a name"):
        await t.find_accounts(tb, program=rb.NS)


async def test_account_card(tb):
    card = await t.account_card(tb, 71412, program=rb.NS)
    assert card["van_user_id"] == 71412 and card["status"] == "not on the roster" and card["context"]
    assert "evidence" not in card and "lookalikes" not in card and "merge_suggestion" not in card
    tess = await t.account_card(tb, 40202, program=rb.NS)
    assert tess["status"] == "ours: Tess L." and 40202 in {a["van_user_id"] for a in tess["person_accounts"]}
    with pytest.raises(t.ToolInputError, match="isn't in this committee"):
        await t.account_card(tb, 99999, program=rb.NS)


async def test_data_status(tb):
    r = await t.data_status(tb)
    assert [p["name"] for p in r["programs"]] == [rb.NS, rb.LL]
    assert r["programs"][0]["roster_review"]["not_yet_reviewed"] == tr.unreviewed("initial")
    assert r["rule_set"] == "roster-v5" and r["data"]["contact_history_rows"] > 0


async def test_no_tool_returns_a_voter_van_id_or_coordinates(tb):
    voters = set(tr.pii_values())
    outs = [await t.data_status(tb),
            await t.program_results(tb, *WEEKS, program=rb.NS, group_by="person"),
            await t.find_accounts(tb, program=rb.NS, not_on_roster=True, limit=40),
            await t.roster(tb, program=rb.NS),
            await t.account_card(tb, 48802, program=rb.NS),
            await t.canvasser_pace(tb, *WEEKS, program=rb.NS)]
    text = json.dumps(outs)
    assert not [v for v in voters if v in text]
    assert not re.search(r"(?<![\d:])(41|-87)\.\d{3}", text)  # no coordinates (the fixture's are 41.x, -87.x)
    assert '"lat"' not in text and '"lon"' not in text
