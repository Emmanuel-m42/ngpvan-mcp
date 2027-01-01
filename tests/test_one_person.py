"""A question about one person, or one office, is answered about them alone: the numbers, why they count, the warnings and the
cards, whatever wider counts the model looked at on the way."""

from __future__ import annotations

import html as h
import json
import re

import pytest

from ngpvan_mcp import tools as t
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_store_path
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.review import Review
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


async def test_someone_whose_doors_are_in_no_office_yet_isnt_said_to_count_for_none(programs):
    """Found in review: where a name rule says whose an account is, "They count for None."."""
    store = Store(demo_store_path("rule"))
    try:
        tb = Toolbox(store=store, programs=programs, config=Config(audit_log=None, names="initial"))
        x = await _one(tb, "Priya")
        assert x["answer_lines"][1] == "75 count for Northside and 1 counts for no office yet."
        assert x["counted"]["for_office"] == {"Northside": 75, "no office yet": 1}
        with store.db as db:        # VAN has no precinct for anyone they talked to that day
            db.execute("UPDATE voter_precincts SET precinct = NULL WHERE van_id IN (SELECT van_id FROM contacts WHERE canvassed_by = ? "
                       "AND canvass_date = ?)", (x["van_user_ids"][0], DAY))
        x = await _one(tb, "Priya")
        assert x["answer_lines"][:2] == ["Priya S. on Oct 15: 76 doors, 5 contacts (6.6%).", "They count for no office yet."]
        assert x["counted"]["for_office"] == {"no office yet": 76} and "None" not in json.dumps(x)
    finally:
        store.close()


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
                           "goal_progress": {"start_date": DAY}, "survey_results": {"start_date": DAY},
                           "activist_codes_applied": {"start_date": DAY}, "conversations_without_answers": {"start_date": DAY},
                           "compare_canvassers": {"start_date": DAY}}.items():
            assert name in NAMES_PEOPLE
            got = json.loads((await client.call_tool(name, args | {"program": rb.NS})).content[0].text)
            assert next(iter(got.items())) == ("how_to_refer_to_people", THEY)


# -- the chat, with a model that looks at the whole program first --------------------


class Wide:
    """A model that answers from the calls it's given, however wide they are."""
    def __init__(self, *calls):
        self.calls = calls

    async def chat(self, messages, tools):
        if messages[-1]["role"] == "user":
            return {"content": "", "tool_calls": [{"id": str(i), "name": n, "arguments": a} for i, (n, a) in enumerate(self.calls)]}
        return {"content": "Here it is.", "tool_calls": []}


ALL = ("program_results", {"start_date": DAY, "group_by": "person"})
REVIEW = ("accounts_to_review", {})


@pytest.fixture
def ask(store, programs):
    chat = Review(store, programs, Config(audit_log=None), AuditLog(None), "Gil M.", True).chat

    def go(q, *calls):
        chat.model = Wide(*calls)
        sid, _ = chat.session(None)
        out = h.unescape(chat.render(0, chat.ask(sid, programs[0], q)))
        because = re.search(r"<p class=because>(.*?)</p>", out)
        return out, re.sub(r"<[^>]+>|\s?\u2197\ufe0e", "", because.group(1)) if because else None
    return go


def _cards(out: str) -> tuple[list[str], list[str]]:
    page = re.sub(r"(?s)<details.*?</details>", "", out)
    return re.findall(r"walked by ([A-Z]\w+)", page), re.findall(r"Is (\w+) yours\?", page)


@pytest.mark.parametrize("calls", [(ALL,), (ALL, REVIEW), (("program_results", {"start_date": DAY, "office": "Eastside"}),),
                                   (("program_results", {"start_date": DAY, "person": "Lena"}), ALL)])
def test_asked_about_lena_nobody_elses_warnings_or_cards_show(ask, calls):
    out, because = ask("How many doors did Lena knock yesterday and which office got them?", *calls)
    assert _cards(out) == ([], [])
    assert because == ("Counted because their account was made on Eastside's account page, and the doors are in Eastside's and Harbor's "
                       "precincts, except 1 with no precinct in VAN, which counts for the account's office")


def test_asked_about_someone_with_a_warning_only_theirs_shows(ask):
    out, because = ask("how many doors did theo knock yesterday?", ALL, REVIEW)
    assert _cards(out) == (["Theo"], []) and because is None                  # none of theirs count that day


def test_asked_about_a_stray_only_their_card_shows_and_nothing_is_said_to_count(ask):
    out, because = ask("How many doors did Dana Ruiz knock yesterday?", ALL, REVIEW)
    assert _cards(out) == ([], ["Dana"]) and because is None


def test_a_follow_up_with_no_name_is_about_the_person_the_model_looked_up(ask):
    out, because = ask("And which office got those?", ("program_results", {"start_date": DAY, "person": "Lena"}), ALL)
    assert _cards(out) == ([], []) and "their account was made on Eastside's" in because


def test_asked_about_one_office_only_that_offices_show(ask):
    out, because = ask("How did Harbor do yesterday?", ALL, REVIEW)
    assert _cards(out) == (["Theo"], []) and "the doors are in Harbor's precincts, except 6" in because
    out, because = ask("How did Eastside do yesterday?", ALL, REVIEW)
    assert _cards(out) == ([], ["Dana"]) and "the doors are in Eastside's precincts, except 5" in because


def test_the_whole_program_still_shows_everything(ask):
    out, because = ask("How did we do yesterday?", ALL)
    assert _cards(out) == (["Theo"], ["Dana", "Jamie"]) and "your offices' precincts" in because
    out, _ = ask("Who is walking with Lena and isn't on our roster?", REVIEW)
    assert "Dana" in _cards(out)[1]


def test_an_ordinary_word_isnt_taken_for_a_name(ask, store, programs):
    chat = Review(store, programs, Config(audit_log=None), AuditLog(None), "Gil M.", True).chat
    assert chat._named(programs[0], "How did we do in June?") == [] and chat._named(programs[0], "Will Harbor hit its goal?") == []
    assert chat._named(programs[0], "What about lena?") == [LENA]
