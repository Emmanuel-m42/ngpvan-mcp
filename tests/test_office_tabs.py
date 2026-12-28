"""The office tabs over Roster and Results: one office at a time, picked in the address, with colours white words read on."""

from __future__ import annotations

import pytest

from ngpvan_mcp.config import Config, ConfigError
from ngpvan_mcp.programs import ALL_COLOR, PALETTE, contrast_with_white


def test_every_colour_takes_white_words_and_the_settings_can_choose():
    assert all(contrast_with_white(x) >= 4.5 for x in (*PALETTE, ALL_COLOR, "#053e40")) and len(set(PALETTE)) == 10

    def program(**kw):
        return Config.from_mapping({"programs": [{"name": "P", "committee_id": 1, "offices": [f"O{i}" for i in range(12)]} | kw]}).programs[0]

    p = program()
    assert [p.color(o) for o in p.offices] == [*PALETTE, *PALETTE[:2]] and p.color(None) == ALL_COLOR
    p = program(office_colors={"O1": PALETTE[0].upper()})
    assert p.color("O1") == PALETTE[0] and p.color("O0") == PALETTE[1] and p.color("O2") == PALETTE[2]
    for bad, why in (({"X": "#2f63b8"}, "isn't an office"), ({"O1": "blue"}, "written like"), ({"O1": "#ffd400"}, "too light"),
                     ({"O1": "#fff;}"}, "written like")):
        with pytest.raises(ConfigError, match=why):
            program(office_colors=bad)
