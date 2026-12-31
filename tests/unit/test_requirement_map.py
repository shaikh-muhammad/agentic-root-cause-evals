"""The requirement map counts only a tagged test that ran and passed."""

import json
from pathlib import Path

import pytest

from tests import requirement_map
from tests.requirement_map import FAILED, NOT_RUN, PASSED, Test, write_map

REQUIREMENTS = {"R1": "Users sign in.", "R2": "The list shows sensors."}
TESTS = [
    Test("unit::a[1]", "unit", "tests/unit/test_a.py", "a[1]", ("R1",)),
    Test("unit::a[2]", "unit", "tests/unit/test_a.py", "a[2]", ("R1",)),
    Test("api::b", "api", "tests/api/b.spec.ts", "b", ("R1", "R2")),
    Test("api::c", "api", "tests/api/c.spec.ts", "c", ()),
]
ALL_PASSED = {test.key: PASSED for test in TESTS}


def made(tests=TESTS, **changed):
    results = {**ALL_PASSED, **changed}
    return write_map(REQUIREMENTS, tests, results, "Latest saved runs: none.")


def test_all_is_well_when_every_tagged_test_passed():
    text, wrong = made(**{"api::c": FAILED})  # It has no tag.

    assert wrong == []
    assert "| R1 | Users sign in. | 2 unit, 1 api | passed |" in text
    assert "- `tests/unit/test_a.py`: a (2 cases): passed" in text
    assert "Not proven: nothing." in text


@pytest.mark.parametrize("result", [FAILED, NOT_RUN])
def test_one_test_that_did_not_pass_is_enough_to_fail(result):
    text, wrong = made(**{"unit::a[2]": result})

    assert wrong == [f"R1: 1 {result.upper()}"]
    assert f"a (2 cases): 1 {result}, 1 passed" in text


def test_a_test_without_a_saved_result_did_not_run():
    results = {key: PASSED for key in ALL_PASSED if key != "api::b"}

    _, wrong = write_map(REQUIREMENTS, TESTS, results, "")

    assert wrong == ["R1: 1 DID NOT RUN", "R2: 1 DID NOT RUN"]


def test_a_requirement_without_a_test_and_an_unknown_tag_fail():
    odd = Test("unit::d", "unit", "tests/unit/test_d.py", "d", ("R99",))

    text, wrong = made([TESTS[0], odd])

    assert wrong[0] == "R2: NO TEST"
    assert wrong[1].startswith("R99: ")
    assert "| R2 | The list shows sensors. | none | NO TEST |" in text


def test_the_results_of_both_runners_are_read(tmp_path):
    unit = tmp_path / "unit.xml"
    unit.write_text(
        '<testsuites><testsuite timestamp="2026-12-29T05:00:00">'
        '<testcase classname="tests.unit.test_a" name="good" />'
        '<testcase classname="tests.unit.test_a" name="bad"><failure /></testcase>'
        '<testcase classname="tests.unit.test_a" name="broken"><error /></testcase>'
        '<testcase classname="tests.unit.test_a" name="left"><skipped /></testcase>'
        "</testsuite></testsuites>"
    )
    statuses = {"a": "expected", "b": "unexpected", "c": "flaky", "d": "skipped"}
    specs = [
        {
            "file": "x.spec.ts",
            "title": title,
            "tests": [{"projectName": "api", "status": status}],
        }
        for title, status in statuses.items()
    ]
    live = tmp_path / "api.json"
    suites = [{"specs": specs[:2], "suites": [{"specs": specs[2:]}]}]
    live.write_text(json.dumps({"suites": suites}))

    assert list(requirement_map.unit_results(unit).values()) == [
        *(PASSED, FAILED, FAILED, NOT_RUN)
    ]
    # A test that passes only on a second try is not a pass.
    assert requirement_map.live_results(live) == {
        "api::x.spec.ts::a": PASSED,
        "api::x.spec.ts::b": FAILED,
        "api::x.spec.ts::c": FAILED,
        "api::x.spec.ts::d": NOT_RUN,
    }
    assert requirement_map.live_results(tmp_path / "none.json") == {}


def test_browsers_that_run_the_same_file_are_told_apart(tmp_path):
    """Playwright gives them one spec, with the ID of the first browser."""
    tests = [
        {"projectName": "firefox", "status": "expected"},
        {"projectName": "webkit", "status": "unexpected"},
    ]
    spec = {"id": "of-chromium", "file": "x.spec.ts", "title": "a", "tests": tests}
    file = tmp_path / "look.json"
    file.write_text(json.dumps({"suites": [{"specs": [spec]}]}))

    assert requirement_map.live_results(file) == {
        "firefox::x.spec.ts::a": PASSED,
        "webkit::x.spec.ts::a": FAILED,
    }


def test_a_unit_test_has_the_name_that_its_saved_result_has():
    key = requirement_map.unit_key

    assert key("tests/unit/test_a.py::test_b") == "tests.unit.test_a::test_b"
    assert key("tests/unit/test_a.py::TestC::test_b[x::y[1]]") == (
        "tests.unit.test_a.TestC::test_b[x::y[1]]"
    )


def test_every_requirement_is_found():
    text = Path("REQUIREMENTS.md").read_text(encoding="utf-8")

    found = dict(requirement_map.REQUIREMENT.findall(text))

    assert list(found) == [f"R{number}" for number in range(1, 23)]
