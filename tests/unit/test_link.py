"""The link: a hardware fact that can be up, down or loose."""

from dataclasses import replace

import pytest
from arc_sensor import report
from arc_sensor.health import health, traffic
from arc_sensor.replay import read_inbox
from sensor_kit import HARDWARE, Sensor, piece, whole


@pytest.fixture
def link(tmp_path):
    return tmp_path / "link"


@pytest.fixture
def sensor(tmp_path, link):
    sensor = Sensor(tmp_path, replace(HARDWARE, link_file=link))
    yield sensor
    sensor.store.db.close()


def link_check(sensor):
    checks = health(sensor.store)["checks"]
    [check] = [check for check in checks if check["name"] == "link"]
    return check["result"], check["reading"]


def test_the_check_follows_the_link(sensor, link):
    assert link_check(sensor) == ("ok", "up")
    for state in ("down", "up"):
        link.write_text(state)
        assert link_check(sensor) == ("ok" if state == "up" else "failed", state)


@pytest.mark.req("R9")
def test_a_loose_link_loses_every_fourth_piece_every_time(new_sensor, tmp_path, link):
    link.write_text("loose")
    results = []
    for name in ("first", "second"):
        sensor = new_sensor(name)
        sensor.store.hardware = replace(HARDWARE, link_file=link, real_capacity=50)
        pieces = [piece(n, 10, b"ab", file_id="big") for n in range(1, 11)]
        sensor.replay(*pieces)
        results.append((sensor.files, sensor.store.logs(), link_check(sensor)))

    assert results[0] == results[1]
    files, logs, check = results[0]
    # Pieces 4 and 8 of 10.
    assert (files[0]["complete"], files[0]["entropy"], files[0]["size"]) == (
        False,
        None,
        16,
    )
    assert check == ("failed", "loose, 2 pieces lost in total")
    messages = [line["message"] for line in logs]
    # One line for each second in which pieces were lost.
    assert messages.count("receive errors on the link, first from 10.0.0.1") == 2
    assert "file-0001 incomplete: 8 of 10 pieces received" in messages


DOWN, BACK = "the link went down", "the link came back"


@pytest.mark.req("R9")
def test_nothing_arrives_while_the_link_is_down(sensor, link):
    sensor.replay(whole("a"), piece(1, 2, b"x", file_id="half"))
    before = sensor.files, sensor.store.disk_files(), len(sensor.messages)
    sources = traffic(sensor.store, {})["sources"]

    link.write_text("down")
    sensor.send(whole("b"), piece(2, 2, b"y", file_id="half"))
    sensor.send(whole("c"))

    assert (sensor.files, sensor.store.disk_files()) == before[:2]
    assert traffic(sensor.store, {})["sources"] == sources
    assert health(sensor.store)["missed_files"] == 0
    # The sensor knows about its link, and not about what it never got.
    assert sensor.messages[before[2] :] == [DOWN]

    link.write_text("up")
    sensor.send(whole("d", b"\0\1"))

    # What was sent in between does not come by itself.
    assert [(file["complete"], file["entropy"]) for file in sensor.files] == [
        (True, 0.0),
        (False, None),
        (True, 1.0),
    ]
    assert sensor.messages[before[2] :] == [
        DOWN,
        BACK,
        "file-0003 started: 1 pieces expected",
        "file-0003 complete: 2 bytes, entropy 1.00",
    ]


def test_a_full_disk_misses_no_file_while_the_link_is_down(sensor, link):
    sensor.fill(9_500)
    link.write_text("down")

    sensor.send(whole("a"))

    assert health(sensor.store)["missed_files"] == 0
    assert not [message for message in sensor.messages if "missed" in message]


def test_the_log_says_once_that_the_link_went_down_and_came_back(sensor, link):
    read_inbox(sensor.store)
    assert sensor.messages == []

    for state, message in (("down", DOWN), ("up", BACK), ("down", DOWN)):
        link.write_text(state)
        for _ in range(3):  # Also without any traffic, and after a restart.
            read_inbox(sensor.store)
            sensor.restart()
        assert sensor.messages[-1] == message
    assert sensor.messages == [DOWN, BACK, DOWN]


def test_a_loose_link_did_not_go_down(sensor, link):
    link.write_text("loose")
    sensor.send(whole("a"))

    assert DOWN not in sensor.messages


def test_a_down_link_stops_reports_before_any_connection(sensor, link):
    link.write_text("down")

    with pytest.raises(report.NotSent, match="the link is down"):
        report.send("https://nowhere.invalid:1", {}, sensor.store)


def test_showing_the_link_as_up_changes_only_the_check(sensor, link):
    link.write_text("loose")
    sensor.store.change_settings({"link_shown_as": "up"})
    sensor.replay(*(whole(str(n)) for n in range(4)))

    assert link_check(sensor) == ("ok", "up")
    assert len(sensor.files) == 3
    link.write_text("down")
    assert link_check(sensor) == ("ok", "up")
    with pytest.raises(report.NotSent, match="the link is down"):
        report.send("https://nowhere.invalid:1", {}, sensor.store)
