"""The days before an attempt, for a case whose case.json has a "history".

    python cases/history.py before     everything until the trouble starts
    python cases/history.py after      the trouble, and everything until the attempt

plan() makes all of it from case.json, and starts nothing, so tests can read it. Each
step is then done on the running sensor, at its own moment of case time.

    start          when the first traffic came. Times are in UTC
    trouble        when the cause began. A healthy sensor has none
    now            when the attempt starts
    changes        harmless changes and single events, each with its "time"
    files-a-day    the fewest and the most, for a day that has files
    more-sources   sources that only some cases have
    goes-on        for a busy sensor: its traffic in every step of the attempt

What a change can be: settings, restart, renew, upgrade (it works), ask (an upgrade that
is refused), file, rates with seconds and files (much traffic), link with minutes, or
percent (one large debug file). Only ordinary traffic, settings and files reach the
sensor. Nothing in them may say what the case is about.
"""

import argparse
import json
import math
import random
import urllib.error
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import authority
import case_clock
from cryptography import x509
from generate_traffic import SOURCES
from heavy_traffic import MORE_SOURCES, at_rates, mix
from ordinary_files import File, Files, in_turn
from plant_fault import (
    HARDWARE,
    PACKAGES,
    add_temporary_file,
    add_to_disk,
    maintenance,
    replace_file,
)
from send_traffic import SENSORS, send, settle, wait_until_settled

CASE = Path("/work/evidence/case/case.json")
DISK_SIZE = 10 * 1024 * 1024  # As in docker-compose.yml. run() checks it.
KEEP_DAYS = 7
SENSOR, OTHER = "sensor-01", "sensor-02"
SMALL_PIECE = 256
# A day without any file, for example a holiday.
QUIET_DAY = 0.12
# The disk is this full when it stops, and debug files never fill it completely.
FULL_PERCENT, MOST_PERCENT = (91, 95), 97


@dataclass(frozen=True)
class Step:
    time: datetime
    what: str
    about: object

    def __str__(self) -> str:
        return f"{self.time:%Y-%m-%d %H:%M:%S} {self.what}"


def when(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def program(version: str) -> dict:
    """As the sensor keeps it, for one that never had another version."""
    installed = [{"version": version, "skipped_checks": []}]
    return {"installed": installed, "running": version}


def sources(case: dict) -> dict[str, dict]:
    """Every source that the sensor knows."""
    more = {*case["history"].get("more-sources", [])}
    if noisy := case["fault"].get("noisy-source"):
        more |= {noisy} - SOURCES.keys()
    return SOURCES | {ip: MORE_SOURCES[ip] for ip in sorted(more)}


def usual(case: dict) -> dict[str, int]:
    return {ip: about["usual_per_second"] for ip, about in sources(case).items()}


def first_batch(case: dict) -> int:
    """Files of much traffic are numbered. Those before the attempt come first."""
    changes = case["history"].get("changes", [])
    return 1 + case["fault"].get("bursts", 0) + sum("rates" in c for c in changes)


def plan(case: dict) -> list[Step]:
    """In order of time. Steps of the same moment keep this order."""
    return Plan(case).steps()


class Plan:
    def __init__(self, case: dict) -> None:
        self.case, self.fault, self.history = case, case["fault"], case["history"]
        self.start, self.now = when(self.history["start"]), when(self.history["now"])
        trouble = self.history.get("trouble")
        self.trouble = when(trouble) if trouble else None
        self.files = Files(case["seed"])
        self.starting = self.files.starting(self.history.get("starting-gap"))
        self.usual = usual(case)
        self._burst = 0

    def rng(self, purpose: str) -> random.Random:
        return random.Random(f"{self.case['seed']} {purpose}")

    def steps(self) -> list[Step]:
        # The bursts first: no ordinary day may send its files in the middle of one.
        given = [*self._trouble(), *self._changes()]
        busy = [step for step in given if step.what == "traffic"]
        found = [*given, *self._ordinary_days(busy)]
        found.sort(key=lambda step: step.time)
        found += self._temporary(found)
        return sorted(found, key=lambda step: step.time)

    # What the case says

    def _changes(self) -> Iterator[Step]:
        for change in self.history.get("changes", []):
            time = when(change["time"])
            if file := change.get("file"):
                yield Step(time, "files", [self._named(file)])
            elif rates := change.get("rates"):
                named = self._named_small(change)
                much = self._much(rates, change["seconds"], named)
                yield Step(time, "traffic", much)
            elif link := change.get("link"):
                yield Step(time, "link", link)
                # Somebody sends a file, and the sensor notices what is wrong.
                size = 12 * 1024
                lost = self.files.next("10.20.0.11", only="text", size=size)
                yield Step(time + timedelta(minutes=2), "files", [lost])
                end = time + timedelta(minutes=change["minutes"])
                yield Step(end, "link", "up")
            else:
                [(what, about)] = ((k, v) for k, v in change.items() if k != "time")
                yield Step(time, what, about)

    def _named(self, file: dict) -> File:
        about = {k: v for k, v in file.items() if k not in ("source", "name", "kind")}
        return self.files.named(file["source"], file["name"], file["kind"], **about)

    def _named_small(self, traffic: dict) -> list[File]:
        """The files that arrive during much traffic, and that the text names."""
        small = {"piece-size": SMALL_PIECE}
        return [self._named({**small, **file}) for file in traffic.get("files", [])]

    def _trouble(self) -> Iterator[Step]:
        fault, time = self.fault, self.trouble
        match fault["fault"]:
            case "disk":
                yield Step(time, "settings", {"temp_file_days": fault["keep-days"]})
            case "traffic":
                yield from self._bursts()
            case "entropy" if size := fault.get("piece-size"):
                change = {"entropy_mode": "per_piece", "entropy_piece_size": size}
                yield Step(time, "settings", change)
            case "entropy" if fault["faulty-version"] != fault["start-version"]:
                yield Step(time, "upgrade", fault["faulty-version"])
            case "connection":
                yield Step(time, "link", fault["link"])
            case "certificate":
                # It was valid until then from the beginning. Nobody changed it.
                yield Step(self.start, "valid until", time)
                yield Step(time, "look", None)
            case "upgrade":
                blocker, version = fault["blocker"], fault["version"]
                if blocker == "interrupted":
                    yield Step(time, "interrupted", version)
                    return
                if blocker == "damaged":
                    yield Step(time, "half a package", version)
                if blocker == "lock":
                    earlier = time - timedelta(minutes=fault["lock-minutes"])
                    yield Step(earlier, "lock", None)
                yield Step(time, "ask", version)

    def _bursts(self) -> Iterator[Step]:
        """Much traffic again and again, until just before the attempt."""
        rng, count = self.rng("bursts"), self.fault["bursts"]
        seconds, rates = self.fault["seconds"], self.fault["rates"]
        last = self.now - timedelta(seconds=seconds + rng.randint(20, 100))
        between = (last - self.trouble) / (count - 1)
        named = self._named_small(self.fault)
        for number in range(count):
            time = self.trouble + between * number
            if 0 < number < count - 1:
                time += between * rng.uniform(-0.3, 0.3)
            size = rng.randint(3_000, 5_000)
            files = named if number == 0 else [self._small(size)]
            much = self._much(rates, seconds, files)
            yield Step(time.replace(microsecond=0), "traffic", much)

    def _small(self, size: int) -> File:
        kinds = {"10.20.0.11": "text", "10.20.0.13": "table"}
        source = self.rng(f"burst {size}").choice(list(kinds))
        about = {"size": size, "piece-size": SMALL_PIECE}
        return self.files.next(source, kinds[source], **about)

    def _much(
        self, rates: dict[str, int], seconds: int, files: list[File] = ()
    ) -> list[dict]:
        """Ordinary files come at the same time, no faster than usual."""
        self._burst += 1
        rng = self.rng(f"burst {self._burst}")
        pieces = at_rates(rng, rates, seconds, self._burst)
        for file in files:
            made = file.pieces()
            a_second = max(1, min(self.usual[file.source], -(-len(made) // seconds)))
            pieces += [{"second": n // a_second, **p} for n, p in enumerate(made)]
        return mix(rng, pieces)

    # What happens by itself

    def _days(self) -> Iterator[datetime]:
        day = self.start.replace(hour=0, minute=0, second=0, microsecond=0)
        while day < self.now:
            yield day
            day += timedelta(days=1)

    def _ordinary_days(self, busy: list[Step]) -> Iterator[Step]:
        rng = self.rng("days")
        low, high = self.history.get("files-a-day", (1, 3))
        opens, others = rng.randint(4, 10), list(self.usual)[4:]
        for day in [*self._days()][1:]:
            quiet, count = rng.random() < QUIET_DAY, rng.randint(low, high)
            second = rng.randint(opens * 3600, (opens + 9) * 3600)
            time = day + timedelta(seconds=second)
            if quiet or not count or time > self.now - timedelta(minutes=6):
                continue
            moments = [step.time for step in busy]
            moments += [self.trouble] if self.trouble else []
            if any(abs(time - moment) < timedelta(minutes=4) for moment in moments):
                time += timedelta(minutes=9)
            files = [self.files.next() for _ in range(count)]
            if rng.random() < 0.25:  # The copies and machines send less often.
                files.append(self.files.next(rng.choice(others)))
            yield Step(time, "files", files)

    def _temporary(self, steps: list[Step]) -> Iterator[Step]:
        """Debug and update files. They come on most days, also before the start."""
        rng, found = self.rng("temporary"), []
        for days in sorted(rng.sample(range(1, 7), rng.randint(1, 3)), reverse=True):
            time = self.start - timedelta(days=days, seconds=rng.randint(0, 40_000))
            folder = rng.choice(("debug", "updates"))
            found.append((time, folder, rng.uniform(0.4, 1.2)))
        for day in [*self._days()][1:]:
            time = day + timedelta(seconds=rng.randint(0, 86_399))
            folder = "updates" if rng.random() < 0.2 else "debug"
            weight, comes = rng.uniform(0.5, 1.5), rng.random() < 0.8
            if comes and time < self.now - timedelta(minutes=6):
                found.append((time, folder, weight))
        percent = rng.uniform(0.6, 3.2)
        if self.fault["fault"] == "disk":
            percent = self._percent_that_fills(steps, found, rng.uniform(*FULL_PERCENT))
        for time, folder, weight in found:
            name = "capture-{}.log" if folder == "debug" else "update-{}.pkg"
            path = f"{folder}/{name.format(f'{time:%Y%m%d-%H%M%S}')}"
            size = int(DISK_SIZE * percent * weight / 100)
            # Those from before the start are there when it starts.
            yield Step(max(time, self.start), "temporary", (path, size, time))

    def _percent_that_fills(
        self, steps: list[Step], found: list[tuple], target: float
    ) -> float:
        """As much each day as it takes to fill the disk at the moment "full".

        So nothing stands out: the files are not larger than before the change. They are
        only kept for longer.
        """
        full = when(self.fault["full"])
        time = max(time for time, _, _ in found if time <= full)
        keep = timedelta(days=self.fault["keep-days"])
        alive = sum(
            weight
            for came, _, weight in found
            if came <= time
            and time - came < keep
            # Older ones had already gone when they began to be kept for longer.
            and self.trouble - came < timedelta(days=self._kept_before())
        )
        collected = sum(len(file.data) for file in self.starting)
        for step in steps:
            if step.what == "files" and step.time < time:
                collected += sum(len(file.data) for file in step.about)
        return (target - 100 * collected / DISK_SIZE) / alive

    def _kept_before(self) -> int:
        """How many days, just before the trouble."""
        days = KEEP_DAYS
        for change in self.history.get("changes", []):
            if when(change["time"]) < self.trouble:
                days = change.get("settings", {}).get("temp_file_days", days)
        return days


# Doing it


def run(case: dict, part: str) -> None:
    the_plan = Plan(case)
    steps, trouble = the_plan.steps(), the_plan.trouble
    wait_until_settled(SENSOR)
    if maintenance(SENSOR, "/health")["disk_size"] != DISK_SIZE:
        raise RuntimeError("the disk has another size than the plan")
    for step in steps:
        if (trouble is None or step.time < trouble) == (part == "before"):
            _advance(step.time)
            ACTIONS[step.what](step.about, the_plan)
            if step.what not in ("files", "traffic", "look"):
                settle(SENSOR)  # send() has done it, and a look is only that.
            print(f"{SENSOR}: {step}", flush=True)
    if part == "after" or trouble is None:
        _advance(the_plan.now)
    settle(SENSOR)
    wait_until_settled(OTHER)


def _advance(moment: datetime) -> None:
    if moment > case_clock.now():
        case_clock.set_to(moment)
        settle(SENSOR)


def _files(files: list[File], the_plan: Plan) -> None:
    send(SENSOR, in_turn(files, the_plan.usual))


def _traffic(pieces: list[dict], _: Plan) -> None:
    send(SENSOR, pieces)


def _post(path: str, body: dict) -> None:
    maintenance(SENSOR, path, body)


def _ask(version: str, _: Plan) -> None:
    try:
        _post("/upgrade", {"version": version})
    except urllib.error.HTTPError as refusal:
        print(f"{SENSOR}: {json.load(refusal)['error']}")
    else:
        raise RuntimeError(f"nothing stopped the upgrade to {version}")


def _link(state: str, _: Plan) -> None:
    replace_file(HARDWARE / SENSOR, state)


def _temporary_file(about: tuple[str, int, datetime], _: Plan) -> None:
    path, size, time = about
    used = maintenance(SENSOR, "/health")["disk_used"]
    if (used + size) * 100 < DISK_SIZE * MOST_PERCENT:
        add_to_disk(SENSOR, path, bytes(size), time)


def _large_file(percent: int, _: Plan) -> None:
    """One debug file that takes the disk to this percentage."""
    used = maintenance(SENSOR, "/health")["disk_used"]
    size = math.ceil(DISK_SIZE * percent / 100) - used
    now = case_clock.now()
    add_temporary_file(SENSOR, "debug", "capture-{}.log", now, size)


def _valid_until(end: datetime, _: Plan) -> None:
    folder = authority.CERTIFICATES / SENSOR
    now = x509.load_pem_x509_certificate((folder / "certificate.pem").read_bytes())
    new = authority.issue(authority.AUTHORITY, SENSOR, now.public_key(), end)
    authority.replace_certificate(folder, new)


def _package(version: str) -> tuple[str, bytes]:
    name = f"arc-sensor-{version}.pkg"
    return f"updates/{name}", (PACKAGES / name).read_bytes()


def _half_a_package(version: str, _: Plan) -> None:
    path, data = _package(version)
    add_to_disk(SENSOR, path, data[: len(data) // 2], case_clock.now())


def _lock(_: None, __: Plan) -> None:
    add_to_disk(SENSOR, "updates/upgrade.lock", b"", case_clock.now())


def _interrupted(version: str, the_plan: Plan) -> None:
    """What a power cut leaves behind just before the last step of an upgrade: the new
    package and version are there, and the old program still runs.
    """
    path, data = _package(version)
    add_to_disk(SENSOR, path, data, case_clock.now())
    file = SENSORS / SENSOR / "program" / "versions.json"
    now = program(the_plan.fault.get("start-version", "1.0.0"))
    if file.exists():
        now = json.loads(file.read_text(encoding="utf-8"))
    now["installed"].append({"version": version, "skipped_checks": []})
    replace_file(file, json.dumps(now))


ACTIONS = {
    "look": lambda _, __: None,
    "files": _files,
    "traffic": _traffic,
    "settings": lambda about, _: _post("/settings", about),
    "restart": lambda service, _: _post("/restart", {"service": service}),
    "renew": lambda _, __: _post("/renew", {}),
    "upgrade": lambda version, _: _post("/upgrade", {"version": version}),
    "ask": _ask,
    "link": _link,
    "percent": _large_file,
    "temporary": _temporary_file,
    "valid until": _valid_until,
    "half a package": _half_a_package,
    "lock": _lock,
    "interrupted": _interrupted,
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("part", choices=("before", "after"))
    part = parser.parse_args().part
    run(json.loads(CASE.read_text(encoding="utf-8")), part)
