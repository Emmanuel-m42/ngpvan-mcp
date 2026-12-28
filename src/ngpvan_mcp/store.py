"""The local database the puller fills, the server reads and a person curates.

SQLite, one file. VAN's export rows go in `contacts` with every column kept
(the ones this code doesn't know about land in `extra`, as JSON). Beside
them sit the two lists the whole design rests on:

- every account seen in the committee: `CanvassedBy` and `CreatedBy` in
  the export, plus the canvassers and creators on MiniVAN exports, with
  the names VAN gave in `van_users`;
- the program's roster: `people` (a person, with an office and a role) and
  `roster` (one row per account a person has looked at: ours and whose,
  not ours, or maybe).

`accounts` is where the roster starts: one row per VAN account an organizer
made through this system, with its VAN name, office, who made it and when.
Making one puts it on the roster from that day.

`voter_precincts` holds the precinct of each person attempted and nothing else
about them. `contacts` itself is never edited to change a count.

Nothing in this file decides that an account is ours. Only an explicit
person action writes the roster or the program's rule (`rules`): making an
account, an import the person runs, or a decision in the review page or the
decision tool, each one logged in `decisions` with who, when, why and what
it changed. The log is only added to: an undo is a new entry.

The server opens the file read only unless the decision tool is on.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS contacts (
    contact_id INTEGER PRIMARY KEY,         -- ContactsContactID
    van_id INTEGER,
    result_id INTEGER,
    canvassed_by INTEGER,
    committee_id INTEGER,
    created_by INTEGER,
    date_created TEXT,                      -- ISO, committee local time as VAN gives it
    date_canvassed TEXT,
    canvass_date TEXT,                      -- YYYY-MM-DD of date_canvassed: the knock date
    created_date TEXT,                      -- YYYY-MM-DD of date_created: the sync or entry date
    input_type_id INTEGER,
    contact_type_id INTEGER,
    change_type_id INTEGER,
    deleted INTEGER NOT NULL DEFAULT 0,
    team_id INTEGER,
    script_id INTEGER,
    minivan_campaign_id INTEGER,
    extra TEXT,                             -- columns this code doesn't map, as JSON
    pull_id INTEGER,
    pulled_at TEXT
);
CREATE INDEX IF NOT EXISTS contacts_date ON contacts (canvass_date);
CREATE INDEX IF NOT EXISTS contacts_by ON contacts (canvassed_by);

CREATE TABLE IF NOT EXISTS lookups (
    kind TEXT NOT NULL, id INTEGER NOT NULL, name TEXT, PRIMARY KEY (kind, id)
);

CREATE TABLE IF NOT EXISTS pulls (
    pull_id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource TEXT NOT NULL,
    job_id INTEGER,
    window_from TEXT NOT NULL,
    window_to TEXT NOT NULL,
    status TEXT NOT NULL,                   -- running, ok, failed
    rows INTEGER DEFAULT 0,
    deletions INTEGER DEFAULT 0,
    files INTEGER DEFAULT 0,
    files_expire TEXT,
    columns TEXT,                           -- the header VAN sent, as JSON
    started_at TEXT NOT NULL,
    finished_at TEXT,
    message TEXT
);

CREATE TABLE IF NOT EXISTS minivan_exports (
    export_id INTEGER PRIMARY KEY, name TEXT, date_created TEXT, created_by INTEGER
);
CREATE TABLE IF NOT EXISTS minivan_canvassers (
    export_id INTEGER NOT NULL, van_user_id INTEGER NOT NULL, first_name TEXT, last_name TEXT,
    PRIMARY KEY (export_id, van_user_id)
);

CREATE TABLE IF NOT EXISTS voter_precincts ( -- which precinct each person attempted lives in, and nothing else
    van_id INTEGER PRIMARY KEY, precinct TEXT, fetched_at TEXT   -- precinct NULL: VAN has none for them
);

CREATE TABLE IF NOT EXISTS van_users (       -- the name VAN shows for an account, as last seen
    van_user_id INTEGER PRIMARY KEY, first_name TEXT, last_name TEXT, seen_on TEXT
);

CREATE TABLE IF NOT EXISTS people (
    person_id INTEGER PRIMARY KEY AUTOINCREMENT,
    program TEXT NOT NULL,
    first_name TEXT,
    last_name TEXT,
    office TEXT,
    role TEXT NOT NULL DEFAULT 'canvasser', -- canvasser or organizer
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS accounts (        -- the record of accounts made on the offices' pages (accounts.py)
    program TEXT NOT NULL,
    van_user_id INTEGER NOT NULL,
    person_id INTEGER NOT NULL,
    van_name TEXT NOT NULL,                 -- as VAN shows it, prefix and all
    office TEXT NOT NULL,
    made_by TEXT NOT NULL,
    made_on TEXT NOT NULL,                  -- YYYY-MM-DD: its doors count from this day
    PRIMARY KEY (program, van_user_id)
);

CREATE TABLE IF NOT EXISTS roster (
    program TEXT NOT NULL,
    van_user_id INTEGER NOT NULL,
    status TEXT NOT NULL,                   -- ours, not_ours, maybe
    person_id INTEGER,                      -- for ours: whose account it is
    effective_from TEXT,                    -- for ours: first and last day it counts (NULL: open)
    effective_to TEXT,
    note TEXT,
    updated_at TEXT,
    PRIMARY KEY (program, van_user_id)
);

CREATE TABLE IF NOT EXISTS exclusions (
    exclusion_id INTEGER PRIMARY KEY AUTOINCREMENT,
    program TEXT NOT NULL,
    kind TEXT NOT NULL,                     -- training_day, shared_list
    office TEXT, date TEXT, date_to TEXT, floor INTEGER,
    van_ids TEXT,                           -- shared_list: the list's people, as JSON
    reason TEXT
);

CREATE TABLE IF NOT EXISTS goals (
    program TEXT NOT NULL, office TEXT NOT NULL, date TEXT NOT NULL, doors INTEGER NOT NULL,
    PRIMARY KEY (program, office, date)
);

CREATE TABLE IF NOT EXISTS rules (           -- a program's roster rule, saved by a person (see rules.py)
    program TEXT PRIMARY KEY,
    committee_id INTEGER NOT NULL,
    rule TEXT NOT NULL,                     -- JSON: {"prefix": "NSF_"}
    new_accounts TEXT NOT NULL DEFAULT 'count',  -- count: new matches count, flagged; hold: wait for a person
    saved_at TEXT,
    saved_by TEXT,
    data_through TEXT                       -- the last knock date in the data when saved: later accounts are new
);

CREATE TABLE IF NOT EXISTS decisions (
    decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    decided_at TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    action TEXT NOT NULL,
    program TEXT NOT NULL,
    accounts TEXT,                          -- the VAN user IDs it touched, as JSON
    changes TEXT NOT NULL,                  -- [{table, key, before, after}], for undo
    reason TEXT NOT NULL,
    via TEXT,                               -- mcp, review_page, import
    undone_by INTEGER,
    detail TEXT                             -- JSON {words, before, after}: what it did, in plain words
);
"""

ROLES = ("canvasser", "organizer")
STATUSES = ("ours", "not_ours", "maybe")


def now_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, path: str | Path, *, read_only: bool = False) -> None:
        self.path = Path(path).expanduser()
        self.read_only = read_only
        # The page answers on several threads over one connection. Without this, one thread's read could land inside
        # another's half done decision, or end its transaction.
        self.lock = threading.RLock()
        self._in_tx = False
        if read_only:
            if not self.path.exists():
                raise FileNotFoundError(f"no database at {self.path}; run ngpvan-mcp-pull first")
            self.db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.path, check_same_thread=False)
            self.db.executescript(SCHEMA)
            if "detail" not in {r[1] for r in self.db.execute("PRAGMA table_info(decisions)")}:
                self.db.execute("ALTER TABLE decisions ADD COLUMN detail TEXT")   # a database made before it
        self.db.row_factory = sqlite3.Row
        self.clock: Callable[[], str] | None = None
        try:
            # The demo database carries its own today.
            row = self.db.execute("SELECT name FROM lookups WHERE kind = 'demo_today'").fetchone()
        except sqlite3.OperationalError:
            row = None
        self.demo_today: str | None = row[0] if row else None

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """All of it is saved, or none. One opened inside another is part of it, so several loads can be one."""
        with self.lock:
            if self._in_tx:
                yield self.db
                return
            self._in_tx = True
            try:
                with self.db:
                    yield self.db
            finally:
                self._in_tx = False

    def now(self) -> str:
        """The time a decision is logged with: the real one, or the demo's own day."""
        if self.clock:
            return self.clock()
        if self.demo_today:
            n = self.one("SELECT count(*) AS n FROM decisions")
            return f"{self.demo_today}T{15 + (n['n'] // 60) % 9:02d}:{n['n'] % 60:02d}:00Z"
        return now_utc()

    def today(self) -> str:
        return self.now()[:10]

    def rows(self, sql: str, *params: Any) -> list[dict[str, Any]]:
        return [dict(r) for r in self.tuples(sql, *params)]

    def tuples(self, sql: str, *params: Any) -> list[sqlite3.Row]:
        with self.lock:
            return self.db.execute(sql, params).fetchall()

    def one(self, sql: str, *params: Any) -> dict[str, Any] | None:
        with self.lock:
            r = self.db.execute(sql, params).fetchone()
        return dict(r) if r else None

    # -- what the puller writes ------------------------------------------

    def upsert_contacts(self, rows: Iterable[dict[str, Any]], pull_id: int, pulled_at: str) -> int:
        """Insert or replace by ContactsContactID. VAN exports the current version of each record,
        so the newest pull always wins."""
        n = 0
        with self.tx() as db:
            for r in rows:
                db.execute(
                    """INSERT OR REPLACE INTO contacts (contact_id, van_id, result_id, canvassed_by, committee_id,
                       created_by, date_created, date_canvassed, canvass_date, created_date, input_type_id,
                       contact_type_id, change_type_id, deleted, team_id, script_id, minivan_campaign_id, extra,
                       pull_id, pulled_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (r["contact_id"], r.get("van_id"), r.get("result_id"), r.get("canvassed_by"),
                     r.get("committee_id"), r.get("created_by"), r.get("date_created"), r.get("date_canvassed"),
                     (r.get("date_canvassed") or "")[:10] or None, (r.get("date_created") or "")[:10] or None,
                     r.get("input_type_id"), r.get("contact_type_id"), r.get("change_type_id"),
                     1 if r.get("deleted") else 0, r.get("team_id"), r.get("script_id"),
                     r.get("minivan_campaign_id"), json.dumps(r.get("extra") or {}, sort_keys=True), pull_id,
                     pulled_at),
                )
                n += 1
        return n

    def set_lookups(self, kind: str, items: Iterable[tuple[int, str]]) -> None:
        with self.tx() as db:
            db.execute("DELETE FROM lookups WHERE kind = ?", (kind,))
            db.executemany("INSERT INTO lookups (kind, id, name) VALUES (?,?,?)",
                           [(kind, int(i), name) for i, name in items])

    def lookup(self, kind: str) -> dict[int, str]:
        return {r["id"]: r["name"] for r in self.rows("SELECT id, name FROM lookups WHERE kind = ?", kind)}

    def precincts_wanted(self, limit: int | None) -> list[int]:
        """People attempted whose precinct isn't known yet: those knocked by accounts on a roster first, the most
        recent first."""
        rows = self.rows(
            "SELECT c.van_id AS v FROM contacts c LEFT JOIN voter_precincts p ON p.van_id = c.van_id "
            "LEFT JOIN (SELECT DISTINCT van_user_id AS u FROM roster WHERE status = 'ours') r ON r.u = c.canvassed_by "
            "WHERE p.van_id IS NULL AND c.van_id IS NOT NULL AND c.deleted = 0 GROUP BY c.van_id "
            "ORDER BY max(r.u IS NOT NULL) DESC, max(c.canvass_date) DESC, c.van_id LIMIT ?", -1 if limit is None else limit)
        return [r["v"] for r in rows]

    def set_precincts(self, items: Iterable[tuple[int, str | None]], at: str) -> None:
        with self.tx() as db:
            db.executemany("INSERT OR REPLACE INTO voter_precincts (van_id, precinct, fetched_at) VALUES (?,?,?)",
                           [(v, p, at) for v, p in items])

    def precincts(self) -> dict[int, str | None]:
        """The precinct of each person looked up so far: None when VAN has none for them. Somebody not looked up yet isn't
        in it, which is a different thing: a later pull may still find their precinct."""
        try:
            return {r[0]: r[1] for r in self.tuples("SELECT van_id, precinct FROM voter_precincts")}
        except sqlite3.OperationalError:       # an older database opened read only
            return {}

    def start_pull(self, resource: str, window_from: str, window_to: str, at: str | None = None) -> int:
        with self.tx() as db:
            cur = db.execute("INSERT INTO pulls (resource, window_from, window_to, status, started_at) "
                             "VALUES (?,?,?,?,?)", (resource, window_from, window_to, "running", at or now_utc()))
            return int(cur.lastrowid or 0)

    def finish_pull(self, pull_id: int, *, status: str, job_id: int | None = None, rows: int = 0,
                    deletions: int = 0, files: int = 0, files_expire: str | None = None,
                    columns: list[str] | None = None, message: str | None = None, at: str | None = None) -> None:
        with self.tx() as db:
            db.execute("UPDATE pulls SET status=?, job_id=?, rows=?, deletions=?, files=?, files_expire=?, "
                       "columns=?, finished_at=?, message=? WHERE pull_id=?",
                       (status, job_id, rows, deletions, files, files_expire,
                        json.dumps(columns) if columns is not None else None, at or now_utc(), message, pull_id))

    def cursor(self, resource: str) -> str | None:
        """The end of the last good pull's window: where the next one starts (less an overlap)."""
        r = self.one("SELECT max(window_to) AS t FROM pulls WHERE resource = ? AND status = 'ok'", resource)
        return r["t"] if r else None

    def upsert_minivan_export(self, export: dict[str, Any]) -> None:
        with self.tx() as db:
            db.execute("INSERT OR REPLACE INTO minivan_exports (export_id, name, date_created, created_by) "
                       "VALUES (?,?,?,?)", (export["export_id"], export.get("name"), export.get("date_created"),
                                            export.get("created_by")))
            db.execute("DELETE FROM minivan_canvassers WHERE export_id = ?", (export["export_id"],))
            canvassers = export.get("canvassers", [])
            db.executemany("INSERT INTO minivan_canvassers (export_id, van_user_id, first_name, last_name) "
                           "VALUES (?,?,?,?)", [(export["export_id"], c["van_user_id"], c.get("first_name"),
                                                 c.get("last_name")) for c in canvassers])
            names = [(c["van_user_id"], c.get("first_name"), c.get("last_name")) for c in canvassers]
            if export.get("created_by") is not None:
                names.append((export["created_by"], export.get("created_by_first"), export.get("created_by_last")))
            for uid, first, last in names:
                if first or last:
                    db.execute("INSERT OR REPLACE INTO van_users (van_user_id, first_name, last_name, seen_on) "
                               "VALUES (?,?,?,?)", (uid, first, last, (export.get("date_created") or "")[:10]))

    # -- the program's own records ----------------------------------------

    def add_exclusion(self, e: dict[str, Any]) -> None:
        with self.tx() as db:
            db.execute("INSERT INTO exclusions (program, kind, office, date, date_to, floor, van_ids, reason) "
                       "VALUES (?,?,?,?,?,?,?,?)",
                       (e["program"], e["kind"], e.get("office"), e.get("date"), e.get("date_to"), e.get("floor"),
                        json.dumps(e["van_ids"]) if e.get("van_ids") is not None else None, e.get("reason")))

    def add_goal(self, g: dict[str, Any]) -> None:
        with self.tx() as db:
            db.execute("INSERT OR REPLACE INTO goals (program, office, date, doors) VALUES (?,?,?,?)",
                       (g["program"], g["office"], g["date"], int(g["doors"])))

    def people(self, program: str, active_only: bool = True) -> list[dict[str, Any]]:
        """The program's roster people. A role an older version saved that isn't one now reads as canvasser."""
        sql = "SELECT * FROM people WHERE program = ?" + (" AND active = 1" if active_only else "")
        return [p if p["role"] in ROLES else p | {"role": "canvasser"} for p in self.rows(sql + " ORDER BY person_id", program)]

    def roster(self, program: str | None = None) -> list[dict[str, Any]]:
        if program:
            return self.rows("SELECT * FROM roster WHERE program = ? ORDER BY van_user_id", program)
        return self.rows("SELECT * FROM roster ORDER BY program, van_user_id")

    def accounts(self, program: str) -> list[dict[str, Any]]:
        """The program's account record: every account its organizers made."""
        try:
            return self.rows("SELECT * FROM accounts WHERE program = ? ORDER BY made_on, van_user_id", program)
        except sqlite3.OperationalError:       # an older database opened read only
            return []

    def import_roster(self, rows: list[dict[str, Any]], reviewer: str, reason: str) -> int:
        """Load a roster file a person chose to import: one row per account (or per person with no account
        yet). Rows that share a `person` key become one person with several accounts. Logged as one
        decision for each program in the file, all saved or none, so each program can undo its own."""
        at = self.now()
        with self.tx() as db:
            for program in dict.fromkeys(r["program"] for r in rows):
                changes: list[dict[str, Any]] = []
                touched: list[int] = []
                made: dict[tuple[str, str], int] = {}
                for r in (r for r in rows if r["program"] == program):
                    role = r.get("role") or "canvasser"
                    if role not in ROLES:
                        raise ValueError(f"roster role must be one of {', '.join(ROLES)}")
                    key = (r["program"], str(r.get("person") or f"{r.get('first_name')} {r.get('last_name')}"))
                    if key not in made:
                        cur = db.execute("INSERT INTO people (program, first_name, last_name, office, role, created_at) "
                                         "VALUES (?,?,?,?,?,?)", (r["program"], r.get("first_name"), r.get("last_name"),
                                                                  r.get("office"), role, at))
                        made[key] = int(cur.lastrowid or 0)
                        after = dict(db.execute("SELECT * FROM people WHERE person_id = ?", (made[key],)).fetchone())
                        changes.append({"table": "people", "key": made[key], "before": None, "after": after})
                    uid = r.get("van_user_id")
                    if uid in (None, ""):
                        continue
                    uid = int(uid)
                    before = db.execute("SELECT * FROM roster WHERE program = ? AND van_user_id = ?",
                                        (r["program"], uid)).fetchone()
                    db.execute("INSERT OR REPLACE INTO roster (program, van_user_id, status, person_id, effective_from, "
                               "effective_to, note, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                               (r["program"], uid, "ours", made[key], r.get("effective_from"), r.get("effective_to"),
                                "imported", at))
                    after = dict(db.execute("SELECT * FROM roster WHERE program = ? AND van_user_id = ?",
                                            (r["program"], uid)).fetchone())
                    changes.append({"table": "roster", "key": [r["program"], uid],
                                    "before": dict(before) if before else None, "after": after})
                    touched.append(uid)
                db.execute("INSERT INTO decisions (decided_at, reviewer, action, program, accounts, changes, reason, via, "
                           "detail) VALUES (?,?,?,?,?,?,?,?,?)",
                           (at, reviewer, "import", program, json.dumps(touched), json.dumps(changes), reason, "import",
                            json.dumps({"words": [f"Imported a list of {len(touched)} accounts for {len(made)} people."]})))
        return len(rows)

    def load_program_side(self, side: dict[str, Any], reviewer: str = "demo organizer") -> None:
        for program in dict.fromkeys(r["program"] for r in side.get("roster", [])):
            self.import_roster([r for r in side["roster"] if r["program"] == program], reviewer,
                               "imported the account list from the program's account system")
        for e in side.get("exclusions", []):
            self.add_exclusion(e)
        for g in side.get("goals", []):
            self.add_goal(g)
