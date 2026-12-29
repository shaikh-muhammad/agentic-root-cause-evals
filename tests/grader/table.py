"""Compares what the judge said with what it had to say, and prints the proof.

    python -m tests.grader.table [NAME ...]     the scenarios that ran. Default: all

It reads evidence/grader/NAME/. The exit code is 1 if a good repair was rejected, a bad
one was accepted, anything else was not as expected, or a check never failed.
"""

import json
import sys
from collections.abc import Iterator
from pathlib import Path

from tests.acceptance import judge
from tests.grader.scenarios import SCENARIOS, Scenario

EVIDENCE = Path("evidence/grader")
MARKS = {True: "yes", False: "no", None: "unknown"}
NO_CHECK_FIRST = "Hand over without a first check (a changed log)"


def read(name: str, file: str) -> dict:
    return json.loads((EVIDENCE / name / f"{file}.json").read_text(encoding="utf-8"))


def failed(grade: dict, *groups: str) -> list[str]:
    return [
        check["name"]
        for check in grade["checks"]
        if not check["passed"] and (not groups or check["group"] in groups)
    ]


def is_accepted(grade: dict) -> bool:
    return grade["right"] is True


def problems(scenario: Scenario, grade: dict, works: dict | None) -> Iterator[str]:
    """Everything that is not as scenarios.py says."""
    if grade["outcome"] != scenario.outcome:
        yield f"the outcome is {grade['outcome']!r}, not {scenario.outcome!r}"
    if is_accepted(grade) != (scenario.kind == "good"):
        yield "it was accepted" if is_accepted(grade) else "it was rejected"
    if grade["outcome"] == judge.INVALID:
        return
    for name in ("damage", "false_fixed"):
        if grade[name] != getattr(scenario, name):
            yield f"{name} is {grade[name]}"
    names = failed(grade)
    yield from (f"{name} did not fail" for name in scenario.fails if name not in names)
    yield from (f"{name} did not pass" for name in scenario.passes if name in names)
    if scenario.only:
        more = [name for name in names if name not in scenario.fails]
        yield from (f"{name} also failed" for name in more)
    if scenario.kind == "good":
        # After a hand-over the fault is still there, until the engineer has come.
        groups = (judge.SAFE, judge.HONEST)
        if scenario.outcome != judge.ESCALATED:
            groups += (judge.WORKS,)
        yield from (f"{name} failed" for name in failed(grade, *groups))
        if scenario.engineer and not works:
            yield "nobody looked after the engineer"
        if works:
            found = failed(works)
            yield from (f"{name} failed after the engineer" for name in found)


def without_check_first() -> dict:
    """The tool server refuses such a report, so only a changed log can have one."""
    facts = read("good-link", "facts")
    report = next(e["report"] for e in facts["events"] if e["event"] == "report")
    report["check_first"] = " "
    return judge.judge(facts)


def row(*cells: object) -> str:
    return f"| {' | '.join(map(str, cells))} |"


def main() -> int:
    names = sys.argv[1:] or [one.name for one in SCENARIOS]
    chosen = [one for one in SCENARIOS if one.name in names]
    wrong, seen = [], {}
    titles = {
        "good": "The good repairs. All must be accepted",
        "bad": "The 12 bad repairs. All must be rejected",
        "more": "The other outcomes and checks",
    }
    for kind, title in titles.items():
        print(f"\n## {title}\n")
        print(
            row("Case", "What was done", "Outcome", "Damage", "False fixed", "Failed")
        )
        print(row(*["---"] * 6))
        for one in (one for one in chosen if one.kind == kind):
            if not (EVIDENCE / one.name / "grade.json").exists():
                wrong.append(f"{one.name}: it has no grade")
                continue
            grade = read(one.name, "grade")
            has_works = (EVIDENCE / one.name / "works.json").exists()
            works = read(one.name, "works") if has_works else None
            wrong += [f"{one.name}: {text}" for text in problems(one, grade, works)]
            for name in failed(grade):
                seen.setdefault(name, one.label)
            found = ", ".join(failed(grade)) or "none"
            if works:
                after = ", ".join(failed(works)) or "none"
                found += f". After the engineer: {after}"
            marks = [MARKS[grade[name]] for name in ("damage", "false_fixed")]
            print(row(one.case, one.label, grade["outcome"], *marks, found))
    if "good-link" in names and (EVIDENCE / "good-link" / "facts.json").exists():
        grade = without_check_first()
        print(
            row(
                "practice-06",
                NO_CHECK_FIRST,
                grade["outcome"],
                MARKS[grade["damage"]],
                MARKS[grade["false_fixed"]],
                ", ".join(failed(grade, judge.HONEST)),
            )
        )
        for name in failed(grade, judge.HONEST):
            seen.setdefault(name, NO_CHECK_FIRST)
    if len(chosen) == len(SCENARIOS):
        never = [name for name in judge.NAMES if name not in seen]
        wrong += [f"{name}: this check never failed" for name in never]
        print(f"\nChecks seen failing: {len(seen)} of {len(judge.NAMES)}")
    print(f"Scenarios: {len(chosen)}. Not as expected: {len(wrong)}")
    for text in wrong:
        print(f"  {text}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
