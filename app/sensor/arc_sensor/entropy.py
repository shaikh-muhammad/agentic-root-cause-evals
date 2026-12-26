"""Shannon entropy in bits per byte (R10)."""

import math
from collections import Counter


def entropy(data: bytes) -> float:
    """Entropy over the whole of data, rounded to two decimals."""
    return round(_bits(data), 2)


def average_entropy(data: bytes, piece_size: int) -> float:
    """The average entropy of the pieces of data. Small pieces give a low answer."""
    pieces = [data[i : i + piece_size] for i in range(0, len(data), piece_size)]
    if not pieces:
        return 0.0
    return round(math.fsum(map(_bits, pieces)) / len(pieces), 2)


def score(data: bytes, mode: str, piece_size: int) -> float:
    return average_entropy(data, piece_size) if mode == "per_piece" else entropy(data)


def _bits(data: bytes) -> float:
    total = len(data)
    # log2(total / n) is never negative, so the result is never -0.0.
    return math.fsum(n / total * math.log2(total / n) for n in Counter(data).values())
