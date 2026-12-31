"""Compares the results of the same tests in several runs, for scripts/test-flaky.sh.

    python -m tests.flaky evidence/flaky

A test is stable if it passed in every run, or was skipped in every run. Every other
one is in the table, with its result in each run. A test that is missing from a run did
not run, and that is a change too. The exit code is 1 if the table is not empty.
"""

import json
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

PASSED, FAILED, SKIPPED, MISSING = "passed", "FAILED", "skipped", "did not run"
OUTCOMES = {"expected": PASSED, "skipped": SKIPPED}

Results = dict[str, str]


def unit(file: Path) -> Results:
    results = {}
    for case in ElementTree.parse(file).iter("testcase"):
        bad = {child.tag for child in case} & {"failure", "error", "skipped"}
        result = PASSED if not bad else SKIPPED if bad == {"skipped"} else FAILED
        results[f"unit: {case.get('classname')}::{case.get('name')}"] = result
    return results


def live(file: Path) -> Results:
    results = {}

    def add(suites: list[dict]) -> None:
        for suite in suites:
            for spec in suite.get("specs", []):
                for test in spec["tests"]:
                    file = Path(spec["file"]).name
                    name = f"{test['projectName']}: {file}: {spec['title']}"
                    results[name] = OUTCOMES.get(test["status"], FAILED)
            add(suite.get("suites", []))

    add(json.loads(file.read_text(encoding="utf-8"))["suites"])
    return results


def read(folder: Path) -> Results:
    """Every test of one run, and every command: a scan is not a test, but can fail."""
    results = {}
    for line in (folder / "commands.txt").read_text(encoding="utf-8").splitlines():
        command, code, _ = line.split()
        results[f"make {command}"] = PASSED if code == "0" else FAILED
    for file in sorted(folder.glob("*.json")):
        results |= live(file)
    if (file := folder / "unit.xml").exists():
        results |= unit(file)
    return results


def unstable(runs: list[Results]) -> dict[str, list[str]]:
    names = dict.fromkeys(name for run in runs for name in run)
    found = {name: [run.get(name, MISSING) for run in runs] for name in names}
    return {
        name: results
        for name, results in found.items()
        if set(results) not in ({PASSED}, {SKIPPED})
    }


def table(runs: list[Results]) -> str:
    changed = unstable(runs)
    count = len({name for run in runs for name in run})
    lines = [f"{len(runs)} runs of {count} tests and commands.", ""]
    if not changed:
        return "\n".join([*lines, "No test changed its result, and none failed."])
    numbers = [str(number + 1) for number in range(len(runs))]
    rows = [["Test", *numbers], ["---"] * (len(runs) + 1)]
    rows += [[name.replace("|", "\\|"), *results] for name, results in changed.items()]
    lines += [f"| {' | '.join(row)} |" for row in rows]
    return "\n".join([*lines, "", f"{len(changed)} failed or changed their result."])


def main(folder: Path) -> int:
    runs = [read(run) for run in sorted(folder.glob("run-*"))]
    print(table(runs))
    return 1 if not runs or unstable(runs) else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
