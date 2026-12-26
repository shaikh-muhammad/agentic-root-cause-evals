"""The API's only source of time. Nothing else may read the system clock."""

from datetime import UTC, datetime


def now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)
