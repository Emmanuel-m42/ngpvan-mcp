"""The demo leaves nothing behind: each process removes the exact folders it made, however it ends."""

from __future__ import annotations

import os
import subprocess
import sys

from ngpvan_mcp.demo import build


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
