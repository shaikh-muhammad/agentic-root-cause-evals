from datetime import UTC, datetime, timedelta

import arc_api.certificates
import arc_api.clock
import arc_sensor.certificates
import arc_sensor.clock
import authority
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


@pytest.fixture(autouse=True)
def certificates(tmp_path_factory, case_clock_file, monkeypatch):
    """An authority, and a certificate for the API and for the sensor."""
    folder = tmp_path_factory.mktemp("certificates")
    for name in ("authority", "api", "sensor-01"):
        (folder / name).mkdir()
    authority.create_authority(folder / "authority")
    end = case_clock.now() + timedelta(days=365)
    for name in ("api", "sensor-01"):
        authority.issue_with_new_key(folder / "authority", name, folder / name, end)
    monkeypatch.setattr(arc_api.certificates, "FOLDER", folder / "api")
    monkeypatch.setattr(arc_sensor.certificates, "FOLDER", folder / "sensor-01")
    return folder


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
