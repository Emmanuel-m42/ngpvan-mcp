"""What the server and its commands promise, each checked through the way in that people use: an MCP client or the command."""

from __future__ import annotations

import asyncio
import csv
import functools
import io
import json
import re
import sqlite3
import subprocess
import sys
from dataclasses import replace

import httpx
import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from ngpvan_mcp import answer_tools, cli, export, keycheck
from ngpvan_mcp import tools as t
from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.client import VanClient
from ngpvan_mcp.config import Config, ConfigError
from ngpvan_mcp.demo import fake_van
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_programs, demo_store_path
from ngpvan_mcp.demo.fake_van import FakeVan
from ngpvan_mcp.evals.truth import pii_values
from ngpvan_mcp.server import build_server
from ngpvan_mcp.store import Store

from .conftest import make_download, make_van, no_sleep, read_audit

WRITE = "record_roster_decision"
ON = Config(audit_log=None, writes={WRITE: True})
DANA = 48802
WEEK = {"start_date": "2026-10-12", "end_date": "2026-10-16"}
NS = {"program": rb.NS}
OURS = NS | {"action": "ours", "van_user_ids": [DANA], "office": "Eastside", "reason": "started Monday", "reviewer": "Gil M."}
READS = {
    "data_status": {},
    "program_results": WEEK | NS,
    "goal_progress": WEEK | NS,
    "canvasser_pace": WEEK | NS,
    "roster": NS,
    "accounts_to_review": NS,
    "find_accounts": NS | {"not_on_roster": True},
    "account_card": NS | {"van_user_id": DANA},
    "survey_results": WEEK | NS,
    "activist_codes_applied": WEEK | NS,
    "conversations_without_answers": WEEK | NS,
    "compare_canvassers": WEEK | NS,
}
RESULTS = ("program_results", "goal_progress", "canvasser_pace", "survey_results", "activist_codes_applied",
           "conversations_without_answers", "compare_canvassers")


@pytest.fixture
def serve(audit_path):
    """A server on a demo state, opened the way the command opens it, and the store under it."""
    opened: list[Store] = []

    def start(state: str = "standard", config: Config | None = None, programs=None, change: str = ""):
        config = config or Config(audit_log=None)
        path = demo_store_path(state)
        if change:
            with Store(path).tx() as db:
                db.execute(change)
        store = Store(path, read_only=not config.write_enabled(WRITE))
        opened.append(store)
        return build_server(config, store, programs or demo_programs(), AuditLog(audit_path)), store

    yield start
    for s in opened:
        s.close()


def _all(store: Store) -> dict[str, list]:
    names = [x["name"] for x in store.rows("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY 1")]
    return {n: store.rows(f"SELECT * FROM {n}") for n in names}


async def _text(c: Client, tool: str, args: dict) -> str:
    got = await c.call_tool(tool, args)
    assert not got.is_error, (tool, args, got.content[0].text)
    return got.content[0].text


# -- the tools that are here, and the ones that went -------------------------------------------


async def test_the_old_lookup_tools_and_the_old_write_are_gone_and_a_try_is_logged(serve, audit_path):
    old = ["check_connection", "search_people", "get_person", "person_activist_codes", "person_signups", "contact_history_summary",
           "list_events", "event_signups_summary", "list_folders", "turf_door_counts", "list_survey_questions",
           "list_activist_codes", "canvass_codes", "apply_canvass_response"]
    async with Client(serve(config=ON)[0]) as c:
        assert {x.name for x in (await c.list_tools()).tools} == {*READS, WRITE}
        for name in old:
            got = await c.call_tool(name, {"last_name": "Ruiz"})
            assert got.is_error and "Unknown tool" in got.content[0].text
    lines = read_audit(audit_path)
    assert [(x["tool"], x["error_kind"]) for x in lines] == [("[no such tool]", "unknown_tool")] * len(old)
    assert all(x["args"] == {"given": ["[no such argument]"]} for x in lines)
    assert "Ruiz" not in audit_path.read_text()


# -- the local database, read only, and never VAN -------------------------------------------------


@pytest.mark.parametrize("demo", [True, False])
@pytest.mark.parametrize("on", [True, False])
def test_the_command_opens_the_database_read_only_unless_decisions_are_on(tmp_path, monkeypatch, demo, on):
    got = {}

    class Stopped:
        def run(self, transport):
            got["transport"] = transport

    monkeypatch.setattr(cli, "build_server", lambda config, store, programs, audit: got.update(store=store) or Stopped())
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'[audit]\npath = "{tmp_path / "a.jsonl"}"\n[store]\npath = "{demo_store_path("standard")}"\n'
                   f'[writes]\n{WRITE} = {str(on).lower()}\n'
                   f'[[programs]]\nname = "{rb.NS}"\ncommittee_id = {rb.COMMITTEE_ID}\noffices = ["Eastside"]\n')
    assert cli.main(["--config", str(cfg), *(["--demo"] if demo else [])]) == 0
    assert got["transport"] == "stdio"
    if on:
        got["store"].db.execute("DELETE FROM goals")
    else:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            got["store"].db.execute("DELETE FROM goals")
    got["store"].close()


async def test_no_tool_calls_van_not_even_a_saved_decision(serve, monkeypatch, audit_path):
    sent = []

    async def caught(self, *a, **kw):
        sent.append(a)
        raise AssertionError("a tool made a web request")

    monkeypatch.setattr(httpx.AsyncClient, "send", caught)
    monkeypatch.setattr(httpx.Client, "send", lambda self, *a, **kw: sent.append(a))
    monkeypatch.setattr(VanClient, "request", caught)
    server, store = serve(config=ON)
    async with Client(server) as c:
        for tool, args in READS.items():
            await _text(c, tool, args)
        token = json.loads(await _text(c, WRITE, OURS))["confirm_token"]
        assert json.loads(await _text(c, WRITE, OURS | {"dry_run": False, "confirm_token": token}))["applied"]
    assert not sent
    assert store.one("SELECT status FROM roster WHERE program = ? AND van_user_id = ?", rb.NS, DANA)["status"] == "ours"
    assert [x["van_requests"] for x in read_audit(audit_path)] == [0] * (len(READS) + 2)


# -- the one write ----------------------------------------------------------------------------


@pytest.mark.parametrize("change", [
    {"action": "not_ours"}, {"van_user_ids": [48801]}, {"office": "Harbor"}, {"role": "organizer"},
    {"reason": "another reason"}, {"reviewer": "Dee W."}, {"confirm_token": None}, {"confirm_token": "abcd"}])
async def test_a_decision_is_saved_only_with_the_token_its_own_preview_gave(serve, change):
    server, store = serve(config=ON)
    before = _all(store)
    async with Client(server) as c:
        token = json.loads(await _text(c, WRITE, OURS))["confirm_token"]
        got = await c.call_tool(WRITE, OURS | {"dry_run": False, "confirm_token": token} | change)
        assert got.is_error and "run with dry_run=true first" in got.content[0].text
    assert _all(store) == before                 # neither the preview nor the refusal saved anything


async def test_another_servers_token_is_refused_and_ones_own_saves_once(serve):
    server, store = serve(config=ON)
    other = build_server(ON, store, demo_programs(), AuditLog(None))
    async with Client(other) as c:
        foreign = json.loads(await _text(c, WRITE, OURS))["confirm_token"]
    async with Client(server) as c:
        assert (await c.call_tool(WRITE, OURS | {"dry_run": False, "confirm_token": foreign})).is_error
        go = OURS | {"dry_run": False, "confirm_token": json.loads(await _text(c, WRITE, OURS))["confirm_token"]}
        assert json.loads(await _text(c, WRITE, go))["applied"]
        assert (await c.call_tool(WRITE, go)).is_error
    assert len(store.rows("SELECT 1 FROM decisions WHERE via = 'mcp'")) == 1


async def test_the_setting_is_checked_again_when_the_tool_is_called(serve, audit_path):
    writes = {WRITE: True}
    server, store = serve(config=Config(audit_log=None, writes=writes))
    before = _all(store)
    async with Client(server) as c:
        go = OURS | {"dry_run": False, "confirm_token": json.loads(await _text(c, WRITE, OURS))["confirm_token"]}
        writes[WRITE] = False
        for args in (OURS, go):
            got = await c.call_tool(WRITE, args)
            assert got.is_error and "turned off" in got.content[0].text
    assert _all(store) == before
    assert [x["status"] for x in read_audit(audit_path)] == ["ok", "denied", "denied"]


# -- which program, and a program with nobody on it --------------------------------------------


@pytest.mark.parametrize("tool", [x for x in READS if x != "data_status"])
async def test_with_no_program_named_every_tool_asks_which_and_gives_nothing_else(serve, tool):
    async with Client(serve()[0]) as c:
        got = await c.call_tool(tool, {k: v for k, v in READS[tool].items() if k != "program"})
    said = got.content[0].text
    assert got.is_error and got.structured_content is None
    assert "Ask the person which program" in said and rb.NS in said and rb.LL in said
    assert not re.search(r"\d", said)


@pytest.mark.parametrize("tool,more", [(x, {}) for x in RESULTS] + [
    ("program_results", {"person": str(DANA)}), ("program_results", {"group_by": "person"})])
async def test_a_program_with_no_accounts_gets_no_number(serve, tool, more):
    async with Client(serve("fresh")[0]) as c:
        got = json.loads(await _text(c, tool, READS[tool] | more))
    assert got["roster_not_set_up"]["say_first"].endswith("nothing counts and there is no count to give.")
    assert set(got) == {"how_to_refer_to_people", "program", "office", "dates", "roster_not_set_up", "freshness", "source"}


# -- compared to what --------------------------------------------------------------------------


async def test_with_no_goal_set_the_doors_are_given_alone(serve):
    programs = [replace(p, doors_per_canvasser_day=None) for p in demo_programs()]
    async with Client(serve(programs=programs, change="DELETE FROM goals")[0]) as c:
        day = json.loads(await _text(c, "program_results", WEEK | NS))
        progress = json.loads(await _text(c, "goal_progress", WEEK | NS))
        one = json.loads(await _text(c, "program_results", WEEK | NS | {"person": "Lena"}))
        pace = await c.call_tool("canvasser_pace", WEEK | NS)
    for got in (day, progress, one):
        assert " doors, " in got["answer_lines"][0] and "goal" not in " ".join(got["answer_lines"]).lower()
    assert "goal" not in day
    assert {(x["door_goal"], x["share_of_goal"]) for x in progress["totals"] + progress["by_office_and_day"]} == {(None, None)}
    assert pace.is_error and "no pace to compare against" in pace.content[0].text


async def test_only_the_doors_of_days_with_a_goal_are_held_against_it(serve):
    """Eastside's middle days lose their goal: their doors are in the count and in no share of a goal."""
    server, _ = serve(change="DELETE FROM goals WHERE office = 'Eastside' AND date BETWEEN '2026-10-13' AND '2026-10-15'")
    async with Client(server) as c:
        ask = WEEK | {"office": "Eastside"}
        days = {x["date"]: x["doors"] for x in json.loads(await _text(c, "program_results", ask | {"group_by": "day"}))["groups"]}
        result = json.loads(await _text(c, "program_results", ask))
        progress = json.loads(await _text(c, "goal_progress", ask))
    held = days["2026-10-12"] + days["2026-10-16"]
    assert held < sum(days.values()) == result["counted"]["doors"]
    assert result["goal"]["door_goal"] == 840 and result["goal"]["doors_on_days_with_a_goal"] == held
    assert result["goal"]["share_of_goal"] == round(held / 840, 3)
    (total,) = progress["totals"]
    assert (total["door_goal"], total["doors_on_days_with_a_goal"], total["share_of_goal"]) == (840, held, round(held / 840, 3))
    for got in (result, progress):
        assert "goal" not in got["answer_lines"][0] and got["answer_lines"][1] == (
            f"Goals are only set for part of that, Oct 12 and Oct 16: {held:,} of 840 doors ({held / 840:.0%}).")
    assert result["goal"]["goal_days"]["only"] == [{"from": d, "to": d} for d in ("2026-10-12", "2026-10-16")]


async def test_the_answer_says_which_days_have_a_goal_and_when_an_office_has_none(serve):
    server, _ = serve(change="DELETE FROM goals WHERE (office = 'Eastside' AND date = '2026-10-12') OR date = '2026-10-14'")
    async with Client(server) as c:
        got = json.loads(await _text(c, "program_results", WEEK | NS))
        weeks = json.loads(await _text(c, "program_results", NS | {"start_date": "2026-09-28", "end_date": "2026-10-16",
                                                                   "office": "Harbor"}))
    said = [next(x for x in a["answer_lines"] if x.startswith("Goals")).partition(": ")[0] for a in (got, weeks)]
    assert said == [
        "Goals are only set for part of that, Oct 12 to 13 and Oct 15 to 16, and not for every office each day",
        "Goals are only set for part of that, Oct 5 to 13 and Oct 15 to 16"]


# -- the scrub, the size cap and the audit line, on every tool ----------------------------------


@pytest.mark.parametrize("tool", [*READS, WRITE])
async def test_every_result_is_scrubbed_capped_and_logged(serve, monkeypatch, audit_path, tool):
    async def careless(tb, **args):
        return {"rows": [{"n": n, "vanId": 100101000, "latitude": 41.5} for n in range(500)],
                "note": "write to voter@example.org or call 970-555-0188"}

    monkeypatch.setattr(t if hasattr(t, tool) else answer_tools, tool, careless)
    async with Client(serve(config=ON)[0]) as c:
        got = await _text(c, tool, OURS if tool == WRITE else READS[tool])
    assert not re.search("100101000|latitude|voter@|555-0188", got)
    assert len(json.loads(got)["rows"]) == ON.limits.max_items and json.loads(got)["truncated"] is True
    (line,) = read_audit(audit_path)
    assert line["tool"] == tool and line["status"] == "ok" and line["truncated"] is True


async def test_every_call_is_one_line_and_no_name_typed_is_in_it(serve, audit_path):
    calls = [*READS.items(),
             ("find_accounts", NS | {"name": "Dana Ruiz"}),
             ("program_results", WEEK | NS | {"person": "Dana Ruiz"}),
             (WRITE, OURS | {"reason": "Dana Ruiz called from 970-555-0188"}),
             ("account_card", NS | {"van_user_id": "Dana Ruiz"}),             # refused before the tool runs
             ("program_results", {"person": "Dana Ruiz"}),                    # no date
             ("Dana Ruiz", {"Dana Ruiz": "Dana Ruiz"})]
    async with Client(serve(config=ON)[0]) as c:
        for n, (tool, args) in enumerate(calls, 1):
            await c.call_tool(tool, args)
            assert len(read_audit(audit_path)) == n, tool
    lines, text = read_audit(audit_path), audit_path.read_text()
    assert not re.search("Dana|Ruiz|555-0188", text)
    assert [x["tool"] for x in lines] == [tool for tool, _ in calls[:-1]] + ["[no such tool]"]
    assert [x.get("error_kind") for x in lines[-3:]] == ["bad_arguments", "bad_arguments", "unknown_tool"]
    assert lines[-3]["args"] == {"given": ["program", "van_user_id"]}


async def test_the_tool_that_writes_says_it_can_take_doors_away(serve):
    async with Client(serve(config=ON)[0]) as c:
        marks = {x.name: x.annotations for x in (await c.list_tools()).tools}
    assert marks[WRITE].destructive_hint and not marks[WRITE].read_only_hint
    assert all(marks[x].read_only_hint and not marks[x].destructive_hint for x in READS)


async def test_no_result_of_any_tool_carries_a_voter(serve):
    """Every row of the database has a voter's name and home beside it, in the columns the puller keeps but doesn't know."""
    kept = json.dumps({"VoterName": "Zebulon Quillfeather", "Latitude": "41.98765", "Longitude": "-87.12345"})
    server, store = serve(config=ON, change=f"UPDATE contacts SET extra = '{kept}'")
    assert "Quillfeather" in store.one("SELECT extra FROM contacts LIMIT 1")["extra"]
    walked = [x["u"] for x in store.rows("SELECT DISTINCT canvassed_by AS u FROM contacts WHERE canvassed_by IS NOT NULL")]
    calls = [*READS.items(), (WRITE, OURS), (WRITE, NS | {"action": "rule", "prefix": "NSF_", "reason": "r", "reviewer": "v"}),
             ("roster", {"program": rb.LL}), ("find_accounts", NS | {"not_on_roster": True, "limit": 40}),
             *[("program_results", WEEK | NS | {"group_by": g}) for g in ("office", "person", "day")],
             *[("program_results", WEEK | {"office": o}) for o in ("Eastside", "Harbor")],
             *[("account_card", NS | {"van_user_id": u}) for u in walked[::3]],
             *[("find_accounts", NS | {"name": str(u)}) for u in walked[::3]]]
    voters = set(pii_values())
    async with Client(server) as c:
        for tool, args in calls:
            got = await c.call_tool(tool, args)
            said = got.content[0].text
            assert not voters & set(re.findall(r"\d+", said)), (tool, args)
            assert not re.search(r"Quillfeather|Zebulon|41\.98|87\.12|\"(lat|lon|latitude|longitude)\"", said), (tool, args)
            assert got.is_error or len(json.dumps(got.structured_content)) <= ON.limits.max_result_chars, (tool, args)


# -- ngpvan-mcp-pull ----------------------------------------------------------------------------


PROGRAM = f'[[programs]]\nname = "{rb.NS}"\ncommittee_id = {rb.COMMITTEE_ID}\noffices = ["Eastside", "Harbor"]\n'


@pytest.fixture
def pull(tmp_path, monkeypatch):
    """`ngpvan-mcp-pull` on a fake VAN and an empty database."""
    cfg, db = tmp_path / "c.toml", tmp_path / "db.sqlite"
    cfg.write_text(f'[store]\npath = "{db}"\n{PROGRAM}')
    clients = []

    def run(*args: str, van: FakeVan | None = None) -> int:
        if van is not None:
            def client(config):
                clients.append(make_van(van))
                return clients[-1]

            monkeypatch.setattr(cli, "make_client", client)
            monkeypatch.setattr(export, "Puller", functools.partial(
                PULLER, download=make_download(van), sleep=no_sleep, clock=van.clock))
        return cli.pull_main(["--config", str(cfg), *args])

    run.db, run.clients, run.folder = db, clients, tmp_path
    return run


PULLER = export.Puller


@pytest.mark.parametrize("cmd", [[], ["run"]])
def test_one_pull_fills_the_database_and_status_shows_it(pull, capsys, cmd):
    assert pull("status") == 0 and json.loads(capsys.readouterr().out) == []
    van = FakeVan()
    assert pull(*cmd, van=van) == 0
    said = json.loads(capsys.readouterr().out)
    s = Store(pull.db, read_only=True)
    assert said["rows"] == s.one("SELECT count(*) AS n FROM contacts")["n"] > 1000
    s.close()
    assert {r.url.path for r in van.requests if r.method != "GET"} == {"/v4/changedEntityExportJobs"}
    # One job for the knocks, then one each for survey answers and codes.
    assert [j["_resource"] for j in van.jobs.values()] == ["ContactHistory", "ContactsSurveyResponses", "ContactsActivistCodes"]
    assert pull.clients[0]._http.is_closed
    assert pull("status") == 0
    row, codes, answers = json.loads(capsys.readouterr().out)
    assert row["status"] == "ok" and row["rows"] == said["rows"] and "resource" not in row
    assert [(x["resource"], x["status"], x["rows"]) for x in (answers, codes)] == [
        (r, "ok", said["survey_and_codes"][r]["rows"]) for r in ("ContactsSurveyResponses", "ContactsActivistCodes")]


def test_a_failed_export_exits_1_and_status_says_why(pull, capsys):
    van = FakeVan(fail_jobs=True)
    assert pull(van=van) == 1
    err = capsys.readouterr().err
    assert "pull failed" in err and pull.clients[0]._http.is_closed
    assert pull("status") == 0
    (row,) = json.loads(capsys.readouterr().out)
    assert row["status"] == "failed" and row["message"]


class Refused(FakeVan):
    def handle(self, request):
        self.requests.append(request)
        return fake_van._err(401, "UNAUTHORIZED", "Authorization has been denied for this request.")


def test_a_key_van_refuses_is_one_plain_line(pull, capsys):
    assert pull(van=Refused()) == 1
    err = capsys.readouterr().err
    assert err.startswith("ngpvan-mcp-pull: VAN API 401") and err.count("\n") == 1


GOALS = "program,office,date,doors\n"
DAYS_OUT = "program,kind,office,date,date_to,floor,van_ids\n"
ROSTER = "program,office,van_user_id,first_name,last_name,effective_from\n"
ACCOUNTS = "van_user_id,van_name,office,made_on,made_by\n"


@pytest.mark.parametrize("kind,text,said", [
    ("goals", GOALS + f"{rb.NS},Harbor,2026-10-07,120\n{rb.NS},Harbor,2026-10-08,lots\n", "row 2: doors is a whole number, not 'lots'"),
    ("goals", GOALS + f"{rb.NS},Harbor,2026-10-07,120\n{rb.NS},Harbor,10/8/2026,120\n", "row 2: date is a date like"),
    ("goals", GOALS + f"{rb.NS},,2026-10-07,120\n", "row 1: a goal needs an office"),
    ("goals", f"program,office,date\n{rb.NS},Harbor,2026-10-07\n", "row 1: doors is a whole number"),
    ("exclusions", DAYS_OUT + f"{rb.NS},training_day,Harbor,2026-10-10,,25,\n{rb.NS},holiday,Harbor,2026-10-11,,,\n",
     "row 2: kind is training_day or shared_list, not 'holiday'"),
    ("exclusions", DAYS_OUT + f"{rb.NS},training_day,Harbor,2026-10-10,,25,\n{rb.NS},training_day,Harbor,,,,\n", "row 2: date is a date"),
    ("exclusions", DAYS_OUT + f"{rb.NS},training_day,Harbor,2026-10-10,,few,\n", "row 1: floor is a whole number"),
    ("exclusions", DAYS_OUT + f'{rb.NS},shared_list,,2026-10-10,,,"1;2"\n', "row 1: van_ids is a list of numbers"),
    ("exclusions", DAYS_OUT + f'{rb.NS},shared_list,,2026-10-10,Oct 12,,"[1]"\n', "row 1: date_to is a date"),
    ("roster", ROSTER + f"{rb.NS},Harbor,1,Dana,Ruiz,2026-10-01\n{rb.NS},Harbor,2,Tess,Vale,Oct 1\n", "row 2: effective_from is a date like"),
    ("accounts", ACCOUNTS + "1,NSF_Dana,Harbor,2026-10-01,June\n2,NSF_Tess,Harbor,Oct 1,June\n", "row 2: made_on is a date like"),
    ("accounts", "program," + ACCOUNTS + f"{rb.NS},1,NSF_Dana,Harbor,2026-10-01,June\nNorthstr,2,NSF_Tess,Harbor,2026-10-01,June\n",
     f"row 2: the program column must be one of {rb.NS}, not 'Northstr'"),
])
def test_a_row_that_cant_be_used_is_named_and_none_of_the_file_is_loaded(pull, capsys, kind, text, said):
    (pull.folder / "f.csv").write_text(text)
    assert pull("import", kind, str(pull.folder / "f.csv")) == 2
    err = capsys.readouterr().err
    assert err.startswith("ngpvan-mcp-pull: nothing loaded. ") and said in err
    s = Store(pull.db, read_only=True)
    assert not [x for t in ("goals", "exclusions", "roster", "people", "accounts", "decisions") for x in s.rows(f"SELECT 1 FROM {t}")]
    s.close()


@pytest.mark.parametrize("kind,text,saves", [
    ("goals", GOALS + f"{rb.NS},Harbor,2026-10-07,120\n{rb.NS},Harbor,2026-10-08,130\n", "add_goal"),
    ("exclusions", DAYS_OUT + f"{rb.NS},training_day,Harbor,2026-10-10,,25,\n{rb.NS},training_day,Harbor,2026-10-11,,25,\n",
     "add_exclusion")])
def test_a_file_the_database_stops_partway_is_loaded_not_at_all(pull, monkeypatch, capsys, kind, text, saves):
    (pull.folder / "f.csv").write_text(text)
    save, days = getattr(Store, saves), []

    def full(self, row):
        days.append(row["date"])
        if len(days) == 2:
            raise sqlite3.OperationalError("database or disk is full")
        save(self, row)

    monkeypatch.setattr(Store, saves, full)
    assert pull("import", kind, str(pull.folder / "f.csv")) == 2
    assert capsys.readouterr().err == "ngpvan-mcp-pull: nothing loaded. database or disk is full\n"
    s = Store(pull.db, read_only=True)
    assert len(days) == 2 and not s.rows(f"SELECT 1 FROM {kind}")
    s.close()


def test_a_list_shared_with_another_group_loads_with_its_people(pull):
    (pull.folder / "f.csv").write_text(DAYS_OUT + f'{rb.NS},shared_list,,2026-10-10,2026-10-12,,"[1, 2]"\n')
    assert pull("import", "exclusions", str(pull.folder / "f.csv")) == 0
    s = Store(pull.db, read_only=True)
    (row,) = s.rows("SELECT * FROM exclusions")
    s.close()
    assert (row["kind"], row["date"], row["date_to"], row["floor"], json.loads(row["van_ids"])) == (
        "shared_list", "2026-10-10", "2026-10-12", None, [1, 2])


@pytest.mark.parametrize("kind", cli.IMPORT_KINDS)
def test_a_file_that_isnt_there_or_isnt_text_is_said_plainly(pull, capsys, kind):
    (pull.folder / "bad.csv").write_bytes(b"program,office\n\xff\xfe\x00")
    for name in ("missing.csv", "bad.csv"):
        assert pull("import", kind, str(pull.folder / name)) == 2
        assert "nothing loaded. can't read" in capsys.readouterr().err


# -- the settings file ---------------------------------------------------------------------------


KEY = "11111111-2222-4333-8444-555555555555"


@pytest.mark.parametrize("text", [
    f'api_key = "{KEY}"', f'VAN_API_KEY = "{KEY}"', f'[van]\napiKey = "{KEY}"', f'[secrets]\n"api-key" = "{KEY}"',
    f'[van]\npassword = "{KEY[:8]}"', f'[van]\ntoken = "{KEY[:8]}"', f'[van]\napp_name = "{KEY}|1"', f'[store]\npath = "{KEY}"',
    PROGRAM + f'api_key = "{KEY}"'])
def test_an_api_key_anywhere_in_the_settings_is_refused_by_every_command_and_not_repeated(tmp_path, capsys, text):
    cfg = tmp_path / "c.toml"
    cfg.write_text(text + "\n")
    for command, more in ((cli.main, []), (cli.main, ["--demo"]), (cli.pull_main, ["status"]), (keycheck.main, [])):
        assert command(["--config", str(cfg), *more]) == 2
        err = capsys.readouterr().err
        assert "put the API key in VAN_API_KEY or Secret Manager" in err and KEY not in err


@pytest.mark.parametrize("text,said", [
    ("[writes]\napply_canvass_response = true", "unknown write tool"),
    (f'[writes]\n{WRITE} = "false"', "must be true or false"),
    ("[limits]\nmax_rows = 5", "max_rows"),
    ("writes = 1", "writes is a table of settings"), ("van = 'x'", "van is a table of settings"),
    ("store = []", "store is a table of settings"), ("programs = 3", "programs are tables"),
    ('[limits]\nmax_items = "forty"', "limits.max_items must be a whole number, with no quotes"),
    ("[limits]\ntimeout_seconds = -1", "limits.timeout_seconds must be a number"),
    ("[pull]\nprecincts_per_pull = 10.5", "pull.precincts_per_pull must be a whole number"),
    ("[store]\npath = 5", "store.path must be text, in quotes"), ("[audit]\npath = false", "audit.path must be text"),
    (PROGRAM.replace('offices = [', 'offices = "North" #'), "offices is a list of names"),
    (PROGRAM + 'doors_per_canvasser_day = "80"\n', "doors_per_canvasser_day must be a number"),
    (PROGRAM + 'precincts = "101"\n', "has the wrong kind of value"),
    ('[van]\ndatabase_mode = "campaign"', "database_mode must be 0"),
    ("not = = toml", "isn't valid TOML"),
    (None, "can't read the settings file")])
def test_settings_that_cant_be_used_stop_every_command_with_one_line(tmp_path, capsys, text, said):
    cfg = tmp_path / "c.toml"
    if text is not None:
        cfg.write_text(text)
    for command, more in ((cli.main, ["--demo"]), (cli.pull_main, ["status"]), (keycheck.main, ["--demo"])):
        assert command(["--config", str(cfg), *more]) == 2
        err = capsys.readouterr().err
        assert said in err and err.count("\n") == 1


def test_a_database_that_isnt_one_stops_every_command_with_one_line(tmp_path, capsys):
    (tmp_path / "db.sqlite").write_text("these are notes, not a database\n" * 40)
    cfg = tmp_path / "c.toml"
    for writes in ("false", "true"):
        cfg.write_text(f'[store]\npath = "{tmp_path / "db.sqlite"}"\n[audit]\npath = ""\n[writes]\n{WRITE} = {writes}\n{PROGRAM}')
        for command, more in ((cli.main, []), (cli.pull_main, ["status"])):
            assert command(["--config", str(cfg), *more]) == 2
            err = capsys.readouterr().err
            assert "can't open the database" in err and "[store]" in err and err.count("\n") == 1
    assert (tmp_path / "db.sqlite").read_text().startswith("these are notes")


def test_the_decision_setting_is_on_only_when_it_says_true():
    assert Config.from_mapping({"writes": {WRITE: True}}).write_enabled(WRITE)
    assert not Config.from_mapping({"writes": {WRITE: False}}).write_enabled(WRITE)
    for odd in ("true", "no", 1):
        with pytest.raises(ConfigError):
            Config.from_mapping({"writes": {WRITE: odd}})


# -- ngpvan-mcp-keycheck ------------------------------------------------------------------------


class OddCell(FakeVan):
    """The first row's VanID can't be read as a number."""

    def handle_file(self, request):
        rows = list(csv.reader(io.StringIO(super().handle_file(request).text)))
        rows[1][rows[0].index("VanID")] = "Zebulon O'Quillfeather"
        out = io.StringIO()
        csv.writer(out).writerows(rows)
        return httpx.Response(200, text=out.getvalue())


@pytest.fixture
def check(tmp_path, monkeypatch, capsys):
    """`ngpvan-mcp-keycheck --demo` on a kind of fake VAN: its exit code, the fake, and everything it wrote or printed."""
    def run(kind: type[FakeVan] = FakeVan, *args: str):
        made = []

        def fake(**kw):
            made.append(kind(**kw))
            return made[-1]

        monkeypatch.setattr(fake_van, "FakeVan", fake)
        out = tmp_path / "report.json"
        code = keycheck.main(["--demo", "--out", str(out), *args])
        return code, made[0], json.loads(out.read_text()), out.read_text() + capsys.readouterr().out

    return run


def test_the_key_check_reads_only_and_reports_no_voter_and_no_name(check):
    code, van, report, text = check(FakeVan, "--end-to-end")
    assert code == 0 and report["end_to_end"]["result"] == "pass"
    assert {(r.method, r.url.path) for r in van.requests if r.method != "GET"} == {("POST", "/v4/changedEntityExportJobs")}
    assert any(r.url.path.startswith("/v4/people/") for r in van.requests)      # it did read voters
    assert not set(pii_values()) & set(re.findall(r"\d+", text)) and not re.search(r"\bVoter\b", text)    # the fake's first name
    names = {a[k] for a in rb.ACCOUNTS for k in ("first_name", "last_name")}
    assert not {n for n in names if n and len(n) > 3 and re.search(rf"\b{re.escape(n)}\b", text)}


@pytest.mark.parametrize("kind,args,root", [
    (FakeVan, ["--demo-break", "minivan_ids"], "minivan_canvasser_ids"),
    (FakeVan, ["--demo-break", "columns"], "columns"),
    (Refused, [], "key_context")])
def test_the_key_check_exits_1_when_a_root_assumption_fails(check, kind, args, root):
    code, _, report, text = check(kind, *args)
    failed = {c["id"] for c in report["checks"] if c["root"] and c["result"] == "fail"}
    assert code == 1 and root in failed and "Root assumptions that failed: " in text


def test_a_cell_the_key_check_cant_read_isnt_quoted_in_its_report(check):
    code, _, report, text = check(OddCell, "--end-to-end")
    sample = next(c for c in report["checks"] if c["id"] == "sample_export")
    assert code == 1 and sample["result"] == "fail" and report["end_to_end"]["result"] == "fail"
    assert sample["detail"]["error"] == report["end_to_end"]["error"] == (
        "pull failed: line 2 of the ContactHistory export has a VanID that isn't a number")
    assert "Quillfeather" not in text and "Zebulon" not in text


# -- done when ----------------------------------------------------------------------------------


async def test_over_http_the_real_server_answers_only_with_its_token(tmp_path, monkeypatch):
    got = {}
    monkeypatch.setenv("NGPVAN_MCP_HTTP_TOKEN", "s3cret")
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: got.update(kw, app=app))
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'[audit]\npath = "{tmp_path / "a.jsonl"}"\n')
    assert cli.main(["--demo", "--config", str(cfg), "--transport", "http"]) == 0
    assert got["host"] == "127.0.0.1"
    server = uvicorn.Server(uvicorn.Config(got["app"], host="127.0.0.1", port=0, log_level="error"))
    task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            assert not task.done()
            await asyncio.sleep(0.02)
        url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}/mcp"
        async with httpx2.AsyncClient(headers={"Authorization": "Bearer s3cret"}) as http:
            async with Client(streamable_http_client(url, http_client=http)) as c:
                assert {x.name for x in (await c.list_tools()).tools} == set(READS)
                assert json.loads(await _text(c, "program_results", WEEK | NS))["counted"]["doors"] > 0
        async with httpx.AsyncClient() as http:
            for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "s3cret"}):
                assert (await http.post(url, json={}, headers=headers)).status_code == 401
    finally:
        server.should_exit = True
        await task


def test_the_parts_said_to_need_only_the_standard_library_do():
    code = ("import sys\n"
            "class No:\n"
            "    def find_spec(self, name, *_):\n"
            "        if name.partition('.')[0] in ('httpx', 'mcp', 'anyio', 'pydantic', 'uvicorn'): raise ImportError(name)\n"
            "sys.meta_path.insert(0, No())\n"
            "from ngpvan_mcp import facts, privacy, programs, roster\n"
            "from ngpvan_mcp.evals import scoring, truth\n"
            "try:\n    import ngpvan_mcp.server\nexcept ImportError: print('blocked')\n")
    got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert got.returncode == 0 and got.stdout == "blocked\n", got.stderr


def test_the_answer_key_and_the_scorer_load_no_tool_and_no_counting_code():
    code = ("import sys, ngpvan_mcp.evals.truth, ngpvan_mcp.evals.scoring\n"
            "print(*(m for m in sys.modules if m.startswith('ngpvan_mcp.')))")
    got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split()
    assert not {f"ngpvan_mcp.{m}" for m in ("tools", "server", "roster", "rules", "facts", "store", "precincts", "strays", "accounts")} & set(got)


def test_the_eval_command_runs_the_scripted_plan_and_writes_its_report(tmp_path):
    from ngpvan_mcp.evals.runner import main

    assert main(["--provider", "scripted", "--split", "all", "--cases", "t01,m02", "--out", str(tmp_path), "--label", "x"]) == 0
    report = json.loads((tmp_path / "x.json").read_text())
    assert [(r["id"], r["passed"]) for r in report["results"]] == [("m02", True), ("t01", True)]
