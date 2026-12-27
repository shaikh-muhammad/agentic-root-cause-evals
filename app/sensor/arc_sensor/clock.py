"""The sensor's only source of time. Nothing else may read the system clock.

The case clock is a file that the sensor can only read. It holds a case time and the
real moment it was set, and the case time runs on from there. The sensor's own clock
is the case clock plus an offset, which is normally zero.

The case clock can also be held: then it has no real moment, and it has the number of a
round. While it is held, the background services work only when that number goes up, so
the speed of the machine changes nothing.
"""

import json
import os
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

CLOCK_FILE = Path(os.environ.get("ARC_CLOCK_FILE", "/clock/clock.json"))
SECONDS_BETWEEN_ROUND_CHECKS = 0.02


def now(offset_seconds: int) -> datetime:
    clock = _read()
    held = clock["real_time"] is None
    passed = 0 if held else time.time() - clock["real_time"]
    return at(clock["case_time"], offset_seconds + passed).replace(microsecond=0)


def at(case_time: str, offset_seconds: float) -> datetime:
    """The sensor's own time at a moment of case time."""
    parsed = datetime.fromisoformat(case_time)
    if parsed.tzinfo is None:
        raise ValueError(f"time has no time zone: {case_time!r}")
    return parsed.astimezone(UTC) + timedelta(seconds=offset_seconds)


def text(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def held_round() -> int | None:
    """The number of the current round, or None while the clock runs."""
    clock = _read()
    return clock["round"] if clock["real_time"] is None else None


def rounds(seconds: float, done: Path, after: Path | None = None) -> Iterator[None]:
    """When a service must work: every so many seconds, or once in each round.

    In a round, "after" is the mark of the service that works first. The mark "done" is
    written when the work is finished, so whoever reads it knows that all is saved.
    """
    while True:
        number = held_round()
        if number is None:
            yield
            time.sleep(seconds)
        elif _mark(done) < number and (after is None or _mark(after) >= number):
            yield
            _write_mark(done, number)
        else:
            time.sleep(SECONDS_BETWEEN_ROUND_CHECKS)


def _read() -> dict:
    try:
        return json.loads(CLOCK_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RuntimeError("There is no case clock. Run: make start") from None


def _mark(file: Path) -> int:
    try:
        return int(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return -1


def _write_mark(file: Path, number: int) -> None:
    """Renamed into place, so nobody reads half a number."""
    file.parent.mkdir(exist_ok=True)
    new = file.with_suffix(".tmp")
    new.write_text(str(number), encoding="utf-8")
    new.replace(file)
