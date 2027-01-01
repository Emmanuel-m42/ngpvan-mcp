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

`survey_responses` and `codes_applied` hold what was recorded about people, by
ID only, and `survey_questions`, `survey_answers` and `activist_codes` the
names for those IDs.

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
from typing import Any, TypeVar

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

CREATE TABLE IF NOT EXISTS answer_pulls (    -- pulls of survey answers and codes. Apart from `pulls`, which stays ContactHistory's
    pull_id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource TEXT NOT NULL, job_id INTEGER, window_from TEXT NOT NULL, window_to TEXT NOT NULL,
    status TEXT NOT NULL, rows INTEGER DEFAULT 0, deletions INTEGER DEFAULT 0, files INTEGER DEFAULT 0,
    files_expire TEXT, columns TEXT, started_at TEXT NOT NULL, finished_at TEXT, message TEXT
);

CREATE TABLE IF NOT EXISTS survey_responses (
    record_id INTEGER PRIMARY KEY,          -- ContactsSurveyResponseID
    van_id INTEGER, contact_id INTEGER,     -- contact_id: the knock it was recorded with, when VAN says
    question_id INTEGER, answer_id INTEGER,
    recorded_by INTEGER, committee_id INTEGER,
    date_created TEXT, date_canvassed TEXT, canvass_date TEXT,
    input_type_id INTEGER, contact_type_id INTEGER, change_type_id INTEGER,
    deleted INTEGER NOT NULL DEFAULT 0, extra TEXT, pull_id INTEGER, pulled_at TEXT
);
CREATE INDEX IF NOT EXISTS survey_responses_contact ON survey_responses (contact_id);

CREATE TABLE IF NOT EXISTS codes_applied (
    record_id INTEGER PRIMARY KEY,          -- ContactsActivistCodeID
    van_id INTEGER, contact_id INTEGER,
    code_id INTEGER,
    recorded_by INTEGER, committee_id INTEGER,
    date_created TEXT, date_canvassed TEXT, canvass_date TEXT,
    input_type_id INTEGER, contact_type_id INTEGER, change_type_id INTEGER,
    deleted INTEGER NOT NULL DEFAULT 0, extra TEXT, pull_id INTEGER, pulled_at TEXT
);
CREATE INDEX IF NOT EXISTS codes_applied_contact ON codes_applied (contact_id);

CREATE TABLE IF NOT EXISTS survey_questions ( -- names only, from GET /surveyQuestions
    question_id INTEGER PRIMARY KEY, name TEXT, medium_name TEXT, short_name TEXT, script_question TEXT, cycle INTEGER, status TEXT
);
CREATE TABLE IF NOT EXISTS survey_answers (
    question_id INTEGER NOT NULL, answer_id INTEGER NOT NULL, name TEXT, medium_name TEXT, short_name TEXT,
    place INTEGER,                          -- its place on the script
    PRIMARY KEY (question_id, answer_id)
);
CREATE TABLE IF NOT EXISTS activist_codes (  -- names only, from GET /activistCodes
    code_id INTEGER PRIMARY KEY, name TEXT, medium_name TEXT, short_name TEXT, type TEXT, status TEXT
);
"""

ROLES = ("canvasser", "organizer")
STATUSES = ("ours", "not_ours", "maybe")
# The two resources loaded beside ContactHistory: VAN's name for each, its table, and its own columns there.
SURVEY, CODES = "ContactsSurveyResponses", "ContactsActivistCodes"
ANSWER_TABLES = {SURVEY: ("survey_responses", ("question_id", "answer_id")), CODES: ("codes_applied", ("code_id",))}
_SHARED = ("record_id", "van_id", "contact_id", "recorded_by", "committee_id", "date_created", "date_canvassed", "canvass_date",
           "input_type_id", "contact_type_id", "change_type_id", "deleted", "extra", "pull_id", "pulled_at")


T = TypeVar("T")


def _pulls(resource: str) -> str:
    return "answer_pulls" if resource in ANSWER_TABLES else "pulls"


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
        with self.lock:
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

    def version(self) -> tuple[int, int] | None:
        """Different after anything in the database changes, by this connection or another process, such as a pull. None
        inside a save that isn't finished: what it reads could still be undone."""
        with self.lock:
            if self._in_tx:
                return None
            return self.db.execute("PRAGMA data_version").fetchone()[0], self.db.total_changes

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

    def precincts_wanted(self, limit: int | None, at_door: Callable[[str | None, str | None], bool] | None = None) -> list[int]:
        """People attempted whose precinct isn't known yet: those knocked by accounts on a roster first, the most
        recent first. `at_door` says whether a contact type and an input type are a door, by any program's rule."""
        rows = self.rows(
            "SELECT c.van_id AS v FROM contacts c LEFT JOIN voter_precincts p ON p.van_id = c.van_id "
            "LEFT JOIN (SELECT DISTINCT van_user_id AS u FROM roster WHERE status = 'ours') r ON r.u = c.canvassed_by "
            "WHERE p.van_id IS NULL AND c.van_id IS NOT NULL AND c.deleted = 0 GROUP BY c.van_id "
            "ORDER BY max(r.u IS NOT NULL) DESC, max(c.canvass_date) DESC, c.van_id LIMIT ?", -1 if limit is None else limit)
        got = [r["v"] for r in rows]
        if limit is not None and len(got) >= limit:
            return got
        # Then people with no knock here but an answer or a code that could count: recorded at a door, by somebody, and not taken
        # back. A call or an upload is in no count, so one big upload can't use up every pull's lookups.
        both = " UNION ALL ".join(
            f"SELECT coalesce(s.van_id, k.van_id) AS v, coalesce(s.recorded_by, k.canvassed_by) AS u, coalesce(s.canvass_date, k.canvass_date) AS d, "
            f"coalesce(s.contact_type_id, k.contact_type_id) AS c, coalesce(s.input_type_id, k.input_type_id) AS i FROM {t} s "
            "LEFT JOIN contacts k ON k.contact_id = s.contact_id WHERE s.deleted = 0 AND coalesce(k.deleted, 0) = 0"
            for t, _ in ANSWER_TABLES.values())
        contact_types, input_types = self.lookup("contact_type"), self.lookup("input_type")
        kinds = [(r["c"], r["i"]) for r in self.rows(f"SELECT DISTINCT c, i FROM ({both})")
                 if at_door is None or at_door(contact_types.get(r["c"]), input_types.get(r["i"]))]
        more = self.rows(
            f"SELECT s.v AS v FROM ({both}) s LEFT JOIN voter_precincts p ON p.van_id = s.v "
            "LEFT JOIN (SELECT DISTINCT van_user_id AS u FROM roster WHERE status = 'ours') r ON r.u = s.u "
            "JOIN (SELECT json_extract(value, '$[0]') AS c, json_extract(value, '$[1]') AS i FROM json_each(?)) t ON t.c IS s.c AND t.i IS s.i "
            "WHERE p.van_id IS NULL AND s.v IS NOT NULL AND s.u IS NOT NULL AND s.v NOT IN (SELECT van_id FROM contacts "
            "WHERE deleted = 0 AND van_id IS NOT NULL) GROUP BY s.v ORDER BY max(r.u IS NOT NULL) DESC, max(s.d) DESC, s.v LIMIT ?",
            json.dumps(kinds), -1 if limit is None else limit - len(got))
        return got + [r["v"] for r in more]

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
            cur = db.execute(f"INSERT INTO {_pulls(resource)} (resource, window_from, window_to, status, started_at) "
                             "VALUES (?,?,?,?,?)", (resource, window_from, window_to, "running", at or now_utc()))
            return int(cur.lastrowid or 0)

    def finish_pull(self, pull_id: int, *, status: str, job_id: int | None = None, rows: int = 0,
                    deletions: int = 0, files: int = 0, files_expire: str | None = None,
                    columns: list[str] | None = None, message: str | None = None, at: str | None = None,
                    resource: str = "ContactHistory") -> None:
        with self.tx() as db:
            db.execute(f"UPDATE {_pulls(resource)} SET status=?, job_id=?, rows=?, deletions=?, files=?, files_expire=?, "
                       "columns=?, finished_at=?, message=? WHERE pull_id=?",
                       (status, job_id, rows, deletions, files, files_expire,
                        json.dumps(columns) if columns is not None else None, at or now_utc(), message, pull_id))

    def cursor(self, resource: str) -> str | None:
        """The end of the last good pull's window: where the next one starts (less an overlap)."""
        r = self.one(f"SELECT max(window_to) AS t FROM {_pulls(resource)} WHERE resource = ? AND status = 'ok'", resource)
        return r["t"] if r else None

    # -- survey answers and codes ----------------------------------------

    def upsert_answers(self, resource: str, rows: Iterable[dict[str, Any]], pull_id: int, pulled_at: str) -> int:
        """Survey answers or codes applied, inserted or replaced by VAN's own ID for the record: the newest pull wins. One taken
        back keeps what it said before where the newer row is blank, so its date and its knock aren't lost with it."""
        table, own = ANSWER_TABLES[resource]
        columns = (*_SHARED, *own)
        sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({','.join('?' * len(columns))}) ON CONFLICT (record_id) DO UPDATE SET "
        newest = sql + ", ".join(f"{c} = excluded.{c}" for c in columns)
        taken_back = sql + ", ".join(f"{c} = coalesce(excluded.{c}, {c})" for c in columns)
        n = 0
        with self.tx() as db:
            for r in rows:
                r = r | {"canvass_date": (r.get("date_canvassed") or "")[:10] or None, "deleted": 1 if r.get("deleted") else 0,
                         "extra": json.dumps(r.get("extra") or {}, sort_keys=True), "pull_id": pull_id, "pulled_at": pulled_at}
                db.execute(taken_back if r["deleted"] else newest, [r.get(c) for c in columns])
                n += 1
        return n

    def answers(self, resource: str, start: str, end: str) -> list[dict[str, Any]]:
        """Survey answers or codes in the dates, each beside the knock it was recorded with (`k_` columns, empty when VAN
        links none or it isn't loaded). A record with no date of its own takes its knock's."""
        table, _ = ANSWER_TABLES[resource]
        return self.rows(
            "SELECT s.*, k.contact_id AS k_id, k.van_id AS k_van, k.canvassed_by AS k_by, k.committee_id AS k_committee, "
            "k.contact_type_id AS k_contact_type, k.input_type_id AS k_input_type, k.date_canvassed AS k_at, "
            f"k.canvass_date AS k_day, k.deleted AS k_deleted FROM {table} s LEFT JOIN contacts k ON k.contact_id = s.contact_id "
            "WHERE coalesce(s.canvass_date, k.canvass_date) BETWEEN ? AND ? ORDER BY s.record_id", start, end)

    def undated(self, resource: str, committee_id: int) -> dict[int | None, int]:
        """How many records of each question or code have no date of their own and no knock to take one from, so they fit no
        dates anyone asks about. One that shows no committee is in this too: nothing says it isn't this one's."""
        table, own = ANSWER_TABLES[resource]
        return {r["what"]: r["n"] for r in self.rows(
            f"SELECT s.{own[0]} AS what, count(*) AS n FROM {table} s LEFT JOIN contacts k ON k.contact_id = s.contact_id "
            "WHERE coalesce(s.canvass_date, k.canvass_date) IS NULL AND s.deleted = 0 "
            "AND coalesce(s.committee_id, k.committee_id, ?) = ? GROUP BY 1", committee_id, committee_id)}

    def recorded_with(self, resource: str, start: str, end: str) -> list[dict[str, Any]]:
        """The question or code (`what`) of every record VAN links to a knock in the dates, whatever date the record has itself.
        One with a blank question, answer or code isn't among them."""
        table, own = ANSWER_TABLES[resource]
        shown = "".join(f" AND s.{c} IS NOT NULL" for c in own)
        return self.rows(f"SELECT DISTINCT s.contact_id, s.{own[0]} AS what FROM {table} s JOIN contacts k ON k.contact_id = s.contact_id "
                         f"WHERE k.canvass_date BETWEEN ? AND ? AND s.deleted = 0{shown}", start, end)

    def set_questions(self, items: Iterable[dict[str, Any]]) -> None:
        with self.tx() as db:
            for q in items:
                qid = int(q["surveyQuestionId"])
                db.execute("INSERT OR REPLACE INTO survey_questions VALUES (?,?,?,?,?,?,?)", (
                    qid, q.get("name"), q.get("mediumName"), q.get("shortName"), q.get("scriptQuestion"), q.get("cycle"),
                    q.get("status")))
                db.execute("DELETE FROM survey_answers WHERE question_id = ?", (qid,))
                db.executemany("INSERT OR REPLACE INTO survey_answers VALUES (?,?,?,?,?,?)", [
                    (qid, int(a["surveyResponseId"]), a.get("name"), a.get("mediumName"), a.get("shortName"), i)
                    for i, a in enumerate(q.get("responses") or [])])

    def set_codes(self, items: Iterable[dict[str, Any]]) -> None:
        with self.tx() as db:
            db.executemany("INSERT OR REPLACE INTO activist_codes VALUES (?,?,?,?,?,?)", [
                (int(c["activistCodeId"]), c.get("name"), c.get("mediumName"), c.get("shortName"), c.get("type"), c.get("status"))
                for c in items])

    def answer_pull(self, resource: str) -> dict[str, Any]:
        """How loading survey answers or codes last went: `ok` and `failed`, the latest pull of each kind if any, and `made`,
        whether this database has the tables at all (one made before them and opened read only doesn't)."""
        try:
            ok, failed = (self.one("SELECT window_to, finished_at, message FROM answer_pulls WHERE resource = ? AND status = ? "
                                   "ORDER BY pull_id DESC LIMIT 1", resource, s) for s in ("ok", "failed"))
        except sqlite3.OperationalError:
            return {"made": False, "ok": None, "failed": None}
        return {"made": True, "ok": ok, "failed": failed}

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


class Kept:
    """What a page works out from every raw row, kept until the database changes, so a click that changes nothing doesn't
    count it all again. A count is still never saved: any change, however small, drops everything worked out before it."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self.lock = threading.Lock()
        self.locks: dict[Any, threading.Lock] = {}
        self.got: dict[Any, tuple[tuple[int, int] | None, Any]] = {}

    def __call__(self, key: Any, make: Callable[[], T]) -> T:
        """What `make` gives, from before if nothing has changed since. It's shared by every page, so nobody changes it."""
        if self.store.version() is None:
            return make()
        with self.lock:
            one = self.locks.setdefault(key, threading.Lock())
        with one:                                   # two clicks at once count once
            version = self.store.version()          # before the reads: a change during them makes this one old
            had = self.got.get(key)
            if had and had[0] == version:
                return had[1]
            made = make()
            self.got[key] = version, made
            return made
