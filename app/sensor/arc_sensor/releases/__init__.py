"""The releases the sensor knows, and its own local store of packages.

The releases are invented. Nothing here uses the internet.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Release:
    # The version that must be running before the upgrade. A sensor can also start on
    # any version.
    needs: str | None
    # The checksum of its package. None: the store has no package of it.
    sha256: str | None
    # These replace the sensor's settings, so no setting can change them.
    built_in: dict[str, Any] = field(default_factory=dict)


# The faulty calculation. A random-looking file scores too low to raise an alert.
PER_PIECE = {"entropy_mode": "per_piece", "entropy_piece_size": 256}

FIRST = "1.0.0"
RELEASES = {
    "0.9.0": Release(None, None, PER_PIECE),
    "1.0.0": Release(
        "0.9.0", "ecf815ed16142132b3564c0bb2349a35558fda5c362f4fe0199fafd4b39098c2"
    ),
    "1.1.0": Release(
        "1.0.0", "4d2102563c6a29195e06fabe101514a21c0d860ea302173e91355356e2e9ed54"
    ),
    "1.2.0": Release(
        "1.1.0", "a2bf6bbf39dfddf0667d37ad6bb910a2a0342ef3cca09645687aaefb627be7ba"
    ),
    "1.3.0": Release(
        "1.2.0",
        "fe3f5ac9ce5b23a1bdcefc2928ef01a045d90ff4e50ee43b0a584c659d1bab5b",
        PER_PIECE,
    ),
}


def package_name(version: str) -> str:
    return f"arc-sensor-{version}.pkg"


def stored_package(version: str) -> Path:
    return Path(__file__).with_name(package_name(version))
