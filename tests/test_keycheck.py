"""`ngpvan-mcp-keycheck` against the fake VAN, and against variants that break an assumption."""

from __future__ import annotations

import json
from dataclasses import replace

import httpx

from ngpvan_mcp.demo import riverbend as rb
from ngpvan_mcp.demo.build import demo_programs
from ngpvan_mcp.demo.fake_van import FakeVan
from ngpvan_mcp.evals.truth import pii_values
from ngpvan_mcp.keycheck import FAIL, PASS, KeyCheck, end_to_end, report_text

from .conftest import make_van, no_sleep


async def _run(fake: FakeVan, programs=None, mode: int = 1, e2e: bool = False):
    van = make_van(fake)
    dl = httpx.AsyncClient(transport=fake.file_transport())
    programs = programs or demo_programs()
    kc = KeyCheck(van, programs=programs, database_mode=mode, download=dl, sleep=no_sleep, clock=fake.clock,
                  poll_seconds=0)
    checks = {c.id: c for c in await kc.run()}
    out = await end_to_end(van, programs, download=dl, sleep=no_sleep, clock=fake.clock, poll_seconds=0) \
        if e2e else None
    return checks, out


async def test_every_root_assumption_holds_on_the_fake_van():
    checks, e2e = await _run(FakeVan(), e2e=True)
    assert not [c.id for c in checks.values() if c.result == FAIL]
    for cid in ("key_context", "export_permission", "columns", "sample_export", "committee_rows",
                "canvassed_by_minivan", "minivan_canvasser_ids", "names_for_ids"):
        assert checks[cid].result == PASS and checks[cid].root, cid
    assert e2e["result"] == PASS and e2e["pull"]["rows"] > 0
    assert e2e[rb.NS]["roster_set_up"] is False and "no roster" in e2e["note"]  # a fresh database counts nothing


async def test_the_precinct_check_reads_the_field_and_a_few_people():
    checks, _ = await _run(FakeVan())
    c = checks["precinct_field"]
    assert c.result == PASS and not c.root and c.detail["people_read"] == 5 and c.detail["with_a_precinct"] > 0
    assert "districtFieldValues" in c.detail["district_entry_fields"]
    checks, _ = await _run(FakeVan(no_districts=True))
    assert checks["precinct_field"].result == FAIL
    checks, _ = await _run(FakeVan(), programs=[replace(p, precincts={}) for p in demo_programs()])
    assert "precinct_field" not in checks                        # no tracker, nothing read


async def test_minivan_ids_that_dont_match_canvassed_by_fail():
    checks, _ = await _run(FakeVan(canvasser_id_offset=100_000))
    assert checks["minivan_canvasser_ids"].result == FAIL
    assert checks["names_for_ids"].result != PASS
    assert "Root assumptions that failed: minivan_canvasser_ids" in report_text(list(checks.values()), None)


async def test_a_missing_column_fails_the_column_and_sample_checks():
    cols = [c for c in rb.CORE_COLUMNS if c != "CanvassedBy"]
    checks, _ = await _run(FakeVan(columns=cols))
    assert checks["columns"].result == FAIL and checks["columns"].detail["parser_columns_missing"] == ["canvassedby"]
    assert checks["sample_export"].result == FAIL
    assert checks["evidence_columns"].result != PASS


async def test_a_program_in_another_committee_or_the_wrong_mode_fails():
    programs = [replace(p, committee_id=999) if p.name == rb.LL else p for p in demo_programs()]
    checks, _ = await _run(FakeVan(), programs=programs)
    assert checks["key_context"].result == FAIL and checks["key_context"].detail["programs_in_another_committee"] == 1
    checks, _ = await _run(FakeVan(), mode=0)
    assert checks["key_context"].result == FAIL


async def test_the_report_has_shapes_only():
    fake = FakeVan()
    checks, e2e = await _run(fake, e2e=True)
    text = json.dumps({"checks": [c.__dict__ for c in checks.values()], "end_to_end": e2e})
    assert not [v for v in pii_values() if f'"{v}"' in text or f" {v}," in text or f"[{v}" in text]
    names = {a["first_name"] for a in rb.ACCOUNTS} | {a["last_name"] for a in rb.ACCOUNTS}
    assert not [n for n in names if n and len(n) > 3 and n in text]


async def test_read_only_apart_from_the_export_job():
    fake = FakeVan()
    await _run(fake, e2e=True)
    posts = [r.url.path for r in fake.requests if r.method != "GET"]
    assert posts and set(posts) == {"/v4/changedEntityExportJobs"}


def test_the_command_needs_a_key(tmp_path, capsys, monkeypatch):
    from ngpvan_mcp.keycheck import main

    monkeypatch.delenv("VAN_API_KEY", raising=False)
    monkeypatch.delenv("VAN_API_KEY_SECRET", raising=False)
    cfg = tmp_path / "cfg.toml"
    cfg.write_text('[[programs]]\nname = "P"\ncommittee_id = 1\noffices = ["A"]\n')
    assert main(["--config", str(cfg)]) == 2
    assert "VAN_API_KEY" in capsys.readouterr().err


def test_the_command_writes_a_report_and_exits_1_on_a_root_fail(tmp_path, capsys):
    from ngpvan_mcp.keycheck import main

    ok, broken = tmp_path / "ok.json", tmp_path / "broken.json"
    assert main(["--demo", "--end-to-end", "--out", str(ok)]) == 0
    assert "End to end: PASS" in capsys.readouterr().out
    report = json.loads(ok.read_text())
    assert {c["result"] for c in report["checks"] if c["root"]} <= {PASS, "unknown"}
    assert main(["--demo", "--demo-break", "minivan_ids", "--out", str(broken)]) == 1
    assert "FAIL     [root] minivan_canvasser_ids" in capsys.readouterr().out
