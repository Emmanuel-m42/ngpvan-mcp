from __future__ import annotations

import fcntl
import functools
import gc
import json
import os
import shutil
import signal
import socketserver
import tempfile
from pathlib import Path
from typing import Any

import httpx
import pytest

from ngpvan_mcp.audit import AuditLog
from ngpvan_mcp.client import VanClient
from ngpvan_mcp.config import Config
from ngpvan_mcp.demo import build
from ngpvan_mcp.demo.build import demo_programs, demo_store_path
from ngpvan_mcp.demo.fake_van import DEMO_API_KEY, DEMO_APP_NAME, FakeVan
from ngpvan_mcp.ratelimit import TokenBucket
from ngpvan_mcp.secrets import ApiKey
from ngpvan_mcp.server import build_server
from ngpvan_mcp.store import Store
from ngpvan_mcp.tools import Toolbox


RUN = pytest.StashKey[Path]()
HELD = pytest.StashKey[Any]()
MEMORY = Path("/dev/shm")            # Linux's folder in memory
ROOM = 2 * 1024**3


def _run_folder(config) -> Path:
    """In memory when there's room, since SQLite waits for the disk at every save. A worker (pytest-xdist) gets a folder
    inside the run's own, through the TMPDIR it inherits. A TMPDIR you set yourself is kept to."""
    where = None
    if not hasattr(config, "workerinput") and "TMPDIR" not in os.environ and os.access(MEMORY, os.W_OK) \
            and shutil.disk_usage(MEMORY).free > ROOM:
        where = MEMORY
    return Path(tempfile.mkdtemp(prefix="ngpvan-mcp-tests-", dir=where))


def _hold(folder: Path):
    """Marks a run's folder as in use, for as long as this process lives: the lock goes with it, however it ends."""
    held = open(folder / "starting", "w")
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.rename(folder / "starting", folder / "alive")      # locked before it has the name other runs look for
    return held


def remove_dead_runs(where: Path) -> None:
    """A run that was killed outright couldn't remove its folder, and in memory that costs memory. Only folders whose own
    lock nobody holds."""
    for alive in where.glob("ngpvan-mcp-tests-*/alive"):
        try:
            with open(alive, "r+") as mark:
                fcntl.flock(mark, fcntl.LOCK_EX | fcntl.LOCK_NB)
                shutil.rmtree(alive.parent, ignore_errors=True)
        except OSError:              # in use, somebody else's, or gone already
            continue


def _share_templates(folder: Path) -> None:
    """Each demo state is built once in a run, by the first worker that needs it, with the real puller as ever. The others
    wait for it and copy it."""
    folder.mkdir(exist_ok=True)
    build_one = build._template

    @functools.cache
    def template(state: str) -> Path:
        done = folder / f"{state}.sqlite"
        with open(folder / f"{state}.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not done.exists():
                part = folder / f"{state}.part"
                shutil.copyfile(build_one(state), part)
                part.rename(done)                         # whole or not there
        return done

    build._template = template


def pytest_configure(config):
    """Everything a run puts on disk goes in one folder: pytest's own, the demo copies, and those of any server a test
    starts, which gets the same TMPDIR. It goes away when the run ends, however it ends."""
    folder = config.stash[RUN] = _run_folder(config)
    if folder.parent == MEMORY:
        config.stash[HELD] = _hold(folder)
        remove_dead_runs(MEMORY)
    os.environ["TMPDIR"] = tempfile.tempdir = str(folder)
    _share_templates((folder.parent if hasattr(config, "workerinput") else folder) / "templates")
    # A test's server looks every 0.01 s whether it should stop, not every 0.5 s, which each test with a page waited out.
    socketserver.BaseServer.serve_forever.__defaults__ = (0.01,)
    # A page can take more than httpx's 5 s on a busy machine. Only tests use the plain client: src has the async one.
    httpx.Client.__init__.__kwdefaults__["timeout"] = httpx.Timeout(120)

    # The demo is a few hundred thousand small objects: Python went over them all again and again, a tenth of the work.
    gc.set_threshold(50_000, 20, 100)

    def stop(*_: object) -> None:
        raise KeyboardInterrupt        # pytest then ends the run in order

    signal.signal(signal.SIGTERM, stop)


def pytest_unconfigure(config):
    folder = config.stash.get(RUN, None)
    if folder is not None:
        build.clean_up()
        shutil.rmtree(folder, ignore_errors=True)      # the exact folder made above, and nothing else


@pytest.fixture(autouse=True)
def drop_demo_copies():
    """A test's own demo copies go when it ends; the templates, and a copy a whole file shares, stay for the next."""
    before = build.folders()
    yield
    for folder in build.folders() - before:
        if "-template-" not in folder.name:
            build.drop(folder)


async def no_sleep(_: float) -> None:
    return None


def make_van(fake: FakeVan) -> VanClient:
    return VanClient(app_name=DEMO_APP_NAME, api_key=ApiKey(DEMO_API_KEY), transport=fake.transport(),
                     bucket=TokenBucket(1000, 1000, sleep=no_sleep), sleep=no_sleep)


def make_download(fake: FakeVan) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=fake.file_transport())


@pytest.fixture(autouse=True)
def no_model_key(monkeypatch):
    # The review page's chat calls a hosted model when it has a key; tests use the scripted stand in.
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)


@pytest.fixture
def programs():
    return demo_programs()


@pytest.fixture
def demo_db() -> Path:
    # A private copy per test, built by the real puller from the fake VAN, so no test changes another's data.
    return demo_store_path()


@pytest.fixture
def curated_db() -> Path:
    # After the first review pass (riverbend.CURATED), applied through the real decision code.
    return demo_store_path("curated")


@pytest.fixture
def store(demo_db) -> Store:
    s = Store(demo_db, read_only=True)
    yield s
    s.close()


@pytest.fixture
def config() -> Config:
    return Config(audit_log=None)


@pytest.fixture
def tb(store, programs, config) -> Toolbox:
    return Toolbox(store=store, programs=programs, config=config)


@pytest.fixture
def ctb(curated_db, programs, config) -> Toolbox:
    s = Store(curated_db, read_only=True)
    yield Toolbox(store=s, programs=programs, config=config)
    s.close()


@pytest.fixture
def audit_path(tmp_path: Path) -> Path:
    return tmp_path / "audit.jsonl"


@pytest.fixture
def server_factory(demo_db, programs, audit_path):
    opened: list[Store] = []

    def build(config: Config | None = None):
        cfg = config or Config(audit_log=None)
        s = Store(demo_db, read_only=not cfg.write_enabled("record_roster_decision"))
        opened.append(s)
        return build_server(cfg, s, programs, AuditLog(audit_path))

    yield build
    for s in opened:
        s.close()


def read_audit(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
