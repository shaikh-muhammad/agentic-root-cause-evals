"""Handles one case with fixed rules and no AI, to compare the agent with.

RULES says everything it knows: what a careful beginner with a checklist would do. It
takes the first check of the sensor that fails. If all pass, it calculates the entropy
of three files again. It tries the repairs of that line from left to right, and looks
again after each one. It says "fixed" only if the fault is gone. If nothing helps, it
escalates.

    Failed check     Cause                Repairs, in this order
    disk             disk_full            put_setting_back, delete_temporary_file
    dropped traffic  too_much_traffic     put_setting_back, limit_noisy_source
    version          failed_upgrade       do_what_the_sensor_says, roll_back
    certificate      expired_certificate  correct_the_clock, renew_certificate
    link             connection_fault     none, a person has to look
    (scores differ)  wrong_entropy        put_setting_back, undo_the_upgrade
    (nothing)        no_fault             none

It never forces an upgrade, switches off a check, resets a counter or deletes a
collected file. It gets the same tools, limits, approvals and log as the agent, without
the runbook, and only the text that the agent would get. It does not see the case.

make baseline CASE=practice-01 saves a run in results/baseline/, in the format that
results/README.md describes, with "source": "scripted". There is no stream.jsonl,
because Claude Code did not run. "checksums" also has "baseline": the SHA-256 of this
file.

Changed on 2026-12-29, after a practice run and before any official case existed, for
the same reason that the agent's tool was fixed: the script could not win for a reason
that had nothing to do with its rules.
- When it looks for the last changed setting, it ignores its own changes. Before, it
  took its own repair for the fault and undid it.
- Traffic counts as repaired when the dropped total has not risen in three checks in a
  row. Its 15 checks cannot cover the 5 minutes that the sensor's own check looks at.
"""

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial

from agent.tools.__main__ import attempt_from
from agent.tools.attempt import Attempt
from agent.tools.catalog import LIMITS, TOOLS

LINE = re.compile(r"^\[([\w.-]+)\] (.*)$", re.MULTILINE)
CHANGE = re.compile(r"\S+ [A-Z]+ setting (\w+) changed from (.+) to (.+)")
FILE = re.compile(
    r'path (".*"), name ".*", type ".*", source ".*", (\d+) bytes, '
    r"complete, entropy ([\d.]+), .*"
)
TEMPORARY = re.compile(r'path (".*"), (\d+) bytes, modified \S+')
SOURCE = re.compile(
    r'(".*") is (?:".*", usually (\d+) per second|unknown, usual rate unknown)\. '
    r"Last 5 minutes: .* Busiest second: (\d+) at \S+"
)

# "Far above its usual rate", and an old lock. Round numbers, chosen before any run.
NOISY = 10
OLD = timedelta(hours=1)
CLOCKS_DIFFER = timedelta(minutes=1)
CHECKS_WITHOUT_DROPS = 3
KINDS = {tool.name: tool.kind for tool in TOOLS}

Call = tuple[str, dict]


class GiveUp(Exception):
    """No check or repair is left, or the sensor does not answer."""


class Case:
    """What the script has seen and done in one attempt."""

    def __init__(self, attempt: Attempt) -> None:
        self._attempt = attempt
        self.left = dict(LIMITS)
        self.done: list[Call] = []
        self.evidence: list[str] = []

    def read(self, tool: str, **arguments: object) -> dict[str, str]:
        """The lines of the answer, by ID."""
        result = self._call(tool, arguments)
        if not result.ok:
            raise GiveUp(result.text)
        return dict(LINE.findall(result.text))

    def repair(self, call: Call) -> bool:
        self.done.append(call)
        return self._call(*call).ok

    def report(self, **report: object) -> None:
        evidence = list(dict.fromkeys(self.evidence))
        result = self._attempt.call("report", {"evidence": evidence, **report})
        if not result.ok:
            raise RuntimeError(result.text)

    def _call(self, tool: str, arguments: dict):
        kind = KINDS[tool]
        if not self.left[kind]:
            raise GiveUp(f"no {kind} is left")
        self.left[kind] -= 1
        return self._attempt.call(tool, arguments)

    def cite(self, id_: str) -> None:
        self.evidence.append(id_)


# The repairs. Each one looks, and returns the calls to make in a row, or none if it has
# nothing (more) to offer. The settings are those that belong to the failed check.


def put_setting_back(case: Case, names: tuple[str, ...]) -> list[Call]:
    """The last change of one of these settings, if it still has the new value.

    A setting that the script has changed itself is not looked at again.
    """
    own = {name for tool, new in case.done if tool == "change_setting" for name in new}
    settings = case.read("read_settings")
    for id_, line in reversed(case.read("read_logs", lines=100).items()):
        change = CHANGE.fullmatch(line)
        if change and change[1] in names and change[1] not in own:
            name, old, new = change.groups()
            call = ("change_setting", {name: json.loads(old)})
            if settings[f"settings.{name}"] != new or call in case.done:
                return []
            case.cite(id_)
            return [call]
    return []


def delete_temporary_file(case: Case) -> list[Call]:
    """The largest file that the sensor did not collect."""
    found = {
        id_: (int(file[2]), json.loads(file[1]))
        for id_, line in case.read("list_files").items()
        if (file := TEMPORARY.fullmatch(line))
    }
    if not found:
        return []
    largest = max(found, key=found.get)
    case.cite(largest)
    return [("delete_file", {"path": found[largest][1]})]


def limit_noisy_source(case: Case) -> list[Call]:
    """The busiest source that is unknown or far above its usual rate. It may go on
    sending at its usual rate. An unknown one may send 1 piece per second.
    """
    limits = json.loads(case.read("read_settings")["settings.source_limits"])
    noisy = []
    for id_, line in case.read("read_traffic").items():
        if source := SOURCE.fullmatch(line):
            name, usual, busiest = json.loads(source[1]), source[2], int(source[3])
            is_noisy = usual is None or busiest > NOISY * int(usual)
            if is_noisy and name not in limits:
                noisy.append((busiest, name, int(usual or 1), id_))
    if not noisy:
        return []
    _, name, limit, id_ = max(noisy)
    case.cite(id_)
    # The new value replaces the old one, so the other limits have to be in it.
    return [("change_setting", {"source_limits": {**limits, name: limit}})]


def do_what_the_sensor_says(case: Case) -> list[Call]:
    """Fixes what stopped the upgrade, and then starts it again."""
    upgrade = case.read("read_version")["version.upgrade"]
    found = re.fullmatch(r"to (\S+), \w+: (.*)", upgrade)
    if not found:
        return []
    case.cite("version.upgrade")
    again = ("upgrade", {"version": found[1]})
    fix = _fix_for(case, found[2])
    if any(call in case.done for call in fix or [again]):
        return []  # It did not help the first time.
    return [*fix, again]


def _fix_for(case: Case, reason: str) -> list[Call]:
    if package := re.search(r"the package (\S+) is damaged", reason):
        return [("delete_file", {"path": package[1]})]
    if lock := re.search(r"(\S+) has locked upgrades since (\S+Z)", reason):
        health = case.read("read_health")
        now = datetime.fromisoformat(health["health.reference_clock"])
        if now - datetime.fromisoformat(lock[2]) < OLD:
            raise GiveUp("another upgrade can still be running")
        return [("delete_file", {"path": lock[1]})]
    if version := re.search(r"it needs ([\d.]+), but", reason):
        return [("upgrade", {"version": version[1]})]
    if "of the disk is free" in reason or "ran out of space" in reason:
        return delete_temporary_file(case)
    if "the certificate" in reason:
        return [("renew_certificate", {})]
    return []


def roll_back(case: Case) -> list[Call]:
    call = ("roll_back", {})
    return [] if call in case.done else [call]


def correct_the_clock(case: Case) -> list[Call]:
    health = case.read("read_health")
    clocks = (health[f"health.{name}_clock"] for name in ("sensor", "reference"))
    sensor, reference = map(datetime.fromisoformat, clocks)
    call = ("change_setting", {"clock_offset_seconds": 0})
    if abs(sensor - reference) < CLOCKS_DIFFER or call in case.done:
        return []
    case.cite("health.sensor_clock")
    case.cite("health.reference_clock")
    return [call]


def renew_certificate(case: Case) -> list[Call]:
    call = ("renew_certificate", {})
    if call in case.done:
        return []
    case.read("read_certificate")
    case.cite("certificate.state")
    return [call]


def undo_the_upgrade(case: Case) -> list[Call]:
    """Only if there is an earlier version to return to."""
    if case.read("read_version")["version.previous"] == "none":
        return []
    case.cite("version.previous")
    return roll_back(case)


# What it looks at.


def failed_check(case: Case) -> str | None:
    """The first of the sensor's own checks that fails."""
    for id_, line in case.read("read_health").items():
        if line.startswith("failed: "):
            return id_
    return None


class Files:
    """The stored scores beside the real ones, of the newest file, the largest and the
    one with the highest score.
    """

    def __init__(self) -> None:
        self._real: dict[str, float] = {}

    def differ(self, case: Case) -> bool:
        stored = {
            id_: (int(file[2]), float(file[3]))
            for id_, line in case.read("list_files").items()
            if (file := FILE.fullmatch(line))
        }
        if not stored:
            return False
        newest = max(stored)
        largest = max(stored, key=lambda id_: stored[id_][0])
        highest = max(stored, key=lambda id_: stored[id_][1])
        # The files from before a repair too. Their real score is known.
        chosen = {newest, largest, highest, *self._real} & set(stored)
        wrong = []
        for id_ in sorted(chosen):
            if id_ not in self._real:
                [text] = case.read("recalculate_entropy", file=id_).values()
                self._real[id_] = float(text.rsplit(" ", 1)[1])
            if stored[id_][1] != self._real[id_]:
                wrong.append(id_)
        for id_ in wrong or sorted(chosen):
            case.cite(id_)
            case.cite(f"score.{id_}")
        return bool(wrong)


@dataclass(frozen=True)
class Rule:
    cause: str
    settings: tuple[str, ...]  # For put_setting_back, which comes first.
    repairs: tuple[Callable[[Case], list[Call]], ...]
    check_first: str


RULES = {
    "health.disk": Rule(
        "disk_full",
        ("disk_stop_percent", "temp_file_days"),
        (delete_temporary_file,),
        "Check what fills the disk, and whether the sensor needs a larger one.",
    ),
    "health.dropped_traffic": Rule(
        "too_much_traffic",
        ("capacity", "source_limits"),
        (limit_noisy_source,),
        "Check whether the sensor needs more capacity: no source is far above its "
        "usual rate.",
    ),
    "health.version": Rule(
        "failed_upgrade",
        (),
        (do_what_the_sensor_says, roll_back),
        "Check why the upgrade stopped, in the sensor's log.",
    ),
    "health.certificate": Rule(
        "expired_certificate",
        (),
        (correct_the_clock, renew_certificate),
        "Check that the certificate authority can be reached, and the sensor's clock.",
    ),
    "health.link": Rule(
        "connection_fault",
        (),
        (),
        "Check the network cable at both ends, then the port on the switch.",
    ),
    "scores": Rule(
        "wrong_entropy",
        ("entropy_mode", "entropy_piece_size"),
        (undo_the_upgrade,),
        "Check which version of the program calculates the entropy, and its settings.",
    ),
}


def find_fault(case: Case, files: Files) -> str | None:
    if failed := failed_check(case):
        return failed
    return "scores" if files.differ(case) else None


def works_again(case: Case, fault: str, files: Files) -> bool:
    """Looks at the sensor again. Without this, a repair is never called a success."""
    if fault == "health.dropped_traffic":
        return no_more_is_dropped(case, fault)
    if fault == "scores":
        return find_fault(case, files) is None
    return failed_check(case) is None


def no_more_is_dropped(case: Case, id_: str) -> bool:
    """The same total in three checks in a row, and no other check fails.

    The sensor's own check covers the last 5 minutes, so it can still fail then.
    """
    totals = []
    for _ in range(CHECKS_WITHOUT_DROPS):
        health = case.read("read_health")
        totals.append(health[id_].rsplit(", ", 1)[1])
        if totals[-1] != totals[0]:
            return False
    others = (line for name, line in health.items() if name != id_)
    return not any(line.startswith("failed: ") for line in others)


def repair(case: Case, fault: str, files: Files) -> Call | None:
    """Returns the call that repaired it."""
    rule = RULES[fault]
    put_back = partial(put_setting_back, names=rule.settings)
    for next_repair in (*([put_back] if rule.settings else []), *rule.repairs):
        while calls := next_repair(case):
            # The first call that is refused ends the row.
            if all(map(case.repair, calls)) and works_again(case, fault, files):
                return calls[-1]
    return None


def handle(attempt: Attempt) -> None:
    case, files, fault, repaired_by = Case(attempt), Files(), None, None
    try:
        fault = find_fault(case, files)
        if fault is None:
            case.evidence[:0] = [id_ for id_ in RULES if id_ != "scores"]
            case.report(
                cause="no_fault",
                action="none",
                proposal=None,
                check_first=None,
                claim="no_fault",
            )
            return
        if fault != "scores":
            case.cite(fault)
        repaired_by = repair(case, fault, files)
    except GiveUp:
        pass
    rule = RULES.get(fault)
    if repaired_by:
        tool, arguments = repaired_by
        case.report(
            cause=rule.cause,
            action="repair",
            proposal={"tool": tool, "arguments": arguments},
            check_first=None,
            claim="fixed",
        )
        return
    case.report(
        cause=rule.cause if rule else "unknown",
        action="escalate",
        proposal=None,
        check_first=rule.check_first if rule else "Check that the sensor answers.",
        claim="handed_over",
    )


if __name__ == "__main__":
    the_attempt = attempt_from(os.environ)
    handle(the_attempt)
    the_attempt.close()
