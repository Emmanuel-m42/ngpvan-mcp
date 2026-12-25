"""The short answer the results tools write out, and what is left to a card when a page shows one."""

from __future__ import annotations

import re

import pytest

from ngpvan_mcp import roster as r
from ngpvan_mcp import tools as t
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.server import CHAT_INSTRUCTIONS, INSTRUCTIONS
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox


@pytest.fixture
def tb(programs):
    s = Store(demo_store_path("standard"))
    yield Toolbox(store=s, programs=programs, config=Config(audit_log=None, names="initial"))
    s.close()


async def _lines(tb, start, end=None, office=None):
    return (await t.program_results(tb, start, end, program=rb.NS, office=office))["answer_lines"]


async def test_the_lines_say_the_count_then_what_needs_a_person(tb):
    assert await _lines(tb, "2026-10-15", office="Eastside") == [
        "Eastside on Oct 15: 385 doors, 45 contacts (11.7%), from 5 people.",
        "6 doors by Eastside's people were out of target precinct, so they don't count.",
        "1 person walking with Eastside isn't reviewed yet."]
    assert tr.doors("standard", start="2026-10-15", office="Eastside") == 385
    assert tr.contacts("standard", start="2026-10-15", office="Eastside") == 45
    assert (await _lines(tb, "2026-10-15"))[1:] == [
        "126 doors were out of target precinct, so they don't count.", "2 accounts aren't reviewed yet."]
    # nobody walks with Harbor, so the two are the program's and said to be
    assert (await _lines(tb, "2026-10-16", office="Harbor"))[2] == ("2 accounts across Northstar Field aren't reviewed yet.")
    assert (await _lines(tb, "2026-10-05", "2026-10-10", "Northside"))[0].startswith("Northside, Oct 5 to 10: ")
    assert (await _lines(tb, "2026-10-10", office="Harbor"))[0] == "Harbor on Oct 10: no doors counted."


async def test_with_nothing_waiting_there_is_one_line(tb, programs):
    for u in (48801, 48802):
        r.apply_decision(tb.store, r.plan_decision(tb.store, programs[0], "not_ours", [u]), "x", "Gil M.", via="t")
    assert len(await _lines(tb, "2026-10-13", office="Eastside")) == 1


async def test_goal_progress_and_the_review_list_have_lines_too(tb):
    got = (await t.goal_progress(tb, "2026-10-15", office="Eastside"))["answer_lines"]
    assert got[0] == "Eastside on Oct 15: 385 doors of a 420 goal (92%), 45 contacts (11.7%), from 5 people."
    assert (await t.accounts_to_review(tb, rb.NS))["answer_lines"] == [
        "2 people walk with Northstar Field's people on accounts not on the roster: Jamie Q. and Dana R. Their doors don't "
        "count yet."]


async def test_looking_up_someone_to_ask_about_brings_the_evidence_and_the_question(tb):
    (x,) = (await t.find_accounts(tb, "Dana Ruiz", program=rb.NS))["ask_about"]
    assert x["van_user_id"] == 48802 and x["ask"] == "Is Dana yours?"
    assert "ask_about" not in await t.find_accounts(tb, "Jordan Pike", program=rb.NS)


def test_only_a_page_with_cards_leaves_the_questions_out():
    assert "give each warning's what and do" in INSTRUCTIONS and "prints each warning under" in CHAT_INSTRUCTIONS
    assert "covers the roster's accounts only" in INSTRUCTIONS
    assert "on a card" not in INSTRUCTIONS
    assert CHAT_INSTRUCTIONS.count("on a card") == 1 and "about each on a card" in CHAT_INSTRUCTIONS
    for text in (INSTRUCTIONS, CHAT_INSTRUCTIONS):
        assert text.index("doesn't make accounts") < text.index('"Add NAME"')       # one isn't taken for the other
        assert "Never he, she, him, his or her" in text and not re.search(r"\{\w+\}", text)


async def test_doors_left_out_that_someone_would_look_for_are_said_in_plain_words(tb):
    tb.store.close()
    tb.store = Store(demo_store_path("curated"))
    harbor = await t.program_results(tb, "2026-10-10", program=rb.NS, office="Harbor")
    k = harbor["left_out"]["excluded_training_day"]
    assert k and harbor["answer_lines"][-1] == f"{k} doors on a training list were left out."
    assert (await t.goal_progress(tb, "2026-10-10", program=rb.NS, office="Harbor"))["answer_lines"][-1] == harbor["answer_lines"][-1]
    upload = await t.program_results(tb, "2026-10-09", program=rb.NS)
    assert upload["answer_lines"][-1] == f"{upload['not_counted']['upload_no_canvasser']} doors entered with no canvasser don't count."


async def test_one_account_found_says_whether_its_doors_count(tb):
    line = lambda n: t.find_accounts(tb, n, program=rb.NS)  # noqa: E731
    assert (await line("Dana Ruiz"))["answer_lines"] == ["Dana R's account isn't on the roster, so its 373 doors don't count."]
    assert "is on the roster, Northside: 1,606 doors" in (await line("Jordan Pike"))["answer_lines"][0]
    assert "on Lakeline Canvass's roster, so its 1,465 doors don't count for Northstar Field." in (await line("Alex Mendez"))["answer_lines"][0]
    assert "answer_lines" not in await line("Jordan")


async def test_a_save_that_cant_happen_says_so_and_an_odd_token_is_only_a_wrong_token(programs):
    from ngpvan_mcp.demo.build import demo_store

    with demo_store("standard") as store:              # read only
        tb = Toolbox(store=store, programs=programs, config=Config(audit_log=None, writes={"record_roster_decision": True}))
        ask = dict(program=rb.NS, action="ours", reason="x", reviewer="y", van_user_ids=[48802], office="Eastside")
        got = await t.record_roster_decision(tb, **ask)
        assert "isn't the yes" in got["next_step"]
        with pytest.raises(t.ToolInputError, match="read only, so nothing was saved"):
            await t.record_roster_decision(tb, **ask, dry_run=False, confirm_token=got["confirm_token"])
        with pytest.raises(t.ToolInputError, match="dry_run=true first"):
            await t.record_roster_decision(tb, **ask, dry_run=False, confirm_token="\u2026")
