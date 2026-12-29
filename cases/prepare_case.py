"""Makes everything that one attempt at a case needs, from the seed in its case.json.

A case.json holds:
    seed     for all generated data
    text     what the customer noticed. It is all that the agent gets
    fault    the options of plant_fault.py, for example {"fault": "entropy"}
    answer   the cause, the accepted outcome (repair, escalate or none) and the repair

    OUT/traffic/                 what the sensor replays when it starts
    OUT/arrivals/arrivals.jsonl  what arrives later: one batch of pieces per line
    OUT/originals/               never shown to the sensor
    OUT/fault.txt                the options of plant_fault.py, one per line
"""

import argparse
import json
import random
from pathlib import Path

from generate_traffic import generate, make_csv, make_text, split

# One for each allowed call: 15 checks, 3 repairs and 3 runbook searches.
BATCHES = 21
# Six pieces for each file, so a loose link also loses some of every batch.
SIZE, CSV_ROWS, PIECE_SIZE = 3072, 200, 512
ENCRYPTED_EVERY = 3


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
    return [text for name, value in options.items() for text in (f"--{name}", value)]


def prepare(case: dict, out: Path) -> None:
    generate(case["seed"], out)
    folder = out / "arrivals"
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(batch) + "\n" for batch in arrivals(case["seed"])]
    (folder / "arrivals.jsonl").write_text("".join(lines), encoding="utf-8")
    options = "".join(f"{option}\n" for option in fault_options(case))
    (out / "fault.txt").write_text(options, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("case", type=Path, help="its case.json")
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    prepare(json.loads(arguments.case.read_text(encoding="utf-8")), arguments.out)
