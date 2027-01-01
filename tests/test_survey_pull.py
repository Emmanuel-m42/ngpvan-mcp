"""Loading survey answers and codes: beside the knocks, never in their way. And the settings and key checks about them."""

from __future__ import annotations

import json

import httpx
import pytest

from ngpvan_mcp import keycheck
from ngpvan_mcp.answer_tools import activist_codes_applied, compare_canvassers, conversations_without_answers, survey_results
from ngpvan_mcp.config import Config, ConfigError
from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo import riverbend_answers as ra
from ngpvan_mcp.demo.build import apply_made, demo_programs
from ngpvan_mcp.demo.fake_van import FakeVan
from ngpvan_mcp.evals import truth as tr
from ngpvan_mcp.export import DEFAULT_ANSWER_COLUMNS, ExportFormatError, Puller, PullError, PullSettings, parse_answers
from ngpvan_mcp.keycheck import FAIL, PASS, UNKNOWN, KeyCheck
from ngpvan_mcp.store import CODES, SURVEY, Store
from ngpvan_mcp.tools import Toolbox, data_status

from .conftest import make_download, make_van, no_sleep

BOTH = (SURVEY, CODES)
ALL = ("2026-09-28", "2026-10-16", rb.NS)


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "db.sqlite")
    yield s
    s.close()


def _puller(fake: FakeVan, store: Store, **settings) -> Puller:
    return Puller(make_van(fake), store, PullSettings(poll_seconds=0, **settings), download=make_download(fake), sleep=no_sleep,
                  clock=fake.clock)


def _box(store: Store, **pull) -> Toolbox:
    apply_made(store, demo_programs())
    return Toolbox(store, demo_programs(), Config(audit_log=None, pull=PullSettings(**pull)))


# -- the pull ---------------------------------------------------------------------------------


async def test_both_load_after_the_knocks_with_their_own_windows(store):
    fake = FakeVan(now=rb.PULL_TIMES[1])
    first = await _puller(fake, store).run()
    assert [j["_resource"] for j in fake.jobs.values()] == ["ContactHistory", *BOTH]
    assert all(first.survey_and_codes[r]["rows"] > 500 for r in BOTH)
    fake.now = rb.PULL_TIMES[2]
    second = await _puller(fake, store).run()
    jobs = list(fake.jobs.values())[3:]
    assert all(j["dateChangedFrom"].startswith("2026-10-13T10:00") for j in jobs)       # an hour before the last one ended
    assert second.survey_and_codes[SURVEY]["deletions"] and second.survey_and_codes[CODES]["deletions"] == 2
    # Newest wins by VAN's own ID: one row a record, as it stands now.
    for resource, table, key in ((SURVEY, "survey_responses", "ContactsSurveyResponseID"), (CODES, "codes_applied", "ContactsActivistCodeID")):
        now = ra.current(resource, rb.PULL_TIMES[2])
        rows = {r["record_id"]: r["deleted"] for r in store.rows(f"SELECT record_id, deleted FROM {table}")}
        assert rows == {r[key]: int(r["ChangeTypeId"] == 2) for r in now}
    # The knocks' own pulls and cursor are as if the others weren't there.
    assert [r["resource"] for r in store.rows("SELECT resource FROM pulls")] == ["ContactHistory"] * 2


async def test_codes_are_asked_for_with_the_archived_ones(store):
    fake = FakeVan()
    await _puller(fake, store).run()
    bodies = {b["resourceType"]: b for r in fake.requests if r.method == "POST" for b in [json.loads(r.content)]}
    assert bodies[CODES]["includeInactive"] is True and "includeInactive" not in bodies[SURVEY]
    assert bodies[SURVEY]["requestedFields"] == bodies[CODES]["requestedFields"] == ["ContactsContactID"]
    veteran = ra.CODE_ID[ra.VETERAN]
    assert store.one("SELECT count(*) AS n FROM codes_applied WHERE code_id = ?", veteran)["n"] > 0
    assert store.one("SELECT status FROM activist_codes WHERE code_id = ?", veteran)["status"] == "Archived"
    assert all(r.url.params["$top"] in ("50", "200") for r in fake.requests if r.url.path in ("/v4/surveyQuestions", "/v4/activistCodes"))


@pytest.mark.parametrize("refused", [(SURVEY,), (CODES,), BOTH])
async def test_a_refusal_keeps_the_knocks_and_is_said_not_counted_as_zero(store, refused):
    result = await _puller(FakeVan(not_granted=refused), store).run()
    assert result.rows == store.one("SELECT count(*) AS n FROM contacts")["n"] > 10_000
    assert all("doesn't offer" in result.survey_and_codes[r]["not_loaded"] for r in refused)
    box = _box(store)
    x = await (survey_results if SURVEY in refused else activist_codes_applied)(box, *ALL)
    assert "isn't zero" in x["not_loaded"]["say_first"] and "doesn't offer" in x["not_loaded"]["why"] and "counted" not in x
    status = (await data_status(box))["survey_answers_and_codes"]
    assert [status[k]["loaded"] for k in ("survey_answers", "activist_codes")] == [r not in refused for r in BOTH]


async def test_a_file_that_cant_be_read_stops_only_its_own_part(store):
    class Odd(FakeVan):
        def _csv(self, rows, columns):
            text = super()._csv(rows, columns)
            return text.replace("SurveyQuestionID", "Wrong") if "SurveyQuestionID" in text else text

    result = await _puller(Odd(), store).run()
    assert "missing column(s): question_id" in result.survey_and_codes[SURVEY]["not_loaded"] and result.survey_and_codes[CODES]["rows"]
    assert store.answer_pull(SURVEY)["failed"]["message"] and store.cursor(SURVEY) is None


@pytest.mark.parametrize("off,left", [({"survey_responses": False}, CODES), ({"activist_codes": False}, SURVEY)])
async def test_a_setting_turns_each_off(store, off, left):
    fake = FakeVan()
    result = await _puller(fake, store, **off).run()
    assert list(result.survey_and_codes) == [left] and len(fake.jobs) == 2
    x = await (survey_results if left == CODES else activist_codes_applied)(_box(store, **off), *ALL)
    assert x["not_loaded"]["why"] == "the settings say not to load them"


async def test_names_refused_still_count_by_number(store):
    result = await _puller(FakeVan(no_names=True), store).run()
    assert "VAN refused the names (403" in result.survey_and_codes[SURVEY]["names_not_loaded"]
    x = await survey_results(_box(store), *ALL)
    assert any(line.startswith(f"question {ra.QUESTION_ID[ra.SIGN]}: ") for line in x["answer_lines"])
    assert x["freshness"]["survey_answers_names"].endswith("so they show by VAN's number")


async def test_names_refused_later_say_the_ones_shown_are_older(store):
    fake = FakeVan(now=rb.PULL_TIMES[1])
    await _puller(fake, store).run()
    fake.now, fake.no_names = rb.PULL_TIMES[2], True
    await _puller(fake, store).run()
    x = await survey_results(_box(store), *ALL)
    assert any(line.startswith("Mayor support: ") for line in x["answer_lines"])
    assert "the names are from an earlier pull" in x["freshness"]["survey_answers_names"]


async def test_no_recorder_column_uses_the_knocks_account(store, tmp_path):
    """Everything counted hangs on a knock, so the count is the same with the column and without it."""
    await _puller(FakeVan(hidden=("CanvassedBy",)), store).run()
    whole = Store(tmp_path / "whole.sqlite")
    try:
        await _puller(FakeVan(), whole).run()
        assert store.one("SELECT count(recorded_by) AS n FROM survey_responses")["n"] == 0
        without, with_it = [(await survey_results(_box(s), *ALL, question=ra.SUPPORT, group_by="person")) for s in (store, whole)]
        assert without["counted"] == with_it["counted"] and without["groups"] == with_it["groups"]
        assert without["counted"]["people_who_answered"] >= len(tr.answers(ra.SUPPORT))      # no training days loaded here
    finally:
        whole.close()


async def test_no_recorder_and_no_knock_says_it_cant_be_told(store):
    await _puller(FakeVan(hidden=("CanvassedBy", "ContactsContactID")), store).run()
    box = _box(store)
    for tool in (survey_results, activist_codes_applied, compare_canvassers, conversations_without_answers):
        x = await tool(box, *ALL)
        assert "no telling which" in x["can_not_say"]["say_first"] or "nobody's answers" in x["can_not_say"]["say_first"]
        assert "counted" not in x and "answer_lines" not in x


async def test_people_with_only_an_answer_or_a_code_get_a_precinct_last(store):
    await _puller(FakeVan(), store).run()
    knocked = {r["v"] for r in store.rows("SELECT DISTINCT van_id AS v FROM contacts WHERE deleted = 0")}
    want = store.precincts_wanted(None)
    only = [v not in knocked for v in want]
    assert any(only) and only == sorted(only)                    # everyone looked up before comes first, in the same order
    assert store.precincts_wanted(limit=50) == want[:50]


async def test_a_call_or_an_upload_never_uses_up_the_lookups(store):
    """A person is looked up to say whose turf they live on, which only matters for what was recorded at a door."""
    await _puller(FakeVan(), store).run()
    program = demo_programs()[0]
    base = {"question_id": 1, "answer_id": 1, "recorded_by": 40101, "committee_id": program.committee_id, "deleted": False,
            "date_canvassed": "2026-10-16T12:00:00", "contact_id": None, "contact_type_id": 2, "input_type_id": 14}
    contact, by = ({name: i for i, name in store.lookup(kind).items()} for kind in ("contact_type", "input_type"))
    door = {"contact_type_id": contact["Walk"], "input_type_id": by["MiniVAN"]}
    n = store.start_pull(SURVEY, "a", "b")
    store.upsert_answers(SURVEY, [base | {"record_id": 900_000_000 + v, "van_id": v} | kind for v, kind in (
        (1, door), (2, door | {"recorded_by": None}), (3, door | {"deleted": True}), (4, {"contact_type_id": contact["Phone"], "input_type_id": None}),
        (5, {"contact_type_id": None, "input_type_id": by["Bulk"]}))], n, "t")
    got = store.precincts_wanted(None, program.is_door)
    assert {1, 2, 3, 4, 5} & set(got) == {1}


# -- reading a file ---------------------------------------------------------------------------------


HEAD = "contactssurveyresponseid,VANID,SurveyQuestionID,SurveyResponseID,DateCanvassed,CanvassedBy,TeamID"


def test_columns_in_any_case_and_new_ones_are_kept():
    (row,), columns = parse_answers(f"{HEAD}\n7,8,3,4,10/5/2026 1:00:00 PM,40101,12\n", SURVEY, {2}, DEFAULT_ANSWER_COLUMNS)
    assert (row["record_id"], row["question_id"], row["recorded_by"], row["extra"]) == (7, 3, 40101, {"TeamID": "12"})
    assert row["date_canvassed"].startswith("2026-10-05T13:00") and "contact_id" not in {k for k, v in row.items() if v} and len(columns) == 7


def test_the_recorder_column_is_a_setting():
    text = HEAD.replace("CanvassedBy", "RecordedByUserID")
    (row,), _ = parse_answers(f"{text}\n7,8,3,4,10/5/2026,40101,\n", SURVEY, set(), DEFAULT_ANSWER_COLUMNS | {"recorded_by": "RecordedByUserID"})
    assert row["recorded_by"] == 40101


@pytest.mark.parametrize("line,says", [("7,Zebra Quill,3,4,10/5/2026,1,", "line 2 of the ContactsSurveyResponses export has a VANID that isn't"),
                                       (",8,3,4,10/5/2026,1,", "line 2 .* has no ContactsSurveyResponseID"),
                                       ("7,8,3,4,Zebra,1,", "DateCanvassed that isn't a date")])
def test_a_bad_cell_is_named_by_line_and_column_never_shown(line, says):
    with pytest.raises(ExportFormatError, match=says) as e:
        parse_answers(f"{HEAD}\n{line}\n", SURVEY, set(), DEFAULT_ANSWER_COLUMNS)
    assert "Zebra" not in str(e.value)


async def test_only_these_three_can_be_loaded(store):
    with pytest.raises(PullError, match="only ContactHistory"):
        await _puller(FakeVan(), store).pull("Contributions")


# -- settings ------------------------------------------------------------------------------------------


PROGRAM = {"name": "P", "committee_id": 1, "offices": ["A"]}


def test_the_settings_are_read():
    c = Config.from_mapping({
        "pull": {"activist_codes": False}, "export": {"survey_responses": {"recorded_by": "UserID"}},
        "programs": [PROGRAM | {"survey": {"support_question": "Mayor", "support": ["Yes"], "asked_of": {"Sign": "supporters"}},
                                "codes": {"RB_1": {"label": "One", "group": "G"}, "RB_2": "Two"}}]})
    (p,) = c.programs
    assert c.pull.loads(SURVEY) and not c.pull.loads(CODES)
    assert c.pull.survey_columns == {"recorded_by": "UserID", "contact_id": "ContactsContactID"} != c.pull.code_columns
    assert p.survey.support == ("Yes",) and p.survey.asked_of == {"Sign": "supporters"}
    assert (p.codes["RB_1"].group, p.codes["RB_2"].label, p.codes["RB_2"].group) == ("G", "Two", "")


@pytest.mark.parametrize("data,says", [
    ({"pull": {"survey_responses": "yes"}}, "pull.survey_responses must be true or false"),
    ({"export": {"activist_codes": {"who": "X"}}}, "takes recorded_by and contact"),
    ({"programs": [PROGRAM | {"survey": {"suport": []}}]}, "has no setting called suport"),
    ({"programs": [PROGRAM | {"survey": {"support": ["Yes"]}}]}, "needs support_question"),
    ({"programs": [PROGRAM | {"survey": {"support_question": "Q", "support": "Yes"}}]}, "is a list of answers"),
    ({"programs": [PROGRAM | {"survey": {"support_question": "Q", "support": ["Yes"], "undecided": ["yes"]}}]}, "both support and undecided"),
    ({"programs": [PROGRAM | {"survey": {"support_question": "Q", "support": ["1 - Yes"], "undecided": ["Yes"]}}]}, "both support and undecided"),
    ({"programs": [PROGRAM | {"survey": {"support_question": "Q", "support": ["Yes"], "oppose": ["yes"]}}]}, "both support and oppose"),
    ({"programs": [PROGRAM | {"survey": {"support_question": "Q", "undecided": ["Maybe"], "oppose": ["maybe"]}}]}, "both undecided and oppose"),
    ({"programs": [PROGRAM | {"survey": {"oppose": ["No"]}}]}, "needs support_question"),
    ({"programs": [PROGRAM | {"codes": {"A": {"group": "G"}}}]}, "is written like"),
    ({"programs": [PROGRAM | {"codes": {"A": "One", "B": "one"}}]}, "have the same label")])
def test_a_wrong_setting_is_one_plain_line(data, says):
    with pytest.raises(ConfigError, match=says):
        Config.from_mapping(data)


# -- the key check ----------------------------------------------------------------------------------------


async def _check(fake: FakeVan) -> dict:
    download = httpx.AsyncClient(transport=fake.file_transport())
    kc = KeyCheck(make_van(fake), programs=demo_programs(), database_mode=1, download=download, sleep=no_sleep, clock=fake.clock,
                  poll_seconds=0)
    return {c.id: c for c in await kc.run()}


PARTS = ("fields", "deletion_type", "sample", "recorder", "knock", "recorder_is_canvasser", "names")


async def test_every_check_about_answers_and_codes_passes_on_the_fake_van():
    checks = await _check(FakeVan())
    for p in ("survey", "codes"):
        assert {part: checks[f"{p}_{part}"].result for part in PARTS} == dict.fromkeys(PARTS, PASS)
        assert not any(checks[f"{p}_{part}"].root for part in PARTS)
    d = checks["survey_recorder"].detail
    assert 0 < d["filled"] <= d["rows"] and checks["survey_knock"].detail["matching_a_knock_in_the_sample"] > 0
    text = json.dumps([c.__dict__ for c in checks.values()])
    assert not [v for v in tr.pii_values() if v in text]


def test_the_end_to_end_pull_reads_the_columns_the_settings_name(tmp_path, monkeypatch, capsys):
    """Only the checks did. The pull after them read VAN's usual column names whatever the settings said."""
    config = tmp_path / "c.toml"
    config.write_text('[export.survey_responses]\nrecorded_by = "UserID"\n\n[export.activist_codes]\ncontact = "KnockID"\n')
    seen = []

    class Spy(Puller):
        def __init__(self, van, store, settings, **kw):
            seen.append(settings)
            super().__init__(van, store, settings, **kw)

    monkeypatch.setattr(keycheck, "Puller", Spy)
    keycheck.main(["--demo", "--config", str(config), "--end-to-end", "--out", str(tmp_path / "k.json")])
    capsys.readouterr()
    assert json.loads((tmp_path / "k.json").read_text())["end_to_end"]["result"] == "pass"
    assert seen[-1].first_window_days == 7 and seen[0].first_window_days != 7                 # the last one is the end to end pull
    assert {s.survey_columns["recorded_by"] for s in seen} == {"UserID"} and {s.code_columns["contact_id"] for s in seen} == {"KnockID"}


async def test_what_is_missing_fails_its_own_check_and_never_a_root_one():
    checks = await _check(FakeVan(hidden=("CanvassedBy",)))
    assert checks["survey_recorder"].result == checks["codes_recorder"].result == FAIL
    assert checks["survey_knock"].result == PASS and checks["survey_recorder_is_canvasser"].result == UNKNOWN
    checks |= {f"2{k}": c for k, c in (await _check(FakeVan(not_granted=(SURVEY,), no_names=True))).items()}
    assert checks["2survey_fields"].result != PASS and "2survey_recorder" not in checks and checks["2codes_names"].result == FAIL
    assert not [c.id for c in checks.values() if c.root and c.result == FAIL]


@pytest.mark.parametrize("broken,fails", [("recorder", ["survey_recorder", "codes_recorder"]),
                                          ("recorder_and_knock", ["survey_recorder", "survey_knock", "codes_recorder", "codes_knock"])])
def test_the_demo_can_show_a_missing_recorder(tmp_path, capsys, broken, fails):
    assert keycheck.main(["--demo", "--demo-break", broken, "--out", str(tmp_path / "k.json")]) == 0
    report = json.loads((tmp_path / "k.json").read_text())
    assert [c["id"] for c in report["checks"] if c["result"] == FAIL] == fails and "aren't safe" not in capsys.readouterr().out
