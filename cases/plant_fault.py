"""Plants one fault in a running sensor.

The sensor gets only ordinary files, traffic, settings and certificates, and its link
can change. Nothing in them may say that a fault was planted.

"none" plants nothing, for an attempt with a healthy sensor.

Only the cases use --keep-days, --days-ago, --traffic, --noisy-source, --piece-size,
--faulty-version, --lock-minutes, --more-files and --then-wait. "make break" does not.

Only "make break" and a test use --start-version. It changes the program of a sensor
that already has files, and the sensor logs that. A case never does this: its start
version runs before the first file arrives. See prepare_case.py.

With --faulty-version, wrong scores come from that version of the program, and no
setting changes. The sensor is upgraded to it, unless it already starts with it.
"""

import argparse
import json
import os
import random
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import authority
import case_clock
from cryptography import x509
from generate_traffic import make_csv, make_text, split
from heavy_traffic import MIRROR, MORE_SOURCES, NAMES, heavy, mix
from send_traffic import SENSORS, send, send_file, settle, wait_until_settled

ORIGINALS = Path("/work/evidence/planted")
PACKAGES = Path("/work/app/sensor/arc_sensor/releases")
HARDWARE = Path("/hardware")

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

# With --keep-days: the setting was changed --days-ago, and these files came since.
KEPT_FILES = [
    ("updates", "update-{}.pkg", 18, 0.20),
    ("debug", "capture-{}.log", 14, 0.20),
    ("updates", "update-{}.pkg", 10, 0.15),
    ("debug", "capture-{}.log", 6, 0.25),
    ("debug", "capture-{}.log", 2, 0.20),
]

GENUINE_SECONDS = 10

# With --more-files: ordinary small files from colleagues, after the fault or during it.
PLACES = ("north", "south", "gate")
MORE_FILE_SIZE, MORE_CSV_ROWS, MORE_PIECE_SIZE = 3072, 200, 512
MORE_PER_SECOND = 6

NOISY_PIECES_PER_SECOND = 250
NOISY_SECONDS = 10
NOISY_PIECE_SIZE = 128

ENTROPY_PIECE_SIZE = 256
RANDOM_FILE = "rotor-assembly.enc"
RANDOM_SIZE = 200 * 1024

BLOCKERS = ("damaged", "skipped", "interrupted", "lock")
# The upgrade fault can start from the first two.
UPGRADE_FROM = ("0.9.0", "1.0.0")
START_VERSIONS = (*UPGRADE_FROM, "1.2.0", "1.3.0")
LOCK_MINUTES = 90


def space_to_fill(sensor: str) -> int:
    health = maintenance(sensor, "/health")
    target = health["disk_size"] * DISK_TARGET_PERCENT // 100
    return target - health["disk_used"]


def disk(sensor: str) -> list[str]:
    space, now = space_to_fill(sensor), case_clock.now()
    if space <= 0:
        return ["changed nothing: the disk is already that full"]
    return [
        add_temporary_file(sensor, folder, pattern, now - timedelta(days=days), size)
        for folder, pattern, days, size in _sizes(DISK_FILES, space)
    ]


def disk_kept_longer(
    sensor: str, keep_days: int, days_ago: int, seed: int
) -> list[str]:
    """Temporary files are kept for longer, so they pile up until the disk is full.

    The clock moves from file to file. So the sensor sees the disk fill up, and logs
    that collection stopped on the day it did.
    """
    change = {"temp_file_days": keep_days}
    maintenance(sensor, "/settings", change)
    done = [f"changed settings: {json.dumps(change)}, {days_ago} days ago"]
    end = case_clock.now() + timedelta(days=days_ago)
    for folder, pattern, days, size in _sizes(KEPT_FILES, space_to_fill(sensor)):
        case_clock.set_to(end - timedelta(days=days))
        done.append(add_temporary_file(sensor, folder, pattern, case_clock.now(), size))
        settle(sensor)
    case_clock.set_to(end)
    settle(sensor)
    rng = random.Random(seed)
    for source, name, type_, data in (
        ("10.20.0.11", "shift-notes-00.txt", "text/plain", make_text(rng, 3072)),
        ("10.20.0.13", "pump-readings-00.csv", "text/csv", make_csv(rng, 200)),
    ):
        send_file(sensor, source, name, type_, data)
        done.append(f"sent {name}, which the full disk misses")
    return done


def _sizes(files: list[tuple], space: int) -> list[tuple]:
    return [(*file, int(space * share)) for *file, share in files]


def add_temporary_file(
    sensor: str, folder: str, pattern: str, moment: datetime, size: int
) -> str:
    path = f"{folder}/{pattern.format(f'{moment:%Y%m%d-%H%M%S}')}"
    add_to_disk(sensor, path, bytes(size), moment)
    return f"added {path}: {size} bytes"


def genuine_traffic(sensor: str, seed: int) -> list[str]:
    """All known sources send more than usual, and none of them stands out."""
    rng = random.Random(seed)
    pieces = mix(rng, heavy(rng, "genuine", GENUINE_SECONDS, number=0))
    send(sensor, pieces)
    return [f"sent {len(pieces)} pieces from 4 sources in {GENUINE_SECONDS} seconds"]


def ordinary_files(seed: int, count: int) -> list[tuple[str, str, str, bytes]]:
    """Shift notes and pump readings in turn, one of each for every place."""
    rng, files = random.Random(f"{seed} more files"), []
    for number in range(count):
        place = PLACES[number // 2]
        if number % 2:
            name, data = f"pump-readings-{place}.csv", make_csv(rng, MORE_CSV_ROWS)
            files.append(("10.20.0.13", name, "text/csv", data))
        else:
            name, data = f"shift-notes-{place}.txt", make_text(rng, MORE_FILE_SIZE)
            files.append(("10.20.0.11", name, "text/plain", data))
    return files


def send_more_files(sensor: str, seed: int, count: int) -> list[str]:
    done = []
    for source, name, type_, data in ordinary_files(seed, count):
        id_ = uuid.uuid4().hex
        send(sensor, split(source, id_, name, type_, data, MORE_PIECE_SIZE))
        done.append(f"sent {name}: {len(data)} bytes")
    return done


def with_more_files(noise: list[dict], seed: int, count: int) -> list[dict]:
    """They come during the noise, one after the other. Each piece has its second."""
    pieces = [
        {"second": n // NOISY_PIECES_PER_SECOND, **piece}
        for n, piece in enumerate(noise)
    ]
    for start, (source, name, type_, data) in enumerate(ordinary_files(seed, count)):
        id_ = uuid.uuid4().hex
        pieces += [
            {"second": start + n // MORE_PER_SECOND, **piece}
            for n, piece in enumerate(
                split(source, id_, name, type_, data, NOISY_PIECE_SIZE)
            )
        ]
    return mix(random.Random(f"{seed} mix"), pieces)


def traffic(
    sensor: str, seed: int, source: str = MIRROR, more_files: int = 0
) -> list[str]:
    # One file per second, and every piece of it arrives in that second.
    rng = random.Random(seed)
    pieces = [
        piece
        for n in range(NOISY_SECONDS)
        for piece in split(
            source,
            uuid.uuid4().hex,
            NAMES[source][0].format(n + 1),
            "application/octet-stream",
            rng.randbytes(NOISY_PIECES_PER_SECOND * NOISY_PIECE_SIZE),
            NOISY_PIECE_SIZE,
        )
    ]
    done = [
        f"sent {len(pieces)} pieces from {source}: "
        f"{NOISY_PIECES_PER_SECOND} per second for {NOISY_SECONDS} seconds"
    ]
    if more_files:
        pieces = with_more_files(pieces, seed, more_files)
        done.append(f"sent {more_files} ordinary files at the same time")
    send(sensor, pieces, NOISY_PIECES_PER_SECOND)
    return done


def entropy(
    sensor: str,
    seed: int,
    piece_size: int = ENTROPY_PIECE_SIZE,
    faulty_version: str | None = None,
) -> list[str]:
    if faulty_version is None:
        changes = {"entropy_mode": "per_piece", "entropy_piece_size": piece_size}
        maintenance(sensor, "/settings", changes)
        done = [f"changed settings: {json.dumps(changes)}"]
    elif maintenance(sensor, "/version")["running"] == faulty_version:
        done = [f"{faulty_version} runs from the start"]
    else:
        maintenance(sensor, "/upgrade", {"version": faulty_version})
        done = [f"upgraded it to {faulty_version}"]
    data = random.Random(seed).randbytes(RANDOM_SIZE)
    original = ORIGINALS / sensor / RANDOM_FILE
    original.parent.mkdir(parents=True, exist_ok=True)
    original.write_bytes(data)
    send_file(sensor, "10.20.0.14", RANDOM_FILE, "application/octet-stream", data)
    return [
        *done,
        f"sent {RANDOM_FILE}: {len(data)} random bytes",
        f"kept the original in {original.relative_to('/work')}",
    ]


def connection(sensor: str, link: str, seed: int) -> list[str]:
    replace_file(HARDWARE / sensor, link)
    done = [f"the link is {link}"]
    if link == "loose":
        text = make_text(random.Random(seed), 48 * 1024)
        send_file(sensor, "10.20.0.11", "shift-log.txt", "text/plain", text)
        done.append(f"sent shift-log.txt: {len(text)} bytes of text")
    return done


def certificate(sensor: str) -> list[str]:
    """A real certificate for the sensor's own key, at its last moment."""
    folder = authority.CERTIFICATES / sensor
    now = x509.load_pem_x509_certificate((folder / "certificate.pem").read_bytes())
    end = case_clock.now()
    new = authority.issue(authority.AUTHORITY, sensor, now.public_key(), end)
    authority.replace_certificate(folder, new)
    return [f"its certificate expired at {case_clock.text(end)}"]


def upgrade(sensor: str, blocker: str, lock_minutes: int = LOCK_MINUTES) -> list[str]:
    state = maintenance(sensor, "/version")
    if state["upgrade"] or state["installed"] not in UPGRADE_FROM:
        raise SystemExit(
            f"{sensor}: changed nothing. This needs a sensor that runs 1.0.0 with no "
            "stopped upgrade. Run: make clean"
        )
    after = {release["needs"]: release["version"] for release in state["releases"]}
    target = after[state["running"]]
    now = case_clock.now()
    name = f"arc-sensor-{target}.pkg"
    package = (PACKAGES / name).read_bytes()
    if blocker == "interrupted":
        # What a power cut leaves behind just before the last step of an upgrade. By
        # then the package is on the disk.
        add_to_disk(sensor, f"updates/{name}", package, now)
        installed = [state["running"], target]
        save_program(sensor, installed, state["running"])
        return [f"{target} is installed, but {state['running']} is still running"]
    if blocker == "damaged":
        add_to_disk(sensor, f"updates/{name}", package[: len(package) // 2], now)
        done = [f"added half of updates/{name}"]
    elif blocker == "lock":
        age = timedelta(minutes=lock_minutes)
        add_to_disk(sensor, "updates/upgrade.lock", b"", now - age)
        done = [f"added updates/upgrade.lock, {lock_minutes} minutes old"]
    else:
        target, done = after[target], []
    try:
        maintenance(sensor, "/upgrade", {"version": target})
    except urllib.error.HTTPError as refusal:
        answer = json.load(refusal)["error"]
        return [*done, f"asked for {target}. The sensor answered: {answer}"]
    raise RuntimeError(f"{sensor} was upgraded to {target}, and nothing stopped it")


def start_at(sensor: str, version: str) -> list[str]:
    """Makes it a sensor that runs this version and has no earlier one."""
    state = maintenance(sensor, "/version")
    if state["upgrade"]:
        raise SystemExit(f"{sensor}: changed nothing. An upgrade has stopped.")
    started = f"program {version} started"

    def times_started() -> int:
        logs = maintenance(sensor, "/logs?lines=999999999")
        return sum(line["message"] == started for line in logs)

    expected = times_started() + (state["running"] != version)
    save_program(sensor, [version], version)
    settle(sensor)  # With a held clock, the sensor sees it only in a new round.
    # The sensor logs this when it has scored its files again, with this version.
    for _ in range(300):
        if times_started() == expected:
            return [f"it now runs {version}, with no earlier version"]
        time.sleep(0.1)
    raise TimeoutError(f"{sensor} did not start {version} within 30 seconds")


def save_program(sensor: str, installed: list[str], running: str) -> None:
    """The installed versions, newest last. An unfinished upgrade still runs the old."""
    versions = [{"version": version, "skipped_checks": []} for version in installed]
    program = {"installed": versions, "running": running}
    file = SENSORS / sensor / "program" / "versions.json"
    replace_file(file, json.dumps(program))


def add_to_disk(sensor: str, path: str, data: bytes, moment: datetime) -> None:
    # Finished outside the disk, so the sensor sees it only with its right age.
    new = SENSORS / sensor / "inbox" / f"{uuid.uuid4().hex}.tmp"
    new.write_bytes(data)
    os.utime(new, (moment.timestamp(), moment.timestamp()))
    new.rename(SENSORS / sensor / "disk" / path)


def replace_file(path: Path, text: str) -> None:
    """Renamed into place, so the sensor never reads half a file."""
    new = path.with_name(f"{path.name}.new")
    new.write_text(text, encoding="utf-8")
    new.replace(path)


def maintenance(sensor: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    url = f"http://{sensor}-maintenance:9000{path}"
    with urllib.request.urlopen(url, data, timeout=30) as answer:
        return json.load(answer)


FAULTS = ("disk", "traffic", "entropy", "connection", "certificate", "upgrade")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fault", required=True, choices=(*FAULTS, "none"))
    parser.add_argument("--sensor", required=True)
    parser.add_argument("--link", default="down", choices=("down", "loose"))
    parser.add_argument("--blocker", default="damaged", choices=BLOCKERS)
    parser.add_argument("--start-version", choices=START_VERSIONS)
    parser.add_argument("--seed", type=int, default=1, help="for the data it sends")
    parser.add_argument("--keep-days", type=int, help="for disk: why it filled up")
    parser.add_argument("--days-ago", type=int, help="since when, with --keep-days")
    parser.add_argument("--traffic", default="noisy", choices=("noisy", "genuine"))
    parser.add_argument(
        "--noisy-source", default=MIRROR, choices=(MIRROR, *MORE_SOURCES)
    )
    parser.add_argument("--piece-size", type=int, default=ENTROPY_PIECE_SIZE)
    parser.add_argument("--faulty-version", choices=START_VERSIONS)
    parser.add_argument("--lock-minutes", type=int, default=LOCK_MINUTES)
    parser.add_argument("--more-files", type=int, default=0, choices=range(7))
    parser.add_argument("--then-wait", type=int, default=0, help="seconds of case time")
    arguments = parser.parse_args()
    sensor, done = arguments.sensor, []
    wait_until_settled(sensor)
    if arguments.start_version:
        done += start_at(sensor, arguments.start_version)
    match arguments.fault:
        case "disk" if arguments.keep_days:
            how = (arguments.keep_days, arguments.days_ago, arguments.seed)
            done += disk_kept_longer(sensor, *how)
        case "disk":
            done += disk(sensor)
        case "traffic" if arguments.traffic == "genuine":
            done += genuine_traffic(sensor, arguments.seed)
        case "traffic":
            how = (arguments.noisy_source, arguments.more_files)
            done += traffic(sensor, arguments.seed, *how)
        case "entropy":
            how = (arguments.piece_size, arguments.faulty_version)
            done += entropy(sensor, arguments.seed, *how)
        case "connection":
            done += connection(sensor, arguments.link, arguments.seed)
        case "certificate":
            done += certificate(sensor)
        case "upgrade":
            done += upgrade(sensor, arguments.blocker, arguments.lock_minutes)
        case "none":
            done.append("no fault was planted")
    if arguments.more_files and arguments.fault != "traffic":
        settle(sensor)  # First it notices the fault, then the files come.
        done += send_more_files(sensor, arguments.seed, arguments.more_files)
    if arguments.then_wait:
        settle(sensor)
        case_clock.move(arguments.then_wait)
    settle(sensor)  # So that its background work has also seen the change.
    for line in done:
        print(f"{sensor}: {line}")
