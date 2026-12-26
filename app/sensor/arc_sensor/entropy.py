"""Shannon entropy in bits per byte (R10)."""

import math
from collections import Counter


def entropy(data: bytes) -> float:
    """Entropy over the whole of data, rounded to two decimals."""
    total = len(data)
    # log2(total / n) is never negative, so the result is never -0.0.
    return round(
        math.fsum(n / total * math.log2(total / n) for n in Counter(data).values()), 2
    )
