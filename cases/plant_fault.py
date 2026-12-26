"""Plants one fault in a running sensor.

The sensor gets only ordinary files, traffic and settings. Nothing in them may say
that a fault was planted.
"""

import argparse
import json
import os
import random
import urllib.request
import uuid
from datetime import timedelta
from pathlib import Path

import case_clock
from generate_traffic import split
from send_traffic import SENSORS, send, send_file

ORIGINALS = Path("/work/evidence/planted")

DISK_TARGET_PERCENT = 94
# Folder, name, age in days and share of the space. All are younger than the 7 days
# that the sensor keeps them.
DISK_FILES = [
    ("debug", "capture-{}.log", 2, 0.25),
    ("debug", "capture-{}.log", 4, 0.20),
    ("debug", "capture-{}.log", 6, 0.15),
    ("updates", "update-{}.pkg", 5, 0.20),
    ("updates", "update-{}.pkg", 6, 0.20),
]

NOISY_SOURCE = "10.20.0.66"
NOISY_PIECES_PER_SECOND = 250
NOISY_SECONDS = 10
NOISY_PIECE_SIZE = 128

ENTROPY_PIECE_SIZE = 256
RANDOM_FILE = "rotor-assembly.enc"
RANDOM_SIZE = 200 * 1024


def disk(sensor: str) -> list[str]:
    health = maintenance(sensor, "/health")
    target = health["disk_size"] * DISK_TARGET_PERCENT // 100
    space = target - health["disk_used"]
    if space <= 0:
        return ["changed nothing: the disk is already that full"]
    done = []
    for folder, pattern, days, share in DISK_FILES:
        moment = case_clock.now() - timedelta(days=days)
        name = pattern.format(f"{moment:%Y%m%d-%H%M%S}")
        size = int(space * share)
        # Finished outside the disk, so the sensor sees it only with its right age.
        new = SENSORS / sensor / "inbox" / f"{uuid.uuid4().hex}.tmp"
        new.write_bytes(bytes(size))
        os.utime(new, (moment.timestamp(), moment.timestamp()))
        new.rename(SENSORS / sensor / "disk" / folder / name)
        done.append(f"added {folder}/{name}: {size} bytes, {days} days old")
    return done


def traffic(sensor: str) -> list[str]:
    # One file per second, and every piece of it arrives in that second.
    rng = random.Random(1)
    pieces = [
        piece
        for n in range(NOISY_SECONDS)
        for piece in split(
            NOISY_SOURCE,
            uuid.uuid4().hex,
            f"telemetry-{n + 1:02d}.dat",
            "application/octet-stream",
            rng.randbytes(NOISY_PIECES_PER_SECOND * NOISY_PIECE_SIZE),
            NOISY_PIECE_SIZE,
        )
    ]
    send(sensor, pieces, NOISY_PIECES_PER_SECOND)
    return [
        f"sent {len(pieces)} pieces from {NOISY_SOURCE}: "
        f"{NOISY_PIECES_PER_SECOND} per second for {NOISY_SECONDS} seconds"
    ]


def entropy(sensor: str) -> list[str]:
    changes = {"entropy_mode": "per_piece", "entropy_piece_size": ENTROPY_PIECE_SIZE}
    maintenance(sensor, "/settings", changes)
    data = random.Random(1).randbytes(RANDOM_SIZE)
    original = ORIGINALS / sensor / RANDOM_FILE
    original.parent.mkdir(parents=True, exist_ok=True)
    original.write_bytes(data)
    send_file(sensor, "10.20.0.14", RANDOM_FILE, "application/octet-stream", data)
    return [
        f"changed settings: {json.dumps(changes)}",
        f"sent {RANDOM_FILE}: {len(data)} random bytes",
        f"kept the original in {original.relative_to('/work')}",
    ]


def maintenance(sensor: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    url = f"http://{sensor}-maintenance:9000{path}"
    with urllib.request.urlopen(url, data, timeout=30) as answer:
        return json.load(answer)


FAULTS = {"disk": disk, "traffic": traffic, "entropy": entropy}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fault", required=True, choices=FAULTS)
    parser.add_argument("--sensor", required=True)
    arguments = parser.parse_args()
    for line in FAULTS[arguments.fault](arguments.sensor):
        print(f"{arguments.sensor}: {line}")
