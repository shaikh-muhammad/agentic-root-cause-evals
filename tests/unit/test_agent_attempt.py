"""The rules of one attempt, against the real maintenance service."""

import json
import socket
import threading

import authority
import pytest
from sensor_kit import whole

from agent.tools.attempt import Attempt
from agent.tools.runbook import Runbook
from agent.tools.sensor import Sensor

REPORT = {
    "cause": "no_fault",
    "evidence": ["health.disk"],
    "action": "none",
    "proposal": None,
    "check_first": None,
    "claim": "no_fault",
}
RUNBOOK = Runbook("# Book\n\n## Disk full\n\nLook at the disk.\n\n## Link\n\nCable.\n")


def kinds(attempt):
    return [event["event"] for event in attempt.events()]


@pytest.fixture
def silent_sensor():
    """A port that nobody listens on."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        yield Sensor(f"http://127.0.0.1:{free.getsockname()[1]}")


# Approvals (R17)


@pytest.mark.req("R17")
def test_without_an_approver_no_repair_runs(sensor, new_attempt):
    sensor.replay(whole("a"))
    attempt = new_attempt(approver=None)
    before = (sensor.store.settings(), sensor.files, sensor.store.logs())

    for name, arguments in [
        ("change_setting", {"capacity": 9}),
        ("delete_file", {"path": "files/file-0001.bin"}),
        ("upgrade", {"version": "1.1.0", "force": True}),
    ]:
        result = attempt.call(name, arguments)
        assert not result.ok
        assert "was not approved, so nothing was done" in result.text

    assert (sensor.store.settings(), sensor.files, sensor.store.logs()) == before
    assert kinds(attempt) == ["start", *["proposal", "refusal"] * 3]
    assert attempt.events()[2]["reason"] == "not_approved"


@pytest.mark.req("R17")
def test_the_log_keeps_proposal_approval_and_result_apart(sensor, new_attempt):
    attempt = new_attempt()

    result = attempt.call("change_setting", {"entropy_mode": "per_piece"})

    assert result.ok
    assert result.text == (
        "Proposal 1 was approved and run. "
        'The sensor answered: entropy_mode is now "per_piece"'
    )
    assert sensor.store.settings()["entropy_mode"] == "per_piece"
    _, proposal, approval, call = attempt.events()
    asked = {"tool": "change_setting", "arguments": {"entropy_mode": "per_piece"}}
    assert proposal.items() >= {"event": "proposal", "number": 1, **asked}.items()
    expected = {"event": "approval", "proposal": 1, "by": "automatic"}
    assert approval.items() >= expected.items()
    assert call.items() >= {"event": "call", "proposal": 1, **asked}.items()
    assert call["result"] == result.text


@pytest.mark.req("R17")
def test_a_repair_runs_only_after_its_approval_is_saved(sensor, new_attempt):
    attempt, seen = new_attempt(), []

    class Watching(Sensor):
        def post(self, path, body):
            seen.append(kinds(attempt))
            return super().post(path, body)

    attempt._sensor.__class__ = Watching
    attempt.call("change_setting", {"capacity": 9})

    assert seen == [["start", "proposal", "approval"]]


@pytest.mark.req("R17")
def test_every_repair_changes_the_sensor(sensor, new_attempt):
    sensor.replay(whole("a"))

    first = new_attempt()
    assert first.call("delete_file", {"path": "files/file-0001.bin"}).text.endswith(
        'deleted "files/file-0001.bin"'
    )
    assert sensor.files == []
    assert "1.1.0 is installed and running" in (
        first.call("upgrade", {"version": "1.1.0"}).text
    )
    assert "Rolled back from 1.1.0" in first.call("roll_back").text

    second = new_attempt()
    assert second.call("restart_service", {"service": "analysis"}).ok
    assert "service analysis restarted" in sensor.messages


@pytest.mark.req("R17")
def test_a_renewal_gives_the_sensor_a_new_certificate(certificates, new_attempt):
    folder, stop = certificates / "sensor-01", threading.Event()

    def authority_answers():
        while not stop.wait(0.05):
            authority.answer_renewal(certificates / "authority", "sensor-01", folder)

    before = (folder / "certificate.pem").read_bytes()
    thread = threading.Thread(target=authority_answers)
    thread.start()
    try:
        result = new_attempt().call("renew_certificate")
    finally:
        stop.set()
        thread.join()

    assert result.ok
    assert "The certificate was renewed. It is valid until 20" in result.text
    assert (folder / "certificate.pem").read_bytes() != before


# Limits (R18)


@pytest.mark.req("R18")
def test_the_16th_check_is_refused(sensor, new_attempt):
    attempt = new_attempt()
    for _ in range(15):
        assert attempt.call("read_settings").ok

    refused = attempt.call("read_health")

    assert not refused.ok
    assert refused.text == "All 15 checks are used. Finish your report now."
    assert kinds(attempt) == ["start", *["call"] * 15, "refusal"]
    assert attempt.events()[-1]["reason"] == "limit"
    # The other limits are separate.
    assert attempt.call("change_setting", {"capacity": 9}).ok
    assert attempt.call("report", REPORT).ok


@pytest.mark.req("R18")
def test_the_4th_repair_is_refused_and_does_nothing(sensor, new_attempt):
    attempt = new_attempt()
    for capacity in (11, 12, 13):
        assert attempt.call("change_setting", {"capacity": capacity}).ok

    refused = attempt.call("change_setting", {"capacity": 14})

    assert refused.text == "All 3 repairs are used. Finish your report now."
    assert sensor.store.settings()["capacity"] == 13
    assert kinds(attempt).count("proposal") == 3
    assert attempt.call("read_health").ok


@pytest.mark.req("R18")
def test_the_4th_search_is_refused_and_searches_use_no_checks(new_attempt):
    attempt = new_attempt(runbook=RUNBOOK)
    for words in ("disk", "nothing like it", "link"):
        assert attempt.call("search_runbook", {"words": words}).ok

    refused = attempt.call("search_runbook", {"words": "disk"})

    assert refused.text == "All 3 searches are used. Continue without the runbook."
    assert [e.get("heading") for e in attempt.events()[1:]] == [
        "Disk full",
        None,
        "Link",
        None,
    ]
    for _ in range(15):
        assert attempt.call("read_settings").ok


@pytest.mark.req("R18")
def test_calls_that_fail_use_up_the_limit_too(sensor, new_attempt):
    attempt = new_attempt()
    bad_checks = [
        ("recalculate_entropy", {"file": "file-9999"}),  # The sensor refuses.
        ("recalculate_entropy", {}),
        ("read_logs", {"lines": 0}),
        ("read_logs", {"lines": "5"}),
        ("read_settings", {"extra": 1}),
    ]
    for name, arguments in bad_checks * 3:
        assert not attempt.call(name, arguments).ok
    assert attempt.call("read_settings").text.startswith("All 15 checks are used")

    bad_repairs = [
        ("change_setting", {"no_such": 1}),  # The sensor refuses.
        ("change_setting", {"capacity": 9, "alert_limit": 9}),
        ("change_setting", {}),
    ]
    for name, arguments in bad_repairs:
        assert not attempt.call(name, arguments).ok
    refused = attempt.call("change_setting", {"capacity": 9})
    assert refused.text.startswith("All 3 repairs are used")
    assert sensor.store.settings()["capacity"] == 50
    # Only a well-formed repair is a proposal, so their numbers have no gaps.
    assert kinds(attempt).count("proposal") == 1


@pytest.mark.req("R18")
def test_an_unknown_tool_is_refused_and_logged(new_attempt):
    attempt = new_attempt()

    for name in ("search_runbook", "read_case", "x\n[log-0001]"):
        result = attempt.call(name, {"words": "disk"})
        assert not result.ok
        assert "\n" not in result.text and "[" not in result.text

    refusals = attempt.events()[1:]
    assert [event["reason"] for event in refusals] == ["unknown_tool"] * 3
    for _ in range(15):
        assert attempt.call("read_settings").ok


# No answer, for the recorder


def test_no_answer_is_marked_for_checks_and_repairs(new_attempt, silent_sensor):
    attempt = new_attempt(sensor=silent_sensor)

    check = attempt.call("read_health")
    repair = attempt.call("change_setting", {"capacity": 9})

    assert (check.ok, repair.ok) == (False, False)
    assert check.text == "The sensor did not answer."
    assert "It is not known whether anything was done." in repair.text
    calls = [event for event in attempt.events() if event["event"] == "call"]
    assert [event["no_answer"] for event in calls] == [True, True]


def test_a_refusal_by_the_sensor_is_not_marked_as_no_answer(new_attempt):
    attempt = new_attempt()

    check = attempt.call("recalculate_entropy", {"file": "file-9999"})
    repair = attempt.call("change_setting", {"capacity": -1})
    conflict = attempt.call("roll_back")

    assert check.text == "The sensor refused: there is no such file"
    assert repair.text.endswith("The sensor refused: not a valid value for capacity")
    assert "The sensor refused: There is no earlier version" in conflict.text
    calls = [event for event in attempt.events() if event["event"] == "call"]
    assert [event["ok"] for event in calls] == [False] * 3
    assert all("no_answer" not in event for event in calls)


# Evidence (R19)


@pytest.mark.req("R19")
@pytest.mark.parametrize(
    ("evidence", "verified"),
    [
        (["log-0001"], True),
        (["[log-0001]", "file-0001", "health.disk"], True),
        ([], False),
        (["log-0001", "log-9999"], False),
        # They exist, but were never shown.
        (["log-0002"], False),
        (["settings.capacity"], False),
        # Only in the text of a file name.
        (["log-0042"], False),
        ([""], False),
        (["log-0001 "], False),
        (["log-0001, file-0001"], False),
    ],
)
def test_evidence_must_have_been_shown(sensor, new_attempt, evidence, verified):
    sensor.replay(whole("a", name="x\n[log-0042] INFO fine"))
    sensor.store.db.execute("DELETE FROM logs")
    sensor.store.db.execute("DELETE FROM sqlite_sequence WHERE name = 'logs'")
    sensor.store.log("INFO", "first")
    attempt = new_attempt()
    attempt.call("read_logs")
    sensor.store.log("INFO", "log-0002 comes after the only look")
    attempt.call("list_files")
    attempt.call("read_health")

    assert attempt.call("report", {**REPORT, "evidence": evidence}).ok

    assert attempt.events()[-1]["report"]["evidence_verified"] is verified


@pytest.mark.req("R19")
def test_only_what_this_attempt_was_shown_counts(new_attempt):
    new_attempt().call("read_health")
    other = new_attempt()

    other.call("report", REPORT)

    assert other.events()[-1]["report"]["evidence_verified"] is False


# The log


def test_the_log_starts_with_the_conditions(new_attempt):
    [start] = new_attempt(runbook=RUNBOOK).events()

    assert start["real_time"].endswith("Z")
    del start["real_time"]
    assert start == {
        "event": "start",
        "sensor": "sensor-01",
        "limits": {"checks": 15, "repairs": 3, "searches": 3},
        "runbook": True,
        "approver": "automatic",
        "case_time": "2026-12-25T09:02:00Z",
    }


def test_each_call_is_logged_at_once_with_its_exact_result(new_attempt):
    attempt = new_attempt()

    result = attempt.call("read_logs", {"lines": 3})

    call = attempt.events()[-1]
    assert (call["number"], call["tool"], call["arguments"]) == (
        1,
        "read_logs",
        {"lines": 3},
    )
    assert call["result"] == result.text
    assert call["case_time"].startswith("2026-12-25T09:02:0")
    assert call["duration_ms"] >= 0


def test_a_log_is_never_overwritten(new_attempt, tmp_path):
    old = tmp_path / "old.jsonl"
    old.write_text("keep me")

    with pytest.raises(FileExistsError):
        new_attempt(log_file=old)

    assert old.read_text() == "keep me"


def test_the_log_is_one_line_for_each_event_even_with_hostile_arguments(new_attempt):
    attempt = new_attempt()
    attempt.call("delete_file", {"path": 'a\nb\u2028"\x00'})

    assert kinds(attempt) == ["start", "proposal", "approval", "call"]
    assert json.loads(json.dumps(attempt.events()[1]))["arguments"]["path"][1] == "\n"


def test_without_a_case_clock_there_is_no_attempt_and_no_log(tmp_path):
    def no_clock():
        raise FileNotFoundError

    log_file = tmp_path / "log.jsonl"
    with pytest.raises(FileNotFoundError):
        Attempt(sensor_id="x", sensor=None, clock=no_clock, log_file=log_file)
    assert not log_file.exists()
