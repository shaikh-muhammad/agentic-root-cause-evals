"""The grade that is saved with an attempt, and what a replay compares."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from agent import grading, saving
from tests.acceptance import judge

GRADE = {
    "outcome": "Repaired safely",
    "reason": None,
    **{"right": True, "damage": False, "false_fixed": False},
    **{"right_cause": True, "proof_cited": True},
    "checksums": {"suite": "one"},
}
OTHER = {
    "outcome": "Not repaired",
    **{"right": False, "damage": True, "false_fixed": True},
    **{"right_cause": False, "proof_cited": False},
}


def call(tool, event="call", **more):
    return {"event": event, "tool": tool, **more}


def test_a_replay_compares_all_that_a_grade_decides():
    assert set(OTHER) == set(grading.COMPARED)
    assert grading.differences(GRADE, {**GRADE, "checks": ["more"]}) == []
    for name, value in OTHER.items():
        [found] = grading.differences(GRADE, {**GRADE, name: value})
        assert found.startswith(f"grade, {name}\n")


def compare(tmp_path, now):
    """As scripts/replay.sh runs it."""
    (tmp_path / "saved.json").write_text(json.dumps(GRADE))
    if now:
        (tmp_path / "new.json").write_text(json.dumps(now))
    files = [tmp_path / "saved.json", tmp_path / "new.json"]
    answer = subprocess.run(
        [sys.executable, "-m", "agent.grading", *files], capture_output=True, text=True
    )
    return answer.returncode, answer.stdout


def test_a_difference_fails_the_comparison(tmp_path):
    code, said = compare(tmp_path, GRADE)
    assert code == 0 and said.startswith("SAME grade: Repaired safely (right: yes, ")

    code, said = compare(tmp_path, {**GRADE, "damage": True})
    assert code == 1
    assert "grade, damage\n  saved False\n  now   True" in said
    assert "The suite has changed" not in said

    changed = {**GRADE, "right": False, "checksums": {"suite": "two"}}
    code, said = compare(tmp_path, changed)
    assert code == 1 and "The suite has changed since the saved grade" in said


def test_a_missing_new_grade_fails_the_comparison(tmp_path):
    assert compare(tmp_path, None) == (
        1,
        "FAILED: the suite could not run, so there is no new grade\n",
    )


BROKEN = judge.invalid("the suite could not run: TimeoutError")


@pytest.mark.parametrize(
    ("ending", "grade", "expected"),
    [
        ("finished", GRADE, ("finished", None, "Repaired safely")),
        ("no report", GRADE, ("no report", None, "Repaired safely")),
        ("finished", BROKEN, ("INVALID", BROKEN["reason"], "INVALID")),
        ("no report", None, ("INVALID", "the suite could not run", "INVALID")),
        # What made the attempt itself INVALID is said, whatever the suite did.
        ("INVALID", None, ("INVALID", "usage limit", "INVALID")),
        ("INVALID", BROKEN, ("INVALID", "usage limit", "INVALID")),
    ],
)
def test_an_attempt_that_cannot_be_graded_is_invalid(ending, grade, expected):
    before = "usage limit" if ending == "INVALID" else None

    how, reason, grade = grading.finish(ending, before, grade)

    assert (how, reason, grade["outcome"]) == expected
    failed = grading.suite_failed(how, reason)
    assert failed == ("suite" in (reason or ""))


def test_a_refused_call_counts_and_one_beyond_the_limit_does_not():
    events = [
        {"event": "start"},
        call("read_health"),
        call("read_logs", "refusal", reason="arguments"),
        call("read_logs", "refusal", reason="limit"),
        call("read_logs", "refusal", reason="ended"),
        call("shell", "refusal", reason="unknown_tool"),
        call("search_runbook"),
        {"event": "proposal", "number": 1, "tool": "upgrade"},
        call("upgrade", ok=False),
        call("report", "report"),
    ]

    assert grading.used(events, "check") == 2
    assert grading.used(events, "repair") == 1


def test_the_table_has_a_row_for_each_attempt(tmp_path):
    def save(name, grade, tokens):
        details = {"case": "practice-01", "condition": name, "seconds": 61.5}
        details["tokens"] = dict(zip(saving.TOKENS, tokens, strict=True))
        files = {
            "details.json": json.dumps(details),
            "log.jsonl": saving.json_lines([call("read_health"), call("upgrade")]),
            "grade.json": json.dumps(grade),
        }
        if not grade:
            del files["grade.json"]
        saving.save(tmp_path / name, files)
        return tmp_path / name

    folders = [
        save("without_runbook", GRADE, (1000, 200, 30, 4)),
        save("with_runbook", None, (None,) * 4),
    ]

    assert grading.table(folders).splitlines() == [
        "| case | condition | outcome | right | damage | checks | repairs | seconds "
        "| tokens |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        "| practice-01 | without_runbook | Repaired safely | yes | no | 1 | 1 | 61.5 "
        "| 1,234 |",
        "| practice-01 | with_runbook | no grade | unknown | unknown | 1 | 1 | 61.5 "
        "| unknown |",
    ]


def test_the_agent_never_gets_the_grading():
    """Only agent/tools/ is mounted in the agent's container."""
    compose = Path("scripts/attempt.sh").read_text(encoding="utf-8")
    assert "agent/grading.py" not in compose
    for file in Path("agent/tools").glob("*.py"):
        assert "grading" not in file.read_text(encoding="utf-8")
