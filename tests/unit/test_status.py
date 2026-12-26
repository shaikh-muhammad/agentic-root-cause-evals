from datetime import UTC, datetime, timedelta

import pytest
from arc_api.status import status, with_status

REPORTED = datetime(2026, 12, 25, 9, 2, tzinfo=UTC)
OK = {"name": "disk", "result": "ok", "reading": "2% used"}
FAILED = {"name": "dropped traffic", "result": "failed", "reading": "1 piece"}


@pytest.mark.req("R2")
@pytest.mark.parametrize(
    ("seconds", "checks", "expected"),
    [
        (0, [OK], "healthy"),
        (59, [OK], "healthy"),
        (60, [OK], "offline"),
        (0, [OK, FAILED], "degraded"),
        (59, [FAILED, OK], "degraded"),
        (60, [OK, FAILED], "offline"),
    ],
)
def test_status(seconds, checks, expected):
    now = REPORTED + timedelta(seconds=seconds)

    assert status(REPORTED, checks, now) == expected


@pytest.mark.req("R2")
def test_disk_use_just_below_the_limit_is_not_rounded_up():
    health = {"disk_used": 7_999, "disk_size": 10_000, "checks": [OK]}
    sensor = {"last_report_at": REPORTED.isoformat(), "health": health}

    assert with_status(sensor, REPORTED)["disk_used_percent"] == 79
