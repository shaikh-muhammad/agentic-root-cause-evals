"""What the sensor remembers, and how it follows its clocks."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import arc_api.clock
import arc_sensor.clock
import case_clock
import pytest
from arc_sensor import replay as collecting
from arc_sensor.health import health
from arc_sensor.store import InvalidSetting
from sensor_kit import piece, whole


def everything(sensor):
    return {
        "files": sensor.files,
        "logs": sensor.store.logs(),
        "settings": sensor.store.settings(),
        "health": health(sensor.store),
        "disk": {
            path: (sensor.store.disk / path).read_bytes()
            for path in sensor.store.disk_files()
        },
    }


def busy_traffic():
    """Complete, incomplete, limited, dropped and duplicate, in one second."""
    return [
        whole("limited-1", source="10.0.0.66"),
        whole("limited-2", source="10.0.0.66"),
        piece(2, 2, b"bb", file_id="done"),
        piece(1, 2, b"aa", file_id="done"),
        piece(1, 2, b"aa", file_id="done"),
        piece(1, 3, b"cc", file_id="half"),
        whole("dropped-1"),
        whole("dropped-2"),
    ]


def test_a_restart_keeps_everything_and_replays_nothing(sensor):
    sensor.replay(whole("start"))
    sensor.store.change_settings({"source_limits": {"10.0.0.66": 1}, "capacity": 4})
    sensor.send(*busy_traffic())
    sensor.fill(9_500)
    sensor.send(whole("missed"), time="2026-12-25T09:01:10Z")
    before = everything(sensor)
    readings = before["health"]
    assert readings["missed_files"] == 1
    assert readings["limited_pieces"] == 1
    assert readings["dropped_total"] > 0

    sensor.restart()
    sensor.replay(whole("start"))
    collecting.read_inbox(sensor.store)

    assert everything(sensor) == before


class Killed(BaseException):
    pass


@pytest.mark.parametrize("kill_at", range(1, 9))
def test_a_stop_at_any_piece_ends_the_same_as_no_stop(new_sensor, monkeypatch, kill_at):
    sensors = []
    for name in ("uninterrupted", "killed"):
        sensor = new_sensor(name)
        sensor.store.change_settings({"source_limits": {"10.0.0.66": 1}, "capacity": 4})
        sensors.append(sensor)
    uninterrupted, killed = sensors
    uninterrupted.replay(whole("start"))
    uninterrupted.send(*busy_traffic())

    killed.replay(whole("start"))
    real, calls = collecting._collect, []

    def dies_after_its_work(*arguments):
        # The piece is written to the disk, but the database is not saved yet.
        result = real(*arguments)
        calls.append(1)
        if len(calls) == kill_at:
            raise Killed
        return result

    monkeypatch.setattr(collecting, "_collect", dies_after_its_work)
    with pytest.raises(Killed):
        killed.send(*busy_traffic())
    killed.restart()
    collecting.read_inbox(killed.store)

    assert everything(killed) == everything(uninterrupted)


@pytest.mark.req("R10", "R11")
def test_a_mode_change_scores_stored_files_again(sensor):
    data = bytes(range(256)) * 4
    sensor.replay(
        whole("a", data, type="application/octet-stream"),
        piece(1, 2, b"half", file_id="b"),
    )
    assert (sensor.files[0]["entropy"], sensor.files[0]["alert"]) == (
        8.00,
        "high_entropy",
    )

    sensor.store.change_settings({"entropy_mode": "per_piece", "entropy_piece_size": 2})
    # Two different bytes in every piece: 1 bit.
    assert (sensor.files[0]["entropy"], sensor.files[0]["alert"]) == (1.00, None)
    assert sensor.files[1]["entropy"] is None
    assert "file-0001 scored again: entropy 1.00" in sensor.messages
    assert all(c["result"] == "ok" for c in health(sensor.store)["checks"])

    sensor.store.change_settings({"entropy_mode": "whole_file"})
    assert (sensor.files[0]["entropy"], sensor.files[0]["alert"]) == (
        8.00,
        "high_entropy",
    )


def test_a_changed_setting_is_logged_once(sensor):
    sensor.store.change_settings({"capacity": 3})
    sensor.store.change_settings({"capacity": 3})

    assert sensor.messages == ["setting capacity changed from 50 to 3"]


@pytest.mark.parametrize(
    "changes",
    [
        {"disk_size": 1},
        {"real_capacity": 1000},
        {"capacity": 0},
        {"capacity": True},
        {"capacity": "5"},
        {"entropy_mode": "off"},
        {"disk_stop_percent": 79},
        {"disk_stop_percent": 101},
        {"alert_limit": float("nan")},
        {"source_limits": {"10.0.0.1": -1}},
    ],
)
def test_an_invalid_change_changes_nothing(sensor, changes):
    before = sensor.store.settings()

    with pytest.raises(InvalidSetting):
        sensor.store.change_settings({"temp_file_days": 1, **changes})

    assert sensor.store.settings() == before
    assert sensor.messages == []


@pytest.mark.req("R12")
def test_only_old_temporary_files_are_removed(sensor):
    sensor.replay(whole("collected"))
    now = sensor.store.now()
    seven_days = timedelta(days=7)
    ages = {
        "debug/old.log": seven_days,
        "updates/old.pkg": seven_days,
        "debug/new.log": seven_days - timedelta(minutes=1),
        "files/file-0001.bin": timedelta(days=5000),
    }
    for path, age in ages.items():
        file = sensor.store.disk / path
        file.touch()
        moment = (now - age).timestamp()
        os.utime(file, (moment, moment))

    collecting.look_after_disk(sensor.store)

    assert set(sensor.store.disk_files()) == {"debug/new.log", "files/file-0001.bin"}
    assert "removed debug/old.log: kept for 7 days" in sensor.messages


@pytest.mark.req("R12")
@pytest.mark.parametrize("backwards", [False, True])
def test_old_files_go_in_the_same_order_on_every_disk(sensor, monkeypatch, backwards):
    """A disk gives its files in any order, and two disks can differ."""
    old = (sensor.store.now() - timedelta(days=8)).timestamp()
    paths = ["debug/a.log", "debug/b.log", "updates/1.pkg", "updates/2.pkg"]
    for path in paths:
        (sensor.store.disk / path).touch()
        os.utime(sensor.store.disk / path, (old, old))
    walk, unlink, removed = os.walk, Path.unlink, []

    def in_this_order(top):
        for folder, folders, names in walk(top):
            folders.sort(reverse=backwards)
            yield folder, folders, sorted(names, reverse=backwards)

    def remember(path, **options):
        removed.append(str(path.relative_to(sensor.store.disk)))
        unlink(path, **options)

    monkeypatch.setattr(os, "walk", in_this_order)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", remember)
        collecting.look_after_disk(sensor.store)

    assert removed == paths
    assert sensor.messages == [f"removed {path}: kept for 7 days" for path in paths]


@pytest.mark.req("R10")
def test_files_are_scored_again_in_the_order_they_came(sensor):
    sensor.replay(*(whole(name, b"abcd") for name in "abc"))
    before = len(sensor.messages)
    # SQLite gives every read without an order backwards. It may do that at any time.
    sensor.store.db.execute("PRAGMA reverse_unordered_selects = ON")

    sensor.store.change_settings({"entropy_mode": "per_piece", "entropy_piece_size": 2})

    assert sensor.messages[before + 2 :] == [
        f"file-000{number} scored again: entropy 1.00" for number in (1, 2, 3)
    ]


def test_the_api_and_the_sensor_read_the_same_clock(sensor):
    moment = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
    case_clock.set_to(moment)
    case_clock.move(90)

    for now in (arc_api.clock.now(), arc_sensor.clock.now(0)):
        assert moment + timedelta(seconds=90) <= now < moment + timedelta(seconds=100)
    with pytest.raises(ValueError):
        case_clock.move(-1)


def test_the_sensor_can_have_a_clock_of_its_own(sensor):
    sensor.store.change_settings({"clock_offset_seconds": -3600})

    behind = arc_api.clock.now() - sensor.store.now()
    assert timedelta(minutes=59) < behind < timedelta(minutes=61)
    sensor.replay(whole("a"))
    assert sensor.store.logs()[-1]["time"] == "2026-12-25T08:00:00Z"


def test_without_a_case_clock_nothing_guesses_the_time(case_clock_file):
    case_clock_file.unlink()

    for read in (arc_api.clock.now, lambda: arc_sensor.clock.now(0)):
        with pytest.raises(RuntimeError, match="There is no case clock"):
            read()
