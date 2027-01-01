"""More traffic than a sensor has room for: from one noisy source, or a genuine rise.

It goes on during and after an attempt, so the same code makes the traffic that a fault
starts with and the traffic that follows. The same random numbers give the same bytes.
"""

import random

from generate_traffic import make_csv, make_text, split

PIECE_SIZE = 128
MIRROR, BACKUP, ARCHIVE = "10.20.0.66", "10.20.0.77", "10.20.0.88"
# Only a case that has one of these sources lists it, so the others stay the same.
MORE_SOURCES = {
    BACKUP: {
        "name": "Backup server, a second copy of 10.20.0.11",
        "usual_per_second": 10,
    },
    ARCHIVE: {
        "name": "Archive copy, a second copy of 10.20.0.12",
        "usual_per_second": 8,
    },
    "10.20.0.15": {"name": "Wind tunnel logger", "usual_per_second": 5},
}
# Pieces per second. A sensor has room for 50. The mirror usually sends 5. The
# genuine ones usually send 10, 10, 5 and 10, and all of them grew together.
RATES = {
    "noisy": {MIRROR: 80},
    "genuine": {
        "10.20.0.11": 25,
        "10.20.0.12": 25,
        "10.20.0.13": 12,
        "10.20.0.14": 25,
    },
}
NAMES = {
    "10.20.0.11": ("shift-report-{:02d}.txt", "text/plain"),
    "10.20.0.12": ("casing-drawing-{:02d}.enc", "application/octet-stream"),
    "10.20.0.13": ("pump-log-{:02d}.csv", "text/csv"),
    "10.20.0.14": ("rotor-run-{:02d}.dat", "application/octet-stream"),
    MIRROR: ("telemetry-{:02d}.dat", "application/octet-stream"),
    BACKUP: ("backup-{:02d}.dat", "application/octet-stream"),
    ARCHIVE: ("archive-{:02d}.dat", "application/octet-stream"),
}


def heavy(
    rng: random.Random, kind: str, seconds: int, number: int, noisy: str = MIRROR
) -> list[dict]:
    """One file from each source. Each piece says in which second it comes."""
    rates = {noisy: RATES["noisy"][MIRROR]} if kind == "noisy" else RATES[kind]
    return at_rates(rng, rates, seconds, number)


def at_rates(
    rng: random.Random, rates: dict[str, int], seconds: int, number: int
) -> list[dict]:
    """The same for any rates. A case with a history has its own."""
    pieces = []
    for source, rate in rates.items():
        name, type_ = NAMES[source]
        data = _data(rng, type_, seconds * rate * PIECE_SIZE)
        file_id = f"{rng.getrandbits(64):016x}"
        made = split(source, file_id, name.format(number), type_, data, PIECE_SIZE)
        pieces += [{"second": n // rate, **piece} for n, piece in enumerate(made)]
    return pieces


def mix(rng: random.Random, pieces: list[dict]) -> list[dict]:
    """In order of time. Within a second they are mixed, so each source loses some."""
    pieces = list(pieces)
    rng.shuffle(pieces)
    return sorted(pieces, key=lambda piece: piece["second"])


def _data(rng: random.Random, type_: str, size: int) -> bytes:
    if type_ == "text/plain":
        return make_text(rng, size)
    if type_ == "text/csv":
        # A row has 13 bytes or more, so this is enough of them.
        return make_csv(rng, size // 13 + 1)[:size]
    return rng.randbytes(size)
