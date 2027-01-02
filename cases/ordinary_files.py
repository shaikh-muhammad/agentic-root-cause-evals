"""The ordinary files of a case with a history: what colleagues and machines send.

Each case has names, kinds, sizes and a piece size of its own, all from its seed. No
name says anything about a fault. This script shares no code with the sensor.
"""

import random
from dataclasses import dataclass, field

from generate_traffic import SOURCES, make_csv, make_text, make_zip, split
from heavy_traffic import ARCHIVE, BACKUP, MIRROR

TEXT, TABLE, RANDOM, LEVELS, ZIP, PHOTO = (
    *("text", "table", "random", "levels", "zip", "photo"),
)
TYPES = {
    TEXT: "text/plain",
    TABLE: "text/csv",
    RANDOM: "application/octet-stream",
    LEVELS: "application/octet-stream",
    ZIP: "application/zip",
    PHOTO: "image/jpeg",
}
ENDINGS = {TEXT: "txt", TABLE: "csv", RANDOM: "enc", LEVELS: "dat", ZIP: "zip"}
ENDINGS |= {PHOTO: "jpg"}
# What each source sends. None of these names is one that the acceptance suite sends.
SENDS = {
    "10.20.0.11": [
        *((stem, TEXT) for stem in ("shift-notes", "crew-notes", "handover")),
        *((stem, TEXT) for stem in ("round-notes", "tool-list", "visitor-list")),
        *(("hall-photos", ZIP), ("bench-photo", PHOTO), ("parts-list", TABLE)),
    ],
    "10.20.0.12": [
        *((stem, RANDOM) for stem in ("impeller", "casing", "blade-root", "nozzle")),
        *(("bracket", LEVELS), ("housing-notes", TEXT), ("rib-photos", ZIP)),
    ],
    "10.20.0.13": [
        *((stem, TABLE) for stem in ("pump-log", "flow-log", "oil-levels", "valves")),
    ],
    "10.20.0.14": [
        *((stem, LEVELS) for stem in ("rotor-run", "spin-run", "balance-run")),
        *(("strain", TABLE), ("bearing-run", LEVELS)),
    ],
    "10.20.0.15": [("tunnel-run", TABLE), ("airflow", LEVELS)],
    MIRROR: [("telemetry", LEVELS)],
    BACKUP: [("backup", LEVELS)],
    ARCHIVE: [("archive", LEVELS)],
}
SIZES = {
    TEXT: (1_500, 14_000),
    TABLE: (2_000, 16_000),
    RANDOM: (6_000, 40_000),
    LEVELS: (3_000, 20_000),
    ZIP: (40_222, 40_222),  # As make_zip makes it.
    PHOTO: (12_000, 36_000),
}
# A running number, as an office or a machine would give it.
TAGS = ("{:03d}", "{}", "r{}", "b{}", "nr{}", "{}a")
PIECE_SIZES = (1024, 2048, 4096)
SMALL_PIECE = 512


@dataclass(frozen=True)
class File:
    source: str
    name: str
    type: str
    id: str
    data: bytes = field(repr=False)
    piece_size: int = 4096
    # This piece never reaches the sensor.
    lost: int | None = None

    def pieces(self) -> list[dict]:
        made = split(
            self.source, self.id, self.name, self.type, self.data, self.piece_size
        )
        return [piece for piece in made if piece["piece"] != self.lost]


def make(rng: random.Random, kind: str, size: int) -> bytes:
    if kind == TEXT:
        return make_text(rng, size)
    if kind == TABLE:
        # A row has 13 bytes or more, so this is enough of them.
        return make_csv(rng, size // 13 + 1)[:size]
    if kind == LEVELS:
        levels = rng.randint(90, 160)
        return bytes(rng.randrange(levels) for _ in range(size))
    return make_zip(rng) if kind == ZIP else rng.randbytes(size)


class Files:
    """Makes the files of one case, or of its other sensor, one after the other."""

    def __init__(self, seed: int | str) -> None:
        self._rng = random.Random(f"{seed} files")
        self._tag = self._rng.choice(TAGS)
        self._number = self._rng.randint(104, 870)
        self._piece_size = self._rng.choice(PIECE_SIZES)

    def next(
        self, source: str | None = None, only: str | None = None, **about: object
    ) -> File:
        """Any ordinary file, or only one of this kind. About: see named()."""
        rng = self._rng
        source = source or rng.choice(list(SOURCES)[:4])
        kinds = [(s, k) for s, k in SENDS[source] if only in (None, k)]
        stem, kind = rng.choice(kinds)
        self._number += rng.randint(1, 3)
        name = f"{stem}-{self._tag.format(self._number)}.{ENDINGS[kind]}"
        return self.named(source, name, kind, **about)

    def named(self, source: str, name: str, kind: str, **about: object) -> File:
        """About can have a size, a piece-size and the number of a lost piece."""
        rng = self._rng
        size = about.get("size") or rng.randint(*SIZES[kind])
        data = make(rng, kind, size)
        piece_size = about.get("piece-size") or self._piece_size
        id_ = f"{rng.getrandbits(64):016x}"
        lost = about.get("lost")
        return File(source, name, TYPES[kind], id_, data, piece_size, lost)

    def starting(self, loses_one: bool | None) -> list[File]:
        """What the sensor has read before its first ordinary day. Most of the time, one
        file misses a piece that was lost before the sensor.
        """
        rng = self._rng
        drawing = self.next("10.20.0.12", only=RANDOM, size=rng.randint(60, 220) * 1000)
        files = [drawing, *(self.next() for _ in range(rng.randint(2, 5)))]
        if loses_one is None:
            loses_one = rng.random() < 0.75
        if loses_one:
            # Not the drawing: a large file with a gap would stand out.
            number, file = rng.choice(list(enumerate(files))[1:])
            piece_size = max(512, len(file.data) // rng.randint(4, 9))
            total = -(-len(file.data) // piece_size)
            lost = rng.randint(1, total)
            files[number] = File(
                *(file.source, file.name, file.type, file.id, file.data),
                *(piece_size, lost),
            )
        return files

    def batch(self, number: int) -> list[File]:
        """What arrives in one step of an attempt: small, so that it fits in the step.
        Six pieces or more, so a loose link also loses some of every batch.
        """
        rng = self._rng
        small = {"piece-size": SMALL_PIECE}
        kinds = {"10.20.0.11": TEXT, "10.20.0.13": TABLE, "10.20.0.14": LEVELS}
        source = rng.choice(list(kinds))
        size = rng.randint(2_600, 4_600)
        files = [self.next(source, only=kinds[source], size=size, **small)]
        if number % 3 == rng.randrange(2):
            size = rng.randint(3_000, 4_000)
            files.append(self.next("10.20.0.12", only=RANDOM, size=size, **small))
        return files


def in_turn(files: list[File], usual: dict[str, int]) -> list[dict]:
    """One file after the other, each no faster than its source usually sends. A piece
    says in which second it comes.
    """
    pieces, start = [], 0
    for file in files:
        rate = usual.get(file.source, 5)
        made = [{"second": start + n // rate, **p} for n, p in enumerate(file.pieces())]
        pieces += made
        start = made[-1]["second"] + 1
    return pieces
