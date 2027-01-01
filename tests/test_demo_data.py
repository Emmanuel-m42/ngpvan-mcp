"""The fake committee keeps to believable field volumes."""

from __future__ import annotations

from collections import defaultdict
from functools import cache

from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.fake_van import FakeVan


@cache
def _days():
    """Phone knocks by account and day, leaving out the training day, the rolled back batch and strays' accounts."""
    out = defaultdict(list)
    for r in rb.current_rows(rb.committee_data()):
        if r["InputTypeID"] == rb.MINIVAN and r["_kind"] == "door" and r["CommitteeID"] == rb.COMMITTEE_ID:
            out[(r["CanvassedBy"], r["DateCanvassed"].date())].append(r)
    return dict(out)


def test_a_canvasser_day_is_a_believable_number_of_doors_over_about_four_hours():
    people = {u: rb.true_owner(u) for u, _ in _days()}
    paid = {k: v for k, v in _days().items() if people[k[0]] not in (rb.UNKNOWN, rb.CLIENT_LOGINS)}
    sizes = sorted(len(v) for v in paid.values())
    assert 40 <= sizes[0] and sizes[-1] <= 145 and 80 <= sizes[len(sizes) // 2] <= 100
    assert sum(70 <= n <= 110 for n in sizes) > 0.6 * len(sizes)          # most days
    assert 0 < sum(n >= 120 for n in sizes) < 0.15 * len(sizes)           # strong days are rare
    for rows in paid.values():
        t = [r["DateCanvassed"] for r in rows]
        if len(t) >= 65:
            assert 200 <= (max(t) - min(t)).total_seconds() / 60 <= 260


def test_about_one_in_ten_people_attempted_is_reached_and_nobody_twice_on_a_list():
    rows = [r for v in _days().values() for r in v]
    assert 0.08 < sum(r["ResultID"] == 14 for r in rows) / len(rows) < 0.12
    for v in _days().values():
        assert len({r["VanID"] for r in v}) == len(v)


def _changeable(x, found):
    """Every dict and list in it, by identity."""
    if isinstance(x, (dict, list)) and id(x) not in found:
        found[id(x)] = x
        for y in x.values() if isinstance(x, dict) else x:
            _changeable(y, found)
    return found


def test_each_fake_van_has_the_whole_data_and_shares_none_of_it():
    """A test changes its VAN's records as it likes, and no other VAN, nor the demo's own tables, changes with it."""
    one, two, asked = FakeVan().data, FakeVan().data, rb.committee_data()
    assert one == two == asked == rb._build()
    tables = {}
    for table in (rb.CONTACT_TYPES, rb.INPUT_TYPES, rb.RESULT_CODES, rb.CHANGE_TYPES):
        before = len(tables)
        assert len(_changeable(table, tables)) > before    # there is something in it to share
    found = [_changeable(x, {}).keys() for x in (one, two, asked)] + [tables.keys()]
    assert min(len(x) for x in found[:3]) > 50_000
    assert len(set().union(*found)) == sum(len(x) for x in found)    # nothing is in two of them
    given = {"resources": ["ContactHistory"], "records": [{}]}
    assert FakeVan(given).data == given and FakeVan(given).data["records"][0] is not given["records"][0]
