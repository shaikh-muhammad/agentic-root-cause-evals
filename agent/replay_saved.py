"""Chooses which saved attempts at one case are replayed. It replays nothing itself.

An attempt is repeated only with the tools, prompt, runbook and case that it was made
with. Any other is skipped, and a skipped attempt never counts as passed.

scripts/replay.sh runs this in a container and does what it prints, one line for each
attempt, with tabs between the fields:

    replay  NAME  CASE_FILE  RUNBOOK  LOG  ENDING  GRADE
    skip    NAME  REASON

RUNBOOK is yes or no. ENDING is what the acceptance suite has to know. GRADE is the
saved grade, or - for an attempt from before there were grades.
"""

import argparse
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path

from agent import saving

ROOT = Path(__file__).resolve().parent.parent


def why_skipped(folder: Path, now: dict[str, str]) -> str | None:
    """Now has the checksums of the files as they are today."""
    file = folder / "details.json"
    if not file.exists():
        return "it has no details.json"
    details = json.loads(file.read_text(encoding="utf-8"))
    if details["ending"] == "INVALID":
        return "it is INVALID"
    made_with = details["checksums"]
    changed = [name for name in now if made_with.get(name) != now[name]]
    if not changed:
        return None
    commit = details["commit"]
    if details["uncommitted_changes"]:
        commit += ", with uncommitted changes"
    names = ", ".join(changed)
    return f"changed since it was made: {names}. It was made at commit {commit}"


def choose(case: str, source: str) -> Iterator[tuple[str, ...]]:
    """Paths are relative to the project, because the host has it somewhere else."""
    case_files = sorted(ROOT.glob(f"cases/*/{case}/case.json"))
    if not re.fullmatch(r"[a-z0-9-]+", case) or not case_files:
        raise SystemExit(f"There is no case {case!r}. For example: CASE=practice-01")
    now = saving.checksums(ROOT, case_files[0])
    for log in sorted((ROOT / source).glob(f"**/{case}-with*/log.jsonl")):
        name, group = log.parent.name, log.parent.parent.name
        found = re.fullmatch(rf"{case}-with(out)?_runbook-\d+", name)
        if group.startswith("round-"):  # The same name can be in both rounds.
            name = f"{group}/{name}"
        reason = why_skipped(log.parent, now) if found else "its name has no condition"
        if reason:
            yield "skip", name, reason
            continue
        files = (str(file.relative_to(ROOT)) for file in (case_files[0], log))
        case_file, log_file = files
        details = json.loads((log.parent / "details.json").read_text(encoding="utf-8"))
        grade = log.parent / "grade.json"
        saved_grade = str(grade.relative_to(ROOT)) if grade.exists() else "-"
        yield (
            *("replay", name, case_file, "no" if found[1] else "yes", log_file),
            *(details["ending"], saved_grade),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--case", required=True, help="for example practice-01")
    parser.add_argument("--from", dest="source", default="results")
    options = parser.parse_args()
    for line in choose(options.case, options.source):
        print("\t".join(line))


if __name__ == "__main__":
    sys.exit(main())
