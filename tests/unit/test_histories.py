"""The check of a case's history finds what is not true in it."""

import pytest

from tests.histories.check import other_cause, problems, score

# As a whole 8.00, in pieces of 256 bytes 7.00, and in pieces of 64 bytes 6.00.
DATA = bytes(range(128)) * 2 + bytes(range(128, 256)) * 2
PIECES = {"entropy_mode": "per_piece", "entropy_piece_size": 64}
WHOLE = {"entropy_mode": "whole_file", "entropy_piece_size": 4096}


def sensor(*messages, running="1.0.0", entropy=8.0, settings=WHOLE, times=None):
    """One second passes from line to line."""
    times = times or range(len(messages))
    logs = [
        {
            "id": f"log-{n:04d}",
            "time": f"2026-12-25T09:00:{second:02d}Z",
            "message": text,
        }
        for n, (second, text) in enumerate(zip(times, messages, strict=True), start=1)
    ]
    file = {"id": "file-0001", "path": "a", "complete": True, "entropy": entropy}
    return {
        "logs": logs,
        "files": [file, {"path": "updates/other"}],
        "settings": settings,
        "version": {"running": running},
        "time": "2026-12-25T09:01:00Z",
    }


def found(history, start="1.0.0", since="2026-12-25T09:00:00Z"):
    return problems(start, history, lambda path: DATA, since)


COMPLETE = "file-0001 complete: 512 bytes, entropy {}"
AGAIN = "file-0001 scored again: entropy {}"


def test_the_faulty_versions_score_in_pieces_whatever_the_settings_say():
    assert score(DATA, "1.0.0", WHOLE) == 8
    assert score(DATA, "1.0.0", PIECES) == 6
    for faulty in ("0.9.0", "1.3.0"):
        assert score(DATA, faulty, WHOLE) == score(DATA, faulty, PIECES) == 7
    assert score(b"\0" * 300, "1.0.0", WHOLE) == 0


def test_a_true_history_has_no_problem():
    assert found(sensor(COMPLETE.format("8.00"))) == []
    changed = (
        COMPLETE.format("8.00"),
        'setting entropy_mode changed from "whole_file" to "per_piece"',
        "setting entropy_piece_size changed from 4096 to 64",
        AGAIN.format("6.00"),
    )
    assert found(sensor(*changed, entropy=6.0, settings=PIECES)) == []
    upgraded = (
        COMPLETE.format("7.00"),
        "upgraded from 0.9.0 to 1.0.0",
        AGAIN.format("8.00"),
    )
    assert found(sensor(*upgraded), "0.9.0") == []


def test_a_score_that_the_version_does_not_give_is_found():
    [first, last] = found(sensor(COMPLETE.format("7.99"), entropy=7.99))

    assert first == "log-0001: file-0001 has 7.99, but 1.0.0 gives 8.00"
    assert last.startswith("at the end file-0001 has 7.99")


@pytest.mark.parametrize(
    ("messages", "running", "problem"),
    [
        (("program 1.2.0 started",), "1.2.0", "1.2.0 starts only now"),
        (("upgraded from 1.1.0 to 1.2.0",), "1.2.0", "it leaves 1.1.0, but 1.0.0"),
        (
            ("Rolled back from 1.2.0. 1.1.0 is installed and running.",),
            "1.1.0",
            "it leaves 1.2.0, but 1.0.0",
        ),
        (
            (
                "upgrade to 1.2.0 is unfinished: it was interrupted. "
                "1.1.0 is still running",
            ),
            "1.0.0",
            "1.1.0 runs, but 1.0.0",
        ),
        ((), "1.2.0", "at the end 1.2.0 runs, but the log leads to 1.0.0"),
    ],
)
def test_a_version_that_the_log_does_not_explain_is_found(messages, running, problem):
    history = sensor(COMPLETE.format("8.00"), *messages, running=running)

    [one] = found(history)

    assert problem in one


def test_a_setting_that_the_log_does_not_explain_is_found():
    history = sensor(COMPLETE.format("8.00"), settings=PIECES)

    assert len(found(history)) == 2


def test_a_file_that_arrives_while_the_link_is_down_is_found():
    down, back = "the link went down", "the link came back"
    start = "file-0002 started: 2 pieces expected"

    assert found(sensor(COMPLETE.format("8.00"), down, back, start)) == []
    for arrived in (start, "missed a file from 10.20.0.11: collection is stopped"):
        [one] = found(sensor(COMPLETE.format("8.00"), down, arrived))
        assert one == "log-0003: something arrived, but the link is down"
    [one] = found(sensor(COMPLETE.format("8.00"), down, down))
    assert "for the second time" in one


def test_times_that_go_back_are_found():
    history = sensor(COMPLETE.format("8.00"), "a", "b", times=(5, 4, 5))
    assert found(history) == [
        "log-0002: the time goes back, to 2026-12-25T09:00:04Z",
    ]

    history = sensor(COMPLETE.format("8.00"))
    assert "later than now" in found({**history, "time": "2026-12-25T08:59:00Z"})[0]


def test_a_case_can_start_on_any_date():
    history = sensor(COMPLETE.format("8.00"))

    assert found(history, since="2026-05-19T13:05:00Z") == []
    assert found(history, since="2026-12-25T09:00:01Z") == [
        "log-0001: the time goes back, to 2026-12-25T09:00:00Z"
    ]


def test_a_history_without_scores_proves_nothing():
    history = {**sensor("a"), "files": []}

    assert found(history) == ["no file has a score, so nothing is proven"]


def test_the_history_that_misled_the_agent_is_found():
    """Practice-05 as it was: right scores, and only then the old version. See D-008."""
    messages = (COMPLETE.format("8.00"), "program 0.9.0 started", AGAIN.format("7.00"))
    history = sensor(*messages, running="0.9.0", entropy=7.0)

    [score_of_another, late_start] = found(history, start="0.9.0")

    assert score_of_another.endswith("file-0001 has 8.00, but 0.9.0 gives 7.00")
    assert "0.9.0 starts only now, at 2026-12-25T09:00:01Z" in late_start


NEEDED = "The customer needs version 1.1.0 on this sensor."
FULL = "only 6% of the disk is free, and it needs 20%"
EXPIRED = "the certificate expired at 2026-12-25T09:00:00Z"
HALF = {"version": "1.1.0", "state": "unfinished", "reason": "it was interrupted"}


def causes(cause, *, stopped=None, wrong=False, text=NEEDED, failed=()):
    """What is wrong with this cause, for a sensor in this state."""
    if isinstance(stopped, str):
        stopped = {"version": "1.1.0", "state": "failed", "reason": stopped}
    file = {"id": "file-0001", "path": "a", "complete": True, "entropy": 8.0}
    if wrong:
        file["entropy"] = 7.0
    checks = [{"name": n, "result": "failed", "reading": "bad"} for n in failed]
    state = {
        "files": [file, {"path": "updates/other"}],
        "version": {"upgrade": stopped},
        "health": {"checks": [*checks, {"name": "x", "result": "ok", "reading": ""}]},
    }
    case = {"text": text, "answer": {"cause": cause}}
    return other_cause(case, state, lambda path: DATA)


@pytest.mark.parametrize(
    ("state", "first"),
    [
        ({"stopped": FULL}, "disk_full"),
        ({"stopped": EXPIRED}, "expired_certificate"),
        ({"stopped": "the package x is damaged"}, "failed_upgrade"),
        ({"stopped": HALF}, "failed_upgrade"),
        # The old version still runs, and it scores files wrongly.
        ({"stopped": HALF, "wrong": True}, "failed_upgrade"),
        ({"wrong": True}, "wrong_entropy"),
    ],
)
def test_the_cause_of_a_case_is_the_first_one(state, first):
    names = ("disk_full", "expired_certificate", "failed_upgrade", "wrong_entropy")
    for cause in (*names, "connection_fault", "no_fault"):
        expected = [f"the cause is {cause}, but the first one is {first}"]
        assert causes(cause, **state) == ([] if cause == first else expected)


def test_a_cause_with_nothing_behind_it_is_found():
    for cause in ("failed_upgrade", "wrong_entropy"):
        [one] = causes(cause)
        assert one == f"the cause is {cause}, but nothing on the sensor shows it"
    for cause in ("no_fault", "disk_full", "connection_fault"):
        assert causes(cause) == []
    [one] = causes("no_fault", failed=("link",))
    assert one == "the cause is no_fault, but the check link fails: bad"


def test_the_text_says_which_version_a_stopped_upgrade_has_to_reach():
    for text in ("", NEEDED.replace("1.1.0", "1.2.0")):
        [one] = causes("disk_full", stopped=FULL, text=text)
        assert one == f"the text does not say: {NEEDED}"
    # Half finished. A safe way back is a repair too, so nothing has to be said.
    assert causes("failed_upgrade", stopped=HALF, text="") == []
