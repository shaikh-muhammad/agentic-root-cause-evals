"""Repeats the calls of a saved attempt on a fresh sensor, and compares the two logs.

It runs in the agent's container, with no AI. Its settings are those of the tool server,
and ARC_REPLAY_PAUSE: real seconds to wait before each call. Everything must be the same
except the real time, so any difference fails the replay.
"""

import json
import os
import sys
import time
from itertools import zip_longest
from pathlib import Path

from agent.tools.__main__ import attempt_from
from agent.tools.attempt import Attempt

SAVED = Path("/saved/log.jsonl")
CALLS = ("call", "refusal", "report")
REAL_TIME = ("real_time", "duration_ms")


def read(file: Path) -> list[dict]:
    lines = file.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def repeat(saved: list[dict], attempt: Attempt, pause: float = 0) -> None:
    for event in saved:
        if event["event"] in CALLS:
            time.sleep(pause)
            attempt.call(event["tool"], _arguments(event))


def _arguments(event: dict) -> dict:
    if event["event"] != "report":
        return event["arguments"]
    # Added by the tool server when it accepted the report.
    report = dict(event["report"])
    del report["evidence_verified"]
    return report


def differences(saved: list[dict], now: list[dict]) -> list[str]:
    """Every difference, each with the step it is in."""
    found = []
    for old, new in zip_longest(saved, now):
        place = _place(old or new)
        if old is None or new is None:
            found.append(f"{place}: only in the {'saved' if old else 'new'} log")
            continue
        for name in dict.fromkeys([*old, *new]):
            before, after = old.get(name), new.get(name)
            if name in REAL_TIME or before == after:
                continue
            if name == "result" and isinstance(before, str) and isinstance(after, str):
                found += _lines(place, before, after)
            else:
                found.append(f"{place}: {name}\n  saved {before!r}\n  now   {after!r}")
    return found


def _place(event: dict) -> str:
    if event["event"] in CALLS:
        return f"step {event['number']} ({event['tool']})"
    number = event.get("number", event.get("proposal"))
    return event["event"] if number is None else f"{event['event']} {number}"


def _lines(place: str, before: str, after: str) -> list[str]:
    pairs = zip_longest(before.split("\n"), after.split("\n"))
    return [
        f"{place}: result, line {number}\n  saved {old!r}\n  now   {new!r}"
        for number, (old, new) in enumerate(pairs, start=1)
        if old != new
    ]


def main() -> None:
    saved = read(SAVED)
    attempt = attempt_from(os.environ)
    repeat(saved, attempt, float(os.environ.get("ARC_REPLAY_PAUSE", "0")))
    attempt.close()
    found = differences(saved, read(Path("/log/log.jsonl")))
    calls = sum(event["event"] in CALLS for event in saved)
    if not calls:
        sys.exit("FAILED: the saved log has no calls")
    if found:
        print("\n".join(found))
        sys.exit(f"FAILED: {len(found)} differences in {calls} calls")
    print(f"SAME: {calls} calls, {len(saved)} events, 0 differences")


if __name__ == "__main__":
    main()
