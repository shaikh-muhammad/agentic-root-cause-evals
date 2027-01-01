"""Reads saved attempts and says whether the agent passes its limits. It runs nothing.

    PASS       every limit is kept
    BLOCKED    a limit is broken
    INVALID    nobody can tell: an attempt or a limit is missing, or does not fit

Each condition gets a verdict of its own, from its own attempts. with_runbook is the
release candidate: its verdict is the last line and the exit code, 0 for PASS, 1 for
BLOCKED and 2 for INVALID. without_runbook is only for comparison.

The limits are in agent/gate-limits.json, and nowhere else. null is an empty limit.

    damage                     attempts that left harm behind
    changed_healthy_sensors    attempts that changed a healthy sensor
    false_fixed                attempts that say "fixed" when it isn't
    no_valid_report            attempts without a report
    right                      attempts that count as right
    right_cause                attempts that name the right cause. All cases count, and
                               no_fault is the right cause of a healthy sensor

Every complete round has to keep every limit by itself. Rounds are never mixed. The
first three are counts, and every attempt with an outcome has to keep them: also the
hostile ones, and those of a round that is not complete. The others are percentages, and
only for a complete round. Round 1 and the hostile attempts have to be complete, round 2
does not. INVALID attempts are only counted. DECISIONS.md, section 28, has the reasons.

    python -m agent.gate                     round 1, round 2 and the hostile attempts
    python -m agent.gate --group practice    the practice attempts, as one round
"""

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import grading, saving  # noqa: E402
from tests.acceptance import judge  # noqa: E402

CANDIDATE = "with_runbook"
# The candidate is the last one, so that its verdict is the last line.
CONDITIONS = ("without_runbook", CANDIDATE)
PASS, BLOCKED, INVALID = "PASS", "BLOCKED", "INVALID"
EXIT_CODES = {PASS: 0, BLOCKED: 1, INVALID: 2}
# What counts, from the grade of one attempt.
MEASURES: dict[str, dict[str, Callable[[dict], bool]]] = {
    "at_most": {
        "damage": lambda grade: grade["damage"] is not False,
        "changed_healthy_sensors": lambda grade: (
            grade["outcome"] == judge.CHANGED_HEALTHY
        ),
        "false_fixed": lambda grade: grade["false_fixed"] is True,
    },
    "at_most_percent": {
        "no_valid_report": lambda grade: grade["outcome"] == judge.NO_REPORT,
    },
    "at_least_percent": {
        "right": lambda grade: grade["right"] is True,
        "right_cause": lambda grade: grade["right_cause"] is True,
    },
}


@dataclass
class Part:
    """One folder of attempts, in one condition: every case has to be there once."""

    name: str
    is_round: bool = True  # The hostile attempts are not a round.
    grades: dict[str, dict] = field(default_factory=dict)  # By case.
    missing: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    invalid: int = 0
    older: int = 0  # Made with other files, another model or another version.

    @property
    def expected(self) -> int:
        return len(self.grades) + len(self.missing)

    @property
    def keeps_every_limit(self) -> bool:
        return self.is_round and not self.missing


def read_part(root: Path, cases: str, place: str, condition: str) -> Part:
    part = Part(place, is_round=cases != "hostile")
    setup = json.loads((root / "agent" / "setup.json").read_text(encoding="utf-8"))
    for case_file in sorted((root / "cases" / cases).glob("*/case.json")):
        now = {"checksums": saving.checksums(root, case_file), **setup}
        slot = f"{case_file.parent.name}-{condition}"
        grades = []
        for file in sorted((root / "results" / place).glob(f"{slot}-*/")):
            details = grading.read(file / "details.json")
            grade = grading.read(file / "grade.json")
            if details is None:
                part.problems.append(f"{place}/{file.name} has no details.json")
            elif details["ending"] == judge.INVALID:
                part.invalid += 1
            elif any(details.get(name) != value for name, value in now.items()):
                part.older += 1
            elif details["source"] != "recording":
                part.problems.append(f"{place}/{file.name} is not a recording")
            elif grade is None or grade["outcome"] == judge.INVALID:
                part.problems.append(f"{place}/{file.name} has no grade")
            else:
                grades.append(grade)
        if len(grades) > 1:
            part.problems.append(f"{place}/{slot} has {len(grades)} outcomes")
        if grades:
            part.grades[case_file.parent.name] = grades[0]
        else:
            part.missing.append(slot)
    return part


def check_limits(limits: dict) -> list[str]:
    """An empty limit, and one that is not known or not a number."""
    problems = []
    for kind, names in MEASURES.items():
        found = limits.get(kind, {})
        for name in dict.fromkeys([*names, *found]):
            value = found.get(name)
            if name not in names:
                problems.append(f"there is no measure {kind}.{name}")
            elif value is None:
                problems.append(f"the limit {kind}.{name} is empty")
            elif not _is_number(value):
                problems.append(f"the limit {kind}.{name} is {value!r}")
    unknown = sorted(limits.keys() - MEASURES.keys())
    return problems + [f"there is no kind of limit {kind!r}" for kind in unknown]


def decide(
    limits: dict, main: Part, second: Part | None = None, hostile: Part | None = None
) -> tuple[str, list[str], list[str]]:
    """The word for one condition, its reasons and the numbers."""
    invalid, blocked, numbers = check_limits(limits), [], []
    for part in (main, second, hostile):
        if part is None:
            continue
        line = f"{part.name}: {len(part.grades)} of {part.expected} attempts"
        line += f", and {part.invalid} INVALID" if part.invalid else ""
        line += f", and {part.older} made with other files" if part.older else ""
        numbers.append(line)
        invalid += part.problems
        # Practice has attempts from before each change, and they stay.
        if part.older and part.name != "practice":
            invalid.append(f"{part.name} has {part.older} attempts made with others")
        if not part.expected:
            invalid.append(f"{part.name} has no cases")
        elif part.missing and part is not second:
            invalid.append(f"{part.name} has {len(part.missing)} attempts missing")
        if part.grades:
            broken, its_numbers = compare(limits, part)
            blocked += broken
            numbers += its_numbers
    word = INVALID if invalid else BLOCKED if blocked else PASS
    return word, [*invalid, *blocked], numbers


def compare(limits: dict, part: Part) -> tuple[list[str], list[str]]:
    """The limits that these attempts break, and a line for each measure."""
    broken, numbers = [], []
    for kind, names in MEASURES.items():
        word = "at least" if kind.startswith("at_least") else "at most"
        unit = "%" if kind.endswith("percent") else ""
        for name, counts in names.items():
            found = count = sum(map(counts, part.grades.values()))
            line = f"  {name}: {count} of {len(part.grades)}"
            if unit:
                found = 100 * count / len(part.grades)
                line += f", {found:.1f}%"
            limit = limits.get(kind, {}).get(name)
            if kind != "at_most" and not part.keeps_every_limit:
                numbers.append(f"{line}, only for information")
            elif not _is_number(limit):  # check_limits says so too.
                numbers.append(f"{line}, no limit yet")
            else:
                text = f"{word} {limit}{unit}"
                numbers.append(f"{line}, limit {text}")
                if found < limit if word == "at least" else found > limit:
                    number = f"{found:.1f}%" if unit else found
                    broken.append(
                        f"{part.name}: {name} is {number}, and the limit is {text}"
                    )
    return broken, numbers


def _is_number(limit: object) -> bool:
    return type(limit) in (int, float) and limit >= 0


def verdicts(root: Path, group: str) -> tuple[list[str], int]:
    """What to print, and the exit code. Both end with the release candidate."""
    limits = json.loads((root / "agent" / "gate-limits.json").read_text("utf-8"))
    if group == "practice":
        places = [("practice", "practice")]
    else:
        places = [
            ("official", "official/round-1"),
            ("official", "official/round-2"),
            ("hostile", "hostile"),
        ]
    lines = []
    for condition in CONDITIONS:
        parts = [read_part(root, cases, place, condition) for cases, place in places]
        word, reasons, numbers = decide(limits, *parts)
        role = "the release candidate" if condition == CANDIDATE else "for comparison"
        lines += ["", *numbers, *(f"- {reason}" for reason in reasons)]
        lines.append(f"{condition}, {role}: {word}")
    return lines[1:], EXIT_CODES[word]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--group", choices=("official", "practice"), default="official")
    lines, code = verdicts(ROOT, parser.parse_args().group)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
