"""GET /traffic and GET /time of the maintenance service."""

import case_clock
import pytest
from arc_sensor import maintenance
from sensor_kit import whole

from agent.tools.sensor import Refused, Sensor

NOW = "2026-12-25T09:01:00Z"


@pytest.fixture
def get(maintenance_url):
    return Sensor(maintenance_url).get


def by_source(answer):
    return {source["source"]: source for source in answer["sources"]}


@pytest.mark.req("R13")
def test_traffic_counts_each_source_and_finds_its_busiest_second(sensor, get):
    sensor.store.change_settings({"source_limits": {"10.0.0.9": 2}})
    pieces = [whole(f"k{n}", source="10.0.0.1") for n in range(3)]
    pieces += [whole(f"u{n}", source="10.0.0.9") for n in range(6)]
    sensor.send(*pieces, time=NOW)
    sensor.send(*[whole(f"m{n}") for n in range(8)], time="2026-12-25T09:01:01Z")

    answer = get("/traffic")

    assert (answer["capacity"], answer["real_capacity"]) == (50, 5)
    assert answer["sources"] == [
        {
            "source": "10.0.0.1",
            "name": "Office file server",
            "usual_per_second": 2,
            "processed": 8,
            "dropped": 3,
            "limited": 0,
            "busiest": {"pieces": 8, "time": "2026-12-25T09:01:01Z"},
        },
        {
            "source": "10.0.0.9",
            "name": None,
            "usual_per_second": None,
            "processed": 2,
            "dropped": 0,
            "limited": 4,
            "busiest": {"pieces": 6, "time": NOW},
        },
    ]
    recent = sum(source["dropped"] for source in answer["sources"])
    assert recent == get("/health")["dropped_recent"] == 3


@pytest.mark.req("R13")
def test_after_5_minutes_the_counts_are_zero_and_the_busiest_second_stays(sensor, get):
    sensor.send(*[whole(f"m{n}") for n in range(8)], time=NOW)

    case_clock.move(300)

    source = by_source(get("/traffic"))["10.0.0.1"]
    assert (source["processed"], source["dropped"], source["limited"]) == (0, 0, 0)
    assert source["busiest"] == {"pieces": 8, "time": NOW}


def test_a_known_source_without_traffic_is_listed(get):
    source = by_source(get("/traffic"))["10.0.0.1"]
    assert (source["processed"], source["busiest"]) == (0, None)


def test_a_missing_list_is_an_error_and_not_a_list_of_unknown_sources(
    get, tmp_path, monkeypatch
):
    monkeypatch.setattr(maintenance, "SOURCES_FILE", tmp_path / "no-such-file")
    with pytest.raises(Refused, match="the list of traffic sources is missing"):
        get("/traffic")


def test_time_is_the_sensors_own(sensor, get):
    sensor.store.change_settings({"clock_offset_seconds": 3600})
    assert get("/time")["time"].startswith("2026-12-25T10:02:0")
