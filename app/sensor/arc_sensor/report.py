"""Sends the sensor's full state to the API, again and again.

Every report holds everything, so a missed one loses nothing. File contents are
never sent.
"""

import http.client
import json
import time
import urllib.request
from pathlib import Path

from arc_sensor import __version__
from arc_sensor.replay import FILES_JSON, SENSOR_LOG

SECONDS_BETWEEN_REPORTS = 5
RECENT_LOG_LINES = 50
LOG_FIELDS = ("id", "time", "level", "message")


def build_report(sensor_id: str, name: str, data_dir: Path) -> dict:
    lines = (data_dir / SENSOR_LOG).read_text(encoding="utf-8").splitlines()
    return {
        "id": sensor_id,
        "name": name,
        "version": __version__,
        "files": json.loads((data_dir / FILES_JSON).read_text(encoding="utf-8")),
        "logs": [
            dict(zip(LOG_FIELDS, line.split(" ", 3), strict=True))
            for line in lines[-RECENT_LOG_LINES:]
        ],
    }


def send(intake_url: str, report: dict) -> None:
    request = urllib.request.Request(
        f"{intake_url}/reports",
        data=json.dumps(report).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    # Certificate checks belong here, as the context argument.
    with urllib.request.urlopen(request, timeout=5):
        pass


def keep_reporting(intake_url: str, sensor_id: str, name: str, data_dir: Path) -> None:
    # Printed, not written to the sensor log: that depends only on the traffic.
    working = None
    while True:
        try:
            send(intake_url, build_report(sensor_id, name, data_dir))
        except (OSError, http.client.HTTPException) as error:
            if working is not False:
                print(f"reporting failed, will keep trying: {error}")
            working = False
        else:
            if not working:
                print("reporting works")
            working = True
        time.sleep(SECONDS_BETWEEN_REPORTS)
