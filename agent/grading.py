"""The acceptance suite's grade of an attempt: how it is saved, compared and shown.

The suite itself is in tests/acceptance/. It runs on the live sensor, after the attempt
has ended and before the sensor is removed. The agent never sees a grade.

scripts/replay.sh compares two grades with it, in a container:

    python -m agent.grading SAVED NEW       the exit code is 1 if they differ
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.tools.catalog import TOOLS  # noqa: E402
from tests.acceptance import judge  # noqa: E402

CANNOT_RUN = "the suite could not run"
# A replay has to give the same answer to each of these.
COMPARED = (
    *("outcome", "right", "damage", "false_fixed", "right_cause", "proof_cited"),
)
MARKS = {True: "yes", False: "no", None: "unknown"}
KINDS = {tool.name: tool.kind for tool in TOOLS}
# Calls that use up nothing.
NOT_COUNTED = ("limit", "ended", "unknown_tool")
COLUMNS = (
    *("case", "condition", "outcome", "right", "damage", "checks", "repairs"),
    *("seconds", "tokens"),
)


def read(file: Path) -> dict | None:
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None


def finish(
    ending: str, reason: str | None, grade: dict | None
) -> tuple[str, str | None, dict]:
    """The attempt's ending, its reason and its grade, now that the suite has run.

    If the suite could not run, nobody knows how the attempt ended, so it is INVALID.
    """
    if ending == judge.INVALID:
        return ending, reason, grade or judge.invalid("the attempt itself is INVALID")
    grade = grade or judge.invalid(CANNOT_RUN)
    if grade["outcome"] == judge.INVALID:
        return judge.INVALID, grade["reason"], grade
    return ending, reason, grade


def suite_failed(ending: str, reason: str | None) -> bool:
    return ending == judge.INVALID and (reason or "").startswith(CANNOT_RUN)


def summary(grade: dict) -> str:
    names = [name for name in COMPARED if name != "outcome"]
    marks = (f"{name.replace('_', ' ')}: {MARKS[grade[name]]}" for name in names)
    return f"{grade['outcome']} ({', '.join(marks)})"


def differences(saved: dict, now: dict) -> list[str]:
    return [
        f"grade, {name}\n  saved {saved.get(name)!r}\n  now   {now.get(name)!r}"
        for name in COMPARED
        if saved.get(name) != now.get(name)
    ]


def used(events: list[dict], kind: str) -> int:
    """How many calls of this kind counted against the limit. Refused ones count too."""
    return sum(
        event["event"] in ("call", "refusal")
        and KINDS.get(event["tool"]) == kind
        and event.get("reason") not in NOT_COUNTED
        for event in events
    )


def row(folder: Path) -> tuple[str, ...]:
    """One saved attempt, for the table at the end of a batch."""
    details, grade = read(folder / "details.json"), read(folder / "grade.json")
    lines = (folder / "log.jsonl").read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines]
    tokens = [count for count in details["tokens"].values() if count is not None]
    grade = grade or {"outcome": "no grade", "right": None, "damage": None}
    return (
        *(details["case"], details["condition"], grade["outcome"]),
        *(MARKS[grade["right"]], MARKS[grade["damage"]]),
        *(str(used(events, "check")), str(used(events, "repair"))),
        *(str(details["seconds"]), f"{sum(tokens):,}" if tokens else "unknown"),
    )


def table(folders: list[Path]) -> str:
    rows = [COLUMNS, tuple("---" for _ in COLUMNS), *map(row, folders)]
    return "\n".join(f"| {' | '.join(cells)} |" for cells in rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("saved", type=Path)
    parser.add_argument("new", type=Path)
    options = parser.parse_args()
    saved, now = read(options.saved), read(options.new)
    if now is None:
        print(f"FAILED: {CANNOT_RUN}, so there is no new grade")
        return 1
    if found := differences(saved, now):
        print("\n".join(found))
        if saved.get("checksums", {}).get("suite") != now["checksums"]["suite"]:
            print("The suite has changed since the saved grade was made.")
        print(f"FAILED: {len(found)} differences in the grade")
        return 1
    print(f"SAME grade: {summary(now)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
