from datetime import UTC, datetime

import arc_api.clock
import arc_sensor.clock
import case_clock
import pytest
from sensor_kit import Sensor


@pytest.fixture(autouse=True)
def case_clock_file(tmp_path_factory, monkeypatch):
    """A case clock for every test, written by the real script."""
    file = tmp_path_factory.mktemp("clock") / "clock.json"
    for module in (arc_api.clock, arc_sensor.clock, case_clock):
        monkeypatch.setattr(module, "CLOCK_FILE", file)
    case_clock.set_to(datetime(2026, 12, 25, 9, 2, tzinfo=UTC))
    return file


@pytest.fixture
def new_sensor(tmp_path):
    """Makes fresh sensors, each in a folder of its own."""
    sensors = []

    def make(name):
        folder = tmp_path / name
        folder.mkdir()
        sensors.append(Sensor(folder))
        return sensors[-1]

    yield make
    for sensor in sensors:
        sensor.store.db.close()


@pytest.fixture
def sensor(tmp_path):
    sensor = Sensor(tmp_path)
    yield sensor
    sensor.store.db.close()
