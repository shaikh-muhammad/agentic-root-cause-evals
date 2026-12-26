"""Replays a traffic file and rebuilds the files in it (R9).

The traffic file is JSON Lines, one piece per line, in order of arrival. File names
and types are untrusted: they are stored as text and never used as a path.
"""

import base64
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from arc_sensor.clock import Clock
from arc_sensor.entropy import entropy

FILES_JSON = "files.json"
SENSOR_LOG = "sensor.log"
CONTENT_DIR = "files"


@dataclass
class File:
    id: str
    name: str
    type: str
    total: int
    # Kept after the file is complete, to compare late duplicates.
    pieces: dict[int, bytes] = field(default_factory=dict)
    entropy: float | None = None

    @property
    def complete(self) -> bool:
        return len(self.pieces) == self.total

    def record(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "size": sum(len(data) for data in self.pieces.values()),
            "complete": self.complete,
            "entropy": self.entropy,
        }


class Log:
    def __init__(self, out: TextIO, clock: Clock) -> None:
        self._out = out
        self._clock = clock
        self._count = 0

    def write(self, level: str, message: str) -> None:
        self._count += 1
        self._out.write(
            f"log-{self._count:04d} {self._clock.now()} {level} {message}\n"
        )


def replay(traffic_file: Path, data_dir: Path) -> None:
    """Replaces what is in data_dir with the result of replaying traffic_file."""
    content_dir = data_dir / CONTENT_DIR
    (data_dir / FILES_JSON).unlink(missing_ok=True)
    shutil.rmtree(content_dir, ignore_errors=True)
    content_dir.mkdir(parents=True)

    files: dict[tuple[str, str], File] = {}
    clock = Clock()
    with (
        traffic_file.open(encoding="utf-8") as traffic,
        (data_dir / SENSOR_LOG).open("w", encoding="utf-8") as log_file,
    ):
        log = Log(log_file, clock)
        for line_number, line in enumerate(traffic, start=1):
            piece = json.loads(line)
            clock.set(piece["time"])
            _receive(piece, line_number, files, content_dir, log)
        if not files:
            raise ValueError(f"no usable pieces in {traffic_file}")
        for file in files.values():
            if not file.complete:
                log.write(
                    "WARNING",
                    f"{file.id} incomplete: "
                    f"{len(file.pieces)} of {file.total} pieces received",
                )
        log.write("INFO", f"replay finished: {len(files)} files")

    # Written last: once it exists, the replay is finished.
    records = [file.record() for file in files.values()]
    (data_dir / FILES_JSON).write_text(
        json.dumps(records, indent=2) + "\n", encoding="utf-8"
    )


def _receive(
    piece: dict,
    line_number: int,
    files: dict[tuple[str, str], File],
    content_dir: Path,
    log: Log,
) -> None:
    number, total = piece["piece"], piece["pieces"]
    if not 1 <= number <= total:
        log.write(
            "WARNING", f"traffic line {line_number} ignored: piece number out of range"
        )
        return

    key = (piece["source"], piece["file_id"])
    file = files.get(key)
    if file is None:
        file = File(f"file-{len(files) + 1:04d}", piece["name"], piece["type"], total)
        files[key] = file
        log.write("INFO", f"{file.id} started: {total} pieces expected")
    elif (piece["name"], piece["type"], total) != (file.name, file.type, file.total):
        log.write(
            "WARNING",
            f"{file.id} piece {number} ignored: "
            "its name, type or total differs from the first piece",
        )
        return

    data = base64.b64decode(piece["data"], validate=True)
    if number in file.pieces:
        if data != file.pieces[number]:
            log.write(
                "WARNING",
                f"{file.id} piece {number} arrived again with different data: "
                "kept the first",
            )
        return

    file.pieces[number] = data
    if file.complete:
        content = b"".join(file.pieces[n] for n in range(1, total + 1))
        file.entropy = entropy(content)
        (content_dir / f"{file.id}.bin").write_bytes(content)
        log.write(
            "INFO",
            f"{file.id} complete: {len(content)} bytes, entropy {file.entropy:.2f}",
        )
