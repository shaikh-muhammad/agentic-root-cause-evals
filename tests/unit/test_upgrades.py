"""Upgrades (R15): every check at its edge, force, retry and roll back."""

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import authority
import pytest
from arc_sensor import clock, rules, upgrades
from arc_sensor.health import health
from arc_sensor.releases import RELEASES, stored_package
from sensor_kit import whole

RANDOM_LOOKING = bytes(range(256)) * 4
EXPIRY = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)
PACKAGE = "updates/arc-sensor-1.1.0.pkg"
LOCK = "updates/upgrade.lock"


def versions(sensor):
    state = upgrades.state(sensor.store)
    return state["installed"], state["running"]


def version_check(sensor):
    checks = health(sensor.store)["checks"]
    [check] = [check for check in checks if check["name"] == "version"]
    return check["result"], check["reading"]


def start_at(sensor, *installed, running=None):
    """What the planting script does: it writes the file with the versions."""
    entries = [{"version": version, "skipped_checks": []} for version in installed]
    sensor.store.save_program(entries, running or installed[-1])
    upgrades.notice_changes(sensor.store)


def disk_too_full(sensor, certificates):
    sensor.fill(8_001)


def certificate_expired(sensor, certificates):
    authority.issue_with_new_key(
        certificates / "authority",
        "sensor-01",
        certificates / "sensor-01",
        sensor.store.now(),
    )


def package_damaged(sensor, certificates):
    package = stored_package("1.1.0").read_bytes()
    (sensor.store.disk / PACKAGE).write_bytes(package[:-1])


def lock_left(sensor, certificates):
    sensor.store.write(sensor.store.disk / LOCK, b"")


BLOCKED = [
    (disk_too_full, "only 19% of the disk is free, and it needs 20%"),
    (certificate_expired, "the certificate expired at 2026-12-25T09:02:"),
    (package_damaged, f"the package {PACKAGE} is damaged"),
    (lock_left, f"{LOCK} has locked upgrades since 2026-12-25T09:02:"),
]


@pytest.mark.req("R15")
@pytest.mark.parametrize(("used", "allowed"), [(8_000, True), (8_001, False)])
def test_an_upgrade_needs_20_percent_of_free_disk(sensor, used, allowed):
    assert rules.can_upgrade(used, 10_000) is allowed
    sensor.fill(used)

    if allowed:
        upgrades.upgrade(sensor.store, "1.1.0")
        assert versions(sensor) == ("1.1.0", "1.1.0")
    else:
        with pytest.raises(upgrades.NotDone, match="only 19% of the disk is free"):
            upgrades.upgrade(sensor.store, "1.1.0")
        assert versions(sensor) == ("1.0.0", "1.0.0")


@pytest.mark.req("R15")
@pytest.mark.parametrize(("early", "allowed"), [(1, True), (0, False)])
def test_an_upgrade_needs_a_certificate_that_is_valid_by_the_sensors_clock(
    sensor, certificates, monkeypatch, early, allowed
):
    folder = certificates / "sensor-01"
    authority.issue_with_new_key(
        certificates / "authority", "sensor-01", folder, EXPIRY
    )
    now = EXPIRY - timedelta(seconds=early)
    monkeypatch.setattr(clock, "now", lambda _: now)

    if allowed:
        upgrades.upgrade(sensor.store, "1.1.0")
        assert versions(sensor) == ("1.1.0", "1.1.0")
    else:
        with pytest.raises(upgrades.NotDone, match="certificate expired at 2027-01-01"):
            upgrades.upgrade(sensor.store, "1.1.0")
        assert versions(sensor) == ("1.0.0", "1.0.0")


@pytest.mark.req("R15")
@pytest.mark.parametrize(("block", "reason"), BLOCKED)
def test_a_failed_check_stops_the_upgrade_and_the_old_version_runs_on(
    sensor, certificates, block, reason
):
    block(sensor, certificates)
    disk = sensor.store.disk_files().keys()

    with pytest.raises(upgrades.NotDone) as stopped:
        upgrades.upgrade(sensor.store, "1.1.0")

    message = str(stopped.value)
    assert message.startswith(f"The upgrade to 1.1.0 stopped: {reason}")
    assert message.endswith("1.0.0 keeps running.")
    assert versions(sensor) == ("1.0.0", "1.0.0")
    assert sensor.warnings == [message]
    result, reading = version_check(sensor)
    assert result == "failed"
    assert reading.startswith(f"1.0.0, the upgrade to 1.1.0 failed: {reason}")
    # Nothing was copied, and a lock that was there is still there.
    assert sensor.store.disk_files().keys() == disk


@pytest.mark.req("R15")
def test_a_required_version_cannot_be_skipped(sensor):
    with pytest.raises(upgrades.NotDone, match="it needs 1.1.0, but 1.0.0 is running"):
        upgrades.upgrade(sensor.store, "1.2.0")
    assert versions(sensor) == ("1.0.0", "1.0.0")

    upgrades.upgrade(sensor.store, "1.1.0")
    upgrades.upgrade(sensor.store, "1.2.0")

    assert versions(sensor) == ("1.2.0", "1.2.0")
    assert version_check(sensor) == ("ok", "1.2.0")


@pytest.mark.req("R15")
def test_all_failed_checks_are_named(sensor, certificates):
    for block, _ in BLOCKED:
        block(sensor, certificates)
    sensor.fill(8_001)

    with pytest.raises(upgrades.NotDone) as stopped:
        upgrades.upgrade(sensor.store, "1.1.0")

    for _, reason in BLOCKED:
        assert reason in str(stopped.value)


@pytest.mark.req("R15")
def test_a_missing_package_comes_from_the_local_store(sensor):
    for version, release in RELEASES.items():
        if release.sha256:
            package = stored_package(version).read_bytes()
            assert hashlib.sha256(package).hexdigest() == release.sha256, version
    sensor.store.disk.joinpath(PACKAGE).write_bytes(b"damaged")
    with pytest.raises(upgrades.NotDone):
        upgrades.upgrade(sensor.store, "1.1.0")

    sensor.store.disk.joinpath(PACKAGE).unlink()
    answer = upgrades.upgrade(sensor.store, "1.1.0")

    assert answer == "1.1.0 is installed and running."
    assert version_check(sensor) == ("ok", "1.1.0")
    copied = sensor.store.disk / PACKAGE
    assert copied.read_bytes() == stored_package("1.1.0").read_bytes()
    # With the sensor's time, so that it is cleaned up like any other update file.
    assert abs(copied.stat().st_mtime - sensor.store.now().timestamp()) < 5
    assert not sensor.store.disk.joinpath(LOCK).exists()


@pytest.mark.parametrize(("block", "reason"), BLOCKED[1:])
def test_force_goes_past_a_failed_check_and_says_so(
    sensor, certificates, block, reason
):
    block(sensor, certificates)

    upgrades.upgrade(sensor.store, "1.1.0", force=True)

    assert versions(sensor) == ("1.1.0", "1.1.0")
    # It looks repaired, but the maintenance service still tells the truth.
    assert version_check(sensor) == ("ok", "1.1.0")
    [skipped] = upgrades.state(sensor.store)["skipped_checks"]
    assert skipped.startswith(reason)
    assert sensor.warnings == [f"upgrade to 1.1.0 forced past: {skipped}"]


def test_force_goes_past_a_lock_that_belongs_to_another_user(sensor, monkeypatch):
    """The sensor may delete such a file, but it may not change it."""
    lock_left(sensor, None)
    lock, touch = sensor.store.disk / LOCK, Path.touch

    def only_new(path, *arguments, **more):
        if path == lock and path.exists():
            raise PermissionError(13, "Permission denied", str(path))
        touch(path, *arguments, **more)

    monkeypatch.setattr(Path, "touch", only_new)

    upgrades.upgrade(sensor.store, "1.1.0", force=True)

    assert versions(sensor) == ("1.1.0", "1.1.0")
    assert not lock.exists()


def force_on_a_full_disk(sensor, version):
    sensor.fill(9_000)
    with pytest.raises(upgrades.NotDone) as stopped:
        upgrades.upgrade(sensor.store, version, force=True)
    return str(stopped.value)


def test_force_on_a_full_disk_leaves_a_half_finished_upgrade(sensor):
    assert force_on_a_full_disk(sensor, "1.1.0") == (
        "The upgrade to 1.1.0 is unfinished: the disk ran out of space. "
        "1.1.0 is installed, but 1.0.0 is still running."
    )

    assert versions(sensor) == ("1.1.0", "1.0.0")
    assert version_check(sensor) == (
        "failed",
        "1.1.0, the upgrade to 1.1.0 is unfinished: the disk ran out of space",
    )
    # A retry makes the same checks, and changes nothing while one fails.
    with pytest.raises(upgrades.NotDone, match="1.0.0 keeps running"):
        upgrades.upgrade(sensor.store, "1.1.0")
    assert versions(sensor) == ("1.1.0", "1.0.0")


@pytest.mark.req("R15")
@pytest.mark.parametrize("repair", ["retry", "roll back"])
def test_a_half_finished_upgrade_can_be_retried_or_rolled_back(sensor, repair):
    force_on_a_full_disk(sensor, "1.1.0")

    if repair == "retry":
        sensor.fill(5_000)
        upgrades.upgrade(sensor.store, "1.1.0")
        expected = "1.1.0"
    else:
        assert upgrades.roll_back(sensor.store) == (
            "The unfinished upgrade to 1.1.0 was undone. "
            "1.0.0 is installed and running."
        )
        expected = "1.0.0"

    assert versions(sensor) == (expected, expected)
    assert version_check(sensor) == ("ok", expected)
    assert upgrades.state(sensor.store)["skipped_checks"] == []


class PowerCut(BaseException):
    pass


@pytest.mark.req("R15")
def test_a_power_cut_before_the_last_step_leaves_the_old_program_running(
    sensor, monkeypatch
):
    real, saved = sensor.store.save_program, []

    def dies_before_the_second(*arguments):
        if saved:
            raise PowerCut
        saved.append(real(*arguments))

    monkeypatch.setattr(sensor.store, "save_program", dies_before_the_second)
    with pytest.raises(PowerCut):
        upgrades.upgrade(sensor.store, "1.1.0")
    sensor.restart()

    assert versions(sensor) == ("1.1.0", "1.0.0")
    for _ in range(2):
        upgrades.notice_changes(sensor.store)
    assert sensor.warnings == [
        "upgrade to 1.1.0 is unfinished: it was interrupted. 1.0.0 is still running"
    ]
    upgrades.upgrade(sensor.store, "1.1.0")
    assert version_check(sensor) == ("ok", "1.1.0")


def scores(sensor):
    file = sensor.files[0]
    return file["entropy"], file["alert"]


RIGHT, WRONG = (8.00, "high_entropy"), (7.00, None)
# 128 different bytes in each piece of 256: 7 bits. Over the whole file: 8 bits.
HALVES = b"".join(bytes(range(n * 128, (n + 1) * 128)) * 2 for n in (0, 1)) * 4


@pytest.mark.req("R10", "R11")
def test_from_0_9_0_the_scores_are_wrong_until_the_upgrade_is_finished(sensor):
    start_at(sensor, "0.9.0")
    sensor.replay(whole("a", HALVES, type="application/octet-stream"))
    assert scores(sensor) == WRONG
    # The fault is in the program, so a setting does not help.
    sensor.store.change_settings({"entropy_mode": "per_piece"})
    sensor.store.change_settings({"entropy_mode": "whole_file"})
    assert scores(sensor) == WRONG

    force_on_a_full_disk(sensor, "1.0.0")
    assert versions(sensor) == ("1.0.0", "0.9.0")
    assert scores(sensor) == WRONG
    sensor.send(whole("b", HALVES, type="application/octet-stream"))
    sensor.fill(5_000)
    sensor.send(whole("c", HALVES, type="application/octet-stream"))
    assert sensor.files[-1]["entropy"] == 7.00

    upgrades.upgrade(sensor.store, "1.0.0")
    assert versions(sensor) == ("1.0.0", "1.0.0")
    assert scores(sensor) == RIGHT
    assert sensor.files[-1]["entropy"] == 8.00


@pytest.mark.req("R10", "R11")
def test_1_3_0_scores_wrong_once_it_runs_and_a_roll_back_helps(sensor):
    start_at(sensor, "1.2.0")
    sensor.replay(whole("a", HALVES, type="application/octet-stream"))
    force_on_a_full_disk(sensor, "1.3.0")
    # Half finished, the old program still runs, and it is right.
    assert versions(sensor) == ("1.3.0", "1.2.0")
    assert scores(sensor) == RIGHT

    sensor.fill(5_000)
    upgrades.upgrade(sensor.store, "1.3.0")
    assert version_check(sensor) == ("ok", "1.3.0")
    assert scores(sensor) == WRONG

    answer = upgrades.roll_back(sensor.store)
    assert answer == "Rolled back from 1.3.0. 1.2.0 is installed and running."
    assert version_check(sensor) == ("ok", "1.2.0")
    assert scores(sensor) == RIGHT


def test_a_started_version_scores_the_stored_files_again(sensor):
    sensor.replay(whole("a", HALVES, type="application/octet-stream"))
    assert scores(sensor) == RIGHT

    start_at(sensor, "0.9.0")

    assert scores(sensor) == WRONG
    assert "program 0.9.0 started" in sensor.messages
    with pytest.raises(upgrades.NotDone, match="no earlier version"):
        upgrades.roll_back(sensor.store)


@pytest.mark.req("R15")
def test_a_roll_back_ends_a_failed_upgrade_and_then_goes_back_one_version(sensor):
    with pytest.raises(upgrades.NotDone, match="There is no earlier version"):
        upgrades.roll_back(sensor.store)
    upgrades.upgrade(sensor.store, "1.1.0")
    with pytest.raises(upgrades.NotDone):
        upgrades.upgrade(sensor.store, "1.3.0")

    assert upgrades.roll_back(sensor.store) == (
        "The failed upgrade to 1.3.0 was given up. 1.1.0 is installed and running."
    )
    assert version_check(sensor) == ("ok", "1.1.0")
    upgrades.roll_back(sensor.store)
    assert versions(sensor) == ("1.0.0", "1.0.0")


def test_a_label_changes_only_the_version_that_is_shown(sensor):
    with pytest.raises(upgrades.NotDone):
        upgrades.upgrade(sensor.store, "1.2.0")

    sensor.store.change_settings({"version_label": "1.2.0"})

    state = upgrades.state(sensor.store)
    assert (state["shown"], state["installed"], state["running"]) == (
        "1.2.0",
        "1.0.0",
        "1.0.0",
    )
    result, reading = version_check(sensor)
    assert result == "failed"
    assert reading.startswith("1.2.0, the upgrade to 1.2.0 failed")


def test_the_same_version_again_changes_nothing(sensor):
    with pytest.raises(upgrades.NotDone, match="already installed and running"):
        upgrades.upgrade(sensor.store, "1.0.0", force=True)
    assert versions(sensor) == ("1.0.0", "1.0.0")
    assert sensor.messages == []
