"""Review in the chat: a card of the accounts waiting, where a tap only previews and Confirm saves, a link to the
Roster tab filtered to them, and a page that fits a phone."""

from __future__ import annotations


def test_plural_words():
    from ngpvan_mcp.names import plural
    assert plural(1, "account") == "1 account" and plural(14, "account") == "14 accounts"
    assert plural(1, "person", "people") == "1 person" and plural(1200, "door") == "1,200 doors"
