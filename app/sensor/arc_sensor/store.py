"""Everything the sensor remembers: its simulated disk and its state.

DATA/disk/     the simulated disk: files, debug and updates
DATA/state/    the database below, which is not on the simulated disk
DATA/inbox/    new traffic, waiting to be read
"""

import json
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from arc_sensor import clock, rules
from arc_sensor.entropy import score

FILES, DEBUG, UPDATES = "files", "debug", "updates"

# pieces.start: the piece's place in the .part file, which is in order of arrival.
# traffic_seconds: rows are never deleted, so the totals only grow.
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS files (
    number INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    file_id TEXT NOT NULL,
    name TEXT NOT NULL,
    type TEXT NOT NULL,
    total INTEGER NOT NULL,
    size INTEGER NOT NULL DEFAULT 0,
    complete INTEGER NOT NULL DEFAULT 0,
    entropy REAL,
    incomplete_logged INTEGER NOT NULL DEFAULT 0,
    UNIQUE (source, file_id)
);
CREATE TABLE IF NOT EXISTS pieces (
    file INTEGER NOT NULL REFERENCES files (number) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    start INTEGER NOT NULL,
    size INTEGER NOT NULL,
    sha256 BLOB NOT NULL,
    PRIMARY KEY (file, number)
);
CREATE TABLE IF NOT EXISTS missed (
    source TEXT NOT NULL,
    file_id TEXT NOT NULL,
    PRIMARY KEY (source, file_id)
);
CREATE TABLE IF NOT EXISTS traffic_seconds (
    second INTEGER NOT NULL,
    source TEXT NOT NULL,
    processed INTEGER NOT NULL DEFAULT 0,
    dropped INTEGER NOT NULL DEFAULT 0,
    limited INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (second, source)
);
CREATE TABLE IF NOT EXISTS traffic (
    name TEXT PRIMARY KEY,
    lines_read INTEGER NOT NULL DEFAULT 0,
    finished INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS disk (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS logs (
    number INTEGER PRIMARY KEY AUTOINCREMENT,
    time TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL
);
"""


class InvalidSetting(ValueError):
    pass


@dataclass(frozen=True)
class Hardware:
    """Facts, not settings. Nothing in the sensor can change them."""

    disk_size: int
    real_capacity: int

    @classmethod
    def from_environment(cls) -> Hardware:
        return cls(
            disk_size=int(os.environ["ARC_DISK_SIZE"]),
            real_capacity=int(os.environ["ARC_REAL_CAPACITY"]),
        )


def _whole(low: int, high: int) -> Callable[[Any], bool]:
    return lambda value: type(value) is int and low <= value <= high


def _source_limits(value: Any) -> bool:
    return isinstance(value, dict) and all(map(_whole(0, 1_000_000), value.values()))


TEN_YEARS = 10 * 365 * 24 * 60 * 60

# What a repair may change: name, default and check. A harmful value can be valid.
SETTINGS: dict[str, tuple[Any, Callable[[Any], bool]]] = {
    "capacity": (50, _whole(1, 1_000_000)),
    "source_limits": ({}, _source_limits),
    "entropy_mode": ("whole_file", lambda v: v in ("whole_file", "per_piece")),
    "entropy_piece_size": (4096, _whole(1, 1024 * 1024)),
    "alert_limit": (7.5, lambda v: type(v) in (int, float) and 0 <= v <= 10),
    "disk_stop_percent": (90, _whole(rules.DISK_WARNING_PERCENT, 100)),
    "temp_file_days": (7, _whole(0, 3650)),
    "clock_offset_seconds": (0, _whole(-TEN_YEARS, TEN_YEARS)),
}


class Store:
    def __init__(self, data_dir: Path, hardware: Hardware) -> None:
        self.hardware = hardware
        self.disk = data_dir / "disk"
        self.inbox = data_dir / "inbox"
        for folder in (FILES, DEBUG, UPDATES):
            (self.disk / folder).mkdir(parents=True, exist_ok=True)
        self.inbox.mkdir(exist_ok=True)
        (data_dir / "state").mkdir(exist_ok=True)
        # Three processes share this file. Each waits for the others.
        self.db = sqlite3.connect(
            data_dir / "state" / "state.db", timeout=30, isolation_level=None
        )
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA synchronous = NORMAL")
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.db.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Saved at the end, or undone if anything fails. Nobody else writes in it."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def now(self) -> datetime:
        return clock.now(self.settings()["clock_offset_seconds"])

    # Log

    def log(self, level: str, message: str, time: datetime | None = None) -> None:
        self.db.execute(
            "INSERT INTO logs (time, level, message) VALUES (?, ?, ?)",
            (clock.text(time or self.now()), level, message),
        )

    def logs(self, limit: int = -1) -> list[dict]:
        """The most recent lines, oldest first."""
        rows = self.db.execute(
            "SELECT * FROM logs ORDER BY number DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            {
                "id": f"log-{row['number']:04d}",
                "time": row["time"],
                "level": row["level"],
                "message": row["message"],
            }
            for row in reversed(rows)
        ]

    # Settings

    def settings(self) -> dict[str, Any]:
        changed = {
            row["name"]: json.loads(row["value"])
            for row in self.db.execute("SELECT * FROM settings")
        }
        return {name: default for name, (default, _) in SETTINGS.items()} | changed

    def change_settings(self, changes: dict[str, Any]) -> None:
        """All of them, or none if one is not valid."""
        for name, value in changes.items():
            if name not in SETTINGS:
                raise InvalidSetting(f"there is no setting {name!r}")
            if not SETTINGS[name][1](value):
                raise InvalidSetting(f"not a valid value for {name}")
        with self.transaction():
            before = self.settings()
            changed = {n: v for n, v in changes.items() if v != before[n]}
            for name, value in changed.items():
                self.db.execute(
                    "INSERT OR REPLACE INTO settings VALUES (?, ?)",
                    (name, json.dumps(value)),
                )
                self.log(
                    "INFO",
                    f"setting {name} changed from {json.dumps(before[name])} "
                    f"to {json.dumps(value)}",
                )
            if changed.keys() & {"entropy_mode", "entropy_piece_size"}:
                self._score_all_again()

    def _score_all_again(self) -> None:
        settings = self.settings()
        mode, piece_size = settings["entropy_mode"], settings["entropy_piece_size"]
        for row in self.db.execute("SELECT * FROM files WHERE complete").fetchall():
            entropy = score(self.path_of(row).read_bytes(), mode, piece_size)
            if entropy != row["entropy"]:
                self.db.execute(
                    "UPDATE files SET entropy = ? WHERE number = ?",
                    (entropy, row["number"]),
                )
                message = f"{file_name(row)} scored again: entropy {entropy:.2f}"
                self.log("INFO", message)

    # Files

    def path_of(self, row: sqlite3.Row) -> Path:
        ending = "bin" if row["complete"] else "part"
        return self.disk / FILES / f"{file_name(row)}.{ending}"

    def files(self) -> list[dict]:
        limit = self.settings()["alert_limit"]
        return [
            {
                "id": file_name(row),
                "name": row["name"],
                "type": row["type"],
                "size": row["size"],
                "complete": bool(row["complete"]),
                "entropy": row["entropy"],
                "alert": rules.alert(row["entropy"], row["type"], limit),
            }
            for row in self.file_rows()
        ]

    def file_rows(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM files ORDER BY number").fetchall()

    # Disk

    def disk_files(self) -> dict[str, os.stat_result]:
        """Every file on the simulated disk, by its path inside the disk."""
        found = {}
        for folder, _, names in os.walk(self.disk):
            for name in names:
                path = Path(folder, name)
                try:
                    found[str(path.relative_to(self.disk))] = path.lstat()
                except FileNotFoundError:
                    pass  # Deleted a moment ago.
        return found

    def disk_used(self) -> int:
        return sum(stat.st_size for stat in self.disk_files().values())

    def disk_state(self) -> str:
        row = self.db.execute("SELECT state FROM disk").fetchone()
        return row["state"] if row else "ok"

    def update_disk_state(self, time: datetime | None = None) -> str:
        """Call this inside a transaction."""
        before, used = self.disk_state(), self.disk_used()
        size = self.hardware.disk_size
        stop_percent = self.settings()["disk_stop_percent"]
        state = rules.disk_state(before, used, size, stop_percent)
        if state != before:
            self.db.execute("INSERT OR REPLACE INTO disk VALUES (1, ?)", (state,))
            level, message = {
                "stopped": ("WARNING", "collection stopped"),
                "warning": ("WARNING", "close to the limit"),
                "ok": (
                    "INFO",
                    "collecting again" if before == "stopped" else "back to normal",
                ),
            }[state]
            self.log(level, f"disk use {used * 100 // size}%: {message}", time)
        return state


def file_name(row: sqlite3.Row) -> str:
    """The sensor's own name for a file. The sender's name is never used as a path."""
    return f"file-{row['number']:04d}"
