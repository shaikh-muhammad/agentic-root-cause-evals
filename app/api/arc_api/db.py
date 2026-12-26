"""The SQLite database: users, last sensor reports, support cases and the audit log.

It never holds file contents.
"""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from arc_api import clock
from arc_api.models import Report

DB_FILE = Path(os.environ.get("ARC_DB_FILE", "/data/api.db"))

# health, files and logs are JSON, because they are always written and read whole.
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('engineer', 'viewer')),
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    username TEXT NOT NULL REFERENCES users (username),
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sensors (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    last_report_at TEXT NOT NULL,
    connection_verified INTEGER NOT NULL,
    health TEXT NOT NULL,
    files TEXT NOT NULL,
    logs TEXT NOT NULL
);
-- attempt is a JSON copy of the attempt being played. A file that changes later
-- can never change a proposal that somebody already approved.
CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY,
    sensor_id TEXT NOT NULL REFERENCES sensors (id),
    description TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN (
        'open', 'investigating', 'waiting_for_approval',
        'resolved', 'escalated', 'no_fault_found'
    )),
    attempt TEXT,
    steps_played INTEGER NOT NULL DEFAULT 0,
    proposals_played INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    time TEXT NOT NULL,
    who TEXT NOT NULL,
    what TEXT NOT NULL,
    case_id INTEGER REFERENCES cases (id),
    detail TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, 'audit entries cannot be edited'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, 'audit entries cannot be deleted'); END;
-- INSERT OR REPLACE deletes the old row without firing the trigger above.
CREATE TRIGGER IF NOT EXISTS audit_no_replace BEFORE INSERT ON audit
WHEN EXISTS (SELECT 1 FROM audit WHERE id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'audit entries cannot be replaced'); END;
"""


@contextmanager
def connect(write: bool = False) -> Iterator[sqlite3.Connection]:
    """One transaction: saved at the end, or undone if anything fails.

    With write=True, no other connection can write until it ends. Use it when a
    change depends on what was read first.
    """
    with closing(sqlite3.connect(DB_FILE)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        if write:
            db.execute("BEGIN IMMEDIATE")
        yield db


def prepare(users: list[tuple[str, str, str]]) -> None:
    """Creates the tables and the given (username, role, password hash) users."""
    with connect() as db:
        db.executescript(SCHEMA)
        db.executemany(
            "INSERT INTO users VALUES (?, ?, ?) ON CONFLICT (username) DO UPDATE "
            "SET role = excluded.role, password_hash = excluded.password_hash",
            users,
        )


def find_user(username: str) -> sqlite3.Row | None:
    with connect() as db:
        return db.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()


def add_session(
    token_hash: str, username: str, now: datetime, expires_at: datetime
) -> None:
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now.isoformat(),))
        db.execute(
            "INSERT INTO sessions VALUES (?, ?, ?)",
            (token_hash, username, expires_at.isoformat()),
        )
        add_audit(db, username, "signed_in")


def find_session_user(token_hash: str, now: datetime) -> sqlite3.Row | None:
    with connect() as db:
        return db.execute(
            "SELECT username, role FROM sessions JOIN users USING (username) "
            "WHERE token_hash = ? AND expires_at > ?",
            (token_hash, now.isoformat()),
        ).fetchone()


def store_report(report: Report, received_at: datetime, verified: bool = False) -> None:
    """Replaces everything known about this sensor."""
    sensor = report.model_dump(mode="json")
    with connect() as db:
        db.execute(
            "INSERT INTO sensors VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) "
            "DO UPDATE SET name = excluded.name, version = excluded.version, "
            "last_report_at = excluded.last_report_at, "
            "connection_verified = excluded.connection_verified, "
            "health = excluded.health, "
            "files = excluded.files, logs = excluded.logs",
            (
                sensor["id"],
                sensor["name"],
                sensor["version"],
                received_at.isoformat(),
                verified,
                json.dumps(sensor["health"]),
                json.dumps(sensor["files"]),
                json.dumps(sensor["logs"]),
            ),
        )


def list_sensors() -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT * FROM sensors ORDER BY id").fetchall()
    return [_sensor(row) for row in rows]


def find_sensor(sensor_id: str) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT * FROM sensors WHERE id = ?", (sensor_id,)).fetchone()
    return _sensor(row) if row else None


def find_latest_case_id(sensor_id: str) -> int | None:
    with connect() as db:
        return db.execute(
            "SELECT MAX(id) FROM cases WHERE sensor_id = ?", (sensor_id,)
        ).fetchone()[0]


def add_audit(
    db: sqlite3.Connection,
    who: str,
    what: str,
    case_id: int | None = None,
    detail: str = "",
) -> None:
    """Takes the caller's connection, so the entry and the change are saved together."""
    db.execute(
        "INSERT INTO audit (time, who, what, case_id, detail) VALUES (?, ?, ?, ?, ?)",
        (clock.now().isoformat(), who, what, case_id, detail),
    )


def list_audit(limit: int) -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(row) for row in rows]


def _sensor(row: sqlite3.Row) -> dict:
    return {
        **dict(row),
        "connection_verified": bool(row["connection_verified"]),
        "health": json.loads(row["health"]),
        "files": json.loads(row["files"]),
        "logs": json.loads(row["logs"]),
    }
