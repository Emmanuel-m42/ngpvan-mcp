from __future__ import annotations

import json

import pytest
from mcp import Client

from ngpvan_mcp.evals.truth import pii_values
from ngpvan_mcp.privacy import display_name, mask_args, mask_text, scrub


def test_scrub_drops_personal_keys_at_any_depth():
    record = {
        "vanId": 1,
        "firstName": "Maria",
        "phones": [{"phoneNumber": "9705550101"}],
        "nested": {"emails": [{"email": "m@example.org"}], "dateOfBirth": "1980-01-01", "ok": 3, "van_ids": [1]},
        "rows": [{"addressLine1": "12 Pier Rd", "city": "Harbor Point", "van_user_id": 40101}],
    }
    out = scrub(record)
    assert out == {"firstName": "Maria", "nested": {"ok": 3},
                   "rows": [{"city": "Harbor Point", "van_user_id": 40101}]}


def test_scrub_key_match_ignores_case():
    assert scrub({"PhoneNumber": "x", "EMAIL": "y", "VANID": 3, "Keep": 1}) == {"Keep": 1}


@pytest.mark.parametrize(
    "text",
    ["call me at (970) 555-0188", "call me at 970-555-0188", "call me at 9705550188", "call me at +1 970.555.0188"],
)
def test_mask_text_phones(text):
    assert "555" not in mask_text(text)
    assert "[phone removed]" in mask_text(text)


def test_mask_text_email_address_and_dob():
    text = "Write harbor.lead@example.org, meet at 12 Pier Rd, DOB 03/14/1988."
    out = mask_text(text)
    assert "example.org" not in out and "12 Pier Rd" not in out and "1988" not in out


def test_mask_text_leaves_dates_counts_and_ids():
    text = "Eastside, 2026-10-15: 182 doors counted; VAN user 40201; loaded through 2026-10-17T03:00:00Z"
    assert mask_text(text) == text


@pytest.mark.parametrize("policy,expected", [("full", "Maria Marlowe"), ("initial", "Maria M."), ("none", None)])
def test_display_name_policies(policy, expected):
    assert display_name("Maria", "Marlowe", policy) == expected


def test_mask_args_redacts_names_but_keeps_user_ids():
    out = mask_args({"first_name": "Maria", "last_name": None, "van_user_id": 48804, "office": "Eastside"})
    assert out == {"first_name": "[redacted, 5 chars]", "last_name": "[none]", "van_user_id": 48804,
                   "office": "Eastside"}


async def test_no_voter_id_reaches_the_model_through_the_server(server_factory):
    voters = set(pii_values())
    async with Client(server_factory()) as c:
        texts = []
        for name, args in [("data_status", {}),
                           ("program_results", {"start_date": "2026-10-05", "end_date": "2026-10-16",
                                                "program": "Northstar", "group_by": "person"}),
                           ("find_accounts", {"program": "Northstar", "not_on_roster": True, "limit": 40}),
                           ("account_card", {"van_user_id": 48802, "program": "Northstar"}),
                           ("roster", {"program": "Lakeline"})]:
            result = await c.call_tool(name, args)
            texts.append(result.content[0].text)
    assert not [v for v in voters if v in json.dumps(texts)]


def test_names_policy_none_hides_canvasser_names(tb):
    import dataclasses

    import anyio

    from ngpvan_mcp import tools as t

    tb.config = dataclasses.replace(tb.config, names="none")
    r = anyio.run(lambda: t.program_results(tb, "2026-10-12", "2026-10-16", program="Northstar", group_by="person"))
    assert r["groups"] and all(g["person"] is None for g in r["groups"])
    s = anyio.run(lambda: t.find_accounts(tb, program="Northstar", not_on_roster=True))
    assert s["accounts"] and all(x["name"] == f"VAN user {x['van_user_id']}" for x in s["accounts"])
    assert anyio.run(lambda: t.find_accounts(tb, name="dana", program="Northstar"))["found"] == 0
