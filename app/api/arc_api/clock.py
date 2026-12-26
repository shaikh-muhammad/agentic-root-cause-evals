"""The API's only source of time. Nothing else may read the system clock.

The case clock is a file that the API can only read. It holds a case time and the
real moment it was set, and the case time runs on from there.
"""

import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

CLOCK_FILE = Path(os.environ.get("ARC_CLOCK_FILE", "/clock/clock.json"))


def now() -> datetime:
    try:
        clock = json.loads(CLOCK_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RuntimeError("There is no case clock. Run: make start") from None
    passed = timedelta(seconds=time.time() - clock["real_time"])
    case_time = datetime.fromisoformat(clock["case_time"]).astimezone(UTC)
    return (case_time + passed).replace(microsecond=0)
