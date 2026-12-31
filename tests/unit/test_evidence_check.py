"""What "make test-evidence" must have kept."""

import pytest

from tests.evidence_check import EXCHANGES, check


def suites(project, *names, file="../api/a.spec.ts", status="expected"):
    attachments = [{"name": name, "path": f"{name}.bin"} for name in names]
    test = {
        "projectName": project,
        "status": status,
        "results": [{"attachments": attachments}],
    }
    return [{"suites": [{"specs": [{"title": "t", "file": file, "tests": [test]}]}]}]


@pytest.fixture
def kept(tmp_path):
    for name in ("screenshot", "video", "trace", EXCHANGES):
        (tmp_path / f"{name}.bin").write_text("something")
    return tmp_path


def test_nothing_is_missing(kept):
    page = suites("browser", "screenshot", "video", "trace")

    count, missing = check(page + suites("api", "trace", EXCHANGES), kept)

    assert missing == []
    assert count["tests"] == 2


@pytest.mark.parametrize("name", ["screenshot", "video", "trace"])
def test_a_browser_test_needs_all_three(kept, name):
    (kept / f"{name}.bin").write_text("")  # An empty file is no evidence.

    _, missing = check(suites("webkit", "screenshot", "video", "trace"), kept)

    assert missing == [f"webkit: t: no {name}"]


def test_an_api_test_needs_its_requests_and_responses(kept):
    assert check(suites("api", "trace"), kept)[1] == [f"api: t: no {EXCHANGES}"]


def test_a_skipped_test_has_no_evidence(kept):
    assert check(suites("look", status="skipped"), kept)[1] == []
