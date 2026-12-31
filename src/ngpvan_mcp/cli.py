"""Command line entry points.

    ngpvan-mcp --demo                         # stdio, fake Riverbend data, no key
    ngpvan-mcp --config ngpvan-mcp.toml       # stdio, answers from the database the puller fills
    ngpvan-mcp --transport http --port 8000   # streamable HTTP at /mcp

    ngpvan-mcp-pull --config ngpvan-mcp.toml                        # one scheduled pull
    ngpvan-mcp-pull --config ngpvan-mcp.toml import accounts a.csv  # the record of accounts organizers made
    ngpvan-mcp-pull --config ngpvan-mcp.toml import roster r.csv    # a roster a person chose to load
    ngpvan-mcp-pull --config ngpvan-mcp.toml status

    ngpvan-mcp-review --demo --writes          # the review page on a fresh demo copy
    ngpvan-mcp-review --config ngpvan-mcp.toml # the review page on the real database
"""

from __future__ import annotations

import argparse
import csv
import hmac
import json
import os
import re
import sqlite3
import sys
from collections.abc import Sequence
from datetime import date
from typing import Any

import anyio

from .audit import AuditLog
from .client import VanApiError, VanClient
from .config import Config, ConfigError
from .demo.build import STATES
from .names import plural, whole
from .programs import Program
from .ratelimit import TokenBucket
from .secrets import MissingKeyError, load_api_key
from .server import build_server
from .store import ROLES, Store


def make_client(config: Config) -> VanClient:
    bucket = TokenBucket(config.limits.requests_per_second, config.limits.burst)
    app_name = os.environ.get("VAN_APP_NAME", config.app_name)
    return VanClient(app_name=app_name, api_key=load_api_key(config.database_mode), base_url=config.base_url,
                     bucket=bucket, max_retries=config.limits.max_retries, timeout=config.limits.timeout_seconds)


class BearerAuth:
    """Plain ASGI middleware: every HTTP request needs `Authorization: Bearer <token>`."""

    def __init__(self, app, token: str) -> None:
        self.app = app
        self.token = token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            header = dict(scope.get("headers") or []).get(b"authorization", b"")
            supplied = header[7:] if header.lower().startswith(b"bearer ") else b""
            if not hmac.compare_digest(supplied, self.token):
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
                return
        await self.app(scope, receive, send)


def open_database(path: str, *, read_only: bool = False) -> Store:
    """The database, or a plain line when the file there can't be used as one."""
    try:
        return Store(path, read_only=read_only)
    except FileNotFoundError:
        raise
    except (sqlite3.Error, OSError) as exc:
        raise ConfigError(f"can't open the database {path} ({exc}); check the path under [store]") from None


def open_store(config: Config, demo: bool, state: str = "initial") -> tuple[Store, list]:
    if demo:
        from .demo.build import clean_up_when_stopped, demo_programs, demo_store_path

        clean_up_when_stopped()
        path = demo_store_path(state)
        writable = config.write_enabled("record_roster_decision")
        return Store(path, read_only=not writable), demo_programs()
    if not config.programs:
        raise ConfigError("no [[programs]] in the config; add at least one")
    # Read only unless the decision tool is on: the puller is the only other writer.
    return open_database(config.store_path, read_only=not config.write_enabled("record_roster_decision")), list(config.programs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ngpvan-mcp", description="MCP server for VAN canvass results, "
                                     "counted by the accounts made for the program. Read only by default.")
    parser.add_argument("--config", help="TOML settings file (see ngpvan-mcp.example.toml)")
    parser.add_argument("--demo", action="store_true", help="build a fresh database from the fake Riverbend VAN")
    parser.add_argument("--demo-state", choices=list(STATES), default="standard",
                        help="the demo roster before or after a first review pass")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    try:
        config = Config.load(args.config)
        store, programs = open_store(config, args.demo, args.demo_state)
        # "stderr" sends audit lines to the platform's log collector (Cloud Run,
        # systemd). stdout is never used: on stdio it carries the protocol.
        audit = _audit(config)
    except (ConfigError, FileNotFoundError) as exc:
        print(f"ngpvan-mcp: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"ngpvan-mcp: can't write the audit log ({exc}); not starting without one", file=sys.stderr)
        return 2
    server = build_server(config, store, programs, audit)

    if args.transport == "stdio":
        server.run("stdio")
        return 0

    token = os.environ.get("NGPVAN_MCP_HTTP_TOKEN")
    if not token:
        print("ngpvan-mcp: set NGPVAN_MCP_HTTP_TOKEN; the HTTP transport doesn't run without a bearer token",
              file=sys.stderr)
        return 2
    import uvicorn

    app = BearerAuth(server.streamable_http_app(host=args.host), token)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


IMPORT_KINDS = ("accounts", "roster", "exclusions", "goals")


def _read_csv(path: str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [{k: (v if v != "" else None) for k, v in row.items()} for row in csv.DictReader(fh)]


def _audit(config: Config) -> AuditLog:
    return AuditLog(stream=sys.stderr) if config.audit_log == "stderr" else AuditLog(config.audit_log)


def import_rows(store: Store, kind: str, rows: list[dict[str, str | None]], reviewer: str,
                programs: Sequence[Program]) -> int:
    """Load a file of the program's own records. A roster import is a person's explicit choice and is
    logged as one decision a program that can be undone. A name the config doesn't have would load rows that count
    nowhere, so it's a ValueError, before anything is loaded."""
    known = {p.name: p for p in programs}
    for i, r in enumerate(rows, 1):
        p = known.get(r.get("program") or "")
        if p is None:
            raise ValueError(f"row {i}: no program named {r.get('program') or ''!r}. This config has: {', '.join(known) or 'none'}")
        if r.get("office") and r["office"] not in p.offices:
            raise ValueError(f"row {i}: {r['office']!r} isn't an office of {p.name}: {', '.join(p.offices)}")
        if kind == "roster":
            _roster_row(i, r)
    if kind == "roster":
        store.import_roster(rows, reviewer, f"imported {len(rows)} roster rows from a file")
        return len(rows)
    read = [(_exclusion if kind == "exclusions" else _goal)(i, r) for i, r in enumerate(rows, 1)]
    with store.tx():        # all of the file, or none of it
        for r in read:
            (store.add_exclusion if kind == "exclusions" else store.add_goal)(r)
    return len(rows)


def _roster_row(i: int, r: dict[str, Any]) -> None:
    if r.get("van_user_id") and not re.fullmatch("[0-9]+", r["van_user_id"].strip()):
        raise ValueError(f"row {i}: van_user_id is a number, not {r['van_user_id']!r}")
    if r.get("role") and r["role"] not in ROLES:
        raise ValueError(f"row {i}: role is {' or '.join(ROLES)}, not {r['role']!r}")
    for column in ("effective_from", "effective_to"):
        if r.get(column):
            _date(i, r, column)


def _date(i: int, r: dict[str, Any], column: str) -> None:
    """Dates are compared as text, so one in another form would load and match no day."""
    try:
        if date.fromisoformat(r.get(column) or "").isoformat() == r[column]:
            return
    except ValueError:
        pass
    raise ValueError(f"row {i}: {column} is a date like 2026-10-14, not {r.get(column) or ''!r}")


def _whole(i: int, r: dict[str, Any], column: str) -> int:
    if (n := whole((r.get(column) or "").strip())) is None:
        raise ValueError(f"row {i}: {column} is a whole number, not {r.get(column) or ''!r}")
    return n


def _goal(i: int, r: dict[str, Any]) -> dict[str, Any]:
    if not r.get("office"):
        raise ValueError(f"row {i}: a goal needs an office")
    _date(i, r, "date")
    return {**r, "doors": _whole(i, r, "doors")}


def _exclusion(i: int, r: dict[str, Any]) -> dict[str, Any]:
    if r.get("kind") not in ("training_day", "shared_list"):
        raise ValueError(f"row {i}: kind is training_day or shared_list, not {r.get('kind') or ''!r}")
    for column in ("date", "date_to"):
        if r.get(column) or (column == "date" and r["kind"] == "training_day"):
            _date(i, r, column)
    try:
        people = json.loads(r.get("van_ids") or "null")
    except ValueError:
        people = ""
    if people is not None and not (isinstance(people, list) and all(type(x) is int for x in people)):
        raise ValueError(f"row {i}: van_ids is a list of numbers like [1, 2]")
    return {**r, "floor": _whole(i, r, "floor") if r.get("floor") else None, "van_ids": people}


def _import_accounts(store: Store, programs: list, rows: list[dict[str, str | None]]) -> int:
    """Load the account record, all of it or none, and say what came of it for each program."""
    from .accounts import load_file

    for name, got in load_file(store, programs, rows).items():
        print(f"{name}: {plural(got['added'], 'account')} added, {got['already_loaded']} already loaded")
        for x in got["left_alone"]:
            print(f"  left alone: {x['van_name']} ({x['van_user_id']}), {x['why']}")
    return 0


def pull_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ngpvan-mcp-pull", description="Run VAN's Changed Entity Export into the "
                                     "local database, or load the program's own records.")
    parser.add_argument("--config", required=True)
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("run", help="one pull (the default)")
    imp = sub.add_parser("import", help="load a CSV of the program's own records")
    imp.add_argument("kind", choices=IMPORT_KINDS)
    imp.add_argument("path")
    imp.add_argument("--reviewer", default=os.environ.get("USER", "import"), help="who is loading it (roster)")
    sub.add_parser("status", help="recent pulls and row counts")
    args = parser.parse_args(argv)
    try:
        config = Config.load(args.config)
        store = open_database(config.store_path)
    except ConfigError as exc:
        print(f"ngpvan-mcp-pull: {exc}", file=sys.stderr)
        return 2
    try:
        return _pull_command(args, config, store)
    finally:
        store.close()


def _pull_command(args: argparse.Namespace, config: Config, store: Store) -> int:
    if args.cmd == "import":
        try:
            rows = _read_csv(args.path)
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            print(f"ngpvan-mcp-pull: nothing loaded. can't read {args.path} as a CSV ({type(exc).__name__})", file=sys.stderr)
            return 2
        try:
            if args.kind == "accounts":
                return _import_accounts(store, config.programs, rows)
            n = import_rows(store, args.kind, rows, args.reviewer, config.programs)
        except (ValueError, sqlite3.Error) as exc:
            print(f"ngpvan-mcp-pull: nothing loaded. {exc}", file=sys.stderr)
            return 2
        print(f"loaded {n} {args.kind} rows")
        return 0
    if args.cmd == "status":
        # The knocks' pulls, then the survey answers' and codes', which say which they are.
        print(json.dumps(store.rows("SELECT pull_id, window_from, window_to, status, rows, deletions, message "
                                    "FROM pulls ORDER BY pull_id DESC LIMIT 10")
                         + store.rows("SELECT resource, pull_id, window_from, window_to, status, rows, deletions, message "
                                      "FROM answer_pulls ORDER BY pull_id DESC LIMIT 10"), indent=1))
        return 0
    from .export import Puller, PullError

    try:
        van = make_client(config)
    except MissingKeyError as exc:
        print(f"ngpvan-mcp-pull: {exc}", file=sys.stderr)
        return 2

    async def pull() -> Any:
        try:
            return await Puller(van, store, config.pull, programs=config.programs).run()
        finally:
            await van.aclose()

    try:
        result = anyio.run(pull)
    except (PullError, VanApiError) as exc:      # VAN can refuse the key before the export starts
        print(f"ngpvan-mcp-pull: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result.__dict__, indent=1))
    return 0


def review_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ngpvan-mcp-review", description="A small local web page for reviewing "
                                     "the roster: every account in the committee, its facts, and decisions.")
    parser.add_argument("--config", help="TOML settings file")
    parser.add_argument("--demo", action="store_true", help="a fresh copy of the fake Riverbend database")
    parser.add_argument("--demo-state", choices=list(STATES), default="standard",
                        help="demo only: standard (the account record loaded), prefix (set up by the program prefix), fresh "
                        "(nothing picked for Northstar), rule (a saved rule only), initial, curated")
    parser.add_argument("--writes", action="store_true", help="demo only: allow decisions on the demo copy")
    parser.add_argument("--reviewer", default=os.environ.get("USER", "reviewer"), help="the name decisions are "
                        "logged under")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--allow-host", action="append", default=[], metavar="NAME", help="a name the page answers to "
                        "besides localhost, such as the one a proxy serves it under; repeat for more")
    args = parser.parse_args(argv)
    from .review import serve

    try:
        config = Config.load(args.config)
        if bad := next((h for h in args.allow_host if not re.fullmatch(r"[\w.-]+", h)), None):
            raise ConfigError(f"--allow-host takes just the name, like maps.example.org, not {bad!r}")
        if args.writes and not args.demo:
            raise ConfigError("--writes is for the demo copy; for a real database set [writes] "
                              "record_roster_decision = true in the config")
        writable = args.writes if args.demo else config.write_enabled("record_roster_decision")
        if args.demo:
            from .demo.build import clean_up_when_stopped, demo_programs, demo_store_path

            clean_up_when_stopped()
            store, programs = Store(demo_store_path(args.demo_state), read_only=not writable), demo_programs()
        else:
            store, programs = open_database(config.store_path, read_only=not writable), list(config.programs)
        if not programs:
            raise ConfigError("no [[programs]] in the config; add at least one")
        audit = _audit(config)
    except (ConfigError, FileNotFoundError) as exc:
        print(f"ngpvan-mcp-review: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"ngpvan-mcp-review: can't write the audit log ({exc}); not starting without one", file=sys.stderr)
        return 2
    serve(store, programs, config, audit, host=args.host, port=args.port, reviewer=args.reviewer, writable=writable,
          allow_hosts=args.allow_host)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
