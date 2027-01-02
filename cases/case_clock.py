"""Sets the one clock that the API and the sensors share. They can only read it.

    start          creates it, just after the starting traffic. Keeps an existing one,
                   and lets a held one run again
    set TIME       for example 2026-12-25T09:02:00Z
    move SECONDS   forward only
    hold [TIME]    creates a clock that stands still, at the same time as start or at
                   this one. For an attempt
    pause          holds the clock that is there, for tests that cannot wait
    resume         lets it run again, from the time it has now

The time runs on by itself from the moment it was set. A held clock only moves when it
is moved. It also has the number of a round: the sensor does its background work once in
each round, and not by itself.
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
    clock = _read()
    held = clock["real_time"] is None
    passed = timedelta(seconds=0 if held else time.time() - clock["real_time"])
    return datetime.fromisoformat(clock["case_time"]) + passed


def held_round() -> int | None:
    """The number of the current round, or None while the clock runs."""
    clock = _read()
    return clock["round"] if clock["real_time"] is None else None


def set_to(moment: datetime) -> None:
    """A held clock stays held, in the same round."""
    number = held_round() if CLOCK_FILE.exists() else None
    if number is None:
        _write(moment, {"real_time": time.time()})
    else:
        _write(moment, {"real_time": None, "round": number})


def hold(moment: datetime) -> None:
    _write(moment, {"real_time": None, "round": 0})


def pause() -> None:
    """The sensors keep the number of the last round that they did, also from an earlier
    pause. Real time gives a number that is above all of those.
    """
    if held_round() is None:
        _write(now(), {"real_time": None, "round": time.time_ns() // 1_000_000})


def resume() -> None:
    if held_round() is not None:
        _write(now(), {"real_time": time.time()})


def start_round() -> int:
    """Only for a held clock. The time stays the same."""
    number = held_round() + 1
    _write(now(), {"real_time": None, "round": number})
    return number


def _read() -> dict:
    return json.loads(CLOCK_FILE.read_text(encoding="utf-8"))


def _write(moment: datetime, more: dict) -> None:
    if moment.tzinfo is None:
        raise ValueError("the time needs a time zone, such as Z")
    clock = {"case_time": moment.isoformat(), **more}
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
    commands.add_parser("hold").add_argument(
        "time", nargs="?", type=datetime.fromisoformat, default=START
    )
    commands.add_parser("pause")
    commands.add_parser("resume")
    commands.add_parser("set").add_argument("time", type=datetime.fromisoformat)
    commands.add_parser("move").add_argument("seconds", type=int)
    arguments = parser.parse_args()
    if arguments.command == "set":
        set_to(arguments.time)
    elif arguments.command == "move":
        move(arguments.seconds)
    elif arguments.command == "pause":
        pause()
    elif arguments.command == "resume":
        resume()
    elif CLOCK_FILE.exists():
        if arguments.command == "hold":
            raise SystemExit("There is a case clock already.")
        resume()  # A test run that was killed can have left it held.
    elif arguments.command == "hold":
        hold(arguments.time)
    else:
        set_to(START)
    print(f"The case clock is at {text(now())}")
