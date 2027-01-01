"""`ngpvan-mcp-keycheck`: test the server's assumptions against a live key, read only.

The server is built to VAN's documented export format, public code that ran
against live keys, and field experience; some details are modeled. This runs the
calls that settle each assumption and prints pass, fail or unknown for each:

1. `GET /apiKeyProfiles`: the key's committee and database mode, against the
   config.
2. `GET /changedEntityExportJobs/resources`: is ContactHistory granted?
3. `fields/ContactHistory`: the column list, and whether the evidence columns
   can be requested.
4. `changeTypes/ContactHistory`: which ID means a deletion.
5. One small ContactHistory export over the last day, through the real
   puller into a throwaway database: the header, the date format,
   `CanvassedBy` against `CreatedBy` on MiniVAN and bulk rows, and the
   `CommitteeID` values.
6. `GET /minivanExports?$expand=canvassers` and one export by ID: do the
   canvasser IDs equal `CanvassedBy`, and do the exports give names for the
   IDs the review needs?
7. The contact type and input type lookups.
8. For survey answers and for activist codes: the columns, the deletion type,
   a one day export, whether it shows who recorded each one and the knock it
   goes with, whether those two agree, and the names for the IDs. Who recorded
   it is very likely in the export but not confirmed against a live key, so
   this is the check to read first.

It records shapes only: headers, field names, ID types and counts of
distinct values. Never a voter row, a voter ID or anyone's name. With
`--end-to-end` it then runs the full puller into a temporary database and
the reporting tools against it, and reports what each returned in counts.

Nothing here writes to VAN. The only POST is the export job request, which
VAN documents as the way to read changes.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import anyio
import httpx

from .client import VanApiError, VanClient
from .export import (ANSWER_COLUMNS, ANSWER_REQUIRED, CORE, DEFAULT_OPTIONAL, Puller, PullError, PullSettings,
                     parse_precinct)
from .programs import Program
from .rules import list_parts
from .store import ANSWER_TABLES, CODES, SURVEY, Store

PASS, FAIL, UNKNOWN = "pass", "fail", "unknown"


@dataclass
class Check:
    id: str
    assumption: str
    source: str             # official docs, public code, field experience, modeled
    root: bool              # if wrong, counts or the roster are wrong at the root
    result: str = UNKNOWN
    detail: dict[str, Any] = field(default_factory=dict)


def _field_names(items: Any) -> list[str]:
    if isinstance(items, dict):
        items = items.get("items") or []
    out = []
    for f in items or []:
        if isinstance(f, str):
            out.append(f)
        elif isinstance(f, dict):
            name = f.get("fieldName") or f.get("name")
            if name:
                out.append(str(name))
    return out


class KeyCheck:
    def __init__(self, van: VanClient, *, programs: list[Program], database_mode: int,
                 optional_columns: dict[str, str] | None = None, bulk_input_types: tuple[str, ...] = ("Bulk",),
                 download: httpx.AsyncClient | None = None, sleep: Callable | None = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC), poll_seconds: float = 10.0,
                 workdir: Path | None = None, precinct_field: str = "Precinct",
                 answer_columns: dict[str, dict[str, str]] | None = None) -> None:
        self.precinct_field = precinct_field
        self.answer_columns = answer_columns or {}     # as PullSettings has them: survey_columns and code_columns
        self.van, self.programs, self.database_mode = van, programs, database_mode
        self.optional = DEFAULT_OPTIONAL if optional_columns is None else optional_columns
        self.bulk_input_types = bulk_input_types
        self.download, self.sleep, self.clock, self.poll = download, sleep, clock, poll_seconds
        self.workdir = workdir
        self.checks: list[Check] = []
        self.profile: dict[str, Any] = {}

    def add(self, check: Check) -> Check:
        self.checks.append(check)
        return check

    def _puller(self, store: Store, days: float) -> Puller:
        kw: dict[str, Any] = {"clock": self.clock}
        if self.download is not None:
            kw["download"] = self.download
        if self.sleep is not None:
            kw["sleep"] = self.sleep
        settings = PullSettings(first_window_days=days, poll_seconds=self.poll, optional_columns=dict(self.optional),
                                **self.answer_columns)
        return Puller(self.van, store, settings, **kw)

    async def _get(self, check: Check, path: str, **params: Any) -> Any:
        try:
            return await self.van.get(path, **params)
        except VanApiError as exc:
            check.result = FAIL if exc.status in (401, 403) else UNKNOWN
            check.detail["error"] = f"HTTP {exc.status} {exc.code}"
            return None

    # -- the checks ------------------------------------------------------------

    async def key_profile(self) -> None:
        c = self.add(Check("key_context", "The key's committee is the one the config names for each program, and "
                           "its database mode matches the config", "official docs", root=True))
        page = await self._get(c, "/apiKeyProfiles")
        if page is None:
            return
        self.profile = (page.get("items") or [{}])[0] if isinstance(page, dict) else {}
        committee = self.profile.get("committeeId")
        db = str(self.profile.get("databaseName") or "")
        mode = 1 if "campaign" in db.lower() else 0 if "voter" in db.lower() else None
        wrong = [p.name for p in self.programs if committee is not None and p.committee_id != committee]
        c.detail = {"committee_id_present": committee is not None, "database_name": db or None,
                    "database_mode_from_key": mode, "database_mode_in_config": self.database_mode,
                    "programs_in_another_committee": len(wrong),
                    "profile_fields": sorted(self.profile)}
        if committee is None or mode is None:
            c.result = UNKNOWN
        else:
            c.result = PASS if not wrong and mode == self.database_mode else FAIL
        self.add(Check("my_voters_note", "MiniVAN canvassing on the voter file lands in My Voters (mode 0); a My "
                       "Campaign key (mode 1) may not see it", "official docs", root=True,
                       result=UNKNOWN, detail={"database_mode_in_config": self.database_mode,
                                               "how_to_settle": "compare a known day's door count in VAN with the "
                                                                "sample export below"}))

    async def resources(self) -> None:
        c = self.add(Check("export_permission", "Changed Entity Export is enabled for the key and ContactHistory "
                           "is one of its resources", "official docs", root=True))
        res = await self._get(c, "/changedEntityExportJobs/resources")
        if res is None:
            return
        names = _field_names(res) if not (isinstance(res, list) and all(isinstance(x, str) for x in res)) else res
        c.detail = {"resources": sorted(names)}
        c.result = PASS if "ContactHistory" in names else FAIL

    async def fields(self) -> None:
        c = self.add(Check("columns", "ContactHistory carries the core columns the parser needs (public code's "
                           "header)", "public code", root=True))
        items = await self._get(c, "/changedEntityExportJobs/fields/ContactHistory")
        if items is None:
            return
        names = _field_names(items)
        lower = {n.lower() for n in names}
        core_raw = [f for f in (items.get("items") if isinstance(items, dict) else items) or []
                    if isinstance(f, dict) and f.get("isCoreField")]
        missing = sorted(k for k in CORE if k not in lower)
        c.detail = {"field_count": len(names), "fields": sorted(names), "core_fields": len(core_raw),
                    "parser_columns_missing": missing}
        c.result = PASS if not missing else FAIL
        e = self.add(Check("evidence_columns", "Team, script and MiniVAN campaign columns can be requested "
                           "(optional; counting doesn't use them)", "modeled", root=False))
        found = {k: v for k, v in self.optional.items() if v.lower() in lower}
        e.detail = {"configured": self.optional, "offered_under_configured_names": sorted(found),
                    "offered_names_like_team_script_campaign": sorted(n for n in names if any(
                        w in n.lower() for w in ("team", "script", "campaign", "minivan")))}
        e.result = PASS if found else UNKNOWN

    async def survey_and_codes(self, store: Store) -> None:
        """Survey answers and activist codes: the columns, who recorded each one, the knock it goes with, and the names for
        the IDs. None is a root assumption: door counts don't use them, and without them the tools say so. Shapes and counts
        only; a sample's rows stay in the throwaway database."""
        for resource, p, thing, path in ((SURVEY, "survey", "survey answer", "/surveyQuestions"),
                                         (CODES, "codes", "activist code", "/activistCodes")):
            settings = self._puller(store, 1).settings.answer_columns(resource)
            c = self.add(Check(f"{p}_fields", f"{resource} can be exported and has the columns the parser needs",
                               "official docs, public code", root=False))
            items = await self._get(c, f"/changedEntityExportJobs/fields/{resource}")
            if items is None:
                continue
            lower = {n.lower() for n in _field_names(items)}
            named = {v: k for k, v in ANSWER_COLUMNS[resource].items()}
            c.detail = {"field_count": len(lower), "fields": sorted(_field_names(items)),
                        "parser_columns_missing": sorted(k for k in ANSWER_COLUMNS[resource] if k not in lower)}
            c.result = FAIL if any(named[f] not in lower for f in ANSWER_REQUIRED[resource]) else PASS
            d = self.add(Check(f"{p}_deletion_type", f"One {resource} change type means a deletion", "official docs", root=False))
            types = await self._get(d, f"/changedEntityExportJobs/changeTypes/{resource}")
            if types is not None:
                names = [str(t.get("ChangeTypeName") or t.get("changeTypeName") or "") for t in types or []]
                d.detail = {"change_type_names": names}
                d.result = PASS if any("delet" in n.lower() for n in names) else FAIL
            s = self.add(Check(f"{p}_sample", f"A one day export of {resource} loads", "modeled", root=False))
            try:
                got = await self._puller(store, 1).pull(resource)
            except PullError as exc:
                s.result, s.detail = FAIL, {"error": str(exc)[:200]}
                continue
            s.detail, s.result = {"rows": got.rows, "header": got.columns, "deletions": got.deletions}, PASS
            header = {x.lower() for x in got.columns}
            rows = store.rows("SELECT s.recorded_by AS who, s.contact_id AS knock, k.contact_id AS found, k.canvassed_by AS walked "
                              f"FROM {ANSWER_TABLES[resource][0]} s LEFT JOIN contacts k ON k.contact_id = s.contact_id")
            for part, key, says in (("recorder", "who", f"The export shows who recorded each {thing}"),
                                    ("knock", "knock", f"The export shows the contact record each {thing} goes with")):
                column = settings["recorded_by" if part == "recorder" else "contact_id"]
                x = self.add(Check(f"{p}_{part}", f"{says} ({column})", "public data dictionary", root=False))
                filled = sum(r[key] is not None for r in rows)
                x.detail = {"column": column, "in_the_file": column.lower() in header, "rows": len(rows), "filled": filled}
                if part == "knock":
                    x.detail["matching_a_knock_in_the_sample"] = sum(r["found"] is not None for r in rows)
                    x.detail["if_not"] = "an answer with no recorder can't be given to anyone, so it's in no count"
                else:
                    x.detail["if_not"] = "the canvasser on the knock it goes with is used, where there is one"
                x.result = FAIL if not x.detail["in_the_file"] else UNKNOWN if not rows else PASS if filled else FAIL
            both = [r for r in rows if r["who"] is not None and r["walked"] is not None]
            m = self.add(Check(f"{p}_recorder_is_canvasser", f"Who recorded each {thing} is who the knock shows", "modeled", root=False))
            same = sum(r["who"] == r["walked"] for r in both)
            m.detail = {"with_both": len(both), "the_same": same}
            m.result = UNKNOWN if not both else PASS if same * 10 >= len(both) * 9 else FAIL
            n = self.add(Check(f"{p}_names", f"GET {path} gives names for the IDs", "official docs", root=False))
            table = "survey_questions" if resource == SURVEY else "activist_codes"
            used = store.rows(f"SELECT DISTINCT {'question_id' if resource == SURVEY else 'code_id'} AS i "
                              f"FROM {ANSWER_TABLES[resource][0]}")
            known = {r["i"] for r in store.rows(f"SELECT {'question_id' if resource == SURVEY else 'code_id'} AS i FROM {table}")}
            n.detail = {"names": len(known), "ids_in_sample": len(used), "with_a_name": sum(r["i"] in known for r in used)}
            if got.names_stopped:
                n.detail["error"] = got.names_stopped
            n.result = FAIL if got.names_stopped else UNKNOWN if not used else PASS if n.detail["with_a_name"] == len(used) else FAIL

    async def change_types(self) -> None:
        c = self.add(Check("deletion_type", "One ContactHistory change type means a deletion (a rolled back "
                           "MiniVAN commit)", "official docs", root=False))
        types = await self._get(c, "/changedEntityExportJobs/changeTypes/ContactHistory")
        if types is None:
            return
        names = [str(t.get("ChangeTypeName") or t.get("changeTypeName") or "") for t in types or []]
        c.detail = {"change_type_names": names}
        c.result = PASS if any("delet" in n.lower() for n in names) else FAIL

    async def lookups(self, store: Store) -> None:
        c = self.add(Check("lookups", "Contact type and input type lookups name MiniVAN and bulk entry",
                           "official docs", root=False))
        try:
            await self._puller(store, 1).pull_lookups()
        except (VanApiError, KeyError) as exc:
            c.detail["error"] = type(exc).__name__
            return
        inputs = set(store.lookup("input_type").values())
        c.detail = {"contact_types": len(store.lookup("contact_type")), "input_type_names": sorted(inputs),
                    "bulk_names_configured": list(self.bulk_input_types)}
        c.result = PASS if "MiniVAN" in inputs and any(b in inputs for b in self.bulk_input_types) else FAIL

    async def sample(self, store: Store) -> None:
        c = self.add(Check("sample_export", "A one day export loads: header, date format, IDs as integers",
                           "public code", root=True))
        puller = self._puller(store, 1)
        try:
            result = await puller.pull("ContactHistory")
        except PullError as exc:
            c.result, c.detail = FAIL, {"error": str(exc)[:200]}
            return
        c.detail = {"rows": result.rows, "header": result.columns, "deletions": result.deletions}
        c.result = PASS
        committee = self.profile.get("committeeId")
        rows = store.rows("SELECT committee_id, canvassed_by, created_by, input_type_id FROM contacts")
        k = self.add(Check("committee_rows", "Every row carries CommitteeID; rows from other committees the key "
                           "can see are filtered out before counting", "public code", root=True))
        committees = {r["committee_id"] for r in rows}
        k.detail = {"distinct_committee_ids": len(committees),
                    "rows_in_key_committee": sum(1 for r in rows if r["committee_id"] == committee),
                    "rows_in_other_committees": sum(1 for r in rows if r["committee_id"] != committee),
                    "rows_without_committee_id": sum(1 for r in rows if r["committee_id"] is None)}
        k.result = (UNKNOWN if not rows else FAIL if k.detail["rows_without_committee_id"] else PASS)
        inputs = {name: i for i, name in store.lookup("input_type").items()}
        minivan = inputs.get("MiniVAN")
        bulk = {inputs[b] for b in self.bulk_input_types if b in inputs}

        def same(subset: list[dict[str, Any]]) -> dict[str, Any]:
            return {"rows": len(subset), "canvassed_by_equals_created_by": sum(
                1 for r in subset if r["canvassed_by"] == r["created_by"]),
                "distinct_canvassed_by": len({r["canvassed_by"] for r in subset}),
                "canvassed_by_blank": sum(1 for r in subset if r["canvassed_by"] is None)}

        m = self.add(Check("canvassed_by_minivan", "On MiniVAN rows CanvassedBy is the canvasser's VAN user ID",
                           "public code", root=True))
        mv = [r for r in rows if r["input_type_id"] == minivan]
        m.detail = same(mv)
        m.result = UNKNOWN if not mv else PASS if not m.detail["canvassed_by_blank"] else FAIL
        b = self.add(Check("canvassed_by_bulk", "On bulk rows with no canvasser mapped, CanvassedBy is the "
                           "uploading account", "field experience", root=False))
        bk = [r for r in rows if r["input_type_id"] in bulk]
        b.detail = same(bk) | {"how_to_read": "equal counts mean CanvassedBy is the uploader on those rows"}
        b.result = UNKNOWN if not bk else PASS if b.detail["canvassed_by_equals_created_by"] else UNKNOWN

    async def minivan(self, store: Store) -> None:
        c = self.add(Check("minivan_canvasser_ids", "MiniVAN export canvasser IDs are the same IDs as CanvassedBy",
                           "modeled", root=True))
        since = self.clock() - timedelta(days=7)
        try:
            n = await self._puller(store, 1).pull_minivan_exports(since)
        except (VanApiError, KeyError) as exc:
            c.detail = {"error": type(exc).__name__}
            return
        ids = {r["u"] for r in store.rows("SELECT DISTINCT van_user_id AS u FROM minivan_canvassers")}
        knocked = {r["u"] for r in store.rows("SELECT DISTINCT canvassed_by AS u FROM contacts WHERE canvassed_by "
                                              "IS NOT NULL")}
        c.detail = {"exports_last_7_days": n, "distinct_canvasser_ids": len(ids),
                    "distinct_canvassed_by_in_sample": len(knocked), "in_both": len(ids & knocked)}
        c.result = UNKNOWN if not ids or not knocked else PASS if ids & knocked else FAIL
        f = self.add(Check("minivan_fields", "MiniVAN exports carry minivanExportId, createdBy.userId and "
                           "canvassers[].canvasserId, also when read by ID", "modeled", root=False))
        one = store.one("SELECT export_id FROM minivan_exports ORDER BY export_id DESC LIMIT 1")
        if one is None:
            f.detail = {"exports": 0}
            return
        e = await self._get(f, f"/minivanExports/{one['export_id']}", **{"$expand": "canvassers"})
        if e is None:
            return
        keys = sorted(e) if isinstance(e, dict) else []
        canv = (e.get("canvassers") or []) if isinstance(e, dict) else []
        f.detail = {"fields": keys, "canvasser_fields": sorted(canv[0]) if canv else [],
                    "created_by_fields": sorted(e.get("createdBy") or {}) if isinstance(e, dict) else []}
        f.result = PASS if "minivanExportId" in keys and (not canv or {"canvasserId", "canvassserId"} & set(canv[0])) else FAIL
        numbers = self.add(Check("list_number", "A MiniVAN export's name carries the list number an organizer sees, as \"List\" and "
                                 "the number", "public code", root=False))
        sent = store.rows("SELECT name FROM minivan_exports")
        have = sum(list_parts(x["name"])[0] is not None for x in sent)
        numbers.detail = {"exports": len(sent), "with_a_list_number": have, "if_not": "warnings give the list's name alone"}
        numbers.result = UNKNOWN if not sent else PASS if have else FAIL
        names = self.add(Check("names_for_ids", "The review can show a name for each account that knocked, from "
                               "MiniVAN exports (the export gives CanvassedBy as an ID)", "modeled", root=True))
        named = {r["u"] for r in store.rows("SELECT van_user_id AS u FROM van_users WHERE first_name IS NOT NULL "
                                            "OR last_name IS NOT NULL")}
        names.detail = {"distinct_canvassed_by_in_sample": len(knocked), "with_a_name": len(knocked & named)}
        names.result = (UNKNOWN if not knocked else PASS if len(knocked & named) == len(knocked)
                        else FAIL if not knocked & named else UNKNOWN)

    async def precincts(self, store: Store) -> None:
        """Only for a program with a precinct tracker. Reads up to five people from the sample; records how many gave a
        precinct and how many are on a tracker, never the person or the precinct."""
        listed = {x for p in self.programs for x in p.office_of_precinct}
        if not listed:
            return
        c = self.add(Check("precinct_field", f"VAN lists a district field named {self.precinct_field}, and a person "
                           "read with $expand=districts carries its value in a shape the puller reads", "modeled",
                           root=False))
        page = await self._get(c, "/districtFields")
        if page is None:
            return
        fields = (page.get("districts") or page.get("items") or []) if isinstance(page, dict) else page or []
        names = sorted(str(f.get("name")) for f in fields)
        field_id = next((f.get("districtFieldId") for f in fields
                         if str(f.get("name") or "").strip().lower() == self.precinct_field.lower()), None)
        c.detail = {"district_fields": names, "named_field_found": field_id is not None}
        if field_id is None:
            c.result = FAIL
            return
        people = store.rows("SELECT DISTINCT van_id AS v FROM contacts WHERE van_id IS NOT NULL AND deleted = 0 LIMIT 5")
        got, keys = [], set()
        for r in people:
            person = await self._get(c, f"/people/{r['v']}", **{"$expand": "districts"})
            if person is None:
                return
            for d in (person.get("districts") or []) if isinstance(person, dict) else []:
                keys |= set(d) if isinstance(d, dict) else {type(d).__name__}
            got.append(parse_precinct(person, field_id, self.precinct_field))
        found = [x for x in got if x]
        c.detail |= {"people_read": len(got), "with_a_precinct": len(found), "district_entry_fields": sorted(keys),
                     "on_a_tracker": sum(x in listed for x in found)}
        c.result = UNKNOWN if not got else PASS if found else FAIL

    async def run(self) -> list[Check]:
        await self.key_profile()
        await self.resources()
        await self.fields()
        await self.change_types()
        with tempfile.TemporaryDirectory(dir=self.workdir) as tmp:
            store = Store(Path(tmp) / "keycheck.sqlite")
            try:
                await self.lookups(store)
                await self.sample(store)
                await self.minivan(store)
                await self.precincts(store)
                await self.survey_and_codes(store)
            finally:
                store.close()
        return self.checks


async def end_to_end(van: VanClient, programs: list[Program], *, days: float = 7, poll_seconds: float = 10.0,
                     download: httpx.AsyncClient | None = None, sleep: Callable | None = None,
                     clock: Callable[[], datetime] = lambda: datetime.now(UTC), workdir: Path | None = None,
                     columns: dict[str, dict[str, str]] | None = None
                     ) -> dict[str, Any]:
    """The full puller into a temporary database, then the reporting tools against it. Counts only."""
    from .config import Config
    from .tools import Toolbox, data_status, find_accounts, program_results

    kw: dict[str, Any] = {"clock": clock}
    if download is not None:
        kw["download"] = download
    if sleep is not None:
        kw["sleep"] = sleep
    out: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        store = Store(Path(tmp) / "e2e.sqlite")
        try:
            result = await Puller(van, store, PullSettings(first_window_days=days, poll_seconds=poll_seconds, **(columns or {})),
                                  **kw).run()
            out["pull"] = {"rows": result.rows, "deletions": result.deletions, "files": result.files,
                           "survey_and_codes": result.survey_and_codes}
            tb = Toolbox(store=store, programs=programs, config=Config(audit_log=None, names="none"))
            status = await data_status(tb)
            out["data_status"] = {"rows": status["data"]["contact_history_rows"],
                                  "key_committee_matches": "warning" not in status["api_key_context"]}
            end = clock().date().isoformat()
            start = (clock().date() - timedelta(days=int(days))).isoformat()
            for p in programs:
                r = await program_results(tb, start, end, program=p.name)
                s = await find_accounts(tb, program=p.name, not_on_roster=True, limit=5)
                out[p.name] = ({"roster_set_up": False} if "roster_not_set_up" in r else
                               {"roster_set_up": True, "counted_doors": r["counted"]["doors"],
                                "not_counted": r["not_counted"],
                                "not_yet_reviewed": r["roster_review"]["not_yet_reviewed"]}) | {
                    "accounts_with_doors_not_on_roster": s["found"]}
            out["note"] = ("A fresh database has no roster, so nothing is counted yet: import the roster "
                           "(ngpvan-mcp-pull import roster) to see counts.")
            out["result"] = PASS
        except (PullError, VanApiError) as exc:
            out["result"], out["error"] = FAIL, str(exc)[:200]
        finally:
            store.close()
    return out


def report_text(checks: list[Check], e2e: dict[str, Any] | None) -> str:
    lines = ["ngpvan-mcp key check (shapes only: no voter rows, IDs or names)", ""]
    for c in checks:
        mark = {"pass": "PASS", "fail": "FAIL", "unknown": "UNKNOWN"}[c.result]
        lines.append(f"{mark:8} {'[root] ' if c.root else ''}{c.id}: {c.assumption} ({c.source})")
    counts = {k: sum(1 for c in checks if c.result == k) for k in (PASS, FAIL, UNKNOWN)}
    lines += ["", f"{counts[PASS]} pass, {counts[FAIL]} fail, {counts[UNKNOWN]} unknown"]
    root_fail = [c.id for c in checks if c.root and c.result == FAIL]
    if root_fail:
        lines.append("Root assumptions that failed: " + ", ".join(root_fail) + ". Counts aren't safe until fixed.")
    if e2e is not None:
        lines.append(f"End to end: {e2e.get('result', 'not run').upper()}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    from .cli import make_client
    from .config import Config, ConfigError
    from .secrets import MissingKeyError

    parser = argparse.ArgumentParser(prog="ngpvan-mcp-keycheck", description="Read only checks of this server's "
                                     "assumptions against a live VAN key. Records shapes only.")
    parser.add_argument("--config", help="the TOML settings, with [[programs]]")
    parser.add_argument("--demo", action="store_true", help="run against the fake Riverbend VAN instead of a key")
    parser.add_argument("--demo-break", choices=["minivan_ids", "columns", "recorder", "recorder_and_knock"], help="demo only: a fake VAN that "
                        "breaks one assumption, to see a fail")
    parser.add_argument("--out", default=None, help="report file (JSON); default keycheck-<UTC time>.json")
    parser.add_argument("--end-to-end", action="store_true", help="then run the puller into a temporary database "
                        "and the reporting tools against it")
    parser.add_argument("--days", type=float, default=7, help="history for --end-to-end (default 7)")
    parser.add_argument("--rps", type=float, default=1.0, help="requests per second (default 1, well under limits)")
    args = parser.parse_args(argv)
    extra: dict[str, Any] = {}
    try:
        config = Config.load(args.config)
        if args.rps:
            from dataclasses import replace

            config = replace(config, limits=replace(config.limits, requests_per_second=args.rps, burst=1))
        if args.demo:
            from dataclasses import replace

            from .demo import riverbend
            from .demo.build import demo_programs
            from .demo.fake_van import DEMO_API_KEY, DEMO_APP_NAME, FakeVan
            from .ratelimit import TokenBucket
            from .secrets import ApiKey

            fake = FakeVan(canvasser_id_offset=100_000 if args.demo_break == "minivan_ids" else 0,
                           columns=[c for c in riverbend.CORE_COLUMNS if c != "CanvassedBy"]
                           if args.demo_break == "columns" else None,
                           hidden={"recorder": ("CanvassedBy",), "recorder_and_knock": ("CanvassedBy", "ContactsContactID")}.get(
                               args.demo_break, ()))

            async def no_sleep(_: float) -> None:
                return None

            van = VanClient(app_name=DEMO_APP_NAME, api_key=ApiKey(DEMO_API_KEY), transport=fake.transport(),
                            bucket=TokenBucket(1000, 1000, sleep=no_sleep), sleep=no_sleep)
            extra = {"download": httpx.AsyncClient(transport=fake.file_transport()), "sleep": no_sleep,
                     "clock": fake.clock, "poll_seconds": 0}
            config = replace(config, programs=tuple(demo_programs()), database_mode=1)
        elif not args.config:
            raise ConfigError("--config is required (or --demo for the fake VAN)")
        else:
            van = make_client(config)
    except (ConfigError, MissingKeyError) as exc:
        print(f"ngpvan-mcp-keycheck: {exc}", file=sys.stderr)
        return 2
    programs = list(config.programs)
    bulk = tuple(sorted({b for p in programs for b in p.bulk_input_types})) or ("Bulk",)

    async def go() -> tuple[list[Check], dict[str, Any] | None]:
        kw = {"poll_seconds": config.pull.poll_seconds} | extra
        answer_columns = {"survey_columns": config.pull.survey_columns, "code_columns": config.pull.code_columns}
        kc = KeyCheck(van, programs=programs, database_mode=config.database_mode,
                      optional_columns=config.pull.optional_columns, bulk_input_types=bulk,
                      precinct_field=config.pull.precinct_field,
                      answer_columns=answer_columns, **kw)
        try:
            checks = await kc.run()
            e2e = await end_to_end(van, programs, days=args.days, columns=answer_columns | {
                "optional_columns": config.pull.optional_columns}, **kw) if args.end_to_end else None
        finally:
            await van.aclose()
            if "download" in extra:
                await extra["download"].aclose()
        return checks, e2e

    checks, e2e = anyio.run(go)
    path = Path(args.out or f"keycheck-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json")
    path.write_text(json.dumps({"checks": [c.__dict__ for c in checks], "end_to_end": e2e}, indent=1))
    print(report_text(checks, e2e))
    print(f"\nReport: {path}")
    return 1 if any(c.root and c.result == FAIL for c in checks) else 0
