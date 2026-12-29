"""Sends a file to a running sensor, as numbered pieces.

The case clock moves forward by the time the traffic takes, so new traffic always
comes after everything the sensor has already seen.
"""

import argparse
import json
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import case_clock
from generate_traffic import split

SENSORS = Path("/sensors")
PIECES_PER_SECOND = 10


def send(sensor: str, pieces: list[dict], per_second: int = PIECES_PER_SECOND) -> None:
    """Waits until the sensor has read everything."""
    wait_until_settled(sensor)
    start = case_clock.now()
    last = max(_second(piece, n, per_second) for n, piece in enumerate(pieces))
    case_clock.move(last + 1)
    waiting = put_in_inbox(sensor, pieces, start, per_second)
    settle(sensor)
    for _ in range(600):
        if not waiting.exists():
            return
        time.sleep(0.1)
    raise TimeoutError(f"{sensor} did not read its new traffic within 60 seconds")


def put_in_inbox(
    sensor: str, pieces: list[dict], start: datetime, per_second: int
) -> Path:
    """Renamed into place, so the sensor never reads half a file.

    A piece can have a "second" of its own, counted from the start. It stays here.
    """
    lines = []
    for n, piece in enumerate(pieces):
        moment = start + timedelta(seconds=_second(piece, n, per_second))
        sent = {name: value for name, value in piece.items() if name != "second"}
        lines.append(json.dumps({"time": case_clock.text(moment), **sent}))
    # The name puts traffic in order of time, and says nothing about its purpose.
    name = f"{start:%Y%m%dT%H%M%S}-{uuid.uuid4().hex}"
    new = SENSORS / sensor / "inbox" / f"{name}.tmp"
    new.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return new.rename(new.with_suffix(".jsonl"))


def _second(piece: dict, n: int, per_second: int) -> int:
    return piece.get("second", n // per_second)


def settle(sensor: str, seconds: float = 50) -> None:
    """With a held clock: one more round of the sensor's background work, until it is
    done. With a clock that runs it does nothing, because the sensor works by itself.
    """
    if case_clock.held_round() is None:
        return
    wait_until_settled(sensor, seconds)
    case_clock.start_round()
    wait_until_settled(sensor, seconds)


def wait_until_settled(sensor: str, seconds: float = 50) -> None:
    """With a held clock: until the current round is done. Call it before any change, or
    the round could still see the change.

    The reporter works last in a round, so its mark means that nothing is left to do.
    """
    number = case_clock.held_round()
    if number is None:
        return
    end = time.monotonic() + seconds
    mark = SENSORS / sensor / "rounds" / "reporter"
    while not mark.exists() or int(mark.read_text(encoding="utf-8")) < number:
        if time.monotonic() > end:
            raise TimeoutError(f"{sensor} did not finish round {number} in time")
        time.sleep(0.02)


def send_file(sensor: str, source: str, name: str, type_: str, data: bytes) -> None:
    send(sensor, split(source, uuid.uuid4().hex, name, type_, data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sensor", required=True)
    parser.add_argument("--source", default="10.20.0.11")
    parser.add_argument("--type", required=True)
    parser.add_argument("file", type=Path)
    arguments = parser.parse_args()
    send_file(
        arguments.sensor,
        arguments.source,
        arguments.file.name,
        arguments.type,
        arguments.file.read_bytes(),
    )
    print(f"{arguments.sensor} has read {arguments.file.name}")
