"""The demo leaves nothing behind: each process removes the exact folders it made, however it ends."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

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


def test_two_workers_build_each_demo_state_once(tmp_path):
    """A real run of two workers that both need the same states, with this suite's conftest and a stand in for the pull."""
    (tmp_path / "stand_in.py").write_text(f"""
import os, time
from pathlib import Path
from ngpvan_mcp.demo import build

def one(state):
    with open({str(tmp_path / "built")!r}, "a") as built:
        built.write(state + "\\n")
    time.sleep(0.5)                       # long enough for the other worker to ask as well
    made = Path({str(tmp_path)!r}, f"{{state}}-{{os.getpid()}}")
    made.write_text(state)
    return made

build._template = one
""")
    (tmp_path / "test_both.py").write_text("""
import pytest
from ngpvan_mcp.demo import build

@pytest.mark.parametrize("state", ["fresh", "standard"])
def test_it(state):
    assert build._template(state).read_text() == state
""")
    # Settings of its own: with /dev/null for them, pytest takes /dev for the top and looks through it, which a sandbox can refuse.
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    root = Path(__file__).parent.parent
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-c", str(tmp_path / "pytest.ini"), "-p", "stand_in", "-p",
                          "tests.conftest", "-n", "2", "--dist", "each", str(tmp_path / "test_both.py")], capture_output=True,
                         text=True, timeout=120, cwd=tmp_path, env={k: v for k, v in os.environ.items() if "PYTEST" not in k}
                         | {"PYTHONPATH": os.pathsep.join([str(tmp_path), str(root)]), "TMPDIR": str(tmp_path)})
    assert "4 passed" in run.stdout, run.stdout + run.stderr
    assert sorted((tmp_path / "built").read_text().split()) == ["fresh", "standard"]
