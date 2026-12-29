"""Writes the demo traffic, and the original files it was made from.

The same seed always gives the same bytes. This script shares no code with the
sensor, so the originals can be used to check the sensor independently.

    OUT/traffic/traffic.jsonl   what the sensor replays
    OUT/traffic/sources.json    what each source is, and what it usually sends
    OUT/originals/              never shown to the sensor
"""

import argparse
import base64
import io
import json
import random
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

START = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)
PIECE_SIZE = 4096
DUPLICATES = 3
# Every source that demo traffic can come from, also traffic that is sent later.
SOURCES = {
    "10.20.0.11": {"name": "Office file server", "usual_per_second": 10},
    "10.20.0.12": {"name": "Design workstation", "usual_per_second": 10},
    "10.20.0.13": {"name": "Pump controller", "usual_per_second": 5},
    "10.20.0.14": {"name": "Rotor test bench", "usual_per_second": 10},
    "10.20.0.66": {
        "name": "Telemetry mirror, a second copy of 10.20.0.13",
        "usual_per_second": 5,
    },
}
WORDS = (
    "valve pump north south gate shift crew note check pressure reading normal steady "
    "panel morning evening replaced filter tested sealed before after the and with was"
).split()


def make_text(rng: random.Random, size: int) -> bytes:
    text = ""
    while len(text) < size:
        text += " ".join(rng.choices(WORDS, k=10)).capitalize() + ".\n"
    return text[:size].encode()


def make_csv(rng: random.Random, rows: int) -> bytes:
    lines = ["row,pump,pressure"]
    lines += [
        f"{n},pump-{rng.randint(1, 9)},{rng.randint(100, 999)}" for n in range(rows)
    ]
    return ("\n".join(lines) + "\n").encode()


def make_zip(rng: random.Random) -> bytes:
    # Stored, not deflated: deflate output can differ between zlib versions. The
    # random contents stand for photos, which are already compressed.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for name in ("intake-1.jpg", "intake-2.jpg"):
            archive.writestr(zipfile.ZipInfo(name), rng.randbytes(20_000))
    return buffer.getvalue()


def split(
    source: str,
    file_id: str,
    name: str,
    type_: str,
    data: bytes,
    piece_size: int = PIECE_SIZE,
) -> list[dict]:
    chunks = [data[i : i + piece_size] for i in range(0, len(data), piece_size)]
    return [
        {
            "source": source,
            "file_id": file_id,
            "name": name,
            "type": type_,
            "piece": number,
            "pieces": len(chunks),
            "data": base64.b64encode(chunk).decode(),
        }
        for number, chunk in enumerate(chunks, start=1)
    ]


def generate(seed: int, out: Path) -> None:
    rng = random.Random(seed)
    originals = [
        ("10.20.0.11", "a1", "shift-notes.txt", "text/plain", make_text(rng, 20_000)),
        (
            "10.20.0.12",
            "b1",
            "impeller-design.enc",
            "application/octet-stream",
            rng.randbytes(200 * 1024),
        ),
        ("10.20.0.11", "a2", "intake-photos.zip", "application/zip", make_zip(rng)),
        ("10.20.0.13", "c1", "pump-readings.csv", "text/csv", make_csv(rng, 1_200)),
    ]

    pieces = [piece for original in originals for piece in split(*original)]
    # One file loses a middle piece.
    pieces = [p for p in pieces if (p["file_id"], p["piece"]) != ("c1", 3)]
    # Shuffling mixes the files together and puts their pieces out of order.
    rng.shuffle(pieces)
    for _ in range(DUPLICATES):
        position = rng.randrange(len(pieces))
        pieces.insert(rng.randint(position + 1, len(pieces)), pieces[position])

    originals_dir = out / "originals"
    originals_dir.mkdir(parents=True, exist_ok=True)
    for _, _, name, _, data in originals:
        (originals_dir / name).write_bytes(data)

    traffic_dir = out / "traffic"
    traffic_dir.mkdir(parents=True, exist_ok=True)
    with (traffic_dir / "traffic.jsonl").open("w", encoding="utf-8") as traffic:
        for second, piece in enumerate(pieces):
            time = (START + timedelta(seconds=second)).isoformat()
            line = {"time": time.replace("+00:00", "Z"), **piece}
            traffic.write(json.dumps(line) + "\n")
    text = json.dumps(SOURCES, indent=2) + "\n"
    (traffic_dir / "sources.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    generate(arguments.seed, arguments.out)
