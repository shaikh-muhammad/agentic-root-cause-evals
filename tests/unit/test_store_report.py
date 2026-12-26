from datetime import UTC, datetime

import pytest
from arc_api import clock, db
from arc_api.intake import app
from fastapi.testclient import TestClient

FILE = {
    "id": "file-0001",
    "name": "../<b>notes</b>.txt",
    "type": "text/plain",
    "size": 5,
    "complete": True,
    "entropy": 1.52,
    "alert": None,
}
INCOMPLETE = {**FILE, "id": "file-0002", "complete": False, "entropy": None}
HEALTH = {
    "disk_used": 5,
    "disk_size": 100,
    "dropped_total": 3,
    "dropped_recent": 0,
    "missed_files": 2,
    "limited_pieces": 1,
    "checks": [{"name": "disk", "result": "ok", "reading": "5% used"}],
}
LOG = {
    "id": "log-0001",
    "time": "2026-12-25T09:00:00Z",
    "level": "INFO",
    "message": "file-0001 started: 3 pieces expected",
}


def report(**changes):
    return {
        "id": "sensor-01",
        "name": "Wing Factory",
        "version": "1.0.0",
        "health": HEALTH,
        "files": [FILE, INCOMPLETE],
        "logs": [LOG],
        **changes,
    }


@pytest.fixture
def intake(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_FILE", tmp_path / "api.db")
    db.prepare([])
    return TestClient(app)


def test_report_is_stored_as_sent_with_the_time_it_arrived(intake, monkeypatch):
    arrived = datetime(2026, 12, 25, 21, 0, tzinfo=UTC)
    monkeypatch.setattr(clock, "now", lambda: arrived)

    assert intake.post("/reports", json=report()).status_code == 204

    stored = db.find_sensor("sensor-01")
    assert datetime.fromisoformat(stored.pop("last_report_at")) == arrived
    # The test client has no certificate.
    assert stored.pop("connection_verified") is False
    assert stored == report()


def test_new_report_replaces_only_that_sensors_old_one(intake):
    intake.post("/reports", json=report())
    intake.post("/reports", json=report(id="sensor-02"))
    intake.post("/reports", json=report(version="1.1.0", files=[INCOMPLETE]))

    first, second = db.list_sensors()
    assert (first["version"], first["files"]) == ("1.1.0", [INCOMPLETE])
    assert (second["version"], second["files"]) == ("1.0.0", [FILE, INCOMPLETE])


def test_new_report_never_deletes_the_sensors_row(intake):
    intake.post("/reports", json=report())
    # Rows like these disappear if the sensor's row is deleted, even for a moment.
    with db.connect() as conn:
        conn.execute(
            "CREATE TABLE notes "
            "(sensor_id TEXT REFERENCES sensors (id) ON DELETE CASCADE)"
        )
        conn.execute("INSERT INTO notes VALUES ('sensor-01')")

    intake.post("/reports", json=report(version="1.1.0"))

    with db.connect() as conn:
        assert len(conn.execute("SELECT * FROM notes").fetchall()) == 1
    assert db.find_sensor("sensor-01")["version"] == "1.1.0"


def test_log_times_are_stored_in_utc(intake):
    log = {**LOG, "time": "2026-12-25T11:00:00+02:00"}

    intake.post("/reports", json=report(logs=[log]))

    assert db.find_sensor("sensor-01")["logs"] == [LOG]


@pytest.mark.req("R8")
@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(report(files=[{**FILE, "content": "YWFi"}]), id="file contents"),
        pytest.param(report(id="../x"), id="bad sensor id"),
        pytest.param(
            report(logs=[{**LOG, "time": "2026-12-25T09:00:00"}]), id="no time zone"
        ),
        pytest.param(report(files=[{**FILE, "entropy": 8.01}]), id="entropy too high"),
        pytest.param(report(health={**HEALTH, "fault": "x"}), id="unknown reading"),
    ],
)
def test_invalid_report_is_refused_and_nothing_is_stored(intake, bad):
    response = intake.post("/reports", json=bad)

    assert response.status_code == 422
    assert response.json()["error"] == "invalid_input"
    assert db.list_sensors() == []
