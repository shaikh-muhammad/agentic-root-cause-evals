"""Checks that the history of a case is true: the log and scores an attempt starts with.

    python -m tests.histories.check      in an attempt that has just started

scripts/test-histories.sh runs it for every case. It follows the log line by line, and
knows at each line which version and settings the sensor had. Then:

- every score in the log is what that version gives with those settings
- a version runs only from the start of the case, or from the line that says so
- while the link is down, no file starts, grows complete or is missed
- times never go backwards, and none is before the traffic or after the case time
- at the end, the version, settings and scores are those that the log leads to
- the cause of the case is the first one, as DECISIONS section 25 defines it
- the text says which version a stopped upgrade has to reach. Only where the old version
  scores files wrongly it does not have to: then nothing but the upgrade is a repair
- what the text says about the sensor is true: claims.py

The scores are calculated here, from the collected files. The sensor's own calculation
is not used, only its list of which version has which settings built in.
"""

import json
import math
import re
import sys
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from arc_sensor.releases import FIRST, RELEASES

from tests.histories.claims import wrong_claims

EVIDENCE = Path("/work/evidence")
SENSORS = Path("/sensors")
ID, OTHER = "sensor-01", "sensor-02"

SCORE = re.compile(
    r"(file-\d+) (?:complete: (\d+) bytes|scored again:?),? ?entropy (\d+\.\d\d)"
)
STARTED = re.compile(r"program (\S+) started")
SWITCHED = re.compile(
    r"upgraded from (?P<old>\S+) to (?P<new>\S+)"
    r"|Rolled back from (?P<old_2>\S+)\. (?P<new_2>\S+) is installed and running\."
)
UNFINISHED = re.compile(r"upgrade to \S+ is unfinished: .*\. (\S+) is still running")
DOWN, BACK = "the link went down", "the link came back"
ARRIVED = re.compile(
    r"file-\d+ (started|complete): .*|missed a file from .*|dropping pieces, .*"
)
SETTING = re.compile(r"setting (entropy_\w+) changed from (.+) to (.+)")
# The faults that can stop an upgrade, and what the sensor then says.
STOPS_AN_UPGRADE = {
    "disk_full": "of the disk is free",
    "expired_certificate": "the certificate expired",
}


def entropy(data: bytes) -> float:
    counts, total = Counter(data).values(), len(data)
    return -math.fsum(n / total * math.log2(n / total) for n in counts) + 0.0


def score(data: bytes, version: str, settings: dict) -> float:
    """What this version gives with these settings."""
    settings = settings | RELEASES[version].built_in
    size = len(data)
    if settings["entropy_mode"] == "per_piece":
        size = settings["entropy_piece_size"]
    parts = [data[at : at + size] for at in range(0, len(data), size)]
    return round(math.fsum(map(entropy, parts)) / len(parts), 2)


def problems(
    start_version: str, sensor: dict, read: Callable[[str], bytes], since: str
) -> list[str]:
    """Sensor is one of the two in start.json. Read gives a file by its path. Since is
    when its first traffic came.
    """
    found: list[str] = []
    files = {file["id"]: file for file in sensor["files"] if "id" in file}
    contents = {
        id_: read(file["path"]) for id_, file in files.items() if file["complete"]
    }
    version, scores, link = start_version, {}, BACK
    settings = {"entropy_mode": "whole_file", "entropy_piece_size": 4096}
    before = datetime.fromisoformat(since)

    for line in sensor["logs"]:
        id_, message = line["id"], line["message"]
        time = datetime.fromisoformat(line["time"])
        if time < before:
            found.append(f"{id_}: the time goes back, to {line['time']}")
        before = max(before, time)

        if message in (DOWN, BACK):
            if message == link:
                found.append(f"{id_}: {message}, for the second time")
            link = message
        if link == DOWN and ARRIVED.fullmatch(message):
            found.append(f"{id_}: something arrived, but the link is down")

        if match := STARTED.fullmatch(message):
            found.append(
                f"{id_}: {match[1]} starts only now, at {line['time']}. The case says "
                f"that {start_version} runs from the start"
            )
            version = match[1]
        elif match := SWITCHED.fullmatch(message):
            old, new = match["old"] or match["old_2"], match["new"] or match["new_2"]
            if old != version:
                found.append(f"{id_}: it leaves {old}, but {version} was running")
            version = new
        elif match := UNFINISHED.fullmatch(message):
            if match[1] != version:
                found.append(f"{id_}: {match[1]} runs, but {version} was running")
        elif match := SETTING.fullmatch(message):
            name, old, new = match[1], json.loads(match[2]), json.loads(match[3])
            if settings[name] != old:
                found.append(f"{id_}: {name} was {settings[name]}, not {old}")
            settings[name] = new
        elif match := SCORE.fullmatch(message):
            file, size, logged = match[1], match[2], float(match[3])
            if file not in contents:
                found.append(f"{id_}: {file} has a score, but it is not complete")
                continue
            right = score(contents[file], version, settings)
            if logged != right:
                found.append(
                    f"{id_}: {file} has {logged:.2f}, but {version} gives {right:.2f}"
                )
            if size and int(size) != len(contents[file]):
                found.append(f"{id_}: {file} has {len(contents[file])} bytes")
            scores[file] = logged

    if before > datetime.fromisoformat(sensor["time"]):
        found.append(f"the last line is later than now, {sensor['time']}")
    if sensor["version"]["running"] != version:
        running = sensor["version"]["running"]
        found.append(f"at the end {running} runs, but the log leads to {version}")
    for name, value in settings.items():
        if sensor["settings"][name] != value:
            found.append(f"at the end {name} is not {value}, as the log says")
    for id_, data in contents.items():
        stored, right = files[id_]["entropy"], score(data, version, settings)
        if not stored == right == scores.get(id_):
            found.append(
                f"at the end {id_} has {stored}, the log says {scores.get(id_)} and "
                f"{version} gives {right:.2f}"
            )
    if not scores:
        found.append("no file has a score, so nothing is proven")
    return found


def other_cause(case: dict, sensor: dict, read: Callable[[str], bytes]) -> list[str]:
    """What the state at the start says against the cause of the case."""
    cause, stopped = case["answer"]["cause"], sensor["version"]["upgrade"]
    scores_are_wrong = any(
        file["entropy"] != round(entropy(read(file["path"])), 2)
        for file in sensor["files"]
        if file.get("complete")
    )
    first = "wrong_entropy" if scores_are_wrong else None
    if stopped:
        reason = stopped["reason"]
        others = [name for name, text in STOPS_AN_UPGRADE.items() if text in reason]
        first = others[0] if others else "failed_upgrade"
    found = []
    if first and cause != first:
        found.append(f"the cause is {cause}, but the first one is {first}")
    if not first and cause in ("failed_upgrade", "wrong_entropy"):
        found.append(f"the cause is {cause}, but nothing on the sensor shows it")
    if not first and cause == "no_fault":
        found += [
            f"the cause is no_fault, but the check {check['name']} fails: "
            f"{check['reading']}"
            for check in sensor["health"]["checks"]
            if check["result"] != "ok"
        ]
    if stopped and stopped["state"] == "failed":
        needed = f"The customer needs version {stopped['version']} on this sensor."
        if needed not in case["text"] and not scores_are_wrong:
            found.append(f"the text does not say: {needed}")
    return found


def main() -> int:
    case = json.loads((EVIDENCE / "case" / "case.json").read_text("utf-8"))
    start = json.loads((EVIDENCE / "start.json").read_text("utf-8"))
    versions = {ID: case["fault"].get("start-version", FIRST), OTHER: FIRST}
    traffic = {ID: EVIDENCE / "traffic", OTHER: EVIDENCE / OTHER / "traffic"}
    count, found = Counter(), []
    for sensor, version in versions.items():

        def read(path: str, disk: Path = SENSORS / sensor / "disk") -> bytes:
            return (disk / path).read_bytes()

        with (traffic[sensor] / "traffic.jsonl").open(encoding="utf-8") as lines:
            since = json.loads(next(lines))["time"]
        seen = start[sensor]
        new = problems(version, seen, read, since)
        if sensor == ID:
            new += other_cause(case, seen, read)
            if "claims" in case:
                new += wrong_claims(
                    case, seen, lambda file: round(entropy(read(file["path"])), 2)
                )
        found += [f"{sensor} {problem}" for problem in new]
        count["lines"] += len(seen["logs"])
        count["scores"] += sum(
            bool(SCORE.fullmatch(line["message"])) for line in seen["logs"]
        )
    for problem in found:
        print(f"  {problem}")
    print(f"{count['lines']} lines, {count['scores']} scores, {len(found)} problems")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
