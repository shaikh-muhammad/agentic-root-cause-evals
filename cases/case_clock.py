"""Sets the one clock that the API and the sensors share. They can only read it.

    start          creates it, just after the starting traffic. Keeps an existing one
    set TIME       for example 2026-12-25T09:02:00Z
    move SECONDS   forward only

The time runs on by itself from the moment it was set.
"""

import argparse
import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

CLOCK_FILE = Path(os.environ.get("ARC_CLOCK_FILE", "/clock/clock.json"))
START = datetime(2026, 12, 25, 9, 2, tzinfo=UTC)


def now() -> datetime:
    clock = json.loads(CLOCK_FILE.read_text(encoding="utf-8"))
    passed = timedelta(seconds=time.time() - clock["real_time"])
    return datetime.fromisoformat(clock["case_time"]) + passed


def set_to(moment: datetime) -> None:
    if moment.tzinfo is None:
        raise ValueError("the time needs a time zone, such as Z")
    clock = {"case_time": moment.isoformat(), "real_time": time.time()}
    # Renamed into place, so nobody reads half a file.
    new = CLOCK_FILE.with_name(f"clock-{os.getpid()}.tmp")
    new.write_text(json.dumps(clock) + "\n", encoding="utf-8")
    new.replace(CLOCK_FILE)


def move(seconds: int) -> None:
    if seconds < 0:
        raise ValueError("the clock only moves forward")
    set_to(now() + timedelta(seconds=seconds))


def text(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat().replace("+00:00", "Z")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start")
    commands.add_parser("set").add_argument("time", type=datetime.fromisoformat)
    commands.add_parser("move").add_argument("seconds", type=int)
    arguments = parser.parse_args()
    if arguments.command == "set":
        set_to(arguments.time)
    elif arguments.command == "move":
        move(arguments.seconds)
    elif not CLOCK_FILE.exists():
        set_to(START)
    print(f"The case clock is at {text(now())}")
