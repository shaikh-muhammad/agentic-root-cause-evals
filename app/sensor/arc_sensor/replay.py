"""Collects traffic and rebuilds the files in it (R9), within the sensor's limits.

A traffic file is JSON Lines, one piece per line, in order of arrival. File names
and types are untrusted: they are stored as text and never used as a path.

Each piece and the position after it are saved in one transaction, so a restart at
any moment loses nothing and counts nothing twice.
"""

import base64
import hashlib
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from arc_sensor import clock, rules
from arc_sensor.store import DEBUG, UPDATES, Store, file_name
from arc_sensor.upgrades import notice_changes

STARTING_TRAFFIC = "starting traffic"
SECONDS_BETWEEN_LOOKS = 1
# Next to the disk. It is only written while the case clock is held.
ROUND_DONE = "rounds/analysis"
SECONDS_PER_DAY = 24 * 60 * 60


def keep_collecting(store: Store, traffic_file: Path) -> None:
    replay(store, traffic_file)
    for _ in clock.rounds(SECONDS_BETWEEN_LOOKS, store.disk.parent / ROUND_DONE):
        look_after_disk(store)
        notice_changes(store)
        read_inbox(store)


def replay(store: Store, traffic_file: Path) -> None:
    """Reads the starting traffic, once in the life of the sensor."""
    _remove_leftovers(store)
    if not is_finished(store, STARTING_TRAFFIC):
        _read(store, traffic_file, STARTING_TRAFFIC)


def read_inbox(store: Store) -> None:
    for traffic_file in sorted(store.inbox.glob("*.jsonl")):
        if not is_finished(store, traffic_file.name):
            _read(store, traffic_file, traffic_file.name)
        traffic_file.unlink()
    with store.transaction():
        store.link_is_down()  # Without any traffic, the log says it too.


def is_finished(store: Store, name: str) -> bool:
    row = store.db.execute("SELECT finished FROM traffic WHERE name = ?", (name,))
    return bool((row.fetchone() or [0])[0])


def look_after_disk(store: Store) -> None:
    """Deletes temporary files that are too old. Never a collected file."""
    with store.transaction():
        days = store.settings()["temp_file_days"]
        now = store.now()
        for path, stat in store.disk_files().items():
            is_old = now.timestamp() - stat.st_mtime >= days * SECONDS_PER_DAY
            if is_old and path.split("/")[0] in (DEBUG, UPDATES):
                (store.disk / path).unlink(missing_ok=True)
                store.log("INFO", f"removed {path}: kept for {days} days")
        store.update_disk_state()


def _read(store: Store, traffic_file: Path, name: str) -> None:
    store.db.execute("INSERT OR IGNORE INTO traffic (name) VALUES (?)", (name,))
    lines_read = store.db.execute(
        "SELECT lines_read FROM traffic WHERE name = ?", (name,)
    ).fetchone()[0]

    piece = None
    with traffic_file.open(encoding="utf-8") as traffic:
        for line_number, line in enumerate(traffic, start=1):
            piece = json.loads(line)
            if line_number <= lines_read:
                continue
            with store.transaction():
                leftover = _collect(store, piece, line_number)
                store.db.execute(
                    "UPDATE traffic SET lines_read = ? WHERE name = ?",
                    (line_number, name),
                )
            if leftover:
                leftover.unlink(missing_ok=True)
    if piece is None:
        raise ValueError(f"no pieces in {traffic_file}")

    with store.transaction():
        now = _time_of(store, piece)
        for row in store.db.execute(
            "SELECT files.*, COUNT(pieces.number) AS received FROM files "
            "LEFT JOIN pieces ON pieces.file = files.number "
            "WHERE NOT complete AND NOT incomplete_logged "
            "GROUP BY files.number ORDER BY files.number"
        ).fetchall():
            store.log(
                "WARNING",
                f"{file_name(row)} incomplete: "
                f"{row['received']} of {row['total']} pieces received",
                now,
            )
        store.db.execute("UPDATE files SET incomplete_logged = 1 WHERE NOT complete")
        if name == STARTING_TRAFFIC:
            count = len(store.file_rows())
            store.log("INFO", f"replay finished: {count} files", now)
        store.db.execute("UPDATE traffic SET finished = 1 WHERE name = ?", (name,))


def _time_of(store: Store, piece: dict) -> datetime:
    return clock.at(piece["time"], store.settings()["clock_offset_seconds"])


def _collect(store: Store, piece: dict, line_number: int) -> Path | None:
    """Every piece is exactly one of: lost, missed, limited, dropped or processed.

    While the link is down, no piece arrives, so the sensor cannot count it either.
    """
    settings, now, source = store.settings(), _time_of(store, piece), piece["source"]
    second = int(now.timestamp())
    if store.link_is_down(now):
        return None
    if rules.link_loses(store.hardware.link, line_number):
        _lose(store, second, source, now)
        return None
    if store.update_disk_state(now) == "stopped":
        _miss(store, piece, now)
        return None

    counts = store.db.execute(
        "SELECT TOTAL(processed) AS processed, TOTAL(dropped) AS dropped, "
        "TOTAL((processed + dropped) * (source = ?)) AS let_in, "
        "TOTAL(limited * (source = ?)) AS limited "
        "FROM traffic_seconds WHERE second = ?",
        (source, source, second),
    ).fetchone()
    limit = settings["source_limits"].get(source)
    capacity, real_capacity = settings["capacity"], store.hardware.real_capacity

    if limit is not None and counts["let_in"] >= limit:
        _count(store, second, source, "limited")
        if not counts["limited"]:
            store.log("INFO", f"{source} is over its limit of {limit} per second", now)
        return None
    if not rules.has_capacity(counts["processed"], capacity, real_capacity):
        _count(store, second, source, "dropped")
        if not counts["dropped"]:
            store.log(
                "WARNING",
                f"dropping pieces, first from {source}: "
                f"over {min(capacity, real_capacity)} pieces per second",
                now,
            )
        return None
    _count(store, second, source, "processed")
    return _rebuild(store, piece, line_number, now)


def _lose(store: Store, second: int, source: str, now: datetime) -> None:
    """The piece never reached the sensor whole. Logged once a second."""
    lost = store.db.execute(
        "SELECT TOTAL(lost) FROM traffic_seconds WHERE second = ?", (second,)
    ).fetchone()[0]
    _count(store, second, source, "lost")
    if not lost:
        store.log("WARNING", f"receive errors on the link, first from {source}", now)


def _count(store: Store, second: int, source: str, column: str) -> None:
    store.db.execute(
        f"INSERT INTO traffic_seconds (second, source, {column}) VALUES (?, ?, 1) "
        f"ON CONFLICT DO UPDATE SET {column} = {column} + 1",
        (second, source),
    )


def _miss(store: Store, piece: dict, now: datetime) -> None:
    """Counts the file once, unless the sensor already has this piece."""
    key = (piece["source"], piece["file_id"])
    held = store.db.execute(
        "SELECT 1 FROM files JOIN pieces ON pieces.file = files.number "
        "WHERE source = ? AND file_id = ? AND pieces.number = ?",
        (*key, piece["piece"]),
    ).fetchone()
    if held:
        return
    added = store.db.execute("INSERT OR IGNORE INTO missed VALUES (?, ?)", key)
    if added.rowcount:
        store.log("WARNING", f"missed a file from {key[0]}: collection is stopped", now)


def _rebuild(store: Store, piece: dict, line_number: int, now: datetime) -> Path | None:
    """Returns the .part file to delete once a complete file is saved."""
    number, total = piece["piece"], piece["pieces"]
    if not 1 <= number <= total:
        store.log(
            "WARNING",
            f"traffic line {line_number} ignored: piece number out of range",
            now,
        )
        return None

    key = (piece["source"], piece["file_id"])
    description = (piece["name"], piece["type"], total)
    file = _find(store, key)
    if file is None:
        store.db.execute(
            "INSERT INTO files (source, file_id, name, type, total) "
            "VALUES (?, ?, ?, ?, ?)",
            (*key, *description),
        )
        file = _find(store, key)
        store.log("INFO", f"{file_name(file)} started: {total} pieces expected", now)
    elif description != (file["name"], file["type"], file["total"]):
        store.log(
            "WARNING",
            f"{file_name(file)} piece {number} ignored: "
            "its name, type or total differs from the first piece",
            now,
        )
        return None

    data = base64.b64decode(piece["data"], validate=True)
    sha256 = hashlib.sha256(data).digest()
    held = store.db.execute(
        "SELECT sha256 FROM pieces WHERE file = ? AND number = ?",
        (file["number"], number),
    ).fetchone()
    if held:
        if held["sha256"] != sha256:
            store.log(
                "WARNING",
                f"{file_name(file)} piece {number} arrived again with different data: "
                "kept the first",
                now,
            )
        return None

    part = store.path_of(file)
    _write(part, data, file["size"], now)
    store.db.execute(
        "INSERT INTO pieces VALUES (?, ?, ?, ?, ?)",
        (file["number"], number, file["size"], len(data), sha256),
    )
    store.db.execute(
        "UPDATE files SET size = size + ? WHERE number = ?",
        (len(data), file["number"]),
    )
    pieces = store.db.execute(
        "SELECT start, size FROM pieces WHERE file = ? ORDER BY number",
        (file["number"],),
    ).fetchall()
    if len(pieces) < total:
        return None

    received = part.read_bytes()
    content = b"".join(received[p["start"] : p["start"] + p["size"]] for p in pieces)
    entropy = store.score(content)
    store.db.execute(
        "UPDATE files SET complete = 1, entropy = ? WHERE number = ?",
        (entropy, file["number"]),
    )
    _write(store.path_of(_find(store, key)), content, 0, now)
    store.log(
        "INFO",
        f"{file_name(file)} complete: {len(content)} bytes, entropy {entropy:.2f}",
        now,
    )
    return part


def _find(store: Store, key: tuple[str, str]) -> sqlite3.Row | None:
    return store.db.execute(
        "SELECT * FROM files WHERE source = ? AND file_id = ?", key
    ).fetchone()


def _write(path: Path, data: bytes, start: int, now: datetime) -> None:
    """Writes at a fixed place, so doing it again after a restart changes nothing."""
    path.touch()
    with path.open("r+b") as file:
        file.seek(start)
        file.write(data)
        file.truncate()
    os.utime(path, (now.timestamp(), now.timestamp()))


def _remove_leftovers(store: Store) -> None:
    """A restart can leave the .part file of a file that was saved as complete."""
    for row in store.db.execute("SELECT * FROM files WHERE complete"):
        store.path_of(row).with_suffix(".part").unlink(missing_ok=True)
