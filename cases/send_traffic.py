"""Sends a file to a running sensor, as numbered pieces.

The case clock moves forward by the time the traffic takes, so new traffic always
comes after everything the sensor has already seen.
"""

import argparse
import json
import math
import time
import uuid
from datetime import timedelta
from pathlib import Path

import case_clock
from generate_traffic import split

SENSORS = Path("/sensors")
PIECES_PER_SECOND = 10


def send(sensor: str, pieces: list[dict], per_second: int = PIECES_PER_SECOND) -> None:
    """Waits until the sensor has read everything."""
    start = case_clock.now()
    case_clock.move(math.ceil(len(pieces) / per_second))
    lines = [
        json.dumps(
            {
                "time": case_clock.text(start + timedelta(seconds=n // per_second)),
                **piece,
            }
        )
        for n, piece in enumerate(pieces)
    ]
    # The name puts traffic in order of time, and says nothing about its purpose.
    name = f"{start:%Y%m%dT%H%M%S}-{uuid.uuid4().hex}"
    new = SENSORS / sensor / "inbox" / f"{name}.tmp"
    new.write_text("\n".join(lines) + "\n", encoding="utf-8")
    waiting = new.rename(new.with_suffix(".jsonl"))
    for _ in range(600):
        if not waiting.exists():
            return
        time.sleep(0.1)
    raise TimeoutError(f"{sensor} did not read its new traffic within 60 seconds")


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
