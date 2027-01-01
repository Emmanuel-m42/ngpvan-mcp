"""A fake NGP VAN API for the export side, over the Riverbend data.

It plugs into httpx as a transport, so the real client and puller run end
to end: Basic auth, the error envelope, 429s, the export job lifecycle and
the file download. It follows the documented behaviour where the docs
describe it:

- `POST /changedEntityExportJobs` needs `dateChangedFrom` within the last
  90 days and a `dateChangedTo` after it and not in the future; it returns
  the job with `jobStatus` `Pending`.
- `GET /changedEntityExportJobs/{id}` moves through `InProcess` to
  `Complete` (after `polls_to_complete` reads), then lists `files` with a
  `downloadUrl` and a `dateExpired` 20 days out.
- A file holds every record changed in the window, **as its current
  version**: a record deleted after the window still comes back deleted.
- `GET /changedEntityExportJobs/changeTypes/{resourceType}` and
  `fields/{resourceType}`, the lookups under `/canvassResponses/`,
  `GET /minivanExports?$expand=canvassers` and `/minivanExports/{id}`.
- Columns that aren't core (the evidence columns) are in the file only when
  the job names them in `requestedFields`, as the fields docs describe.
- `GET /districtFields` lists the fields without their values, as documented.
  `GET /people/{vanId}?$expand=districts` gives a person's districts; the docs
  name that array but not its shape, so this uses the documented District
  Field with the one value that applies (modeled).
- Survey answers and activist codes applied are exported the same way. An
  archived code's records are in the file only when the job says
  `includeInactive`. `GET /surveyQuestions` and `/activistCodes` page, and
  leave out archived ones unless `statuses` asks for them.
- A 429 carries the wait in the error text, with no Retry-After header.

Downloads are served from a separate fake file host, which rejects any
request carrying an Authorization header: the puller must not send VAN
credentials to a file host.
"""

from __future__ import annotations

import base64
import copy
import csv
import io
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from . import riverbend
from . import riverbend_answers as said

DEMO_APP_NAME = "ngpvan-mcp-demo"
DEMO_API_KEY = "00000000-0000-4000-8000-000000000000|1"
FILE_HOST = "https://files.example-van-export.test"


def _err(status: int, code: str, text: str) -> httpx.Response:
    return httpx.Response(status, json={"errors": [{"code": code, "text": text}]})


def _parse_ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace(".00Z", "+00:00").replace("Z", "+00:00"))


def _van_date(dt: datetime) -> str:
    hour = dt.hour % 12 or 12
    return f"{dt.month}/{dt.day}/{dt.year} {hour}:{dt.minute:02d}:{dt.second:02d} {'PM' if dt.hour >= 12 else 'AM'}"


class FakeVan:
    """`now` is the fake clock (UTC ISO); set it before each pull. `columns` picks the export header."""

    def __init__(self, data: dict[str, Any] | None = None, *, now: str = riverbend.PULL_TIMES[-1],
                 polls_to_complete: int = 2, rate_limit_every: int = 0, columns: list[str] | None = None,
                 fail_jobs: bool = False, canvasser_id_offset: int = 0, no_districts: bool = False,
                 hidden: tuple[str, ...] = (), not_granted: tuple[str, ...] = (), no_names: bool = False) -> None:
        self.data = copy.deepcopy(data) if data is not None else riverbend.committee_data()
        self.now = now
        self.polls_to_complete = polls_to_complete
        self.rate_limit_every = rate_limit_every
        self.columns = columns or riverbend.CORE_COLUMNS + riverbend.OFFERED_COLUMNS
        self.fail_jobs = fail_jobs
        self.no_districts = no_districts      # a key that isn't allowed to read people or district fields
        # Survey answers and codes: columns this VAN doesn't have, resources this key can't export, and no names for IDs.
        self.hidden = {c.lower() for c in hidden}
        self.data["resources"] = [r for r in self.data["resources"] if r not in not_granted]
        self.no_names = no_names
        # A broken variant for the key check: MiniVAN canvasser IDs that don't equal CanvassedBy.
        self.canvasser_id_offset = canvasser_id_offset
        self.jobs: dict[int, dict[str, Any]] = {}
        self.files: dict[str, str] = {}
        self.requests: list[httpx.Request] = []
        self.downloads: list[httpx.Request] = []
        self._next_job = 4001

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def file_transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle_file)

    def clock(self) -> datetime:
        return _parse_ts(self.now)

    # -- the API ----------------------------------------------------------

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.rate_limit_every and len(self.requests) % self.rate_limit_every == 0:
            return _err(429, "429", "API rate limit exceeded. Try again in 250 ms.")
        auth = request.headers.get("authorization", "")
        expected = "Basic " + base64.b64encode(f"{DEMO_APP_NAME}:{DEMO_API_KEY}".encode()).decode()
        if auth != expected:
            return _err(401, "UNAUTHORIZED", "Authorization has been denied for this request.")
        path = request.url.path.removeprefix("/v4")
        if request.method == "POST" and path == "/changedEntityExportJobs":
            return self._create_job(json.loads(request.content or b"{}"))
        if request.method != "GET":
            return _err(405, "METHOD_NOT_ALLOWED", "The requested resource does not support that method.")
        if path == "/apiKeyProfiles":
            return httpx.Response(200, json={"items": [self.data["apiKeyProfile"]], "nextPageLink": None, "count": 1})
        if path == "/changedEntityExportJobs/resources":
            return httpx.Response(200, json=self.data["resources"])
        if path.startswith("/changedEntityExportJobs/changeTypes/"):
            resource = path.rsplit("/", 1)[1]
            if resource not in self.data["changeTypes"]:
                return _err(404, "NOT_FOUND", "Resource type not found.")
            return httpx.Response(200, json=self.data["changeTypes"][resource])
        if path.startswith("/changedEntityExportJobs/fields/"):
            resource = path.rsplit("/", 1)[1]
            if resource not in self.data["resources"]:
                return _err(404, "NOT_FOUND", "Resource type not found.")
            if resource != "ContactHistory":
                return httpx.Response(200, json=[{"fieldName": c, "fieldType": "N", "isCoreField": c not in said.OFFERED,
                                                  "availableValues": None} for c in self._answer_columns(resource)])
            core = set(riverbend.CORE_COLUMNS)
            return httpx.Response(200, json=[{"fieldName": c, "fieldType": "N", "isCoreField": c in core,
                                              "availableValues": riverbend.AVAILABLE_VALUES.get(c)}
                                             for c in self.columns])
        if path == "/districtFields":
            if self.no_districts:
                return _err(403, "FORBIDDEN", "You do not have permission to this resource.")
            return httpx.Response(200, json={"districts": riverbend.DISTRICT_FIELDS})
        if path.startswith("/people/"):
            return self._person(path.rsplit("/", 1)[1], request.url.params.get("$expand") or "")
        if path.startswith("/changedEntityExportJobs/"):
            return self._get_job(path.rsplit("/", 1)[1])
        if path == "/canvassResponses/contactTypes":
            return httpx.Response(200, json=self.data["contactTypes"])
        if path == "/canvassResponses/inputTypes":
            return httpx.Response(200, json=self.data["inputTypes"])
        if path == "/canvassResponses/resultCodes":
            return httpx.Response(200, json=self.data["resultCodes"])
        if path in ("/surveyQuestions", "/activistCodes"):
            return self._names(request, self.data[path[1:]])
        if path == "/minivanExports":
            return self._minivan_exports(request)
        if path.startswith("/minivanExports/"):
            raw = path.rsplit("/", 1)[1]
            found = [e for e in self.data["minivanExports"] if str(e["minivanExportId"]) == raw]
            if not found:
                return _err(404, "NOT_FOUND", "MiniVAN export not found.")
            return httpx.Response(200, json=self._shift(found[0]))
        return _err(404, "NOT_FOUND", "The resource was not found.")

    def _answer_columns(self, resource: str) -> list[str]:
        return [c for c in said.COLUMNS[resource] + said.OFFERED if c.lower() not in self.hidden]

    def _names(self, request: httpx.Request, items: list[dict[str, Any]]) -> httpx.Response:
        """Questions or codes, a page at a time, active ones only unless `statuses` asks for more."""
        if self.no_names:
            return _err(403, "FORBIDDEN", "You do not have permission to this resource.")
        statuses = (request.url.params.get("statuses") or "Active").split(",")
        items = [x for x in items if x["status"] in statuses]
        top, skip = int(request.url.params.get("$top", 50)), int(request.url.params.get("$skip", 0))
        if top > 200:
            return _err(400, "INVALID_PARAMETER", "'$top' must be 200 or less.")
        return httpx.Response(200, json={"items": items[skip: skip + top], "count": len(items),
                                         "nextPageLink": "next" if skip + top < len(items) else None})

    def _person(self, raw: str, expand: str) -> httpx.Response:
        if self.no_districts:
            return _err(403, "FORBIDDEN", "You do not have permission to this resource.")
        if not raw.isdigit() or not 100_000_000 <= int(raw) < 101_000_000:
            return _err(404, "NOT_FOUND", "Person not found.")
        voter = int(raw)
        out: dict[str, Any] = {"vanId": voter, "firstName": "Voter", "lastName": raw, "districts": None}
        if "districts" in expand.lower():
            name = riverbend.precinct_name(voter)
            values = {903: "Riverbend 4", 907: name}
            out["districts"] = [f | {"districtFieldValues": [{"id": values[f["districtFieldId"]],
                                                              "name": values[f["districtFieldId"]], "parentId": None}]}
                                for f in riverbend.DISTRICT_FIELDS if values[f["districtFieldId"]]]
        return httpx.Response(200, json=out)

    def _create_job(self, body: dict[str, Any]) -> httpx.Response:
        now = self.clock()
        try:
            start = _parse_ts(body["dateChangedFrom"])
        except (KeyError, ValueError):
            return _err(400, "INVALID_PARAMETER", "'dateChangedFrom' is required and must be a timestamp.")
        end = _parse_ts(body["dateChangedTo"]) if body.get("dateChangedTo") else now
        if start < now - timedelta(days=90):
            return _err(400, "INVALID_PARAMETER", "'dateChangedFrom' must be within the last 90 days.")
        if end <= start or end > now + timedelta(seconds=1):
            return _err(400, "INVALID_PARAMETER", "'dateChangedTo' must be after 'dateChangedFrom' and not in the future.")
        resource = body.get("resourceType")
        if resource not in self.data["resources"]:
            return _err(400, "INVALID_PARAMETER", f"'{resource}' is not an available resource type.")
        job_id = self._next_job
        self._next_job += 1
        self.jobs[job_id] = {"exportJobId": job_id, "jobStatus": "Pending", "dateChangedFrom": body["dateChangedFrom"],
                             "dateChangedTo": end.strftime("%Y-%m-%dT%H:%M:%S.00Z"), "files": [], "message": None,
                             "code": None, "exportedRecordCount": None, "_reads": 0, "_resource": resource,
                             "_window": (start, end), "_created": now, "_inactive": body.get("includeInactive") is True,
                             "_requested": {str(f).lower() for f in body.get("requestedFields") or []}}
        return httpx.Response(201, json=self._public(self.jobs[job_id]))

    def _public(self, job: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in job.items() if not k.startswith("_")}

    def _get_job(self, raw_id: str) -> httpx.Response:
        try:
            job = self.jobs[int(raw_id)]
        except (KeyError, ValueError):
            return _err(404, "NOT_FOUND", "Export job not found.")
        job["_reads"] += 1
        if job["jobStatus"] in ("Pending", "InProcess"):
            if self.fail_jobs:
                job["jobStatus"], job["message"], job["code"] = "Error", "The export job failed.", "EX-500"
            elif job["_reads"] >= self.polls_to_complete:
                self._complete(job)
            else:
                job["jobStatus"] = "InProcess"
        return httpx.Response(200, json=self._public(job))

    def _complete(self, job: dict[str, Any]) -> None:
        start, end = job["_window"]
        now = self.clock()
        rows, resource = [], job["_resource"]
        for rec in self.data["records"] if resource == "ContactHistory" else self.data["answers"][resource]:
            if rec.get("_code") in said.ARCHIVED and not job["_inactive"]:
                continue
            versions = [v for v in rec["versions"] if _parse_ts(v["changed_at"]) <= now]
            if not versions:
                continue
            if any(start <= _parse_ts(v["changed_at"]) <= end for v in versions):
                rows.append(versions[-1]["row"])  # the current version, not the one in the window
        name = f"{FILE_HOST}/export-{job['exportJobId']}-1.csv"
        core = {c.lower() for c in riverbend.CORE_COLUMNS}
        columns = [c for c in self.columns if c.lower() in core or c.lower() in job["_requested"]]
        if resource != "ContactHistory":
            columns = [c for c in self._answer_columns(resource) if c not in said.OFFERED or c.lower() in job["_requested"]]
        self.files[name] = self._csv(rows, columns)
        job["jobStatus"], job["message"] = "Complete", "Finished processing export job"
        job["exportedRecordCount"] = len(rows)
        job["files"] = [{"downloadUrl": name,
                         "dateExpired": (job["_created"] + timedelta(days=20)).strftime("%Y-%m-%dT%H:%M:%S.0000000Z")}]

    def _csv(self, rows: list[dict[str, Any]], columns: list[str]) -> str:
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\r\n")
        w.writerow(columns)
        for r in rows:
            cells = []
            for col in columns:
                v = r.get(col)
                if isinstance(v, datetime):
                    v = _van_date(v)
                cells.append("" if v is None else v)
            w.writerow(cells)
        return out.getvalue()

    def _minivan_exports(self, request: httpx.Request) -> httpx.Response:
        after = request.url.params.get("generatedAfter")
        now = self.clock()
        items = [e for e in self.data["minivanExports"] if (not after or e["dateCreated"][:10] > after)
                 and _parse_ts(e["dateCreated"]) <= now]
        if "canvassers" not in (request.url.params.get("$expand") or ""):
            items = [{k: v for k, v in e.items() if k != "canvassers"} | {"canvassers": None} for e in items]
        items = [self._shift(e) for e in items]
        top = int(request.url.params.get("$top", 50))
        skip = int(request.url.params.get("$skip", 0))
        page = items[skip: skip + top]
        nxt = "next" if skip + top < len(items) else None
        return httpx.Response(200, json={"items": page, "nextPageLink": nxt, "count": len(items)})

    def _shift(self, export: dict[str, Any]) -> dict[str, Any]:
        if not self.canvasser_id_offset or not export.get("canvassers"):
            return export
        return export | {"canvassers": [c | {"canvasserId": c["canvasserId"] + self.canvasser_id_offset}
                                        for c in export["canvassers"]]}

    # -- the file host ------------------------------------------------------

    def handle_file(self, request: httpx.Request) -> httpx.Response:
        self.downloads.append(request)
        if "authorization" in request.headers:
            return httpx.Response(400, text="presigned URL: unexpected Authorization header")
        body = self.files.get(str(request.url))
        if body is None:
            return httpx.Response(404, text="not found")
        return httpx.Response(200, text=body, headers={"content-type": "text/csv"})


def now_utc() -> datetime:
    return datetime.now(UTC)
