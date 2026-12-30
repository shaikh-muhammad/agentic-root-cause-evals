"""Checks that "make test-evidence" kept everything, for each test that ran.

A test that opens a page needs a screenshot, a video and a trace. Every other test needs
a trace, and the requests and responses if it made any. The exit code is 1 if one is
missing.
"""

import json
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.requirement_map import LIVE_RUNS  # noqa: E402

PAGE = {"screenshot", "video", "trace"}
WITH_PAGE = ("browser", "look", "firefox", "webkit")
EXCHANGES = "requests and responses"
# These calculate or read a file, and ask no service anything.
NO_REQUESTS = ("the independent calculation is right on known data",)


def needed(project: str, file: str, title: str) -> set[str]:
    if project in WITH_PAGE or file.endswith("hostile.spec.ts"):
        # It needs a browser only to compare what the sensor and the API say.
        return {"trace"} if title.startswith("a file name that looks like") else PAGE
    return {"trace"} if title in NO_REQUESTS else {"trace", EXCHANGES}


def tests(suites: list[dict]) -> Iterator[tuple[dict, dict]]:
    for suite in suites:
        for spec in suite.get("specs", []):
            for test in spec["tests"]:
                yield spec, test
        yield from tests(suite.get("suites", []))


def check(suites: list[dict], root: Path) -> tuple[Counter, list[str]]:
    """How many files of each kind there are, and what is missing."""
    count, missing = Counter(), []
    for spec, test in tests(suites):
        if test["status"] == "skipped":
            continue
        project, title = test["projectName"], spec["title"]
        names = set()
        for result in test["results"]:
            for one in result["attachments"]:
                path = Path(one.get("path") or "")
                # The paths are those in the container, where this runs too.
                if (root / path).is_file() and (root / path).stat().st_size > 0:
                    names.add(one["name"])
        count.update(names)
        count["tests"] += 1
        for name in sorted(needed(project, spec["file"], title) - names):
            missing.append(f"{project}: {title}: no {name}")
    return count, missing


def main() -> int:
    total, missing = Counter(), []
    for run in LIVE_RUNS:
        file = ROOT / "evidence" / f"{run}.json"
        if not file.exists():
            missing.append(f"{run}: it has no saved run")
            continue
        found = check(json.loads(file.read_text(encoding="utf-8"))["suites"], ROOT)
        total += found[0]
        missing += found[1]
    kinds = ", ".join(f"{total[k]} {k}" for k in (*sorted(PAGE), EXCHANGES))
    print(f"Kept for {total['tests']} tests: {kinds}.")
    for line in missing:
        print(f"MISSING {line}")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
