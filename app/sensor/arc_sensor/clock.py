"""The sensor's only source of time. Nothing else may read the system clock."""

from datetime import UTC, datetime


class Clock:
    """Follows the traffic, so the same traffic always gives the same times."""

    def __init__(self) -> None:
        self._now: datetime | None = None

    def set(self, time: str) -> None:
        parsed = datetime.fromisoformat(time)
        if parsed.tzinfo is None:
            raise ValueError(f"time has no time zone: {time!r}")
        self._now = parsed.astimezone(UTC)

    def now(self) -> str:
        if self._now is None:
            raise RuntimeError("the clock has not been set")
        return self._now.isoformat().replace("+00:00", "Z")
