"""A line that runs through names and numbers comes out as a list on the chat page, and everything else stays a sentence."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from ngpvan_mcp.bullets import bullets
from ngpvan_mcp.chat import _md

ISSUES = "Most important issue, of the 195 with an answer: Health care 34% (66), Jobs and wages 13% (25), Schools 11% (22)."


@pytest.mark.parametrize(("line", "blocks"), [
    (ISSUES, ["Most important issue, of the 195 with an answer:", ["Health care 34% (66)", "Jobs and wages 13% (25)", "Schools 11% (22)"]]),
    # Two are enough after a colon, and a comma inside parentheses doesn't cut.
    ("Mayor support: support 64% (690 of 1,081 people, all offices), undecided 20% (220).",
     ["Mayor support:", ["support 64% (690 of 1,081 people, all offices)", "undecided 20% (220)"]]),
    # An answer can start with a word that would carry a sentence on.
    ("Yard sign: No 67% (438), Not voting 4% (19), and Yes 29% (190)", ["Yard sign:", ["No 67% (438)", "Not voting 4% (19)", "Yes 29% (190)"]]),
    # The sentences around the list stay whole, one before it with its colon and one after.
    ("Follow up: 367 people, 389 codes. Okay to text 305, Ride to vote 50, Spanish speaker needed 34.",
     ["Follow up: 367 people, 389 codes.", ["Okay to text 305", "Ride to vote 50", "Spanish speaker needed 34"]]),
    ("Vote plan by week: Sep 28 to Oct 4 nobody answered, Oct 5 to 11 34% (67 of 199). Up 2 points first to last.",
     ["Vote plan by week:", ["Sep 28 to Oct 4 nobody answered", "Oct 5 to 11 34% (67 of 199)"], "Up 2 points first to last."]),
    ("Too few people to compare: Alex M. (26), Theo B. (22).", ["Too few people to compare:", ["Alex M. (26)", "Theo B. (22)"]]),
    ("Ruth hardly asks it. It mostly asks Mayor support (1,081 people), Vote plan (440 people) and Yard sign (655 people).",
     ["Ruth hardly asks it. It mostly asks:", ["Mayor support (1,081 people)", "Vote plan (440 people)", "Yard sign (655 people)"]]),
    # Semicolons: a name in each part, or one lead for all of them, or a second thought after the list.
    ("Northside: 1,788 doors, 186 contacts; Eastside: 1,971 doors, 181 contacts; Harbor: 1,479 doors, 137 contacts.",
     [["Northside: 1,788 doors, 186 contacts", "Eastside: 1,971 doors, 181 contacts", "Harbor: 1,479 doors, 137 contacts"]]),
    ("By shift: morning, 12 people; noon, 9 people; and evening, 4 people.", ["By shift:", ["morning, 12 people", "noon, 9 people", "evening, 4 people"]]),
    ("It was hardly asked, all on Oct 14 \u2014 Undecided 29% (5), Other 6% (1); 17 people is too few.",
     ["It was hardly asked, all on Oct 14:", ["Undecided 29% (5)", "Other 6% (1)"], "17 people is too few."]),
    # Bold around the whole line stays on the lead, and bold around a name stays on the name.
    ("**Vote plan: Early 19% (70), By mail 10% (38).**", ["**Vote plan:**", ["Early 19% (70)", "By mail 10% (38)"]]),
    ("**Follow up: 367 people.** The codes are **Okay to text** 305, **Ride to vote** 50, **Yard sign** 34.",
     ["**Follow up: 367 people.** The codes are:", ["**Okay to text** 305", "**Ride to vote** 50", "**Yard sign** 34"]]),
])
def test_a_line_of_names_and_numbers_is_a_list(line, blocks):
    assert bullets(line) == blocks


@pytest.mark.parametrize("line", [
    "Northstar Field, Sep 28 to Oct 16, Mayor support: support 64% (690 of 1,081 people who answered).",      # one number
    "Eastside on Oct 15: 391 doors of a 420 goal (93%), 46 contacts (11.8%), from 5 people.",                 # the number comes first
    "Northstar Field, Oct 5 to 10: 5,238 doors of a 6,120 goal (86%), 504 contacts (9.6%), from 11 people.",
    "Priya S., Northside: support 97% (131 of 135 people), where the rest have 55% (137 of 247)",
    "These aren't the same: Mayor support counts Strong support (579 people) and Lean support (111 people) as support.",
    "For a bad number, the result codes are Not Home (ID 1), Wrong Number (ID 20), or Disconnected (ID 25) \u2014 plus Busy (ID 18).",
    "It looks like yours: the account walked the same lists as your people on 4 days (last day Oct 16), alongside Lena V. and Alex M.",
    "Support means Strong support and Lean support, as Northstar Field's settings say.",
    "35 answers by accounts not reviewed yet, across all of Northstar Field, aren't in this.",
    "**Lena V. on Oct 15: 83 doors, 4 contacts (4.8%).",
    "We did 300 doors; you need 200 more; finish by 8.",                                                      # sentences, not names
    "Here's the plan: we did 300 doors; you need 200 more; finish by 8.",
])
def test_everything_else_stays_a_sentence(line):
    assert bullets(line) == [line]


def test_no_word_or_number_changes_in_any_answer_the_model_gave():
    """Every answer line in the published eval run, as the page would show it."""
    same = lambda s: re.sub(r"[\s,;:.*\u2013\u2014]+|\band\b", "", s)  # noqa: E731
    report = json.loads((Path(__file__).parent.parent / "evals/reports/deepseek-v4.1-flash_answers_k3.json").read_text())
    lines = {x.strip() for r in report["results"] for x in r["answer"].splitlines() if x.strip()}
    listed = 0
    for line in lines:
        got = bullets(line)
        listed += any(isinstance(b, list) for b in got)
        assert same(" ".join(b if isinstance(b, str) else " ".join(b) for b in got)) == same(line)
    assert listed > 20


def test_the_page_draws_the_list_whoever_wrote_it():
    assert _md(ISSUES) == ("<p>Most important issue, of the 195 with an answer:</p><ul><li>Health care 34% (66)</li>"
                           "<li>Jobs and wages 13% (25)</li><li>Schools 11% (22)</li></ul>")
    # A list the model already made stays as it is, numbers and all.
    assert _md("By office:\n- Northside: support 70% (268), undecided 16% (60)\n- Harbor: support 64% (213), undecided 20% (67)") == (
        "<p>By office:</p><ul><li>Northside: support 70% (268), undecided 16% (60)</li>"
        "<li>Harbor: support 64% (213), undecided 20% (67)</li></ul>")
    # A citation the model added goes first, so it can't end up in the last bullet.
    assert _md("The codes: Renter 253, Parent 218 (activist_codes_applied).", ["activist_codes_applied"]).endswith("<li>Parent 218</li></ul>")
    assert "<script" not in _md("Codes: <script>x</script> 4, Renter 253, Parent 218.")
