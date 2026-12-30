"""Which known problems in packages fail the check."""

import json
from pathlib import Path

import pytest

from tests.security.packages import judge, packages, problems


def match(id_="CVE-1", severity="High", state="fixed", source="zlib", name="zlib1g"):
    return {
        "vulnerability": {
            "id": id_,
            "severity": severity,
            "fix": {"state": state, "versions": ["2.0"] if state == "fixed" else []},
        },
        "artifact": {"name": name, "version": "1.0", "upstreams": [{"name": source}]},
    }


def judged(*matches, accepted=()):
    return judge(problems({"api-image": {"matches": matches}}), list(accepted))


ACCEPTED = {"package": "zlib", "problems": ["CVE-1"], "reason": "Nobody uses it."}


@pytest.mark.parametrize("severity", ["High", "Critical"])
def test_a_serious_problem_with_a_fix_fails_even_if_it_is_accepted(severity):
    failed, allowed, _ = judged(match(severity=severity), accepted=[ACCEPTED])

    assert len(failed) == 1
    assert "fixed in 2.0" in failed[0]
    assert allowed == []


@pytest.mark.parametrize("state", ["not-fixed", "wont-fix", "unknown"])
def test_without_a_fix_it_needs_a_written_reason(state):
    problem = match(state=state)

    assert "no reason" in judged(problem)[0][0]
    assert "no reason" in judged(problem, accepted=[{**ACCEPTED, "reason": " "}])[0][0]
    other = {**ACCEPTED, "package": "perl"}
    assert "no reason" in judged(problem, accepted=[other])[0][0]
    failed, allowed, unused = judged(problem, accepted=[ACCEPTED])
    assert (failed, unused) == ([], [])
    assert allowed[0].endswith("Nobody uses it.")


@pytest.mark.parametrize("severity", ["Medium", "Low", "Negligible", "Unknown"])
def test_a_smaller_problem_does_not_fail(severity):
    assert judged(match(severity=severity))[0] == []


def test_an_entry_that_is_not_needed_any_more_is_named():
    assert judged(accepted=[ACCEPTED])[2] == ["CVE-1 in zlib"]


def test_packages_of_one_source_are_one_problem():
    scans = {
        "api-image": {"matches": [match(), match(name="zlib1g-dev")]},
        "console-image": {"matches": [match()]},
    }

    [one] = problems(scans)

    assert one.where == {"api-image", "console-image"}


def test_every_lock_file_is_read():
    found = packages(Path("."))

    for start in ("pkg:pypi/fastapi@", "pkg:pypi/cryptography@", "pkg:pypi/pytest@"):
        assert any(one.startswith(start) for one in found), start
    for start in ("pkg:npm/next@", "pkg:npm/%40playwright/test@"):
        assert any(one.startswith(start) for one in found), start


def test_every_accepted_problem_has_a_real_reason():
    listed = json.loads(Path("tests/security/no-fix-yet.json").read_text("utf-8"))

    for entry in listed["accepted"]:
        assert len(entry["reason"]) > 30, entry["problems"]
        assert entry["problems"]
