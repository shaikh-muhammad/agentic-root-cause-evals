"""Saves a run of agent/baseline.py in the format of a recording, marked scripted.

scripts/baseline.sh runs it in a container after the attempt. What does not exist for a
script, such as turns and tokens, is null.
"""

import argparse
import hashlib
import json
from pathlib import Path

from agent import grading, saving

ROOT = Path(__file__).resolve().parent.parent
# The script has no runbook.
CONDITION = "without_runbook"
SCRIPTED = "scripted"


def save(log: Path, grade_file: Path, case_file: Path, out: Path, about: dict) -> str:
    """Returns the name of the new folder. It never replaces one."""
    events = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
    reported = any(event["event"] == "report" for event in events)
    how, reason, grade = grading.finish(
        "finished" if reported else "no report", None, grading.read(grade_file)
    )
    case, group = case_file.parent.name, out / "baseline"
    name = saving.next_name(group, f"{case}-{CONDITION}")
    code = (ROOT / "agent" / "baseline.py").read_bytes()
    details = {
        "attempt": name,
        "case": case,
        "condition": CONDITION,
        "source": SCRIPTED,
        "ending": how,
        "reason": reason,
        "stopped_early": None,
        "date": about["date"],
        "checksums": {
            **saving.checksums(ROOT, case_file),
            "baseline": hashlib.sha256(code).hexdigest(),
        },
        "model": SCRIPTED,
        "claude_code_version": SCRIPTED,
        "answered_by": [],
        "commit": about["commit"],
        "uncommitted_changes": about["changes"] == "yes",
        "seconds": about["seconds"],
        "seconds_with_sensor": about["seconds_with_sensor"],
        "turns": None,
        "tokens": dict.fromkeys(saving.TOKENS),
        "left_out_of_stream": [],
    }
    attempt = saving.attempt_file(events, source=SCRIPTED, condition=CONDITION)
    files = {
        "log.jsonl": saving.json_lines(saving.without_private(events)),
        "attempt.json": _pretty(saving.without_private(attempt)),
        "details.json": _pretty(saving.without_private(details)),
        "grade.json": _pretty(saving.without_private(grade)),
    }
    saving.save(group / name, files)
    return name


def _pretty(value: object) -> str:
    return json.dumps(value, indent=2) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("log", type=Path)
    parser.add_argument("grade", type=Path, help="there is none if the suite failed")
    parser.add_argument("case_file", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--changes", choices=("yes", "no"), required=True)
    parser.add_argument("--seconds", type=int, required=True)
    parser.add_argument("--seconds-with-sensor", type=int, required=True)
    options = vars(parser.parse_args())
    files = [options.pop(name) for name in ("log", "grade", "case_file", "out")]
    print(save(*files, options))


if __name__ == "__main__":
    main()
