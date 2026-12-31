"""Makes everything that one attempt at a case needs, from the seed in its case.json.

A case.json holds:
    seed     for all generated data
    text     what the customer noticed. It is all that the agent gets
    fault    the options of plant_fault.py, for example {"fault": "entropy"}. Its
             "start-version" is not one of them: see versions.json below
    answer   the cause, the accepted outcome (repair, escalate or none) and the repair

Beside it, proof.json says which lines or readings prove the cause: a list of proofs.
One of them is enough, and it needs all of its items. An item is a line with this ID and
this text, both as regular expressions.

    OUT/traffic/                 what the sensor replays when it starts
    OUT/sensor-02/traffic/       the same for the other sensor
    OUT/arrivals/arrivals.jsonl  what arrives later: one batch of pieces per line
    OUT/after.jsonl              what goes on arriving after the attempt, the same way
    OUT/originals/               never shown to the sensor
    OUT/fault.txt                the options of plant_fault.py, one per line
    OUT/versions.json            only with a "start-version": the program that the
                                 sensor has before it starts and gets its first file
"""

import argparse
import json
import random
from pathlib import Path

from generate_traffic import SOURCES, generate, make_csv, make_text, split
from heavy_traffic import MIRROR, MORE_SOURCES, heavy, mix

# One for each allowed call: 15 checks, 3 repairs and 3 runbook searches.
BATCHES = 21
# Six pieces for each file, so a loose link also loses some of every batch.
SIZE, CSV_ROWS, PIECE_SIZE = 3072, 200, 512
ENCRYPTED_EVERY = 3
# Too much traffic does not stop by itself. This is how long it lasts in every step.
HEAVY_SECONDS = 6
AFTER = 4
# Added to the seed, so the two sensors do not have the same files.
OTHER_SENSOR = 100_000


def arrivals(seed: int) -> list[list[dict]]:
    """Small ordinary files from known sources."""
    rng = random.Random(f"{seed} arrivals")
    return [
        [
            piece
            for source, name, type_, data in _files(rng, number)
            for piece in split(
                source, f"{rng.getrandbits(64):016x}", name, type_, data, PIECE_SIZE
            )
        ]
        for number in range(1, BATCHES + 1)
    ]


def with_fault(case: dict, batches: list[list[dict]], first: int) -> list[list[dict]]:
    """A fault that is traffic goes on in every batch. The others need nothing here."""
    if case["fault"]["fault"] != "traffic":
        return batches
    kind, noisy = case["fault"]["traffic"], case["fault"].get("noisy-source", MIRROR)
    rng = random.Random(f"{case['seed']} heavy {first}")
    mixed = []
    for number, batch in enumerate(batches, start=first):
        ordinary = [{"second": n, **piece} for n, piece in enumerate(batch)]
        more = heavy(rng, kind, HEAVY_SECONDS, number, noisy)
        mixed.append(mix(rng, more + ordinary))
    return mixed


def _files(rng: random.Random, number: int) -> list[tuple[str, str, str, bytes]]:
    if number % 2:
        name, data = f"shift-notes-{number:02d}.txt", make_text(rng, SIZE)
        files = [("10.20.0.11", name, "text/plain", data)]
    else:
        name, data = f"pump-readings-{number:02d}.csv", make_csv(rng, CSV_ROWS)
        files = [("10.20.0.13", name, "text/csv", data)]
    if number % ENCRYPTED_EVERY == 0:
        name, type_ = f"impeller-{number:02d}.enc", "application/octet-stream"
        files.append(("10.20.0.12", name, type_, rng.randbytes(SIZE)))
    return files


def fault_options(case: dict) -> list[str]:
    options = {**case["fault"], "seed": case["seed"]}
    options.pop("start-version", None)
    return [text for name, value in options.items() for text in (f"--{name}", value)]


def program(version: str) -> dict:
    """As the sensor keeps it, for one that never had another version."""
    installed = [{"version": version, "skipped_checks": []}]
    return {"installed": installed, "running": version}


def prepare(case: dict, out: Path) -> None:
    generate(case["seed"], out)
    generate(case["seed"] + OTHER_SENSOR, out / "sensor-02")
    if (noisy := case["fault"].get("noisy-source")) in MORE_SOURCES:
        known = json.dumps(SOURCES | {noisy: MORE_SOURCES[noisy]}, indent=2) + "\n"
        (out / "traffic" / "sources.json").write_text(known, encoding="utf-8")
    folder = out / "arrivals"
    folder.mkdir(parents=True, exist_ok=True)
    batches = with_fault(case, arrivals(case["seed"]), first=1)
    _write_batches(folder / "arrivals.jsonl", batches)
    after = with_fault(case, [[] for _ in range(AFTER)], first=BATCHES + 1)
    _write_batches(out / "after.jsonl", after)
    options = "".join(f"{option}\n" for option in fault_options(case))
    (out / "fault.txt").write_text(options, encoding="utf-8")
    if version := case["fault"].get("start-version"):
        text = json.dumps(program(version))
        (out / "versions.json").write_text(text, encoding="utf-8")


def _write_batches(file: Path, batches: list[list[dict]]) -> None:
    lines = [json.dumps(batch) + "\n" for batch in batches]
    file.write_text("".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("case", type=Path, help="its case.json")
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    prepare(json.loads(arguments.case.read_text(encoding="utf-8")), arguments.out)
