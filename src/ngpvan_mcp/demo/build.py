"""Build the demo database the way a real deployment would: the real puller against the fake VAN.

The program side (the roster each program imported, exclusions, goals) is
loaded first, as an operator would from their own files. Then three
scheduled pulls run on the fake clock. Kofi's late sync lands in the
second, and the rollback of Omar's Oct 12 commit happens before the third,
which is what retracts it.

States:

- `standard`: the demo's start. Northstar's account record is loaded
  (riverbend.MADE), so the roster is already there; Dana and Jamie are the
  two that aren't on it. Lakeline works by its prefix.
- `initial`: only the imported rosters. People who joined
  after it wait for a person.
- `curated`: after a first review pass (riverbend.CURATED), applied through
  the same decision code the review page and the decision tool use.
- `fresh`: no roster imported. Lakeline has saved a name rule; Northstar
  has nothing yet, so its review starts at the rule builder.
- `rule`: `fresh`, then Northstar saves riverbend.NS_RULE as of Oct 9, so
  the accounts that started after that show as new.
- `prefix`: `fresh`, then Northstar's roster set up by the prefix, every
  account it picks on the roster.
"""

from __future__ import annotations

import atexit
import functools
import os
import shutil
import signal
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from functools import cache
from pathlib import Path

import anyio
import httpx

from .. import accounts
from ..client import VanClient
from ..export import Puller, PullSettings
from ..facts import plan_setup
from ..programs import Program, load_programs
from ..ratelimit import TokenBucket
from ..roster import apply_decision, plan_decision, plan_rule
from ..secrets import ApiKey
from ..store import Store
from . import riverbend
from .fake_van import DEMO_API_KEY, DEMO_APP_NAME, FakeVan

STATES = ("standard", "prefix", "initial", "curated", "fresh", "rule")


# Every folder this process made and hasn't removed yet, by the process that made it. A demo database is several
# megabytes, so each one goes as soon as it's done with, and the rest when the process ends.
_DB = "riverbend.sqlite"
_made: dict[Path, int] = {}


def _folder(prefix: str) -> Path:
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    _made[folder] = os.getpid()
    return folder


def folders() -> set[Path]:
    """The folders this process made that are still there."""
    return {f for f, pid in _made.items() if pid == os.getpid()}


def drop(path: Path) -> None:
    """Remove one demo database by the path `demo_store_path` gave: SQLite's own files by name, then the empty
    folder. Only a folder this process made; anything else is left alone."""
    folder = path.parent if path.name == _DB else path
    if _made.get(folder) != os.getpid():
        return
    for end in ("", "-wal", "-shm", "-journal"):
        folder.joinpath(_DB + end).unlink(missing_ok=True)
    try:
        folder.rmdir()
    except FileNotFoundError:
        pass
    except OSError:              # something else is in it, so it isn't ours to remove
        return
    _made.pop(folder, None)


def clean_up() -> None:
    """Remove every folder this process made."""
    for folder in folders():
        drop(folder)


atexit.register(clean_up)


def clean_up_when_stopped() -> None:
    """A stop signal ends Python without its exit steps, so the commands that serve a demo clean up first, then let
    the signal end the process as it would have."""
    def stop(number: int, _: object) -> None:
        clean_up()
        signal.signal(number, signal.SIG_DFL)
        os.kill(os.getpid(), number)

    for number in (signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(number) is signal.SIG_DFL:
            signal.signal(number, stop)


async def _nosleep(_: float) -> None:
    return None


async def build_demo_store(path: str | Path, fake: FakeVan | None = None, *, roster: bool = True) -> Store:
    store = Store(path)
    side = riverbend.program_side()
    if not roster:
        side["roster"] = []
    store.load_program_side(side)
    fake = fake or FakeVan()
    van = VanClient(app_name=DEMO_APP_NAME, api_key=ApiKey(DEMO_API_KEY), transport=fake.transport(),
                    bucket=TokenBucket(1000, 1000, sleep=_nosleep), sleep=_nosleep)
    download = httpx.AsyncClient(transport=fake.file_transport())
    puller = Puller(van, store, PullSettings(poll_seconds=0, precincts=True, precincts_per_pull=None), programs=demo_programs(),
                    download=download, sleep=_nosleep, clock=fake.clock)
    for when in riverbend.PULL_TIMES:
        fake.now = when
        await puller.run()
    await download.aclose()
    await van.aclose()
    return store


def apply_curated(store: Store, programs: list[Program]) -> None:
    """The first review pass, decided one account at a time as a person would in the review page."""
    ns = next(p for p in programs if p.name == riverbend.NS)
    for action, uid, target in riverbend.CURATED:
        if action == "merge":
            plan = plan_decision(store, ns, "merge", [uid], into_van_user_id=target)
        elif action == "ours":
            plan = plan_decision(store, ns, "ours", [uid], office=target)
        else:
            plan = plan_decision(store, ns, action, [uid])
        apply_decision(store, plan, "first review pass (demo)", "Gil M.", via="review_page")


def apply_made(store: Store, programs: list[Program]) -> None:
    """Northstar's account record, read once, as a real deployment loads its own."""
    store.clock = lambda: f"{riverbend.TODAY.isoformat()}T11:00:00Z"
    try:
        accounts.load(store, next(p for p in programs if p.name == riverbend.NS), riverbend.MADE)
    finally:
        store.clock = None


def apply_rule(store: Store, programs: list[Program], name: str, rule: dict, data_through: str | None = None,
               new_accounts: str = "count") -> None:
    p = next(x for x in programs if x.name == name)
    plan = plan_rule(store, p, rule, new_accounts, data_through=data_through)
    apply_decision(store, plan, "the program's naming and list practice (demo)", "Rae H." if name == riverbend.LL
                   else "Gil M.", via="review_page")


def demo_programs() -> list[Program]:
    return load_programs(riverbend.programs())


def with_tracker(programs: list[Program], adds: dict[str, list[str]] | None) -> list[Program]:
    """The programs with more precincts on some offices' lists, as after the tracker is updated."""
    return [replace(p, precincts={o: (*ps, *(adds or {}).get(o, [])) for o, ps in p.precincts.items()}) for p in programs]


@cache
def _template(state: str) -> Path:
    path = _folder(f"ngpvan-mcp-demo-{state}-template-") / _DB
    if state == "curated":
        shutil.copyfile(_template("initial"), path)
        store = Store(path)
        apply_curated(store, demo_programs())
        store.close()
        return path
    if state == "standard":
        shutil.copyfile(_template("fresh"), path)
        store = Store(path)
        apply_made(store, demo_programs())
        store.close()
        return path
    if state == "prefix":
        shutil.copyfile(_template("fresh"), path)
        store = Store(path)
        programs = demo_programs()
        ns = next(p for p in programs if p.name == riverbend.NS)
        apply_decision(store, plan_setup(store, ns, programs, riverbend.NS_RULE),
                       "the program prefix (demo)", "Gil M.", via="review_page")
        store.close()
        return path
    if state == "rule":
        shutil.copyfile(_template("fresh"), path)
        store = Store(path)
        apply_rule(store, demo_programs(), riverbend.NS, riverbend.NS_RULE, riverbend.NS_RULE_DATA_THROUGH)
        store.close()
        return path
    if state in ("initial", "fresh"):
        shutil.copyfile(_template("pulled"), path)
        store = Store(path)
        if state == "fresh":
            apply_rule(store, demo_programs(), riverbend.LL, riverbend.LL_RULE)
        else:
            store.load_program_side({"roster": riverbend.program_side()["roster"]})
        store.close()
        return path
    errors: list[BaseException] = []

    def work() -> None:              # the pull itself, once per process: every state starts from it
        try:
            store = anyio.run(functools.partial(build_demo_store, path, roster=False))
            store.set_lookups("demo_today", [(1, riverbend.TODAY.isoformat())])
            store.close()
        except BaseException as exc:  # handed back to the caller's thread
            errors.append(exc)

    # Its own thread, so this works from inside a running event loop too.
    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    if errors:
        raise errors[0]
    return path


def demo_store_path(state: str = "initial") -> Path:
    """A fresh copy of the demo database in a temporary folder (never real state). Removed when the process ends, or
    sooner with `drop`."""
    if state not in STATES:
        raise ValueError(f"demo state must be one of {', '.join(STATES)}")
    path = _folder("ngpvan-mcp-demo-") / _DB
    shutil.copyfile(_template(state), path)
    return path


@contextmanager
def demo_store(state: str = "initial") -> Iterator[Store]:
    """A read only copy for one job, gone when the job is done."""
    path = demo_store_path(state)
    store = Store(path, read_only=True)
    try:
        yield store
    finally:
        store.close()
        drop(path)
