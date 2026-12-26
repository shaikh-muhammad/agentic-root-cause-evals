"""Sends the sensor's full state to the API, again and again.

Every report holds everything, so a missed one loses nothing. File contents are
never sent.
"""

import http.client
import json
import time
import urllib.request

from arc_sensor import __version__
from arc_sensor.health import health
from arc_sensor.store import Store

SECONDS_BETWEEN_REPORTS = 5
RECENT_LOG_LINES = 50


def build_report(sensor_id: str, name: str, store: Store) -> dict:
    return {
        "id": sensor_id,
        "name": name,
        "version": __version__,
        "health": health(store),
        "files": store.files(),
        "logs": store.logs(RECENT_LOG_LINES),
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


def keep_reporting(intake_url: str, sensor_id: str, name: str, store: Store) -> None:
    # Printed, not written to the sensor log: that is about the sensor's own work.
    working = None
    while True:
        try:
            send(intake_url, build_report(sensor_id, name, store))
        except (OSError, http.client.HTTPException) as error:
            if working is not False:
                print(f"reporting failed, will keep trying: {error}")
            working = False
        else:
            if not working:
                print("reporting works")
            working = True
        time.sleep(SECONDS_BETWEEN_REPORTS)
