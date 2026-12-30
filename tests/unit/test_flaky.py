"""The table of tests that changed their result."""

import json

import pytest

from tests.flaky import FAILED, MISSING, PASSED, SKIPPED, main, read, table, unstable

STABLE = {"unit: a": PASSED, "look: b": SKIPPED}


def test_a_test_with_the_same_good_result_is_not_in_the_table():
    assert unstable([STABLE, STABLE]) == {}
    assert "No test changed its result" in table([STABLE, STABLE])


@pytest.mark.parametrize("other", [FAILED, SKIPPED, MISSING])
def test_every_change_is_in_the_table(other):
    second = {**STABLE, "unit: a": other}
    if other == MISSING:
        del second["unit: a"]

    assert unstable([STABLE, second]) == {"unit: a": [PASSED, other]}
    assert f"| unit: a | {PASSED} | {other} |" in table([STABLE, second])


def test_a_test_that_always_fails_is_in_the_table_too():
    assert unstable([{"unit: a": FAILED}] * 2) == {"unit: a": [FAILED, FAILED]}


def save(folder, status, code):
    folder.mkdir(parents=True)
    (folder / "commands.txt").write_text(f"test-api {code} 12\n")
    tests = [{"projectName": "api", "status": status}]
    spec = {"title": "it works", "file": "../api/a.spec.ts", "tests": tests}
    suites = [{"suites": [{"specs": [spec]}]}]
    (folder / "api.json").write_text(json.dumps({"suites": suites}))
    (folder / "unit.xml").write_text(
        '<testsuites><testcase classname="tests.unit.test_a" name="b" /></testsuites>'
    )


def test_the_saved_runs_are_read(tmp_path, capsys):
    save(tmp_path / "run-01", "expected", 0)
    assert read(tmp_path / "run-01") == {
        "make test-api": PASSED,
        "api: a.spec.ts: it works": PASSED,
        "unit: tests.unit.test_a::b": PASSED,
    }
    assert main(tmp_path) == 0

    save(tmp_path / "run-02", "flaky", 1)

    assert main(tmp_path) == 1
    assert "2 failed or changed their result." in capsys.readouterr().out


def test_no_saved_run_is_not_a_pass(tmp_path):
    assert main(tmp_path) == 1
