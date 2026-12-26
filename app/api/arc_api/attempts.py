"""Saved attempts: one JSON file each, mounted read-only."""

import json
import os
from pathlib import Path

from arc_api.models import Attempt

FOLDER = Path(os.environ.get("ARC_ATTEMPTS_DIR", "/attempts"))


def load_all() -> list[Attempt]:
    return [_load(path) for path in sorted(FOLDER.glob("*.json"))]


def for_sensor(sensor_id: str) -> list[Attempt]:
    return [attempt for attempt in load_all() if attempt.sensor_id == sensor_id]


def _load(path: Path) -> Attempt:
    try:
        return Attempt(id=path.stem, **json.loads(path.read_text(encoding="utf-8")))
    except (TypeError, ValueError) as error:
        raise ValueError(f"Bad attempt file {path.name}: {error}") from error
