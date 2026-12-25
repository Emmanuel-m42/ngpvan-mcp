"""The fake Riverbend committee, shaped by how shared committees work in practice.

Everything here is made up. It is built in code from a fixed seed, so the
data is the same on every run. Every VAN account carries its true owner
and the true person behind it (`ACCOUNTS`), and every Contact History
record carries `_kind` (a door, a phone call, a rolled back knock, a short
training day knock...). The eval answer key and the tests read those
labels, never the server's own rules, so a bug in the rules shows up as a
failure instead of moving the answer key.

The committee, "Riverbend Coalition", holds:

- **Northstar Field**: offices Northside, Eastside and Harbor. The program
  this demo is for. Its organizers make each canvasser's account on
  their office's page, and the record of those (`MADE`) is the roster; two
  canvassers walk with the team on accounts that weren't made there.
- **Lakeline Canvass**: another configured program with its own roster.
- **Crestline**: another vendor nobody configured, knocking the same turf.
- The client's own canvassers on numbered logins ("RCF Canvass 0412").
- Client staff, who make lists, call voters and enter paper.
- A volunteer group that shows up together on two days.

Canvassing runs Monday to Saturday, Sept 28 to Oct 16, 2026. A canvasser's day is about four hours and usually 70
to 110 doors, with some short days and a few strong ones; about 1 in 10 people attempted is reached. "Today" is
Friday, Oct 16.

What broke in the field, and where it is here:

| Field break | Where |
| --- | --- |
| A digit suffix replacement account | "NSF_Tess2 Lindqvist" starts Oct 13, the day after "NSF_Tess Lindqvist" stops |
| Client numbered logins with the client's prefix | "RCF Canvass 0412", "0413" and "0415": one name apart but for the number, so never one person; 0412 also works two lists some days |
| Staff duplicate users split by committee | "Jordan Lee (RCF)" and "Jordan Lee" |
| Shared team turf lists | each office's day is one MiniVAN list sent to the whole office |
| Uploads by a staffer | Northstar's data entry account uploads paper on Oct 8 (canvassers mapped) and Oct 9 (no canvasser) |
| Sync later than the knock | Kofi's Oct 7 knocks sync on Oct 9 |
| A rolled back batch | Omar's second Oct 12 commit is rolled back on Oct 14 |
| Repeated list names | Northstar and Crestline both send an "Eastside turf 4" on Oct 13 |
| A volunteer group starting together | five accounts start within 12 minutes on Sat Oct 10, near Harbor's turf |
| Another vendor on the same turf | Lakeline and Crestline knock Eastside's people on Oct 13 |
| A canvasser whose account isn't on the record | Dana walks Eastside's lists from Oct 12 on "dana ruiz"; Jamie walks a separate Northside list from Oct 9 on "jamie quinlan", starting within minutes of the Northside team |
| New people after the roster import | Dana and Jamie, Nia, and three Harbor trainees who start together on Oct 14 |
| Same name, different person | Lakeline's "LLC_Chris Dale" and Northstar's Chris Dale; volunteer "Dana Ruis" and Northstar's Dana Ruiz |
| A roster person with no account yet, one with no knocks | Rosa Fenwick, Casey Dunn |
| A substitute organizer | "NSF_Sam Reyes", not on the import, sends Eastside's lists from Oct 12 while Gil is out |
| Training list day | Harbor, Sat Oct 10: short days left out by the program's rule |
| Wrong walk type | Northside doors as Walk, Paid Walk and Community Canvass until Oct 10; Priya's Oct 13 doors as Lit Drop, which the program's settings don't list |
| Wrong script | Lena's Oct 15 shift on the client's script; two Lakeline canvassers on Northstar's script on Oct 14 |
| Wrong list name | Crestline's Oct 13 and 14 lists are named "Eastside turf N", like Northstar's |
| Work in another office's precincts (ordinary) | Lena (Eastside) is sent Harbor's list too on Oct 15 and knocks the second half of the day there; Alex knocks 3 there |
| A list mostly out of target precinct | Theo's and Wren's list on Oct 15, the one sent by its number |
| A list partly out of target precinct | Kofi's, Ben's and Chris's on Oct 16: the last 41 doors |
| A few doors out of target precinct | Priya's last 12 on Oct 14 and Omar's last 6 on Oct 15 |
| Voters with no precinct in VAN | about 1 in 100 |

A wrong walk type, script or list name never changes what counts. The account says a door is Northstar's, and the
precinct says which office it counts for; a precinct on no office's list is out of target, so the door doesn't count.

Three ways the roster gets there, one demo state each (build.py): the record of accounts made (`MADE`), an
imported list (`INITIAL_ROSTER`, then `CURATED` after a review), and the program prefix (`NS_RULE`) for a
program whose VAN accounts already exist. Every Northstar account name but Dana's and Jamie's starts with
"NSF_". The data entry account only uploads paper, so no MiniVAN list names it.
"""

from __future__ import annotations

import copy
import random
from datetime import date, datetime, timedelta
from functools import cache
from typing import Any

COMMITTEE_ID = 51001
OTHER_COMMITTEE_ID = 51002
NS, LL = "Northstar Field", "Lakeline Canvass"
CRESTLINE = "Crestline (another vendor, not configured)"
CLIENT_LOGINS, CLIENT_STAFF, VOLUNTEERS = "client canvass logins", "client staff", "volunteers"
TODAY = date(2026, 10, 16)
WEEK2 = date(2026, 10, 5)           # goals, and Crestline, start here
# The three scheduled pulls the demo runs, in UTC (the committee is on Central time, UTC-5 in October).
PULL_TIMES = ("2026-10-06T11:00:00Z", "2026-10-13T11:00:00Z", "2026-10-17T03:00:00Z")
UTC_OFFSET_HOURS = 5

DAYS = [date(2026, 9, 28) + timedelta(days=i) for i in range(19)]
DAYS = [d for d in DAYS if d.weekday() != 6]  # no Sunday shifts
AFTER = [d for d in DAYS if d >= WEEK2]

CONTACT_TYPES = [
    {"contactTypeId": 1, "name": "Phone"},
    {"contactTypeId": 2, "name": "Walk"},
    {"contactTypeId": 36, "name": "Paid Walk"},
    {"contactTypeId": 101, "name": "Community Canvass"},
    {"contactTypeId": 102, "name": "Lit Drop"},   # not in Northstar's settings
]
INPUT_TYPES = [
    {"inputTypeId": 2, "name": "Manual"},
    {"inputTypeId": 4, "name": "Bulk"},
    {"inputTypeId": 14, "name": "MiniVAN"},
]
RESULT_CODES = [
    {"resultCodeId": 1, "name": "Not Home", "shortName": "NH"},
    {"resultCodeId": 2, "name": "Refused", "shortName": "R"},
    {"resultCodeId": 4, "name": "Moved", "shortName": "MV"},
    {"resultCodeId": 14, "name": "Canvassed", "shortName": "Ca"},
]
CHANGE_TYPES = [
    {"ChangeTypeID": 1, "ChangeTypeName": "CreatedOrUpdated", "Description": "The record was created or updated"},
    {"ChangeTypeID": 2, "ChangeTypeName": "Deleted", "Description": "The record was deleted"},
]
WALK, PAID_WALK, PHONE, COMMUNITY, LIT_DROP = 2, 36, 1, 101, 102
MANUAL, BULK, MINIVAN = 2, 4, 14

# Optional export columns. Names are placeholders until a live key's fields/ContactHistory shows them.
NS_SCRIPT, LL_SCRIPT, CRS_SCRIPT, CLIENT_SCRIPT = 9001, 9002, 9003, 9004
# MiniVAN campaigns: the organizer picks one when sending a list. Names aren't in the export, so the
# demo has IDs only, as a live key may (not yet confirmed against a live key).
NS_CAMPAIGN, LL_CAMPAIGN, CRS_CAMPAIGN, CLIENT_CAMPAIGN = 5101, 5201, 5301, 5401
CORE_COLUMNS = ["ContactsContactID", "VanID", "ResultID", "CanvassedBy", "CommitteeID", "CreatedBy",
                "DateCreated", "DateCanvassed", "InputTypeID", "ContactTypeID", "ChangeTypeId", "ErrorMessage"]
OPTIONAL_COLUMNS = ["TeamID", "ScriptID", "MiniVANCampaignID"]
# What this fake key's fields/ContactHistory offers: team and script, not MiniVAN campaign. Script is a coded
# field, so it lists its values with names; team has no names. Whether a live key offers these is not yet
# confirmed against a live key.
OFFERED_COLUMNS = ["TeamID", "ScriptID"]
AVAILABLE_VALUES = {"ScriptID": [{"id": 9001, "name": "Northstar doors 2026"}, {"id": 9002, "name": "Lakeline canvass"},
                                 {"id": 9003, "name": "Crestline door script"}, {"id": 9004, "name": "RCF field script"}]}

# A public demo of a tool that makes canvasser accounts, on its own made up program. Nothing made there comes here.
ACCOUNT_PAGE = "https://ebot.vote/demos/canvasser-accounts"

PROGRAMS: list[dict[str, Any]] = [
    {
        "name": NS,
        "committee_id": COMMITTEE_ID,
        "offices": ["Northside", "Eastside", "Harbor"],
        "door_contact_types": ["Walk", "Paid Walk", "Community Canvass"],
        "contacted_results": ["Canvassed"],
        "doors_per_canvasser_day": 80,
        "matching": {"our_tags": ["NSF_"]},
        "account_page": ACCOUNT_PAGE,
        "precincts": {"Northside": [str(x) for x in range(101, 107)], "Eastside": [str(x) for x in range(201, 207)],
                      "Harbor": [str(x) for x in range(301, 307)]},
    },
    {
        "name": LL,
        "committee_id": COMMITTEE_ID,
        "offices": ["Lakeline"],
        "door_contact_types": ["Walk", "Paid Walk", "Community Canvass"],
        "contacted_results": ["Canvassed"],
        "doors_per_canvasser_day": 80,
        "matching": {"our_tags": ["LLC_"]},
    },
]


def _a(uid, first, last, owner, person, office=None, role="canvasser"):
    return {"van_user_id": uid, "first_name": first, "last_name": last, "owner": owner, "person": person,
            "office": office, "role": role}


# Every account in the committee, with who really owns it and which real person it is.
ACCOUNTS = [
    # Northstar staff.
    _a(40100, "NSF_Dee", "Walton", NS, "dee-walton", "Northside", "organizer"),
    _a(40200, "NSF_Gil", "Moreno", NS, "gil-moreno", "Eastside", "organizer"),
    _a(40300, "NSF_June", "Okafor", NS, "june-okafor", "Harbor", "organizer"),
    _a(40900, "NSF_Data", "Entry", NS, "ns-data-entry", "Northside", "data_entry"),
    _a(40210, "NSF_Sam", "Reyes", NS, "sam-reyes", "Eastside", "organizer"),   # covers Eastside from Oct 12
    # Northstar canvassers ...
    _a(40101, "NSF_Maya", "Kessler", NS, "maya-kessler", "Northside"),
    _a(40102, "NSF_Jordan", "Pike", NS, "jordan-pike", "Northside"),
    _a(40103, "NSF_Priya", "Sandoval", NS, "priya-sandoval", "Northside"),
    _a(40201, "NSF_Alex", "Marsh", NS, "alex-marsh", "Eastside"),
    _a(40202, "NSF_Tess", "Lindqvist", NS, "tess-lindqvist", "Eastside"),
    _a(40203, "NSF_Omar", "Haddad", NS, "omar-haddad", "Eastside"),
    _a(40204, "NSF_Lena", "Voss", NS, "lena-voss", "Eastside"),
    _a(40301, "NSF_Ruth", "Bellamy", NS, "ruth-bellamy", "Harbor"),
    _a(40302, "NSF_Kofi", "Asante", NS, "kofi-asante", "Harbor"),
    _a(40303, "NSF_Casey", "Dunn", NS, "casey-dunn", "Harbor"),
    _a(40304, "NSF_Ben", "Corliss", NS, "ben-corliss", "Harbor"),
    _a(40305, "NSF_Chris", "Dale", NS, "chris-dale", "Harbor"),
    # ... a replacement account after a lost login ...
    _a(40205, "NSF_Tess2", "Lindqvist", NS, "tess-lindqvist", "Eastside"),
    # ... two people whose accounts aren't on the record ...
    _a(48801, "jamie", "quinlan", NS, "jamie-quinlan", "Northside"),
    _a(48802, "dana", "ruiz", NS, "dana-ruiz", "Eastside"),
    # ... and people who joined later.
    _a(40206, "NSF_Nia", "Talbot", NS, "nia-talbot", "Eastside"),
    _a(40306, "NSF_Ines", "Calder", NS, "ines-calder", "Harbor"),
    _a(40307, "NSF_Theo", "Brandt", NS, "theo-brandt", "Harbor"),
    _a(40308, "NSF_Wren", "Oduya", NS, "wren-oduya", "Harbor"),
    # Lakeline Canvass.
    _a(60100, "LLC_Rae", "Holm", LL, "rae-holm", "Lakeline", "organizer"),
    _a(60101, "LLC_Alex", "Mendez", LL, "alex-mendez", "Lakeline"),
    _a(60102, "LLC_Kim", "Nguyen", LL, "kim-nguyen", "Lakeline"),
    _a(60103, "LLC_Luis", "Garza", LL, "luis-garza", "Lakeline"),
    _a(60104, "LLC_Ivy", "Park", LL, "ivy-park", "Lakeline"),
    _a(60105, "LLC_Chris", "Dale", LL, "chris-dale-lakeline", "Lakeline"),
    # Crestline, a vendor nobody configured.
    _a(62001, "CRS_Pat", "Ober", CRESTLINE, "pat-ober", role="organizer"),
    _a(62002, "CRS_Lee", "Vance", CRESTLINE, "lee-vance"),
    _a(62003, "CRS_Mo", "Ito", CRESTLINE, "mo-ito"),
    _a(62004, "CRS_Ana", "Lund", CRESTLINE, "ana-lund"),
    # The client: staff (one person, two users) and numbered canvass logins.
    _a(70001, "Jordan", "Lee (RCF)", CLIENT_STAFF, "jordan-lee", role="staff"),
    _a(70002, "Jordan", "Lee", CLIENT_STAFF, "jordan-lee", role="staff"),
    _a(71412, "RCF", "Canvass 0412", CLIENT_LOGINS, "login-0412", role="login"),
    _a(71413, "RCF", "Canvass 0413", CLIENT_LOGINS, "login-0413", role="login"),
    _a(71415, "RCF", "Canvass 0415", CLIENT_LOGINS, "login-0415", role="login"),
    # Volunteers who come out together.
    _a(72001, "sara", "bell", VOLUNTEERS, "sara-bell"),
    _a(72002, "Dana", "Ruis", VOLUNTEERS, "dana-ruis"),
    _a(72003, "Mike", "Tran", VOLUNTEERS, "mike-tran"),
    _a(72004, "Lou", "Perez", VOLUNTEERS, "lou-perez"),
    _a(72005, "Gwen", "Adair", VOLUNTEERS, "gwen-adair"),
]
BY_UID = {a["van_user_id"]: a for a in ACCOUNTS}
# VAN teams on the knocks (IDs only; no team names are documented). Northstar has one team per office;
# Jamie's account was never put on one.
TEAMS = {"Northside": 3101, "Eastside": 3102, "Harbor": 3103, "Lakeline": 3201}
TEAM_OF = {a["van_user_id"]: TEAMS[a["office"]] for a in ACCOUNTS
           if a["office"] in TEAMS and a["role"] == "canvasser" and a["van_user_id"] != 48801}
TEAM_OF |= {u: 3301 for u in (71412, 71413, 71415)}


def _r(program, person, first, last, office, uid=None, role="canvasser"):
    return {"program": program, "person": person, "first_name": first, "last_name": last, "office": office,
            "van_user_id": uid, "role": role}


# The roster each program loaded on Oct 5 from its own account system: a person's explicit import.
INITIAL_ROSTER = [
    _r(NS, "dee-walton", "Dee", "Walton", "Northside", 40100, "organizer"),
    _r(NS, "gil-moreno", "Gil", "Moreno", "Eastside", 40200, "organizer"),
    _r(NS, "june-okafor", "June", "Okafor", "Harbor", 40300, "organizer"),
    _r(NS, "ns-data-entry", "Northstar", "Data Entry", "Northside", 40900, "data_entry"),
    _r(NS, "maya-kessler", "Maya", "Kessler", "Northside", 40101),
    _r(NS, "jordan-pike", "Jordan", "Pike", "Northside", 40102),
    _r(NS, "priya-sandoval", "Priya", "Sandoval", "Northside", 40103),
    _r(NS, "rosa-fenwick", "Rosa", "Fenwick", "Northside"),  # on the roster, no VAN account yet
    _r(NS, "alex-marsh", "Alex", "Marsh", "Eastside", 40201),
    _r(NS, "tess-lindqvist", "Tess", "Lindqvist", "Eastside", 40202),
    _r(NS, "omar-haddad", "Omar", "Haddad", "Eastside", 40203),
    _r(NS, "lena-voss", "Lena", "Voss", "Eastside", 40204),
    _r(NS, "ruth-bellamy", "Ruth", "Bellamy", "Harbor", 40301),
    _r(NS, "kofi-asante", "Kofi", "Asante", "Harbor", 40302),
    _r(NS, "casey-dunn", "Casey", "Dunn", "Harbor", 40303),
    _r(NS, "ben-corliss", "Ben", "Corliss", "Harbor", 40304),
    _r(NS, "chris-dale", "Chris", "Dale", "Harbor", 40305),
    _r(LL, "rae-holm", "Rae", "Holm", "Lakeline", 60100, "organizer"),
    _r(LL, "alex-mendez", "Alex", "Mendez", "Lakeline", 60101),
    _r(LL, "kim-nguyen", "Kim", "Nguyen", "Lakeline", 60102),
    _r(LL, "luis-garza", "Luis", "Garza", "Lakeline", 60103),
    _r(LL, "ivy-park", "Ivy", "Park", "Lakeline", 60104),
    _r(LL, "chris-dale-lakeline", "Chris", "Dale", "Lakeline", 60105),
]

# Northstar's account record: every account its organizers made, on which day, by whom. Dana's and Jamie's aren't on
# it, so nothing says whose they are until a person does.
_OFFICE_ORGANIZER = {"Northside": "Dee Walton", "Eastside": "Gil Moreno", "Harbor": "June Okafor"}
_LATER = {40210: "2026-10-09", 40206: "2026-10-12", 40205: "2026-10-13", 40306: "2026-10-14", 40307: "2026-10-14",
          40308: "2026-10-14"}
MADE = [{"van_user_id": a["van_user_id"], "van_name": f"{a['first_name']} {a['last_name']}", "office": a["office"], "role": a["role"],
         "made_on": _LATER.get(a["van_user_id"], "2026-09-24" if a["role"] != "canvasser" else "2026-09-25"),
         "made_by": _OFFICE_ORGANIZER[a["office"]] if a["role"] == "canvasser" else "Northstar data team"}
        for a in ACCOUNTS if a["owner"] == NS and a["van_user_id"] not in (48801, 48802)]
MADE.sort(key=lambda m: (m["made_on"], m["made_by"] != "Northstar data team", m["van_user_id"]))

# The first review pass on the imported roster: the "curated" demo state. Each entry is (action, van_user_id,
# target): merge into the person holding target's account, or ours as a new person in an office, or not ours.
# Jamie and Crestline are left undecided on purpose.
CURATED = (
    [("merge", 40205, 40202)]
    + [("ours", uid, office) for uid, office in ((48802, "Eastside"), (40206, "Eastside"), (40306, "Harbor"),
                                                 (40307, "Harbor"), (40308, "Harbor"))]
    + [("not_ours", uid, None) for uid in (70001, 70002, 71412, 71413, 71415, 72001, 72002, 72003, 72004, 72005)]
)

# The rule a Northstar organizer saves in the "rule" demo state, the day after the first week (so the
# accounts that start later show as new). Lakeline works by its own prefix in every state without an import.
NS_RULE = {"prefix": "NSF_"}
NS_RULE_DATA_THROUGH = "2026-10-09"
LL_RULE = {"prefix": "LLC_"}

EXCLUSIONS = [
    {"program": NS, "kind": "training_day", "office": "Harbor", "date": "2026-10-10", "floor": 25,
     "reason": "Harbor training list day; canvasser days under 25 doors are practice"},
]

GOALS = (
    [{"program": NS, "office": o, "date": d.isoformat(), "doors": g}
     for d in AFTER for o, g in (("Northside", 260), ("Eastside", 420), ("Harbor", 340 if d.day < 14 else 600))]
    + [{"program": LL, "office": "Lakeline", "date": d.isoformat(), "doors": 440} for d in AFTER]
)

# Where each group's turf is: its precincts, each with PRECINCT_SIZE voters. A voter's VAN ID says which
# precinct they live in (precinct_of), so a day's list is two precincts and nobody is knocked twice on it.
PRECINCT_SIZE = 500
AREAS = {"Northside": range(101, 107), "Eastside": range(201, 207), "Harbor": range(301, 307),
         "Lakeline": range(401, 405), "Client": range(501, 505), "Crestline": range(601, 604),
         "Unlisted": range(510, 512)}      # on no office's list


def precinct_of(voter: int) -> int:
    return (voter - 100_000_000) // 1000


def precinct_name(voter: int) -> str | None:
    """What VAN shows as this person's precinct. About 1 in 100 has none."""
    return None if voter % 100 == 37 else str(precinct_of(voter))


DISTRICT_FIELDS = [
    {"districtFieldId": 903, "name": "State House", "parentFieldId": None, "isCustomDistrict": False},
    {"districtFieldId": 907, "name": "Precinct", "parentFieldId": None, "isCustomDistrict": False},
]
# Doors away from the office's own turf: (account, day) to (how many of the day's last doors, whose precincts).
# Lena works Harbor's precincts for the second half of Oct 15, on Harbor's list, and Alex knocks three there. "Unlisted"
# is out of target precinct: most of one Harbor list on Oct 15, part of another on Oct 16, and a few by Omar and Priya.
AWAY = {(40204, date(2026, 10, 15)): (41, "Harbor"), (40201, date(2026, 10, 15)): (3, "Harbor"),
        (40203, date(2026, 10, 15)): (6, "Unlisted"), (40103, date(2026, 10, 14)): (12, "Unlisted"),
        (40307, date(2026, 10, 15)): (62, "Unlisted"), (40308, date(2026, 10, 15)): (58, "Unlisted"),
        (40302, date(2026, 10, 16)): (10, "Unlisted"), (40304, date(2026, 10, 16)): (14, "Unlisted"),
        (40305, date(2026, 10, 16)): (17, "Unlisted")}
ALSO_SENT = {(40204, date(2026, 10, 15)): "Harbor"}         # sent that office's list too
# The list mostly out of target on Oct 15 (Theo's and Wren's); its number is the one the docs and tests quote.
MOSTLY_OUT, MOSTLY_OUT_NUMBER = ("Harbor", date(2026, 10, 15), 2), "35536745-88712"
SLOW = {"tess-lindqvist", "kofi-asante"}
SEED = 20261022


def _who_knocks(day: date) -> dict[str, list[int]]:
    """Which accounts knock for each Northstar office on a day."""
    east = [40201, 40204, 40203, 40202 if day <= date(2026, 10, 12) else 40205]
    if day >= date(2026, 10, 12):
        east += [40206] if day == date(2026, 10, 14) else [48802, 40206]
    harbor = [40301, 40302, 40304, 40305]
    if day >= date(2026, 10, 14):
        harbor += [40306, 40307, 40308]
    return {"Northside": [40101, 40102, 40103], "Eastside": east, "Harbor": harbor}


def _lists(office: str, uids: list[int]) -> list[list[int]]:
    """An office's day as the lists its organizer cuts: one to four people each, so a list is a few hundred doors at
    most and never the whole office."""
    together = {"Northside": [{40101, 40102}, {40103}], "Eastside": [{40201, 40204, 40206, 48802}, {40203, 40202, 40205}],
                "Harbor": [{40302, 40304, 40305}, {40301, 40306}, {40307, 40308}]}[office]
    return [x for t in together if (x := [u for u in uids if u in t])]


def turf_name(office: str, day: date, i: int = 0) -> str:
    """The name of an office's i-th list of the day. The numbers come round again every four days."""
    return f"{office} turf {day.day % 4 * 3 + i + 1}"


def list_number(export_id: int) -> str:
    """The number an organizer sees for a list, in VAN's form. Made up, one for each list; never the export's own ID."""
    return f"{35_400_000 + (export_id - 13_000) * 611}-{10_000 + export_id * 7_919 % 90_000}"


class _Builder:
    def __init__(self) -> None:
        self.rng = random.Random(SEED)
        self.next_id = 7_000_001
        self.records: list[dict[str, Any]] = []
        self.exports: list[dict[str, Any]] = []
        self.next_export = 13001
        self.pools: dict[tuple, list[int]] = {}

    def turf(self, area: str, day: date) -> list[int]:
        """The two precincts an area's list covers on a day."""
        ps, i = AREAS[area], day.toordinal() * 2
        return [ps[i % len(ps)], ps[(i + 1) % len(ps)]]

    def voter(self, area: str, day: date, group: str = "", half: int = 0) -> int:
        """Someone on the day's list this group hasn't knocked yet that day. `half` is the precinct a canvasser
        works first; when its people run out they go on to the other."""
        turf = self.turf(area, day)
        for precinct in (turf[half % 2], turf[(half + 1) % 2]):
            pool = self.pools.get((day, group, precinct))
            if pool is None:
                pool = self.pools[(day, group, precinct)] = random.Random(
                    f"{SEED} {day} {group} {precinct}").sample(range(PRECINCT_SIZE), PRECINCT_SIZE)
            if pool:
                return 100_000_000 + precinct * 1000 + pool.pop()
        raise ValueError(f"{area}'s list for {day} ran out")

    def result(self) -> int:
        x = self.rng.random()
        return 14 if x < 0.10 else 1 if x < 0.92 else 2 if x < 0.97 else 4   # about 1 in 10 reached

    def add(self, when: datetime, canvassed_by: int, created_by: int, contact_type: int, input_type: int, kind: str,
            *, voter: int, script: int | None = None, campaign: int | None = None, committee: int = COMMITTEE_ID,
            created: datetime | None = None, deleted_at: str | None = None) -> None:
        created = created or when + timedelta(minutes=self.rng.randint(1, 20))
        row = {
            "ContactsContactID": self.next_id, "VanID": voter, "ResultID": self.result(),
            "CanvassedBy": canvassed_by, "CommitteeID": committee, "CreatedBy": created_by,
            "DateCreated": created, "DateCanvassed": when, "InputTypeID": input_type,
            "ContactTypeID": contact_type, "ChangeTypeId": 1, "ErrorMessage": "",
            "TeamID": TEAM_OF.get(canvassed_by) if input_type == MINIVAN else None, "ScriptID": script,
            "MiniVANCampaignID": campaign,
        }
        self.next_id += 1
        changed = created + timedelta(hours=UTC_OFFSET_HOURS)
        versions = [{"changed_at": changed.strftime("%Y-%m-%dT%H:%M:%SZ"), "row": row}]
        if deleted_at:
            versions.append({"changed_at": deleted_at, "row": dict(row, ChangeTypeId=2)})
        self.records.append({"versions": versions, "_kind": kind})

    def shift(self, day: date, uid: int, n: int, area: str, start_minute: int, *, script: int | None,
              campaign: int | None = None, kind: str = "door", types: tuple[int, ...] = (WALK,),
              minutes: float | None = None, synced: datetime | None = None, deleted_at: str | None = None,
              committee: int = COMMITTEE_ID) -> None:
        """One canvasser's day: `n` doors spread unevenly over about four hours, or less on a short day."""
        t = datetime(day.year, day.month, day.day, 10, 0) + timedelta(minutes=start_minute)
        if minutes is None:
            slow = BY_UID[uid]["person"] in SLOW
            minutes = self.rng.uniform(215, 250) if n >= 65 or slow else n * self.rng.uniform(2.3, 2.9)
        waits = [self.rng.uniform(0.5, 1.5) for _ in range(n)]
        step = minutes / (sum(waits) or 1)
        far, there = AWAY.get((uid, day), (0, area)) if kind == "door" else (0, area)
        for i in range(n):
            self.add(t.replace(microsecond=0), uid, uid, types[i % len(types)], MINIVAN, kind,
                     voter=self.voter(there if i >= n - far else area, day, BY_UID[uid]["owner"], uid), script=script,
                     campaign=campaign, committee=committee, deleted_at=deleted_at,
                     created=synced + timedelta(seconds=i) if synced else None)
            t += timedelta(minutes=waits[i] * step)

    def export(self, day: date, name: str, creator: int, canvassers: list[int], hour: int = 9,
               number: str | None = None) -> None:
        when = datetime(day.year, day.month, day.day, hour, 30) + timedelta(hours=UTC_OFFSET_HOURS)
        c = BY_UID[creator]
        self.exports.append({
            "minivanExportId": self.next_export, "name": f"List {number or list_number(self.next_export)} ({name})",
            "dateCreated": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "createdBy": {"userId": creator, "firstName": c["first_name"], "lastName": c["last_name"]},
            "canvassers": [{"canvasserId": u, "firstName": BY_UID[u]["first_name"],
                            "lastName": BY_UID[u]["last_name"]} for u in canvassers],
        })
        self.next_export += 1

    def doors(self, person: str) -> int:
        """Doors in one day: most days 70 to 110, some short days, a few strong ones."""
        if person in SLOW:
            return self.rng.randint(45, 55)
        x = self.rng.random()
        lo, hi = (40, 60) if x < 0.08 else (120, 138) if x < 0.16 else (70, 110)
        return self.rng.randint(lo, hi)


ORGANIZER = {"Northside": 40100, "Eastside": 40200, "Harbor": 40300}


def _build() -> dict[str, Any]:
    b = _Builder()
    for day in DAYS:
        teams = _who_knocks(day)
        if day >= date(2026, 10, 9):
            # Jamie works a separate Northside list, sent under the client's campaign, with the client's script.
            b.export(day, f"Northside walk-in {day.day}", ORGANIZER["Northside"], [48801])
            b.shift(day, 48801, b.doors("jamie-quinlan"), "Northside", b.rng.randint(0, 15), script=CLIENT_SCRIPT,
                    campaign=CLIENT_CAMPAIGN)
        for office, uids in teams.items():
            maker = 40210 if office == "Eastside" and day >= date(2026, 10, 12) else ORGANIZER[office]  # Gil is out
            also = [u for (u, d), o in ALSO_SENT.items() if d == day and o == office]
            for i, walkers in enumerate(_lists(office, uids)):
                b.export(day, turf_name(office, day, i), maker, walkers + (also if i == 1 else []),
                         number=MOSTLY_OUT_NUMBER if (office, day, i) == MOSTLY_OUT else None)
            base = {"Northside": 0, "Eastside": 10, "Harbor": 20}[office]
            for uid in uids:
                person = BY_UID[uid]["person"]
                n = b.doors(person)
                kind, types, area, start = "door", (WALK,), office, base + b.rng.randint(0, 15)
                synced = deleted = None
                if office == "Northside" and day <= date(2026, 10, 10):
                    types = (WALK, PAID_WALK, COMMUNITY)               # contact type drift
                if uid == 40103 and day == date(2026, 10, 13):
                    types = (LIT_DROP,)                                 # a walk type the settings don't list
                if office == "Harbor" and day == date(2026, 10, 10):
                    n, kind = b.rng.randint(8, 18), "training_short"    # training list day
                if uid in (40306, 40307, 40308) and day == date(2026, 10, 14):
                    start = 30 + (uid - 40306) * 4                     # trainees start together
                if uid == 40302 and day == date(2026, 10, 7):
                    synced = datetime(2026, 10, 9, 18, 0)              # the phone syncs two days late
                script = CLIENT_SCRIPT if uid == 40204 and day == date(2026, 10, 15) else NS_SCRIPT  # slip up
                b.shift(day, uid, n, area, start, script=script, campaign=NS_CAMPAIGN, kind=kind, types=types,
                        synced=synced, deleted_at=deleted)
                if uid == 40203 and day == date(2026, 10, 12):
                    # A second commit the same afternoon, rolled back on Oct 14.
                    b.shift(day, uid, 34, office, 300, script=NS_SCRIPT, campaign=NS_CAMPAIGN, kind="rolled_back",
                            deleted_at="2026-10-14T15:30:00Z")

        # Lakeline: its own two lists every day, Eastside's people on Oct 13; Northstar's script by mistake Oct 14.
        ll = [60101, 60102, 60103, 60104, 60105]
        b.export(day, f"Lakeline {day:%b} {day.day}", 60100, ll[:3])
        b.export(day, f"Lakeline {day:%b} {day.day} B", 60100, ll[3:])
        for uid in ll:
            area = "Eastside" if day == date(2026, 10, 13) else "Lakeline"
            script = NS_SCRIPT if day == date(2026, 10, 14) and uid in (60102, 60103) else LL_SCRIPT
            b.shift(day, uid, b.doors(""), area, 5 + b.rng.randint(0, 20), script=script, campaign=LL_CAMPAIGN)

        # Crestline from Oct 5, on Eastside's turf Oct 13 and 14, with list names that repeat ours.
        if day >= WEEK2:
            crs = [62002, 62003, 62004]
            on_east = day in (date(2026, 10, 13), date(2026, 10, 14))
            b.export(day, turf_name("Eastside", day) if on_east else f"CRS walk {day.day}", 62001, crs)
            campaign = NS_CAMPAIGN if day == date(2026, 10, 13) else CRS_CAMPAIGN  # slip up: our campaign
            for uid in crs:
                b.shift(day, uid, b.doors(""), "Eastside" if on_east else "Crestline",
                        15 + b.rng.randint(0, 15), script=CRS_SCRIPT, campaign=campaign)

        # The client's numbered logins, most days; 0412 works two lists at once on some days.
        staff = 70001 if day.day % 3 else 70002
        for uid in (71412, 71413, 71415):
            if uid == 71415 and day.weekday() == 5:
                continue
            two = uid == 71412 and day in (date(2026, 10, 6), date(2026, 10, 8), date(2026, 10, 13),
                                           date(2026, 10, 15))
            b.export(day, f"RCF canvass {day.day}", staff, [uid])
            b.shift(day, uid, b.doors(""), "Client", b.rng.randint(0, 30), script=CLIENT_SCRIPT,
                    campaign=CLIENT_CAMPAIGN)
            if two:
                b.export(day, f"RCF canvass {day.day} B", staff, [uid])
                b.shift(day, uid, b.rng.randint(70, 95), "Client", b.rng.randint(0, 10), script=CLIENT_SCRIPT,
                        campaign=CLIENT_CAMPAIGN)

        # Client staff call voters every day (not doors).
        for i in range(b.rng.randint(10, 20)):
            t = datetime(day.year, day.month, day.day, 13, 0) + timedelta(minutes=i * 7)
            b.add(t, staff, staff, PHONE, MANUAL, "phone", voter=b.voter("Client", day, "calls"))

        # The volunteer group: a Saturday and a Wednesday, near Harbor's turf, lists made by client staff.
        if day in (date(2026, 10, 10), date(2026, 10, 14)):
            vols = [72001, 72002, 72003, 72004, 72005]
            b.export(day, "Volunteer day", 70001, vols[:3])
            b.export(day, "Volunteer day B", 70001, vols[3:])
            for i, uid in enumerate(vols):
                b.shift(day, uid, b.rng.randint(25, 45), "Harbor", 20 + i * 3, script=CLIENT_SCRIPT,
                        campaign=CLIENT_CAMPAIGN)

    # Northstar's data entry account uploads paper.
    for i in range(40):  # Oct 8: CanvassedBy mapped to Maya and Jordan.
        t = datetime(2026, 10, 7, 12, 0) + timedelta(minutes=i)
        b.add(t, (40101, 40102)[i % 2], 40900, WALK, BULK, "door", voter=b.voter("Northside", t.date(), "paper"),
              created=datetime(2026, 10, 8, 16, 0) + timedelta(seconds=i))
    for i in range(48):  # Oct 9: CanvassedBy left as the uploader.
        t = datetime(2026, 10, 9, 12, 0) + timedelta(minutes=i)
        b.add(t, 40900, 40900, WALK, BULK, "upload_no_canvasser", voter=b.voter("Northside", t.date(), "paper"),
              created=datetime(2026, 10, 9, 17, 0) + timedelta(seconds=i))

    # Client staff entering paper under their own logins, Oct 13 to 15.
    for day in (date(2026, 10, 13), date(2026, 10, 14), date(2026, 10, 15)):
        for i in range(15):
            t = datetime(day.year, day.month, day.day, 15, 0) + timedelta(minutes=i)
            b.add(t, 70001, 70001, WALK, MANUAL, "staff_entry", voter=b.voter("Client", day, "staff"))

    # A few rows from another committee the key can see.
    for i in range(12):
        t = datetime(2026, 10, 14, 11, 0) + timedelta(minutes=i * 4)
        b.add(t, 40101, 40101, WALK, MINIVAN, "other_committee", voter=b.voter("Northside", t.date(), "other"),
              committee=OTHER_COMMITTEE_ID)

    return {
        "apiKeyProfile": {"committeeId": COMMITTEE_ID, "committeeName": "Riverbend Coalition (demo)",
                          "databaseName": "My Campaign", "apiKeyTypeName": "Custom Integration",
                          "hasMyCampaign": True, "hasMyVoters": False, "userFirstName": "Demo",
                          "userLastName": "Integration"},
        "contactTypes": CONTACT_TYPES, "inputTypes": INPUT_TYPES, "resultCodes": RESULT_CODES,
        "changeTypes": {"ContactHistory": CHANGE_TYPES},
        "resources": ["ContactHistory", "ContactsSurveyResponses"],
        "records": b.records,
        "minivanExports": b.exports,
    }


@cache
def _cached() -> dict[str, Any]:
    return _build()


def committee_data() -> dict[str, Any]:
    """What the fake VAN serves: lookups, Contact History records with their versions, MiniVAN exports."""
    return copy.deepcopy(_cached())


def program_side() -> dict[str, Any]:
    """What the programs keep on their own side: the roster each imported, exclusions and goals."""
    return copy.deepcopy({"programs": PROGRAMS, "roster": INITIAL_ROSTER, "exclusions": EXCLUSIONS, "goals": GOALS})


def current_rows(data: dict[str, Any], as_of: str | None = None) -> list[dict[str, Any]]:
    """Each record's latest version as of `as_of` (UTC ISO), with `_kind` attached."""
    out = []
    for rec in data["records"]:
        versions = [v for v in rec["versions"] if as_of is None or v["changed_at"] <= as_of]
        if versions:
            out.append(versions[-1]["row"] | {"_kind": rec["_kind"]})
    return out


def true_owner(uid: int) -> str:
    return BY_UID[uid]["owner"]


def true_person(uid: int) -> str:
    return BY_UID[uid]["person"]
