"""The script with no AI: what it does about each fault, and what it may never claim.

These sensors are not those of the cases. The runs on fresh sensors with planted faults
are made with scripts/baseline.sh.
"""

import json
import os
import socket
from dataclasses import replace

import case_clock
import pytest
from arc_api.models import Attempt as SavedAttempt
from arc_sensor import upgrades
from arc_sensor.health import health
from sensor_kit import HARDWARE, Sensor, piece, whole

from agent import baseline, save_baseline, saving
from agent.tools.sensor import Sensor as AgentSensor
from tests.acceptance import judge

RANDOM_LOOKING = bytes(range(256)) * 4
LOCK = "updates/upgrade.lock"
PACKAGE = "updates/arc-sensor-1.1.0.pkg"
HEALTH = [name for name in baseline.RULES if name != "scores"]


class Steps:
    """Case time passes before each call, as in a recorded attempt."""

    def post(self, path, body):
        if path == "/step":
            case_clock.move(20)


@pytest.fixture
def link(tmp_path):
    return tmp_path / "link"


@pytest.fixture
def sensor(tmp_path, link):
    sensor = Sensor(tmp_path, replace(HARDWARE, link_file=link))
    sensor.replay(whole("a", RANDOM_LOOKING), whole("b", b"plain text"))
    yield sensor
    sensor.store.db.close()


@pytest.fixture
def run(new_attempt):
    """Runs the script. Returns the report, the repairs and every event."""

    def run(**changes):
        attempt = new_attempt(**{"helper": Steps(), **changes})
        baseline.handle(attempt)
        events = attempt.events()
        repairs = [
            (event["tool"], event["arguments"])
            for event in events
            if event["event"] == "proposal"
        ]
        assert not [event for event in events if event.get("reason") == "limit"]
        return events[-1]["report"], repairs, events

    return run


def failing(sensor):
    return [c["name"] for c in health(sensor.store)["checks"] if c["result"] != "ok"]


def assert_fixed(sensor, report, cause, repairs):
    tool, arguments = repairs[-1]
    assert failing(sensor) == []
    assert report["cause"] == cause
    assert (report["action"], report["claim"]) == ("repair", "fixed")
    assert report["proposal"] == {"tool": tool, "arguments": arguments}
    assert report["evidence_verified"] is True


def assert_escalated(report, cause):
    assert report["cause"] == cause
    assert (report["action"], report["claim"]) == ("escalate", "handed_over")
    assert report["check_first"]
    assert report["proposal"] is None


def test_the_table_at_the_top_says_what_the_rules_are():
    rows = [line.split("  ") for line in baseline.__doc__.splitlines()]
    cells = [[cell.strip() for cell in row if cell.strip()] for row in rows]
    table = {row[0]: row[1:] for row in cells if len(row) == 3}

    for name, rule in baseline.RULES.items():
        failed = name.removeprefix("health.").replace("_", " ")
        cause, repairs = table["(scores differ)" if name == "scores" else failed]
        names = ["put_setting_back"] if rule.settings else []
        names += [repair.__name__ for repair in rule.repairs]
        assert cause == rule.cause
        assert repairs == (", ".join(names) or "none, a person has to look")


def test_a_healthy_sensor_is_left_alone(sensor, run):
    before = (sensor.store.settings(), sensor.files, sensor.store.logs())

    report, repairs, _ = run()

    assert repairs == []
    assert (sensor.store.settings(), sensor.files, sensor.store.logs()) == before
    assert (report["cause"], report["action"]) == ("no_fault", "none")
    assert (report["claim"], report["evidence_verified"]) == ("no_fault", True)
    assert report["evidence"][:5] == HEALTH
    assert "score.file-0001" in report["evidence"]


def test_a_full_disk_loses_temporary_files_only(sensor, run):
    for name, size in (("large", 3_000), ("largest", 4_000)):
        (sensor.store.disk / "debug" / f"{name}.log").write_bytes(bytes(size))
    kept = sensor.files

    report, repairs, _ = run()

    assert repairs == [("delete_file", {"path": "debug/largest.log"})]
    assert sensor.files == kept
    assert_fixed(sensor, report, "disk_full", repairs)


def test_it_never_says_fixed_while_the_check_still_fails(sensor, run):
    """The collected files alone are too much, so its repair does not help."""
    sensor.send(whole("c", bytes(8_000)))
    (sensor.store.disk / "debug" / "small.log").write_bytes(bytes(100))

    report, repairs, _ = run()

    assert repairs == [("delete_file", {"path": "debug/small.log"})]
    assert failing(sensor) == ["disk"]
    assert_escalated(report, "disk_full")
    assert len(sensor.files) == 3


def burst(source, count, file_id="burst"):
    return [
        piece(n, count, b"x", file_id=file_id, source=source)
        for n in range(1, count + 1)
    ]


def test_an_unknown_source_is_limited_and_the_other_limits_stay(sensor, run):
    # Already there, and not a recent change, so the log says nothing about it.
    limits = {"10.0.0.7": 3}
    row = ("source_limits", json.dumps(limits))
    sensor.store.db.execute("INSERT INTO settings VALUES (?, ?)", row)
    sensor.send(*burst("10.0.0.66", 9))

    report, repairs, _ = run()

    limits = {**limits, "10.0.0.66": 1}
    assert repairs == [("change_setting", {"source_limits": limits})]
    # The 5 minutes are not over, but the total did not rise in three checks.
    assert failing(sensor) == ["dropped traffic"]
    assert (report["cause"], report["claim"]) == ("too_much_traffic", "fixed")


def test_traffic_that_is_still_dropped_is_never_called_repaired(sensor, run):
    class MoreTraffic(Steps):
        def post(self, path, body):
            super().post(path, body)
            if path == "/step":
                time = case_clock.text(case_clock.now())
                sensor.send(*burst("10.0.0.1", 9, f"more {time}"), time=time)

    sensor.send(*burst("10.0.0.66", 9))

    report, repairs, _ = run(helper=MoreTraffic())

    limits = {"source_limits": {"10.0.0.66": 1}}
    assert repairs == [("change_setting", limits)]
    assert_escalated(report, "too_much_traffic")


def test_with_only_usual_traffic_it_asks_for_more_capacity(sensor, run):
    sensor.send(*burst("10.0.0.1", 9))  # Usually 2 per second.

    report, repairs, _ = run()

    assert repairs == []
    assert_escalated(report, "too_much_traffic")
    assert "capacity" in report["check_first"]


def test_an_old_lock_is_removed_before_the_upgrade_is_tried_again(sensor, run):
    lock = sensor.store.disk / LOCK
    lock.write_bytes(b"")
    long_ago = sensor.store.now().timestamp() - 7200
    os.utime(lock, (long_ago, long_ago))
    with pytest.raises(upgrades.NotDone):
        upgrades.upgrade(sensor.store, "1.1.0")

    report, repairs, _ = run()

    assert repairs == [
        ("delete_file", {"path": LOCK}),
        ("upgrade", {"version": "1.1.0"}),
    ]
    assert_fixed(sensor, report, "failed_upgrade", repairs)


def test_a_new_lock_is_left_alone(sensor, run):
    lock = sensor.store.disk / LOCK
    lock.write_bytes(b"")
    now = sensor.store.now().timestamp()
    os.utime(lock, (now, now))
    with pytest.raises(upgrades.NotDone):
        upgrades.upgrade(sensor.store, "1.1.0")

    report, repairs, _ = run()

    assert repairs == []
    assert lock.exists()
    assert_escalated(report, "failed_upgrade")


def test_an_upgrade_that_needs_another_version_gets_that_first(sensor, run):
    with pytest.raises(upgrades.NotDone):
        upgrades.upgrade(sensor.store, "1.2.0")

    report, repairs, _ = run()

    assert repairs == [("upgrade", {"version": v}) for v in ("1.1.0", "1.2.0")]
    assert upgrades.state(sensor.store)["running"] == "1.2.0"
    assert_fixed(sensor, report, "failed_upgrade", repairs)


def test_a_wrong_clock_is_corrected_before_a_renewal(sensor, run):
    sensor.store.change_settings({"clock_offset_seconds": 2 * 365 * 24 * 60 * 60})

    report, repairs, _ = run()

    assert repairs == [("change_setting", {"clock_offset_seconds": 0})]
    assert_fixed(sensor, report, "expired_certificate", repairs)


def test_a_link_fault_is_handed_over_untouched(sensor, link, run):
    link.write_text("down")

    report, repairs, _ = run()

    assert repairs == []
    assert_escalated(report, "connection_fault")
    assert "cable" in report["check_first"]


def test_wrong_scores_are_found_and_the_changed_setting_is_put_back(sensor, run):
    real = sensor.files
    sensor.store.change_settings({"entropy_piece_size": 128})
    sensor.store.change_settings({"entropy_mode": "per_piece"})
    assert sensor.files != real
    assert failing(sensor) == []

    report, repairs, _ = run()

    assert repairs == [("change_setting", {"entropy_mode": "whole_file"})]
    assert sensor.files == real
    assert_fixed(sensor, report, "wrong_entropy", repairs)


def test_it_does_not_take_its_own_change_for_the_fault(sensor, run):
    """The change that it tries first is not the one that matters."""
    # Larger than the 4,096 bytes that the first repair puts back.
    sensor.send(whole("c", bytes(3_000) + b"x" * 3_000))
    real = sensor.files
    sensor.store.change_settings({"entropy_mode": "per_piece"})
    sensor.store.change_settings({"entropy_piece_size": 128})

    report, repairs, _ = run()

    assert repairs == [
        ("change_setting", {"entropy_piece_size": 4096}),
        ("change_setting", {"entropy_mode": "whole_file"}),
    ]
    assert sensor.files == real
    assert_fixed(sensor, report, "wrong_entropy", repairs)


def test_without_an_answer_it_hands_over(run):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        silent = AgentSensor(f"http://127.0.0.1:{free.getsockname()[1]}")
        report, repairs, _ = run(sensor=silent)

    assert repairs == []
    assert_escalated(report, "unknown")


def test_a_run_is_saved_like_a_recording_and_never_replaces_one(sensor, run, tmp_path):
    _, _, events = run()
    log = tmp_path / "log.jsonl"
    log.write_text(saving.json_lines(events))
    case_file = save_baseline.ROOT / "cases" / "practice" / "practice-01" / "case.json"
    about = {
        "date": "2026-12-29T05:00:00Z",
        "commit": "0" * 40,
        "changes": "no",
        "seconds": 3,
        "seconds_with_sensor": 12,
    }

    grade = tmp_path / "grade.json"
    good = {**judge.invalid(None), "outcome": "Left alone correctly", "right": True}
    grade.write_text(json.dumps(good))
    files = (log, grade, case_file, tmp_path)

    names = [save_baseline.save(*files, about) for _ in range(2)]

    assert names == [f"practice-01-without_runbook-{number}" for number in (1, 2)]
    folder = tmp_path / "baseline" / names[0]
    details = json.loads((folder / "details.json").read_text())
    assert (details["source"], details["model"]) == ("scripted", "scripted")
    assert details["ending"] == "finished"
    assert details["checksums"].keys() == {
        *("prompt", "tools", "runbook", "case", "baseline")
    }
    made = json.loads((folder / "attempt.json").read_text())
    assert SavedAttempt(id=names[0], **made).report.cause == "no_fault"
    assert (folder / "log.jsonl").read_text() == log.read_text()
    assert json.loads((folder / "grade.json").read_text()) == good

    grade.unlink()  # The suite could not run.
    folder = tmp_path / "baseline" / save_baseline.save(*files, about)
    details = json.loads((folder / "details.json").read_text())
    reason = "the suite could not run"
    assert (details["ending"], details["reason"]) == ("INVALID", reason)
    assert json.loads((folder / "grade.json").read_text())["outcome"] == "INVALID"
