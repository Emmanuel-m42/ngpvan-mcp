"""The charts of the made up exports in test_survey_shapes: whatever an export looks like, a chart is drawn or isn't, and never
breaks, shows a blank, or shows a number its result doesn't have."""

from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest

from ngpvan_mcp import answer_tools as at
from ngpvan_mcp.answer_tools import activist_codes_applied, compare_canvassers, conversations_without_answers, survey_results
from ngpvan_mcp.answers import FEW
from ngpvan_mcp.config import Config
from ngpvan_mcp.charts import HUES, chart
from ngpvan_mcp.chat import Item, _charted
from ngpvan_mcp.demo.build import STATES, demo_programs, demo_store_path
from ngpvan_mcp.programs import Survey
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox, canvasser_pace, goal_progress, program_results

from .test_charts import numbers, words
from .test_survey_answers import small  # noqa: F401
from .test_survey_shapes import DATES, tb  # noqa: F401

CALLS = [(survey_results, {}), (compare_canvassers, {}), (compare_canvassers, {"question": "8"}), (conversations_without_answers, {}),
         *((survey_results, {"question": q, "group_by": by}) for q in ("9", "8") for by in ("none", "office", "person", "precinct", "week")),
         *((survey_results, {"answer": w, "question": "9", "group_by": by}) for w in ("support", "oppose") for by in ("none", "office", "week")),
         (survey_results, {"question": "8", "among_question": "9", "among_answer": "2", "group_by": "office"}),
         *((activist_codes_applied, {"group_by": by}) for by in ("none", "office", "person", "precinct", "week"))]


async def test_a_chart_never_breaks_or_shows_what_the_result_doesnt_have(tb):  # noqa: F811
    for tool, kw in CALLS:
        for office in (None, "North"):
            try:
                x = json.loads(json.dumps(await tool(tb, *DATES, office=office, **kw)))
            except at.ToolInputError:
                continue
            drawn = chart(tool.__name__, x)
            if drawn is None:
                continue
            text = words(drawn.html)
            assert "None" not in text and "nan" not in text and "no office yet," not in text, (tool.__name__, kw, text)
            counts = re.sub(r"[\d.]+%|\b\d+ more\b|The rest \d+", "", text.replace(",", ""))
            assert numbers(counts) <= numbers(x) | {str(FEW)}, (tool.__name__, kw)
            assert all(0 < float(w) <= 100.01 for w in re.findall(r"width:([\d.]+)%", drawn.html))
            head = words(re.search(r"<p class=ch>(.*?)</p>", drawn.html, re.S)[1])
            assert "office yet" not in head and "in VAN" not in head and "looked up" not in head, head
            it = Item("answer", "\n".join(x["answer_lines"]), [{"name": tool.__name__, "arguments": kw, "is_error": False, "result": json.dumps(x)}])
            charts, beside, folded = _charted(it)
            assert sorted(beside.splitlines() + folded.splitlines()) == sorted(x["answer_lines"])
            assert not [line for line in folded.splitlines() if "aren't in this" in line or "no count" in line or "too few to read much" in line]


@pytest.mark.parametrize("state", STATES)
async def test_nothing_is_called_none_however_the_roster_was_set_up(state):
    """Under a name rule a canvasser has no office of their own, and an office's canvassers can include one from another
    office: a label read "Priya S., None" for the first, and the chart broke on the second."""
    store = Store(demo_store_path(state), read_only=True)
    try:
        tb, drew = Toolbox(store, demo_programs(), Config(audit_log=None)), 0
        calls = [(program_results, {"group_by": by}) for by in ("none", "office", "person", "day")] + [
            (program_results, {"person": "Priya S."}), (canvasser_pace, {}), (goal_progress, {}), *CALLS[:1], *CALLS[3:4],
            *((survey_results, {"question": "Mayor support", "group_by": by}) for by in ("office", "person", "precinct", "week")),
            (compare_canvassers, {}), *((activist_codes_applied, {"group_by": by}) for by in ("office", "person", "precinct", "week"))]
        for tool, kw in calls:
            for office in (None, "Harbor"):
                try:
                    x = json.loads(json.dumps(await tool(tb, "2026-09-28", "2026-10-16", program="Northstar Field", office=office, **kw)))
                except at.ToolInputError:
                    continue
                lines = x.get("answer_lines") or []
                drawn = chart(tool.__name__, x)
                drew += drawn is not None
                text = " ".join(lines) + " " + (words(drawn.html) if drawn else "")
                assert "None" not in text and " ," not in text, (tool.__name__, kw, office, text)
        assert drew > 15 or state == "fresh"
    finally:
        store.close()


async def test_someone_from_another_office_is_shown_with_where_theyre_from():
    store = Store(demo_store_path("standard"), read_only=True)
    try:
        tb = Toolbox(store, demo_programs(), Config(audit_log=None))
        x = await program_results(tb, "2026-09-28", "2026-10-16", program="Northstar Field", office="Harbor", group_by="person")
        here = [g for g in x["groups"] if "knocked_here_from" in g]
        assert here
        text = words(chart("program_results", x).html)
        assert all(f"{g['person']}, from {g['knocked_here_from']}" in text for g in here)
    finally:
        store.close()


async def test_an_answer_named_oppose_is_only_that_until_the_settings_say_so(small):  # noqa: F811
    """Found in review: answers VAN itself calls "support" and "oppose" got red, and "Most opposed", with no setting at all."""
    given = [(a, day, who) for day, who, mix in (("05", 1, (60, 40, 20)), ("12", 1, (30, 80, 10)), ("12", 2, (70, 20, 20)))
             for a, n in zip((1, 2, 3), mix, strict=True) for _ in range(n)]
    tb = small(*({"record_id": i, "contact_id": None, "van_id": 200 + i, "answer_id": a, "recorded_by": who,
                  "date_canvassed": f"2026-10-{day}T10:30:00"} for i, (a, day, who) in enumerate(given, 1)))
    tb.store.import_roster([{"program": "P", "person": "bo", "first_name": "Bo", "last_name": "Ruiz", "office": "South", "van_user_id": 2,
                             "role": "canvasser"}], "x", "test")
    tb.store.set_questions([{"surveyQuestionId": 9, "name": "School bond", "responses": [
        {"surveyResponseId": i, "name": name} for i, name in ((1, "oppose"), (2, "support"), (3, "undecided"))]}])
    drew = 0
    for survey, red in ((Survey(), False), (Survey("School bond", support=("support",), undecided=("undecided",), oppose=("oppose",)), True)):
        tb = Toolbox(tb.store, [replace(tb.programs[0], offices=("North", "South"), survey=survey)], Config(audit_log=None))
        for tool, by in ((compare_canvassers, None), *((survey_results, by) for by in ("none", "office", "person", "week"))):
            x = json.loads(json.dumps(await tool(tb, "2026-10-05", "2026-10-18", question="School bond", **({"group_by": by} if by else {}))))
            if drawn := chart(tool.__name__, x):
                drew += 1
                assert any(w in drawn.html for w in ("Opposition", "Most opposed", "class=oppose", 'class="oppose', *HUES["oppose"])) is red, (by, drawn.html)
    assert drew >= 8
