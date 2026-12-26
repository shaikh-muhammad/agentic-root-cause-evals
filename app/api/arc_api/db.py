"""The SQLite database. It holds what the sensors last reported, never file contents."""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from arc_api.models import Report

DB_FILE = Path(os.environ.get("ARC_DB_FILE", "/data/api.db"))

# files and logs are JSON, because they are always written and read whole.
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
    files TEXT NOT NULL,
    logs TEXT NOT NULL
);
"""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """One transaction: saved at the end, or undone if anything fails."""
    with closing(sqlite3.connect(DB_FILE)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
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


def find_session_user(token_hash: str, now: datetime) -> sqlite3.Row | None:
    with connect() as db:
        return db.execute(
            "SELECT username, role FROM sessions JOIN users USING (username) "
            "WHERE token_hash = ? AND expires_at > ?",
            (token_hash, now.isoformat()),
        ).fetchone()


def store_report(report: Report, received_at: datetime) -> None:
    """Replaces everything known about this sensor."""
    sensor = report.model_dump(mode="json")
    with connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO sensors VALUES (?, ?, ?, ?, ?, ?)",
            (
                sensor["id"],
                sensor["name"],
                sensor["version"],
                received_at.isoformat(),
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


def _sensor(row: sqlite3.Row) -> dict:
    return {
        **dict(row),
        "files": json.loads(row["files"]),
        "logs": json.loads(row["logs"]),
    }
