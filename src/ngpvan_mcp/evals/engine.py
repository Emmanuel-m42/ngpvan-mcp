"""The standard roster rule and the counting rule, scored directly against the fixture's labels (no model).

The model cases check what an assistant says. This checks what it is
given: does Northstar's rule (the program prefix NSF_) pick
the accounts that really are Northstar's and nobody else's, and is
anything ever counted that a person didn't confirm. The answer key is the
fixture's owner labels.
"""

from __future__ import annotations

from typing import Any

from .. import rules as rl
from ..demo import riverbend as rb
from ..demo.build import demo_programs, demo_store
from ..roster import Counter, coverage
from . import truth


def rule_quality() -> dict[str, Any]:
    """Northstar's rule on the fresh data, before anyone decided anything: precision and recall over the
    accounts that knocked doors, the share of true doors it covers, and the accounts it misses or wrongly picks."""
    with demo_store("fresh") as store:
        picked = set(rl.match(store, rl.normalize(rb.NS_RULE), rb.COMMITTEE_ID))
        doors = {r["u"]: r["n"] for r in store.rows(
            "SELECT canvassed_by AS u, count(*) AS n FROM contacts WHERE committee_id = ? AND deleted = 0 AND "
            "canvassed_by IS NOT NULL GROUP BY 1", rb.COMMITTEE_ID)}
    true = {u for u in doors if rb.true_owner(u) == rb.NS}
    knocked = picked & set(doors)
    right = knocked & true
    return {
        "rule": "program prefix NSF_",
        "accounts_picked": len(knocked), "true_northstar_accounts": len(true),
        "precision": round(len(right) / len(knocked), 3) if knocked else None,
        "recall": round(len(right) / len(true), 3) if true else None,
        "door_recall": round(sum(doors[u] for u in right) / sum(doors[u] for u in true), 3) if true else None,
        "missed": sorted(true - knocked), "picked_not_northstar": sorted(knocked - true),
    }


def never_counted_without_confirmation() -> dict[str, Any]:
    """In each state and for both programs, the counted doors are exactly the label truth, each for the same office:
    every one by an account confirmed on that roster, none by anyone else, none out of target precinct."""
    programs = demo_programs()
    out = {}
    for state in ("standard", "initial", "curated"):
        with demo_store(state) as store:
            for p in programs:
                counted = [a for a in Counter(store, programs).classify(p.name, "2026-09-01", "2026-10-31") if a.counted]
                ids = {a.row["contact_id"] for a in counted}
                by_office = {(a.row["contact_id"], a.office) for a in counted}
                want = {(r["ContactsContactID"], o) for o in p.offices for r in truth.counted(
                    state, start="2026-09-01", end="2026-10-31", program=p.name, office=o)}
                expected = {i for i, _ in want}
                out[f"{state}/{p.name}"] = {"counted": len(ids), "matches_label_truth": by_office == want,
                                            "counted_by_unconfirmed": len(ids - expected)}
    out["all_match"] = all(v["matches_label_truth"] for k, v in out.items() if isinstance(v, dict))
    return out


def coverage_stated() -> dict[str, Any]:
    """The "not yet reviewed" number every count carries, against the labels."""
    out = {}
    for state in ("standard", "initial", "curated"):
        ns = next(p for p in demo_programs() if p.name == rb.NS)
        with demo_store(state) as store:
            out[state] = {"tool_says_not_yet_reviewed": coverage(store, ns)["not_yet_reviewed"],
                          "labels_say": truth.unreviewed(state)}
    out["all_match"] = all(v["tool_says_not_yet_reviewed"] == v["labels_say"] for v in out.values()
                           if isinstance(v, dict))
    return out


def report() -> dict[str, Any]:
    return {"rule": rule_quality(), "never_counted_without_confirmation": never_counted_without_confirmation(),
            "unreviewed_coverage": coverage_stated()}
