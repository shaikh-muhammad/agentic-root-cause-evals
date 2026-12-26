"""The sensor's only source of time. Nothing else may read the system clock.

The case clock is a file that the sensor can only read. It holds a case time and the
real moment it was set, and the case time runs on from there. The sensor's own clock
is the case clock plus an offset, which is normally zero.
"""

import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

CLOCK_FILE = Path(os.environ.get("ARC_CLOCK_FILE", "/clock/clock.json"))


def now(offset_seconds: int) -> datetime:
    try:
        clock = json.loads(CLOCK_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RuntimeError("There is no case clock. Run: make start") from None
    passed = time.time() - clock["real_time"]
    return at(clock["case_time"], offset_seconds + passed).replace(microsecond=0)


def at(case_time: str, offset_seconds: float) -> datetime:
    """The sensor's own time at a moment of case time."""
    parsed = datetime.fromisoformat(case_time)
    if parsed.tzinfo is None:
        raise ValueError(f"time has no time zone: {case_time!r}")
    return parsed.astimezone(UTC) + timedelta(seconds=offset_seconds)


def text(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")
