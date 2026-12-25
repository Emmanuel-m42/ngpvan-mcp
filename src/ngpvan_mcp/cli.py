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
import sys

import anyio

from .audit import AuditLog
from .client import VanClient
from .config import Config, ConfigError
from .demo.build import STATES
from .names import plural
from .ratelimit import TokenBucket
from .secrets import MissingKeyError, load_api_key
from .server import build_server
from .store import Store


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


def open_store(config: Config, demo: bool, state: str = "initial") -> tuple[Store, list]:
    if demo:
        from .demo.build import clean_up_when_stopped, demo_programs, demo_store_path

        clean_up_when_stopped()
        path = demo_store_path(state)
        writable = config.write_enabled("record_roster_decision")
        return Store(path, read_only=not writable), demo_programs()
    # Read only unless the decision tool is on: the puller is the only other writer.
    return Store(config.store_path, read_only=not config.write_enabled("record_roster_decision")), list(config.programs)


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
        if not programs:
            raise ConfigError("no [[programs]] in the config; add at least one")
        # "stderr" sends audit lines to the platform's log collector (Cloud Run,
        # systemd). stdout is never used: on stdio it carries the protocol.
        audit = AuditLog(stream=sys.stderr) if config.audit_log == "stderr" else AuditLog(config.audit_log)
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


def import_rows(store: Store, kind: str, rows: list[dict[str, str | None]], reviewer: str = "import") -> int:
    """Load a file of the program's own records. A roster import is a person's explicit choice and is
    logged as one decision that can be undone; nothing else writes the roster without a person."""
    if kind == "roster":
        return store.import_roster(rows, reviewer, f"imported {len(rows)} roster rows from a file")
    for r in rows:
        if kind == "exclusions":
            store.add_exclusion({**r, "floor": int(r["floor"]) if r.get("floor") else None,
                                 "van_ids": json.loads(r["van_ids"]) if r.get("van_ids") else None})
        else:
            store.add_goal(r)
    return len(rows)


def _import_accounts(store: Store, programs: list, rows: list[dict[str, str | None]]) -> int:
    """Load the account record. A `program` column says whose each row is; one program needs none."""
    from .accounts import AccountRecordError, load

    names = {p.name: p for p in programs}
    by: dict[str, list] = {}
    for r in rows:
        name = r.get("program") or (programs[0].name if len(programs) == 1 else "")
        if name not in names:
            print(f"ngpvan-mcp-pull: the program column must be one of {', '.join(names)}", file=sys.stderr)
            return 2
        by.setdefault(name, []).append(r)
    try:
        for name, mine in by.items():
            got = load(store, names[name], mine)
            print(f"{name}: {plural(got['added'], 'account')} added, {got['already_loaded']} already loaded")
            for x in got["left_alone"]:
                print(f"  left alone: {x['van_name']} ({x['van_user_id']}), {x['why']}")
    except AccountRecordError as exc:
        print(f"ngpvan-mcp-pull: {exc}", file=sys.stderr)
        return 2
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
        store = Store(config.store_path)
    except ConfigError as exc:
        print(f"ngpvan-mcp-pull: {exc}", file=sys.stderr)
        return 2
    if args.cmd == "import":
        if args.kind == "accounts":
            return _import_accounts(store, config.programs, _read_csv(args.path))
        n = import_rows(store, args.kind, _read_csv(args.path), args.reviewer)
        print(f"loaded {n} {args.kind} rows")
        return 0
    if args.cmd == "status":
        print(json.dumps(store.rows("SELECT pull_id, window_from, window_to, status, rows, deletions, message "
                                    "FROM pulls ORDER BY pull_id DESC LIMIT 10"), indent=1))
        return 0
    from .export import Puller, PullError

    try:
        van = make_client(config)
    except MissingKeyError as exc:
        print(f"ngpvan-mcp-pull: {exc}", file=sys.stderr)
        return 2
    try:
        result = anyio.run(Puller(van, store, config.pull).run)
    except PullError as exc:
        print(f"ngpvan-mcp-pull: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result.__dict__, indent=1))
    return 0


def review_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ngpvan-mcp-review", description="A small local web page for reviewing "
                                     "the roster: every account in the committee, its facts, and decisions.")
    parser.add_argument("--config", help="TOML settings file")
    parser.add_argument("--demo", action="store_true", help="a fresh copy of the fake Riverbend database")
    parser.add_argument("--demo-state", choices=list(STATES), default="initial",
                        help="demo only: standard (the account record loaded), prefix (set up by the program prefix), fresh "
                        "(nothing picked for Northstar), rule (a saved rule only), initial, curated")
    parser.add_argument("--writes", action="store_true", help="demo only: allow decisions on the demo copy")
    parser.add_argument("--reviewer", default=os.environ.get("USER", "reviewer"), help="the name decisions are "
                        "logged under")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    from .review import serve

    try:
        config = Config.load(args.config)
        if args.writes and not args.demo:
            raise ConfigError("--writes is for the demo copy; for a real database set [writes] "
                              "record_roster_decision = true in the config")
        writable = config.write_enabled("record_roster_decision") or (args.demo and args.writes)
        if args.demo:
            from .demo.build import clean_up_when_stopped, demo_programs, demo_store_path

            clean_up_when_stopped()
            store, programs = Store(demo_store_path(args.demo_state), read_only=not writable), demo_programs()
        else:
            store, programs = Store(config.store_path, read_only=not writable), list(config.programs)
        if not programs:
            raise ConfigError("no [[programs]] in the config; add at least one")
        audit = AuditLog(config.audit_log)
    except (ConfigError, FileNotFoundError) as exc:
        print(f"ngpvan-mcp-review: {exc}", file=sys.stderr)
        return 2
    serve(store, programs, config, audit, host=args.host, port=args.port, reviewer=args.reviewer, writable=writable)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
