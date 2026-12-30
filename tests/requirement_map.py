"""Writes report/requirement-map.md: each requirement, its tests and their last result.

Nothing in it is typed by hand. The requirements come from REQUIREMENTS.md. The tests
and their tags come from the two test runners, which list every test there is now. The
results come from the last saved runs in evidence/. A test that is not in them did not
run, and that is not a pass.

The exit code is 1 if a requirement has no test, or one that failed or did not run.
"""

import contextlib
import io
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAYWRIGHT = ("playwright", "test", "-c", "tests/environment/playwright.config.ts")
# The runs of "make test" that use Playwright. Each saves its results under its name.
LIVE_RUNS = ("api", "browser", "security", "recovery", "look")
REQUIREMENT = re.compile(r"^\| (R\d+) \| (.+) \|$", re.MULTILINE)
PASSED, FAILED, NOT_RUN = "passed", "failed", "did not run"


@dataclass(frozen=True)
class Test:
    __test__ = False  # For pytest: it holds no tests.

    key: str
    kind: str  # unit, or the name of the Playwright project
    file: str
    title: str
    requirements: tuple[str, ...]


class UnitTests:
    """A pytest plugin that notes every test and its tags. No test runs."""

    def __init__(self) -> None:
        self.found: list[Test] = []

    def pytest_collection_modifyitems(self, items) -> None:
        for item in items:
            file, title = item.nodeid.split("::", 1)
            tags = dict.fromkeys(
                tag for mark in item.iter_markers("req") for tag in mark.args
            )
            key = unit_key(item.nodeid)
            self.found.append(Test(key, "unit", file, title, tuple(tags)))


def unit_key(nodeid: str) -> str:
    """As the saved results name it: the file and any class with dots, and the name."""
    name, bracket, case = nodeid.partition("[")
    file, *classes, test = name.split("::")
    place = [file.removesuffix(".py").replace("/", "."), *classes]
    return f"{'.'.join(place)}::{test}{bracket}{case}"


def unit_tests() -> list[Test]:
    import pytest

    plugin, said = UnitTests(), io.StringIO()
    with contextlib.redirect_stdout(said):
        options = ["--collect-only", "-q", "-p", "no:cacheprovider", "-p", "no:cov"]
        code = pytest.main(options, plugins=[plugin])
    if code:
        raise SystemExit(f"{said.getvalue()}\nThe unit tests cannot be listed.")
    return plugin.found


def unit_results(file: Path) -> dict[str, str]:
    if not file.exists():
        return {}
    results = {}
    for case in ElementTree.parse(file).iter("testcase"):
        bad = {child.tag for child in case} & {"failure", "error", "skipped"}
        result = PASSED if not bad else NOT_RUN if bad == {"skipped"} else FAILED
        results[f"{case.get('classname')}::{case.get('name')}"] = result
    return results


def live_tests() -> list[Test]:
    command = [*PLAYWRIGHT, "--list", "--reporter=json"]
    answer = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    if answer.returncode:
        raise SystemExit(f"{answer.stdout}\nThe live tests cannot be listed.")
    return [
        Test(
            _key(spec, test),
            test["projectName"],
            f"tests/{spec['file'].removeprefix('../')}",
            spec["title"],
            tuple(tag for tag in spec["tags"] if re.fullmatch(r"R\d+", tag)),
        )
        for spec, test in _specs(json.loads(answer.stdout)["suites"])
    ]


def live_results(file: Path) -> dict[str, str]:
    if not file.exists():
        return {}
    outcomes = {"expected": PASSED, "skipped": NOT_RUN}
    return {
        _key(spec, test): outcomes.get(test["status"], FAILED)
        for spec, test in _specs(json.loads(file.read_text("utf-8"))["suites"])
    }


def _specs(suites: list[dict]) -> Iterator[tuple[dict, dict]]:
    for suite in suites:
        for spec in suite.get("specs", []):
            for test in spec["tests"]:
                yield spec, test
        yield from _specs(suite.get("suites", []))


def _key(spec: dict, test: dict) -> str:
    """Not the ID: a file that several browsers run has only the ID of the first one."""
    return f"{test['projectName']}::{spec['file']}::{spec['title']}"


def verdict(tests: list[Test], results: dict[str, str]) -> str:
    if not tests:
        return "NO TEST"
    count = Counter(results.get(test.key, NOT_RUN) for test in tests)
    if count[PASSED] == len(tests):
        return PASSED
    return ", ".join(f"{count[r]} {r}" for r in (FAILED, NOT_RUN) if count[r]).upper()


def write_map(
    requirements: dict[str, str], tests: list[Test], results: dict[str, str], runs: str
) -> tuple[str, list[str]]:
    """The text, and what is wrong, one line for each requirement."""
    rows, details, wrong = [], [], []
    for id_, text in requirements.items():
        covering = [test for test in tests if id_ in test.requirements]
        result = verdict(covering, results)
        if result != PASSED:
            wrong.append(f"{id_}: {result}")
        kinds = Counter(test.kind for test in covering)
        counts = ", ".join(f"{count} {kind}" for kind, count in kinds.items())
        rows.append(f"| {id_} | {text} | {counts or 'none'} | {result} |")
        details += ["", f"## {id_}", ""]
        details += _list(covering, results) or ["No test."]
    unknown = {id_ for test in tests for id_ in test.requirements} - set(requirements)
    wrong += [f"{id_}: a tag that is no requirement" for id_ in sorted(unknown)]
    lines = [
        "# Requirement map",
        "",
        "Written by `make test-map`. Do not edit it.",
        "",
        runs,
        "",
        "| ID | Requirement | Tests | Latest result |",
        "| --- | --- | --- | --- |",
        *rows,
        "",
        "Not proven: " + ("; ".join(wrong) if wrong else "nothing") + ".",
        *details,
    ]
    return "\n".join(lines) + "\n", wrong


def _list(tests: list[Test], results: dict[str, str]) -> list[str]:
    """One line for each test. The cases of a unit test share a line."""
    groups: dict[tuple[str, str], list[str]] = {}
    for test in tests:
        title = test.title.split("[")[0] if test.kind == "unit" else test.title
        result = results.get(test.key, NOT_RUN)
        groups.setdefault((test.file, title), []).append(result)
    lines = []
    for (file, title), found in groups.items():
        count = Counter(found)
        times = f" ({len(found)} cases)" if len(found) > 1 else ""
        result = ", ".join(
            r if len(count) == 1 else f"{count[r]} {r}"
            for r in (FAILED, NOT_RUN, PASSED)
            if count[r]
        )
        lines.append(f"- `{file}`: {title}{times}: {result}")
    return lines


def when(evidence: Path) -> str:
    """The time of each saved run, as the runner wrote it."""
    times = {}
    if (file := evidence / "unit.xml").exists():
        times["unit"] = ElementTree.parse(file).find("testsuite").get("timestamp")
    for name in LIVE_RUNS:
        if (file := evidence / f"{name}.json").exists():
            times[name] = json.loads(file.read_text("utf-8"))["stats"]["startTime"]
    runs = (f"{name} {time[:16].replace('T', ' ')} UTC" for name, time in times.items())
    return f"Latest saved runs: {', '.join(runs) or 'none'}."


def main() -> int:
    evidence = ROOT / "evidence"
    text = (ROOT / "REQUIREMENTS.md").read_text(encoding="utf-8")
    results = unit_results(evidence / "unit.xml")
    for name in LIVE_RUNS:
        results |= live_results(evidence / f"{name}.json")
    tests = unit_tests() + live_tests()
    made, wrong = write_map(
        dict(REQUIREMENT.findall(text)), tests, results, when(evidence)
    )
    (ROOT / "report" / "requirement-map.md").write_text(made, encoding="utf-8")
    print("report/requirement-map.md is written.")
    for line in wrong:
        print(f"FAILED {line}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
