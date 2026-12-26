"""The rules at their exact edges, and what a sensor does with them."""

import pytest
from arc_sensor import clock, rules
from arc_sensor.health import health
from arc_sensor.store import Hardware
from sensor_kit import piece, whole

RANDOM_TYPE = "application/octet-stream"


def check(sensor, name):
    [found] = [c for c in health(sensor.store)["checks"] if c["name"] == name]
    return found["result"]


@pytest.mark.req("R11")
@pytest.mark.parametrize(
    ("entropy", "type_", "expected"),
    [
        (7.49, RANDOM_TYPE, None),
        (7.50, RANDOM_TYPE, "high_entropy"),
        (8.00, "application/zip", None),
        (8.00, "image/jpeg", None),
        (8.00, "IMAGE/JPEG", None),
        (8.00, "text/plain", "high_entropy"),
        (None, RANDOM_TYPE, None),
    ],
)
def test_alert_from_7_50_unless_the_type_is_compressed(entropy, type_, expected):
    assert rules.alert(entropy, type_, 7.5) == expected


@pytest.mark.req("R11")
def test_alert_uses_the_rounded_score(sensor):
    # 181 different values: log2(181) = 7.4998..., which rounds to 7.50.
    sensor.replay(whole("a", bytes(range(181)), type=RANDOM_TYPE))

    [file] = sensor.files
    assert file["entropy"] == 7.50
    assert file["alert"] == "high_entropy"


@pytest.mark.req("R12")
@pytest.mark.parametrize(
    ("previous", "used", "expected"),
    [
        ("ok", 7_999, "ok"),
        ("ok", 8_000, "warning"),
        ("warning", 8_999, "warning"),
        ("warning", 9_000, "stopped"),
        ("stopped", 8_999, "stopped"),
        ("stopped", 8_000, "stopped"),
        ("stopped", 7_999, "ok"),
        ("warning", 7_999, "ok"),
    ],
)
def test_disk_state_at_80_and_90_percent(previous, used, expected):
    assert rules.disk_state(previous, used, 10_000, 90) == expected


@pytest.mark.req("R12")
def test_sensor_warns_stops_counts_and_collects_again(sensor):
    sensor.replay(whole("start"))
    seen = []

    def send_at(used, file_id):
        """Sends a file when the disk is this full. Returns whether it was collected."""
        sensor.fill(used)
        before = len(sensor.files)
        sensor.send(whole(file_id, b""), time=f"2026-12-25T09:01:{len(seen):02d}Z")
        seen.append(file_id)
        return len(sensor.files) > before

    assert send_at(7_999, "a") is True
    assert (sensor.store.disk_state(), check(sensor, "disk")) == ("ok", "ok")
    assert send_at(8_000, "b") is True
    assert (sensor.store.disk_state(), check(sensor, "disk")) == ("warning", "failed")
    assert send_at(8_999, "c") is True
    assert send_at(9_000, "d") is False
    assert send_at(8_000, "e") is False
    assert (sensor.store.disk_state(), check(sensor, "disk")) == ("stopped", "failed")
    assert health(sensor.store)["missed_files"] == 2
    # The same file again is still one missed file.
    assert send_at(8_000, "e") is False
    assert health(sensor.store)["missed_files"] == 2
    assert send_at(7_999, "f") is True
    assert (sensor.store.disk_state(), check(sensor, "disk")) == ("ok", "ok")
    assert health(sensor.store)["missed_files"] == 2
    assert [m for m in sensor.messages if m.startswith("disk use")] == [
        "disk use 80%: close to the limit",
        "disk use 90%: collection stopped",
        "disk use 79%: collecting again",
    ]


@pytest.mark.req("R12")
def test_a_setting_can_move_the_stop(sensor):
    sensor.store.change_settings({"disk_stop_percent": 95})
    sensor.fill(9_499)
    sensor.replay(whole("a", b""))
    assert len(sensor.files) == 1

    sensor.fill(9_500)
    sensor.send(whole("b", b""))
    assert len(sensor.files) == 1
    assert health(sensor.store)["missed_files"] == 1


@pytest.mark.req("R12")
def test_a_duplicate_piece_while_stopped_is_not_a_missed_file(sensor):
    sensor.replay(whole("a"))
    sensor.fill(9_000)

    sensor.send(whole("a"))

    assert health(sensor.store)["missed_files"] == 0


@pytest.mark.req("R13")
def test_capacity_exactly_met_and_exceeded_by_one(sensor):
    sensor.replay(whole("start"))

    sensor.send(*(whole(f"a{n}") for n in range(5)), time="2026-12-25T09:01:00Z")
    assert health(sensor.store)["dropped_total"] == 0
    assert check(sensor, "dropped traffic") == "ok"

    sensor.send(*(whole(f"b{n}") for n in range(6)), time="2026-12-25T09:01:01Z")
    readings = health(sensor.store)
    assert (readings["dropped_total"], readings["dropped_recent"]) == (1, 1)
    assert check(sensor, "dropped traffic") == "failed"
    # The start, all of the first five and five of the six.
    assert len(sensor.files) == 1 + 5 + 5


@pytest.mark.req("R13")
def test_a_second_split_over_two_traffic_files_has_one_capacity(sensor):
    sensor.replay(whole("start"))

    sensor.send(*(whole(f"a{n}") for n in range(3)))
    sensor.restart()
    sensor.send(*(whole(f"b{n}") for n in range(3)))

    assert health(sensor.store)["dropped_total"] == 1


@pytest.mark.req("R13")
def test_a_lower_capacity_setting_counts(sensor):
    sensor.replay(whole("start"))
    sensor.store.change_settings({"capacity": 2})

    sensor.send(*(whole(f"a{n}") for n in range(5)))

    assert health(sensor.store)["dropped_total"] == 3


@pytest.mark.req("R13")
def test_a_capacity_setting_above_the_real_one_still_loses_pieces(sensor):
    sensor.replay(whole("start"))
    sensor.store.change_settings({"capacity": 1000})

    sensor.send(*(piece(n, 6, b"ab", file_id="big") for n in range(1, 7)))

    assert health(sensor.store)["dropped_total"] == 1
    file = sensor.files[-1]
    assert (file["complete"], file["entropy"], file["size"]) == (False, None, 10)
    assert "file-0002 incomplete: 5 of 6 pieces received" in sensor.warnings


@pytest.mark.req("R13")
def test_a_source_limit_is_counted_apart_and_leaves_room_for_others(sensor):
    sensor.replay(whole("start"))
    sensor.store.change_settings({"source_limits": {"10.0.0.66": 2}})

    noisy = [whole(f"n{n}", source="10.0.0.66") for n in range(9)]
    sensor.send(*noisy, *(whole(f"q{n}") for n in range(3)))

    readings = health(sensor.store)
    assert (readings["limited_pieces"], readings["dropped_total"]) == (7, 0)
    assert check(sensor, "dropped traffic") == "ok"
    assert len(sensor.files) == 1 + 2 + 3


@pytest.mark.req("R13")
@pytest.mark.parametrize(
    ("now", "recent", "result"),
    [("09:05:59", 1, "failed"), ("09:06:00", 0, "ok")],
)
def test_the_five_minute_window_at_its_edge(sensor, monkeypatch, now, recent, result):
    sensor.replay(whole("start"))
    sensor.send(*(whole(f"a{n}") for n in range(6)), time="2026-12-25T09:01:00Z")
    monkeypatch.setattr(clock, "now", lambda _: clock.at(f"2026-12-25T{now}Z", 0))

    readings = health(sensor.store)

    assert (readings["dropped_recent"], readings["dropped_total"]) == (recent, 1)
    assert check(sensor, "dropped traffic") == result


def test_hardware_facts_are_not_settings(sensor):
    assert sensor.store.hardware == Hardware(disk_size=10_000, real_capacity=5)
    assert not {"disk_size", "real_capacity"} & sensor.store.settings().keys()
