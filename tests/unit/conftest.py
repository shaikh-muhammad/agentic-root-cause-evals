import json
import threading
from datetime import UTC, datetime, timedelta
from functools import partial

import arc_api.certificates
import arc_api.clock
import arc_sensor.certificates
import arc_sensor.clock
import authority
import case_clock
import pytest
from arc_sensor import maintenance
from arc_sensor.store import Store
from sensor_kit import Sensor

from agent.tools.attempt import Attempt
from agent.tools.sensor import Sensor as AgentSensor
from agent.tools.sensor import read_clock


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


SOURCES = {"10.0.0.1": {"name": "Office file server", "usual_per_second": 2}}


@pytest.fixture
def maintenance_url(sensor, tmp_path, monkeypatch):
    """The sensor's real maintenance service, on this machine."""
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps(SOURCES))
    monkeypatch.setattr(maintenance, "SOURCES_FILE", sources)
    monkeypatch.setattr(maintenance, "PORT", 0)
    server = maintenance.serve(
        "127.0.0.1",
        lambda: Store(sensor.data_dir, sensor.hardware),
        lambda service: service == "analysis",
    )
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def new_attempt(maintenance_url, case_clock_file, tmp_path):
    """Makes attempts on the sensor. Each has a log of its own, read with events()."""
    attempts = []

    def make(**changes):
        log_file = tmp_path / f"attempt-{len(attempts) + 1}.jsonl"
        attempt = Attempt(
            **{
                "sensor_id": "sensor-01",
                "sensor": AgentSensor(maintenance_url),
                "clock": partial(read_clock, case_clock_file),
                "log_file": log_file,
                "approver": "automatic",
                **changes,
            }
        )
        attempt.events = lambda: [
            json.loads(line) for line in log_file.read_text().splitlines()
        ]
        attempts.append(attempt)
        return attempt

    yield make
    for attempt in attempts:
        attempt.close()
