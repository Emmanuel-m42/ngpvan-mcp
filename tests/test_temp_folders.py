"""The demo leaves nothing behind: each process removes the exact folders it made, however it ends."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

import pytest

from ngpvan_mcp.demo import build

from .conftest import _hold, remove_dead_runs


def _left(folder) -> list[str]:
    return sorted(x.name for x in folder.iterdir() if x.name.startswith("ngpvan-mcp-demo-"))


def test_drop_takes_sqlites_files_and_only_a_folder_this_process_made(tmp_path):
    path = build.demo_store_path("standard")
    for end in ("-wal", "-shm", "-journal"):
        path.with_name(path.name + end).touch()
    build.drop(path)
    assert not path.parent.exists() and path.parent not in build.folders()
    other = tmp_path / "ngpvan-mcp-demo-other"
    other.mkdir()
    (other / "riverbend.sqlite").touch()
    build.drop(other / "riverbend.sqlite")
    assert (other / "riverbend.sqlite").exists()


def test_a_folder_with_something_else_in_it_is_left(tmp_path):
    path = build.demo_store_path("standard")
    extra = path.with_name("notes.txt")
    extra.touch()
    build.drop(path)
    assert extra.exists() and not path.exists()
    extra.unlink()
    build.drop(path)
    assert not path.parent.exists()


def test_a_process_that_ends_normally_leaves_nothing(tmp_path):
    code = "from ngpvan_mcp.demo.build import demo_store_path, folders; demo_store_path('standard'); print(len(folders()))"
    out = subprocess.run([sys.executable, "-c", code], env=os.environ | {"TMPDIR": str(tmp_path)}, capture_output=True,
                         text=True, timeout=120, check=True)
    assert int(out.stdout) == 4 and _left(tmp_path) == []       # the pull, fresh and standard templates, and the copy


@pytest.mark.parametrize("args", [
    ["ngpvan_mcp.cli", "--demo", "--transport", "http", "--port", "0"],
    ["review", "--demo", "--writes", "--port", "0"]])
@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_a_demo_server_that_is_stopped_leaves_nothing(tmp_path, args, number):
    start = ("import sys; from ngpvan_mcp.cli import review_main as m; sys.exit(m(sys.argv[1:]))" if args[0] == "review" else
             "import sys; from ngpvan_mcp.cli import main as m; sys.exit(m(sys.argv[1:]))")
    said = tmp_path / "said.txt"
    with said.open("w") as out:
        p = subprocess.Popen([sys.executable, "-c", start, *args[1:]], stdout=out, stderr=out, env=os.environ | {
            "TMPDIR": str(tmp_path), "NGPVAN_MCP_HTTP_TOKEN": "x" * 32, "PYTHONUNBUFFERED": "1"})
    try:
        end = time.monotonic() + 90
        while "http://127.0.0.1:" not in said.read_text() and p.poll() is None:       # it says so once it's serving
            assert time.monotonic() < end, said.read_text()
            time.sleep(0.05)
        assert _left(tmp_path) and p.poll() is None
        p.send_signal(number)
        p.wait(30)
    finally:
        if p.poll() is None:
            p.kill()
    assert _left(tmp_path) == []


def test_the_next_run_removes_a_killed_runs_folder_and_no_other(tmp_path):
    dead, live, other = (tmp_path / n for n in ("ngpvan-mcp-tests-dead", "ngpvan-mcp-tests-live", "someone-elses"))
    for folder in (dead, live, other):
        folder.mkdir()
        (folder / "alive").touch()
    with _hold(live):
        remove_dead_runs(tmp_path)
        assert not dead.exists() and live.exists() and other.exists()


def test_a_run_that_is_just_starting_is_left_alone(tmp_path, monkeypatch):
    folder, rename, seen = tmp_path / "ngpvan-mcp-tests-new", os.rename, []
    folder.mkdir()

    def another_run_starts(*names):
        remove_dead_runs(tmp_path)                    # just before the mark gets its name, and just after
        seen.append(sorted(x.name for x in folder.iterdir()))
        rename(*names)
        remove_dead_runs(tmp_path)
        seen.append(sorted(x.name for x in folder.iterdir()))

    monkeypatch.setattr(os, "rename", another_run_starts)
    with _hold(folder):
        assert seen == [["starting"], ["alive"]]
    remove_dead_runs(tmp_path)
    assert not folder.exists()                        # its process is gone
