"""The fake committee keeps to believable field volumes."""

from __future__ import annotations

from collections import defaultdict
from functools import cache

from ngpvan_mcp.demo import riverbend as rb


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
    paid = {k: v for k, v in _days().items() if people[k[0]] not in (rb.VOLUNTEERS, rb.CLIENT_LOGINS)}
    sizes = sorted(len(v) for v in paid.values())
    assert 40 <= sizes[0] and sizes[-1] <= 145 and 80 <= sizes[len(sizes) // 2] <= 100
    assert sum(70 <= n <= 110 for n in sizes) > 0.6 * len(sizes)          # most days
    assert 0 < sum(n >= 120 for n in sizes) < 0.15 * len(sizes)           # strong days are rare
    for rows in paid.values():
        t = [r["DateCanvassed"] for r in rows]
        if len(t) >= 65:
            assert 200 <= (max(t) - min(t)).total_seconds() / 60 <= 260
    vols = [len(v) for k, v in _days().items() if people[k[0]] == rb.VOLUNTEERS]
    assert max(vols) < 50 <= sizes[len(sizes) // 2]                       # volunteers do fewer


def test_about_one_in_ten_people_attempted_is_reached_and_nobody_twice_on_a_list():
    rows = [r for v in _days().values() for r in v]
    assert 0.08 < sum(r["ResultID"] == 14 for r in rows) / len(rows) < 0.12
    for v in _days().values():
        assert len({r["VanID"] for r in v}) == len(v)
