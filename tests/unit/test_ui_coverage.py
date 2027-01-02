"""The report on the controls counts only saved results, and hides nothing."""

import base64
import json

from tests import ui_coverage


def row(user, element="button Play", why=None):
    return {
        **{"page": "Case", "element": element, "user": user},
        **{"says": "Plays", "states": ["open"], "why": why},
    }


def saved(*results):
    """As Playwright writes it: one test for each user."""
    tests = []
    for about, status in results:
        body = base64.b64encode(json.dumps(about).encode()).decode()
        attached = [{"name": "trace"}, {"name": "controls", "body": body}]
        result = {"status": status, "attachments": attached}
        tests.append({"results": [result]})
    file = "../browser/controls/controls.spec.ts"
    return {"suites": [{"specs": [{"file": file, "tests": tests}]}]}


def about(user, *rows, problems=()):
    return {"user": user, "rows": [*rows], "problems": [*problems]}


def made(*results):
    return ui_coverage.write(*ui_coverage.found(saved(*results)), "now")


WELL = [
    (about("engineer", row("engineer"), row("engineer", "link Fleet")), "passed"),
    (about("viewer", row("viewer", "link Fleet")), "passed"),
]


def test_all_is_well_when_every_control_passed_for_both_users():
    text, well = made(*WELL)

    assert well
    assert "**3 of 3** controls passed (engineer 2 of 2, viewer 1 of 1)." in text
    assert "| Case | button Play | engineer | Plays | pass |" in text
    assert "Other problems: none." in text


def test_a_control_without_a_check_counts_and_fails():
    new = row("viewer", "button New", "It has no check")

    text, well = made(WELL[0], (about("viewer", new), "failed"))

    assert not well
    assert "**2 of 3**" in text
    assert "| button New | viewer | Plays | **FAIL**: It has no check |" in text


def test_an_error_in_the_browser_console_fails_even_if_every_control_passed():
    bad = about("viewer", row("viewer"), problems=["Fleet: An error <b>"])

    text, well = made(WELL[0], (bad, "failed"))

    assert not well
    assert "- viewer: Fleet: An error &lt;b>" in text


def test_a_user_without_a_result_or_a_test_that_failed_otherwise_is_a_problem():
    text, well = made(WELL[0])
    assert not well
    assert "viewer: 0 saved results, not 1" in text

    text, well = made(WELL[0], (WELL[1][0], "timedOut"))
    assert not well
    assert "viewer: the test timedOut" in text


def test_without_any_row_nothing_is_well():
    assert ui_coverage.write([], [], "now")[1] is False
