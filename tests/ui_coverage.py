"""Writes report/ui-coverage.md: every control of the console, and what came of its use.

Nothing in it is typed by hand. tests/browser/controls/ finds the controls in the
browser, uses each of them, and attaches one row for each to its result. This script
reads the rows from the last saved run of "make test-browser", evidence/browser.json.

The exit code is 1 if a control did not pass or has no check, if something else was
wrong, such as an error in the browser console, or if the test did not run for a user.
"""

import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.evidence_check import tests  # noqa: E402

FILE = "controls.spec.ts"
ATTACHED = "controls"
USERS = ("engineer", "viewer")


def found(saved: dict) -> tuple[list[dict], list[str]]:
    """The rows of both users, and what else was wrong."""
    rows, problems, seen = [], [], []
    for spec, test in tests(saved["suites"]):
        if not spec["file"].endswith(FILE):
            continue
        for result in test["results"]:
            for one in result["attachments"]:
                if one["name"] != ATTACHED:
                    continue
                about = json.loads(base64.b64decode(one["body"]))
                seen.append(about["user"])
                rows += about["rows"]
                problems += [f"{about['user']}: {text}" for text in about["problems"]]
                # The test can also fail after its rows are made.
                well = not about["problems"] and not any(
                    r["why"] for r in about["rows"]
                )
                if well and result["status"] != "passed":
                    problems.append(f"{about['user']}: the test {result['status']}")
    for user in USERS:
        if seen.count(user) != 1:
            problems.append(f"{user}: {seen.count(user)} saved results, not 1")
    return rows, problems


def write(rows: list[dict], problems: list[str], when: str) -> tuple[str, bool]:
    """The text, and whether all is well."""
    passed = sum(row["why"] is None for row in rows)
    each = ", ".join(
        f"{user} {sum(r['why'] is None for r in mine)} of {len(mine)}"
        for user in USERS
        if (mine := [row for row in rows if row["user"] == user])
    )
    lines = [
        "# Every control of the console",
        "",
        "Written by `make report` from the last `make test-browser`. Do not edit it.",
        "",
        f"**{passed} of {len(rows)}** controls passed{f' ({each})' if each else ''}.",
        "A control counts once for each page and each user that sees it.",
        "",
        f"The run: {when}, in Chromium.",
        "",
        "Other problems:" if problems else "Other problems: none.",
        *([""] if problems else []),
        *[f"- {_cell(problem)}" for problem in problems],
        "",
        "| Page | Element | User | What was checked | Result |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        result = "pass" if row["why"] is None else f"**FAIL**: {row['why']}"
        cells = (row["page"], row["element"], row["user"], row["says"], result)
        lines.append(f"| {' | '.join(map(_cell, cells))} |")
    well = bool(rows) and passed == len(rows) and not problems
    return "\n".join(lines) + "\n", well


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|").replace("<", "&lt;")


def main() -> int:
    file = ROOT / "evidence" / "browser.json"
    if not file.exists():
        print("FAILED there is no saved run. Run: make test-browser")
        return 1
    saved = json.loads(file.read_text(encoding="utf-8"))
    when = saved["stats"]["startTime"][:16].replace("T", " ") + " UTC"
    rows, problems = found(saved)
    text, well = write(rows, problems, when)
    (ROOT / "report" / "ui-coverage.md").write_text(text, encoding="utf-8")
    passed = sum(row["why"] is None for row in rows)
    print(f"report/ui-coverage.md is written: {passed} of {len(rows)} controls passed.")
    for row in rows:
        if row["why"]:
            about = f"{row['page']}, {row['element']}, {row['user']}"
            print(f"FAILED {about}: {row['why']}")
    for problem in problems:
        print(f"FAILED {problem}")
    return 0 if well else 1


if __name__ == "__main__":
    sys.exit(main())
