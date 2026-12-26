"""The link: a hardware fact that can be up, down or loose."""

from dataclasses import replace

import pytest
from arc_sensor import report
from arc_sensor.health import health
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
