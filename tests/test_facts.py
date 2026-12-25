"""What the pages and tools show about each account: plain facts, no guesses, and never a change to a count."""

from __future__ import annotations

import json

from ngpvan_mcp import names
from ngpvan_mcp import roster as r
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.facts import Facts
from ngpvan_mcp.store import Store


def _fx(store, programs) -> Facts:
    ns = next(p for p in programs if p.name == rb.NS)
    return Facts(store, ns, programs, lambda f, la: f"{f} {la}")


def test_an_account_shows_its_days_doors_and_standing(store, programs):
    fx = _fx(store, programs)
    dana = fx.summary(48802)
    assert dana["doors"] > 0 and dana["first_day"] == "2026-10-12"
    assert fx.status_words(48802) == "not reviewed yet"
    assert fx.status_words(60105) == "on Lakeline Canvass's roster"
    assert fx.status_words(40202).startswith("ours: ")


def test_the_card_has_facts_and_no_guesses_or_coordinates(store, programs):
    card = _fx(store, programs).card(60105)
    assert card["status"] == "on Lakeline Canvass's roster" and card["lists"]
    for gone in ("evidence", "suggestion", "lookalikes", "merge_suggestion"):
        assert gone not in card
    text = json.dumps(card)
    assert '"lat"' not in text and '"lon"' not in text


def test_the_card_says_what_an_account_did(store, programs):
    fx = _fx(store, programs)
    assert "doors on" in fx.context(48802)[0]
    kofi = next(u for u, x in fx.facts.items() if x.late_sync)
    assert any("synced after the day" in c for c in fx.context(kofi))


def test_facts_never_change_a_count(demo_db, programs):
    s = Store(demo_db)
    before = [a.bucket for a in r.Counter(s, programs).classify(rb.NS, "2026-09-28", "2026-10-16")]
    fx = _fx(s, programs)
    for u in fx.seen:
        fx.card(u)
    after = [a.bucket for a in r.Counter(s, programs).classify(rb.NS, "2026-09-28", "2026-10-16")]
    assert before == after


def test_a_person_s_name_comes_from_the_account_name():
    assert names.clean_name("NSF_Maya2", "kessler", ["NSF_"]) == ("Maya", "Kessler")
    assert names.clean_name("Pike,", "Jordan") == ("Jordan", "Pike")
    assert names.clean_name("NSF_Pike,", "Jordan", ("NSF_",)) == ("Jordan", "Pike")   # the prefix on a last name
    assert names.clean_name("", "") == ("", "")
