"""The puller: VAN's Changed Entity Export into the local database.

One pull, run on a schedule (cron, a systemd timer, Cloud Scheduler):

1. Read the change types for ContactHistory once, to know which
   `ChangeTypeId` values mean a deletion (a rolled back MiniVAN commit, a
   deleted contact), and the fields, to request any configured evidence
   columns VAN offers beyond the core ones.
2. `POST /changedEntityExportJobs` for the window since the last good pull,
   less an overlap. VAN only accepts a `dateChangedFrom` in the last 90
   days, so the window is clamped to that.
3. Poll `GET /changedEntityExportJobs/{id}` until the job is `Complete` (or
   `Error`, which fails the pull and leaves the cursor where it was).
4. Download each file and load it. Rows are always the current version of
   the record, so a later pull replaces an earlier one by
   `ContactsContactID`, and a deletion marks the row retracted.

Download links are presigned URLs on a file host, not the VAN API, so they
are fetched with a plain client that never sends the VAN credentials. They
expire 20 days after the job; the pull downloads at once and records the
expiry.

5. When a program has a precinct tracker, look up the precinct of people
   attempted that isn't known yet, one `GET /people/{vanId}` with
   `$expand=districts` each: a person once, roster accounts' people first,
   the newest first, up to `precincts_per_pull` a run. The precinct is kept
   and the rest of the response is dropped where it is read.

6. Between those, the same export for ContactsSurveyResponses and
   ContactsActivistCodes, each with its own window, cursor and pull record in
   `answer_pulls`, and the names of questions, answers and codes. If VAN
   refuses either one, the knocks already loaded stand, and why is kept.

The MCP server never runs any of this. It answers from whatever the last
pull loaded and says when that was.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import anyio
import httpx

from .client import VanApiError, VanClient
from .programs import Program
from .store import CODES, SURVEY, Store

Sleep = Callable[[float], Awaitable[None]]
Clock = Callable[[], datetime]

# Core ContactHistory columns, from a public integration's tests that ran against a live key.
CORE = {
    "contactscontactid": "contact_id",
    "vanid": "van_id",
    "resultid": "result_id",
    "canvassedby": "canvassed_by",
    "committeeid": "committee_id",
    "createdby": "created_by",
    "datecreated": "date_created",
    "datecanvassed": "date_canvassed",
    "inputtypeid": "input_type_id",
    "contacttypeid": "contact_type_id",
    "changetypeid": "change_type_id",
}
REQUIRED = ("contact_id", "canvassed_by", "date_canvassed", "contact_type_id", "input_type_id")
INT_FIELDS = {"contact_id", "van_id", "result_id", "canvassed_by", "committee_id", "created_by", "input_type_id",
              "contact_type_id", "change_type_id", "team_id", "script_id", "minivan_campaign_id", "record_id", "question_id",
              "answer_id", "code_id", "recorded_by"}

# Survey answers and codes. The names are the ones Bonterra's data dictionary has for the same tables; this export's own
# header is not yet confirmed against a live key. Who recorded it and the knock it goes with are settings.
_ANSWER_CORE = {
    "vanid": "van_id",
    "committeeid": "committee_id",
    "datecreated": "date_created",
    "datecanvassed": "date_canvassed",
    "inputtypeid": "input_type_id",
    "contacttypeid": "contact_type_id",
    "changetypeid": "change_type_id",
}
ANSWER_COLUMNS = {
    SURVEY: _ANSWER_CORE | {"contactssurveyresponseid": "record_id", "surveyquestionid": "question_id",
                            "surveyresponseid": "answer_id"},
    CODES: _ANSWER_CORE | {"contactsactivistcodeid": "record_id", "activistcodeid": "code_id"},
}
ANSWER_KEY = {SURVEY: "ContactsSurveyResponseID", CODES: "ContactsActivistCodeID"}
ANSWER_REQUIRED = {SURVEY: ("record_id", "van_id", "question_id", "answer_id", "date_canvassed"),
                   CODES: ("record_id", "van_id", "code_id", "date_canvassed")}
DEFAULT_ANSWER_COLUMNS = {"recorded_by": "CanvassedBy", "contact_id": "ContactsContactID"}

# Evidence columns that may or may not be offered by fields/ContactHistory. The names are
# configurable ([export.optional_columns]); a missing column just means no evidence of that kind.
DEFAULT_OPTIONAL = {"team_id": "TeamID", "script_id": "ScriptID", "minivan_campaign_id": "MiniVANCampaignID"}
LOOKUP_OF = {"team_id": "team", "script_id": "script", "minivan_campaign_id": "minivan_campaign"}

_US = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?)?$")


class ExportFormatError(ValueError):
    pass


class PullError(RuntimeError):
    pass


def parse_van_datetime(text: str | None) -> str | None:
    """VAN's export dates (`9/28/2026 3:07:00 PM`) or ISO, as `YYYY-MM-DDTHH:MM:SS`. None if blank."""
    text = (text or "").strip()
    if not text:
        return None
    m = _US.match(text)
    if m:
        mo, d, y, h, mi, s, ampm = m.groups()
        hour = int(h or 0)
        if ampm:
            hour = hour % 12 + (12 if ampm.lower() == "pm" else 0)
        return datetime(int(y), int(mo), int(d), hour, int(mi or 0), int(s or 0)).isoformat()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ExportFormatError(f"unrecognised date {text!r}") from None
    return dt.replace(tzinfo=None).isoformat(timespec="seconds")


def _int(value: str | None) -> int | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return int(float(value))
    except ValueError:
        raise ExportFormatError(f"expected a number, got {value!r}") from None


def parse_contact_history(text: str, deletion_types: set[int], optional: dict[str, str] | None = None
                          ) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse one ContactHistory export file. Column names match case-insensitively; columns this code
    doesn't map are kept in `extra`; a missing required column is an error that names it."""
    optional = DEFAULT_OPTIONAL if optional is None else optional
    return _parse(text, "ContactHistory", {v.lower(): k for k, v in optional.items()} | CORE, REQUIRED, "contact_id",
                  "ContactsContactID", deletion_types)


def parse_answers(text: str, resource: str, deletion_types: set[int], columns: dict[str, str]
                  ) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse one file of survey answers or codes, the same way. `columns` names the two that are settings: who recorded it
    and the knock it goes with. Either can be missing; a record then shows less about whose it is."""
    return _parse(text, resource, ANSWER_COLUMNS[resource] | {v.lower(): k for k, v in columns.items()}, ANSWER_REQUIRED[resource],
                  "record_id", ANSWER_KEY[resource], deletion_types)


def _parse(text: str, resource: str, known: dict[str, str], required: tuple[str, ...], key: str, key_column: str,
           deletion_types: set[int]) -> tuple[list[dict[str, Any]], list[str]]:
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    try:
        header = next(reader)
    except StopIteration:
        return [], []
    names: list[str | None] = [known.get(col.strip().lower()) for col in header]
    missing = [f for f in required if f not in names]
    if missing:
        raise ExportFormatError(f"{resource} export is missing column(s): {', '.join(missing)}; "
                                f"got {', '.join(header)}")
    rows = []
    for line in reader:
        if not any(cell.strip() for cell in line):
            continue
        row: dict[str, Any] = {"extra": {}}
        for col, name, value in zip(header, names, line, strict=False):
            if name is None:
                if value.strip():
                    row["extra"][col.strip()] = value.strip()
            elif (dated := name in ("date_created", "date_canvassed")) or name in INT_FIELDS:
                try:
                    row[name] = parse_van_datetime(value) if dated else _int(value)
                except (ValueError, OverflowError):     # the cell can be a voter's, and this is saved and shown
                    raise ExportFormatError(f"line {reader.line_num} of the {resource} export has a {col.strip()} "
                                            f"that isn't a {'date' if dated else 'number'}") from None
            else:
                row[name] = value
        if row.get(key) is None:       # nothing to match a later version of it to, so it would count twice
            raise ExportFormatError(f"line {reader.line_num} of the {resource} export has no {key_column}")
        row["deleted"] = row.get("change_type_id") in deletion_types
        rows.append(row)
    return rows, [h.strip() for h in header]


def parse_precinct(person: Any, field_id: int | None, field_name: str) -> str | None:
    """The precinct in a person's `districts`. The docs name the array but not its shape, so this takes the
    documented District Field (`districtFieldValues`), a single value, or plain text, by field ID or name."""
    districts = person.get("districts") if isinstance(person, dict) else None
    for d in districts or []:
        if not isinstance(d, dict):
            continue
        if not (field_id is not None and d.get("districtFieldId") == field_id
                or str(d.get("name") or "").strip().lower() == field_name.lower()):
            continue
        v = d.get("districtFieldValues") or d.get("districtFieldValue") or d.get("value")
        if isinstance(v, list):
            v = v[0] if v else None
        if isinstance(v, dict):
            v = v.get("name") or v.get("id")
        if v not in (None, ""):
            return str(v).strip()
    return None


def _van_ts(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.00Z")


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# The settings tables under [export] for the two columns above, and where each goes in PullSettings.
ANSWER_SETTINGS = {"survey_responses": "survey_columns", "activist_codes": "code_columns"}


@dataclass
class PullSettings:
    first_window_days: int = 89          # VAN allows 90; a day of margin
    overlap_minutes: int = 60
    poll_seconds: float = 10.0
    max_wait_minutes: float = 30.0
    file_size_kb_limit: int | None = None
    optional_columns: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_OPTIONAL))
    precincts: bool = False                    # look up precincts; on when a program has a precinct tracker
    precinct_field: str = "Precinct"           # the district field's name in this VAN
    precincts_per_pull: int | None = 2000      # at 5 requests a second, under 7 minutes
    survey_responses: bool = True              # load survey answers
    activist_codes: bool = True                # load activist codes applied
    survey_columns: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_ANSWER_COLUMNS))
    code_columns: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_ANSWER_COLUMNS))

    def loads(self, resource: str) -> bool:
        """Is this resource one the settings say to load?"""
        return {SURVEY: self.survey_responses, CODES: self.activist_codes}[resource]

    def answer_columns(self, resource: str) -> dict[str, str]:
        return self.survey_columns if resource == SURVEY else self.code_columns

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> PullSettings:
        pull = dict(data.get("pull", {}))
        export = data.get("export", {})
        opt = export.get("optional_columns")
        if opt is not None:
            pull["optional_columns"] = dict(opt)
        for table, name in ANSWER_SETTINGS.items():
            given = {"contact_id" if k == "contact" else k: v for k, v in export.get(table, {}).items()}
            pull[name] = DEFAULT_ANSWER_COLUMNS | given
        # Precincts are looked up only for a program that has a precinct tracker to place doors with.
        pull.setdefault("precincts", any(p.get("precincts") or p.get("tracker_files")
                                             for p in data.get("programs", [])))
        return cls(**pull)


@dataclass
class PullResult:
    pull_id: int
    job_id: int | None
    window_from: str
    window_to: str
    rows: int
    deletions: int
    files: int
    columns: list[str]
    precincts: int = 0
    precincts_stopped: str | None = None
    names_stopped: str | None = None                 # survey answers and codes: why their names didn't load
    survey_and_codes: dict[str, dict[str, Any]] = field(default_factory=dict)   # each one's rows, or why it isn't loaded


class Puller:
    def __init__(self, van: VanClient, store: Store, settings: PullSettings | None = None, *, programs: Sequence[Program] = (),
                 download: httpx.AsyncClient | None = None, sleep: Sleep = anyio.sleep,
                 clock: Clock = lambda: datetime.now(UTC)) -> None:
        self.van = van
        self.store = store
        self.settings = settings or PullSettings()
        self.programs = programs               # what each one calls a door, for whose precinct to look up
        self.download = download
        self.sleep = sleep
        self.clock = clock

    @asynccontextmanager
    async def _file_host(self) -> AsyncIterator[httpx.AsyncClient]:
        """No auth, no VAN headers: these URLs are presigned and live on another host. A client given to the puller is its
        owner's to close."""
        if self.download is not None:
            yield self.download
            return
        async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
            yield client

    async def deletion_types(self, resource: str = "ContactHistory") -> set[int]:
        types = await self.van.get(f"/changedEntityExportJobs/changeTypes/{resource}")
        out = set()
        for t in types or []:
            name = str(t.get("ChangeTypeName") or t.get("changeTypeName") or "")
            if re.search(r"delet", name, re.IGNORECASE):
                out.add(int(t.get("ChangeTypeID") or t.get("changeTypeId")))
        return out

    async def requested_fields(self, resource: str = "ContactHistory") -> list[str]:
        """The configured evidence columns that `fields/{resource}` offers but doesn't export by default.
        VAN documents that a field that isn't core must be named in `requestedFields`. For survey answers and codes it's any
        column the parser reads."""
        if resource in ANSWER_COLUMNS:
            want = {*ANSWER_COLUMNS[resource], *(c.lower() for c in self.settings.answer_columns(resource).values())}
            try:
                items = await self.van.get(f"/changedEntityExportJobs/fields/{resource}")
            except VanApiError:
                return []
            items = items.get("items") if isinstance(items, dict) else items
            return [str(f["fieldName"]) for f in items or [] if isinstance(f, dict) and not f.get("isCoreField")
                    and str(f.get("fieldName", "")).lower() in want]
        if not self.settings.optional_columns:
            return []
        try:
            items = await self.van.get(f"/changedEntityExportJobs/fields/{resource}")
        except VanApiError:
            return []  # the core header still loads; evidence columns just stay empty
        if isinstance(items, dict):
            items = items.get("items") or []
        offered = {str(f.get("fieldName", "")).lower(): f for f in items or [] if isinstance(f, dict)}
        out = []
        for col, name in self.settings.optional_columns.items():
            f = offered.get(name.lower())
            if f is not None and not f.get("isCoreField"):
                out.append(str(f["fieldName"]))
                # A coded field lists its values with names (`availableValues`): keep them as a lookup.
                values = [v for v in f.get("availableValues") or [] if isinstance(v, dict) and "id" in v]
                if values and col in LOOKUP_OF:
                    self.store.set_lookups(LOOKUP_OF[col], [(v["id"], v.get("name")) for v in values])
        return out

    async def run(self) -> PullResult:
        """One scheduled run: key profile, lookups, MiniVAN exports for the window, then the export, then survey answers and
        codes. Those two can fail without failing the run: the knocks stand, and why is kept for the tools to say."""
        await self.pull_profile()
        await self.pull_lookups()
        start, _ = self.window("ContactHistory")
        await self.pull_minivan_exports(start)
        result = await self.pull("ContactHistory")
        for resource in (SURVEY, CODES):
            if self.settings.loads(resource):
                result.survey_and_codes[resource] = await self.pull_answers(resource)
        if self.settings.precincts:
            result.precincts, result.precincts_stopped = await self.pull_precincts()
        return result

    async def pull_answers(self, resource: str) -> dict[str, Any]:
        """One pull of survey answers or codes, and the names for their IDs. What stopped it, if anything did, is kept with
        the pull and given back, never raised."""
        try:
            got = await self.pull(resource)
        except Exception as exc:             # not a stop by a person, which ends the run
            return {"not_loaded": str(exc)[:300]}
        return {"rows": got.rows, "deletions": got.deletions} | ({"names_not_loaded": got.names_stopped} if got.names_stopped else {})

    async def _pull_names(self, resource: str) -> str | None:
        """The names for question, answer and code IDs, archived ones too. Returns why not when VAN refuses: the records are
        still worth having by ID."""
        path = "/surveyQuestions" if resource == SURVEY else "/activistCodes"
        try:
            items, _ = await self.van.get_paged(path, limit=20_000, page_size=50 if resource == SURVEY else 200,
                                                statuses="Active,Archived,Inactive")
            (self.store.set_questions if resource == SURVEY else self.store.set_codes)(items)
        except VanApiError as exc:
            return f"VAN refused the names ({exc.status} {exc.code})"
        except (KeyError, TypeError, ValueError):
            return "VAN's list of names came in a form this can't read"
        return None

    async def _granted(self, resource: str) -> bool:
        """False only when VAN lists this key's resources and this isn't one of them."""
        try:
            items = await self.van.get("/changedEntityExportJobs/resources")
        except VanApiError:
            return True                      # it can't say, so ask for the export and see
        items = items.get("items") if isinstance(items, dict) else items
        names = {str((x.get("resourceType") or x.get("name")) if isinstance(x, dict) else x).lower() for x in items or []}
        return not names or resource.lower() in names

    async def pull_precincts(self) -> tuple[int, str | None]:
        """Precincts for people attempted who have none stored. Returns how many were looked up, and why it stopped
        if VAN refused: the counts don't depend on it, so a refusal never fails the pull."""
        at_door = (lambda contact, by: any(p.is_door(contact, by) for p in self.programs)) if self.programs else None
        want = self.store.precincts_wanted(self.settings.precincts_per_pull, at_door)
        if not want:
            return 0, None
        name, got, done, stopped = self.settings.precinct_field, [], 0, None
        try:
            page = await self.van.get("/districtFields")
            fields = page.get("districts") or page.get("items") or [] if isinstance(page, dict) else page or []
            field_id = next((f.get("districtFieldId") for f in fields
                             if str(f.get("name") or "").strip().lower() == name.lower()), None)
            if field_id is None:
                return 0, f"VAN lists no district field named {name}"
            for v in want:
                try:
                    person = await self.van.get(f"/people/{v}", **{"$expand": "districts"})
                except VanApiError as exc:
                    if exc.status != 404:
                        raise
                    person = None                          # no longer in VAN: no precinct, and don't ask again
                got.append((v, parse_precinct(person, field_id, name)))
                done += 1
                if len(got) >= 500:
                    self.store.set_precincts(got, _iso(self.clock()))
                    got = []
        except VanApiError as exc:
            stopped = f"VAN refused the precinct lookup ({exc.status} {exc.code})"
        self.store.set_precincts(got, _iso(self.clock()))
        return done, stopped

    async def pull_profile(self) -> None:
        page = await self.van.get("/apiKeyProfiles")
        profile = (page.get("items") or [{}])[0] if isinstance(page, dict) else {}
        if profile.get("committeeId") is not None:
            self.store.set_lookups("committee", [(profile["committeeId"], profile.get("committeeName"))])
        db = str(profile.get("databaseName") or "")
        mode = 1 if "campaign" in db.lower() else 0 if "voter" in db.lower() else None
        if mode is not None:
            self.store.set_lookups("database_mode", [(mode, db)])

    async def pull_lookups(self) -> None:
        """ID to name maps for contact types, input types and result codes."""
        for kind, path, key in (("contact_type", "/canvassResponses/contactTypes", "contactTypeId"),
                                ("input_type", "/canvassResponses/inputTypes", "inputTypeId"),
                                ("result", "/canvassResponses/resultCodes", "resultCodeId")):
            items = await self.van.get(path)
            if isinstance(items, dict):
                items = items.get("items") or []
            self.store.set_lookups(kind, [(i[key], i.get("name")) for i in items or []])

    async def pull_minivan_exports(self, since: datetime) -> int:
        """MiniVAN exports since a date, with the canvassers each was sent to and who made it (the lists
        shown on each account, who walks the same lists, and the names VAN shows for each account)."""
        # generatedAfter takes a date and gives the days after it, so ask from the day before: a list made later on
        # the day of the last pull would never be fetched otherwise. A list seen twice is stored once.
        after = (since.date() - timedelta(days=1)).isoformat()
        items, _ = await self.van.get_paged("/minivanExports", limit=10_000, page_size=50,
                                            generatedAfter=after, **{"$expand": "canvassers"})
        for e in items:
            creator = e.get("createdBy") or {}
            self.store.upsert_minivan_export({
                "export_id": e["minivanExportId"], "name": e.get("name"),
                "date_created": e.get("dateCreated"), "created_by": creator.get("userId"),
                "created_by_first": creator.get("firstName"), "created_by_last": creator.get("lastName"),
                "canvassers": [{"van_user_id": uid, "first_name": c.get("firstName"), "last_name": c.get("lastName")}
                               for c in e.get("canvassers") or []
                               if (uid := c.get("canvasserId", c.get("canvassserId"))) is not None],   # as the docs spell it
            })
        return len(items)

    def window(self, resource: str) -> tuple[datetime, datetime]:
        now = self.clock()
        floor = now - timedelta(days=self.settings.first_window_days)
        cursor = self.store.cursor(resource)
        if cursor:
            start = datetime.fromisoformat(cursor.replace("Z", "+00:00")) - timedelta(
                minutes=self.settings.overlap_minutes)
            start = max(start, floor)
        else:
            start = floor
        return start, now

    async def pull(self, resource: str = "ContactHistory") -> PullResult:
        if resource != "ContactHistory" and resource not in ANSWER_COLUMNS:
            raise PullError(f"only ContactHistory, {SURVEY} and {CODES} can be loaded")
        answers = resource in ANSWER_COLUMNS
        start, end = self.window(resource)
        pull_id = self.store.start_pull(resource, _iso(start), _iso(end), at=_iso(self.clock()))
        job_id = names_stopped = None
        try:
            if answers and not await self._granted(resource):
                raise PullError(f"VAN doesn't offer {resource} to this key")
            deletions = await self.deletion_types(resource)
            body: dict[str, Any] = {"dateChangedFrom": _van_ts(start), "dateChangedTo": _van_ts(end),
                                    "resourceType": resource, "excludeChangesFromSelf": False}
            requested = await self.requested_fields(resource)
            if requested:
                body["requestedFields"] = requested
            if resource == CODES:
                body["includeInactive"] = True       # archived codes are left out of the export otherwise
            if self.settings.file_size_kb_limit:
                body["fileSizeKbLimit"] = self.settings.file_size_kb_limit
            job = await self.van.post("/changedEntityExportJobs", body)
            job_id = int(job["exportJobId"] if isinstance(job, dict) else job)
            job = await self._wait(job_id)
            files = job.get("files") or []
            total = dels = 0
            columns: list[str] = []
            async with self._file_host() as host:
                for f in files:
                    resp = await host.get(f["downloadUrl"])
                    if resp.status_code != 200:
                        raise PullError(f"download of an export file failed with HTTP {resp.status_code}")
                    if answers:
                        rows, columns = parse_answers(resp.text, resource, deletions, self.settings.answer_columns(resource))
                        total += self.store.upsert_answers(resource, rows, pull_id, _iso(self.clock()))
                    else:
                        rows, columns = parse_contact_history(resp.text, deletions, self.settings.optional_columns)
                        total += self.store.upsert_contacts(rows, pull_id, _iso(self.clock()))
                    dels += sum(1 for r in rows if r["deleted"])
            if answers:
                names_stopped = await self._pull_names(resource)
            expiry = min((f.get("dateExpired") for f in files if f.get("dateExpired")), default=None)
            self.store.finish_pull(pull_id, status="ok", job_id=job_id, rows=total, deletions=dels, files=len(files),
                                   files_expire=expiry, columns=columns, message=names_stopped if answers else job.get("message"),
                                   at=_iso(self.clock()), resource=resource)
            return PullResult(pull_id, job_id, _iso(start), _iso(end), total, dels, len(files), columns, names_stopped=names_stopped)
        except BaseException as exc:             # stopped by a person too, so no pull is left looking like it's running
            self.store.finish_pull(pull_id, status="failed", job_id=job_id, message=f"{type(exc).__name__}: {exc}"[:300],
                                   at=_iso(self.clock()), resource=resource)
            if isinstance(exc, (VanApiError, PullError, ExportFormatError, httpx.HTTPError, KeyError, ValueError)):
                raise PullError(f"pull failed: {exc}") from exc
            raise

    async def _wait(self, job_id: int) -> dict[str, Any]:
        waited = 0.0
        while True:
            job = await self.van.get(f"/changedEntityExportJobs/{job_id}")
            status = job.get("jobStatus")
            if status == "Complete":
                return job
            if status == "Error":
                raise PullError(f"export job {job_id} failed: {job.get('message') or 'no message'}")
            if waited >= self.settings.max_wait_minutes * 60:
                raise PullError(f"export job {job_id} still {status} after {self.settings.max_wait_minutes:g} minutes")
            await self.sleep(self.settings.poll_seconds)
            waited += self.settings.poll_seconds or 1.0       # so a wait of 0 still runs out


def columns_note(store: Store) -> list[str] | None:
    r = store.one("SELECT columns FROM pulls WHERE status = 'ok' AND columns IS NOT NULL "
                  "ORDER BY pull_id DESC LIMIT 1")
    return json.loads(r["columns"]) if r else None
