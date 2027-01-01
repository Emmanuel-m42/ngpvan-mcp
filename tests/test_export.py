"""The puller and the export parser, against the fake VAN's export jobs and file host."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

import httpx
import pytest

from ngpvan_mcp.demo import riverbend
from ngpvan_mcp.demo.fake_van import FakeVan
from ngpvan_mcp.export import (ExportFormatError, Puller, PullError, PullSettings, parse_contact_history,
                               parse_van_datetime)
from ngpvan_mcp.store import Store

from .conftest import make_download, make_van

# The ContactHistory header as a public integration's tests have it (they ran against a live key).
PUBLIC_HEADER = ("ContactsContactID,VanID,ResultID,CanvassedBy,CommitteeID,CreatedBy,DateCreated,"
                 "DateCanvassed,InputTypeID,ContactTypeID,ChangeTypeId,ErrorMessage")


def test_parses_the_public_header_and_date_format():
    text = PUBLIC_HEADER + "\r\n1,123456,14,5,122299,5,9/28/2026 3:16:00 PM,9/28/2026 3:07:00 PM,14,2,1,\r\n"
    rows, cols = parse_contact_history(text, {2})
    assert cols == PUBLIC_HEADER.split(",")
    r = rows[0]
    assert r["contact_id"] == 1 and r["canvassed_by"] == 5 and r["committee_id"] == 122299
    assert r["date_canvassed"] == "2026-09-28T15:07:00" and r["date_created"] == "2026-09-28T15:16:00"
    assert r["deleted"] is False and r["extra"] == {}
    assert "team_id" not in r  # no evidence columns, no evidence


def test_deletion_change_type_marks_the_row_retracted():
    text = PUBLIC_HEADER + "\n7,1,14,5,1,5,9/28/2026 3:16:00 PM,9/28/2026 3:07:00 PM,14,2,2,\n"
    rows, _ = parse_contact_history(text, {2})
    assert rows[0]["deleted"] is True


def test_tolerates_extra_columns_case_bom_and_optional_names():
    header = "﻿contactscontactid,CANVASSEDBY,DateCanvassed,InputTypeID,ContactTypeID,ChangeTypeId,Team,NewThing"
    rows, _ = parse_contact_history(header + "\n9,40101,10/5/2026 10:00:00 AM,14,2,1,301,abc\n", set(),
                                    {"team_id": "Team"})
    assert rows[0]["team_id"] == 301 and rows[0]["extra"] == {"NewThing": "abc"}
    assert "van_id" not in rows[0]  # an absent optional column is just absent


def test_missing_required_column_names_it():
    with pytest.raises(ExportFormatError, match="canvassed_by"):
        parse_contact_history("ContactsContactID,VanID,DateCanvassed,InputTypeID,ContactTypeID\n1,2,3,4,5\n", set())


@pytest.mark.parametrize("text,expected", [
    ("9/28/2026 3:07:00 PM", "2026-09-28T15:07:00"),
    ("12/1/2026 12:05:09 AM", "2026-12-01T00:05:09"),
    ("12/1/2026 12:05:09 PM", "2026-12-01T12:05:09"),
    ("10/5/2026", "2026-10-05T00:00:00"),
    ("2026-10-05T10:00:00Z", "2026-10-05T10:00:00"),
    ("", None),
])
def test_dates(text, expected):
    assert parse_van_datetime(text) == expected


def _puller(fake: FakeVan, store: Store, **settings) -> Puller:
    sleeps: list[float] = []

    async def sleep(s: float) -> None:
        sleeps.append(s)

    p = Puller(make_van(fake), store, PullSettings(**{"poll_seconds": 5, **settings}), download=make_download(fake),
               sleep=sleep, clock=fake.clock)
    p.sleeps = sleeps  # type: ignore[attr-defined]
    return p


async def test_job_lifecycle_window_and_load(tmp_path):
    fake = FakeVan(now=riverbend.PULL_TIMES[0], polls_to_complete=3)
    store = Store(tmp_path / "db.sqlite")
    p = _puller(fake, store)
    result = await p.run()
    posts = [r for r in fake.requests if r.method == "POST"]
    # The knocks first, then a job each for survey answers and codes.
    assert len(posts) == 3 and b'"resourceType":"ContactHistory"' in posts[0].content.replace(b" ", b"")
    assert p.sleeps == [5, 5] * 3  # each one: Pending, InProcess, then Complete on the third read
    assert result.rows == store.one("SELECT count(*) AS n FROM contacts")["n"] > 0
    # First pull: 89 days back (VAN allows 90).
    start = datetime.fromisoformat(result.window_from.replace("Z", "+00:00"))
    assert (fake.clock() - start).days == 89
    pull = store.one("SELECT * FROM pulls")
    assert pull["status"] == "ok" and pull["files_expire"].startswith("2026-10-26")
    assert store.lookup("contact_type")[2] == "Walk" and store.lookup("committee")[riverbend.COMMITTEE_ID]


async def test_second_pull_starts_at_the_cursor_less_overlap_and_later_retracts(tmp_path):
    fake = FakeVan(now=riverbend.PULL_TIMES[0])
    store = Store(tmp_path / "db.sqlite")
    p = _puller(fake, store, overlap_minutes=60)
    await p.run()
    fake.now = riverbend.PULL_TIMES[1]
    second = await p.run()
    assert second.window_from == "2026-10-06T10:00:00Z"
    rolled_back = [r["versions"][0]["row"]["ContactsContactID"] for r in fake.data["records"]
                   if r["_kind"] == "rolled_back"]
    assert rolled_back
    assert store.one("SELECT deleted FROM contacts WHERE contact_id = ?", rolled_back[0])["deleted"] == 0
    fake.now = riverbend.PULL_TIMES[2]
    third = await p.run()
    assert third.deletions == len(rolled_back)
    assert store.one("SELECT count(*) AS n FROM contacts WHERE deleted = 1")["n"] == len(rolled_back)


async def test_failed_job_records_the_failure_and_keeps_the_cursor(tmp_path):
    fake = FakeVan(now=riverbend.PULL_TIMES[0], fail_jobs=True)
    store = Store(tmp_path / "db.sqlite")
    with pytest.raises(PullError, match="failed"):
        await _puller(fake, store).pull()
    assert store.one("SELECT status FROM pulls")["status"] == "failed"
    assert store.cursor("ContactHistory") is None
    assert store.one("SELECT count(*) AS n FROM contacts")["n"] == 0


@pytest.mark.parametrize("poll_seconds", [5, 0])
async def test_job_that_never_finishes_times_out(tmp_path, poll_seconds):
    fake = FakeVan(now=riverbend.PULL_TIMES[0], polls_to_complete=10_000)
    store = Store(tmp_path / "db.sqlite")
    with pytest.raises(PullError, match="still InProcess after 1 minutes"):
        await _puller(fake, store, max_wait_minutes=1, poll_seconds=poll_seconds).pull()
    assert store.one("SELECT status FROM pulls")["status"] == "failed"
    assert store.cursor("ContactHistory") is None
    assert store.one("SELECT count(*) AS n FROM contacts")["n"] == 0


@pytest.mark.parametrize("answer", [404, 500, httpx.ConnectError("no route to the file host")], ids=["404", "500", "unreachable"])
async def test_a_file_that_wont_download_records_the_failure_and_the_next_pull_gets_everything(tmp_path, answer):
    def broken(request: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer)

    fake = FakeVan(now=riverbend.PULL_TIMES[0])
    store = Store(tmp_path / "db.sqlite")
    puller = _puller(fake, store)
    puller.download = httpx.AsyncClient(transport=httpx.MockTransport(broken))
    with pytest.raises(PullError, match=str(answer)):
        await puller.pull()
    assert store.one("SELECT status FROM pulls")["status"] == "failed"
    assert store.cursor("ContactHistory") is None
    assert store.one("SELECT count(*) AS n FROM contacts")["n"] == 0
    whole = await _puller(fake, Store(tmp_path / "other.sqlite")).pull()
    assert (await _puller(fake, store).pull()).rows == whole.rows > 0


async def test_a_row_with_no_contact_id_fails_the_pull_and_names_the_line(tmp_path):
    def blank_id(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=f"{PUBLIC_HEADER}\n,100001,14,40101,{riverbend.COMMITTEE_ID},40101,"
                                        "10/03/2026 02:15 PM,10/03/2026,14,2,1,\n")

    fake = FakeVan(now=riverbend.PULL_TIMES[0])
    store = Store(tmp_path / "db.sqlite")
    puller = _puller(fake, store)
    puller.download = httpx.AsyncClient(transport=httpx.MockTransport(blank_id))
    with pytest.raises(PullError, match="line 2 of the ContactHistory export has no ContactsContactID"):
        await puller.pull()
    assert store.one("SELECT status FROM pulls")["status"] == "failed" and store.cursor("ContactHistory") is None
    assert store.one("SELECT count(*) AS n FROM contacts")["n"] == 0


@pytest.mark.parametrize("cells, said", [
    ("7,100101000X Zebulon,14,40101,9100,40101,10/03/2026 02:15 PM,10/03/2026", "VanID that isn't a number"),
    ("7,100101,14,40101,9100,40101,10/03/2026 02:15 PM,Zebulon 100101", "DateCanvassed that isn't a date"),
    ("7,100101,14,40101,9100,40101,13/40/2026 02:15 PM,10/03/2026", "DateCreated that isn't a date"),
    ("7,100101,inf,40101,9100,40101,10/03/2026 02:15 PM,10/03/2026", "ResultID that isn't a number"),
])
async def test_a_cell_that_cant_be_read_is_named_by_line_and_column_and_never_repeated(tmp_path, cells, said):
    text = f"{PUBLIC_HEADER}\n6,100100,14,40101,9100,40101,10/03/2026 02:15 PM,10/03/2026,14,2,1,\n{cells},14,2,1,\n"
    fake = FakeVan(now=riverbend.PULL_TIMES[0])
    store = Store(tmp_path / "db.sqlite")
    good = await _puller(fake, store).pull()
    cursor = store.cursor("ContactHistory")
    puller = _puller(fake, store)
    puller.download = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, text=text)))
    with pytest.raises(PullError, match=f"line 3 of the ContactHistory export has a {said}") as failed:
        await puller.pull()
    saved = store.one("SELECT * FROM pulls ORDER BY pull_id DESC LIMIT 1")
    assert saved["status"] == "failed" and saved["message"].endswith(said)
    assert not any(x in saved["message"] + str(failed.value) for x in ("Zebulon", "100101", "13/40", "inf"))
    assert store.cursor("ContactHistory") == cursor and store.one("SELECT count(*) AS n FROM contacts")["n"] == good.rows


@pytest.mark.parametrize("error", [TypeError("an answer in a shape nobody planned for"), asyncio.CancelledError()],
                         ids=["unexpected", "stopped"])
async def test_a_pull_that_ends_any_other_way_isnt_left_running(tmp_path, error):
    fake = FakeVan(now=riverbend.PULL_TIMES[0])
    store = Store(tmp_path / "db.sqlite")
    puller = _puller(fake, store)

    async def breaks(s: float) -> None:
        raise error

    puller.sleep = breaks
    with pytest.raises(type(error)):
        await puller.pull()
    pull = store.one("SELECT * FROM pulls")
    assert pull["status"] == "failed" and pull["message"].startswith(type(error).__name__)
    assert store.cursor("ContactHistory") is None
    assert (await _puller(fake, store).pull()).rows > 0


async def test_download_never_carries_van_credentials(tmp_path):
    fake = FakeVan(now=riverbend.PULL_TIMES[0])
    await _puller(fake, Store(tmp_path / "db.sqlite")).pull()
    assert fake.downloads and all("authorization" not in r.headers for r in fake.downloads)


async def test_export_without_evidence_columns_still_loads(tmp_path):
    fake = FakeVan(now=riverbend.PULL_TIMES[0], columns=riverbend.CORE_COLUMNS)
    store = Store(tmp_path / "db.sqlite")
    result = await _puller(fake, store).pull()
    assert result.columns == riverbend.CORE_COLUMNS
    assert store.one("SELECT count(*) AS n FROM contacts WHERE script_id IS NOT NULL")["n"] == 0


async def test_rate_limits_on_export_endpoints_are_retried(tmp_path):
    fake = FakeVan(now=riverbend.PULL_TIMES[0], rate_limit_every=3)
    result = await _puller(fake, Store(tmp_path / "db.sqlite")).run()
    assert result.rows > 0


async def test_window_is_clamped_to_vans_90_days(tmp_path):
    fake = FakeVan(now=riverbend.PULL_TIMES[2])
    store = Store(tmp_path / "db.sqlite")
    pid = store.start_pull("ContactHistory", "2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")
    store.finish_pull(pid, status="ok")
    start, end = _puller(fake, store).window("ContactHistory")
    assert (end - start).days == 89 and end == datetime(2026, 10, 17, 3, tzinfo=UTC)


async def test_evidence_columns_are_requested_by_name(tmp_path):
    """VAN documents that a field that isn't core must be named in requestedFields."""
    fake = FakeVan(now=riverbend.PULL_TIMES[0])
    store = Store(tmp_path / "db.sqlite")
    result = await _puller(fake, store).pull()
    post = next(r for r in fake.requests if r.method == "POST")
    assert json.loads(post.content)["requestedFields"] == ["ScriptID"]   # team and campaign aren't offered
    assert result.columns[-1] == "ScriptID"
    assert store.lookup("script")[9001] == "Northstar doors 2026"   # names from the field's availableValues
    assert store.one("SELECT count(*) AS n FROM contacts WHERE script_id IS NOT NULL")["n"] > 0


async def test_without_requested_fields_the_file_has_the_core_header_only(tmp_path):
    fake = FakeVan(now=riverbend.PULL_TIMES[0])
    result = await _puller(fake, Store(tmp_path / "db.sqlite"), optional_columns={}).pull()
    assert result.columns == riverbend.CORE_COLUMNS


async def test_a_minivan_export_as_the_docs_show_it_keeps_its_name_and_canvassers(tmp_path):
    class Van:
        async def get_paged(self, *_, **__):
            return [{"minivanExportId": 2133, "name": "List 35536745-88712", "dateCreated": "2026-10-09T16:23:53.41Z",
                     "createdBy": {"userId": 111222, "firstName": "Frances", "lastName": "Perkins"},
                     "canvassers": [{"canvassserId": 111223, "firstName": "Eleanor", "lastName": "Roosevelt"},
                                    {"firstName": "No", "lastName": "ID"}, {"canvasserId": None}]}], None

    store = Store(tmp_path / "x.db")
    puller = Puller.__new__(Puller)
    puller.van, puller.store = Van(), store
    assert await puller.pull_minivan_exports(datetime(2026, 10, 9)) == 1
    assert store.one("SELECT name FROM minivan_exports")["name"] == "List 35536745-88712"
    assert [x["u"] for x in store.rows("SELECT van_user_id AS u FROM minivan_canvassers")] == [111223]   # no ID, skipped
    store.close()
