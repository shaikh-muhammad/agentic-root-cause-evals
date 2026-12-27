"""One sensor's maintenance service, and the case clock, which is only read."""

import http.client
import json
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

# A renewal can take 10 seconds, and an upgrade scores every file again.
TIMEOUT = 60


class Refused(Exception):
    """The sensor answered, and said no."""


class NoAnswer(Exception):
    """The sensor did not answer, or not in a way that can be read."""


class Sensor:
    def __init__(self, url: str) -> None:
        self._url = url

    def get(self, path: str) -> object:
        return self._call(path, None)

    def post(self, path: str, body: dict) -> dict:
        return self._call(path, json.dumps(body).encode())

    def _call(self, path: str, data: bytes | None) -> object:
        try:
            with urllib.request.urlopen(self._url + path, data, TIMEOUT) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as error:
            refusal = _message(error)
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise NoAnswer(str(error)) from error
        raise Refused(refusal)


def _message(error: urllib.error.HTTPError) -> str:
    try:
        return json.load(error)["error"]
    except (OSError, http.client.HTTPException, ValueError, LookupError) as problem:
        raise NoAnswer(f"HTTP status {error.code}") from problem


def read_clock(file: Path) -> str:
    """The case time now. The file holds a case time and the real moment it was set.

    A held clock has no real moment, and stands still.
    """
    clock = json.loads(file.read_text(encoding="utf-8"))
    held = clock["real_time"] is None
    passed = timedelta(seconds=0 if held else time.time() - clock["real_time"])
    now = datetime.fromisoformat(clock["case_time"]).astimezone(UTC) + passed
    return utc_text(now)


def utc_text(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat().replace("+00:00", "Z")
