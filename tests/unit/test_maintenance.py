"""The maintenance service, over real HTTP on this machine."""

import http.client
import json
import threading

import pytest
from arc_sensor import certificates, maintenance
from arc_sensor.store import Store
from sensor_kit import HARDWARE, piece, whole

RANDOM_LOOKING = bytes(range(256)) * 4


@pytest.fixture
def call(sensor, monkeypatch):
    sensor.replay(
        whole("a", RANDOM_LOOKING, type="application/octet-stream"),
        piece(1, 2, b"half", file_id="b"),
    )
    (sensor.store.disk / "debug" / "x.log").write_bytes(b"debug")
    monkeypatch.setattr(maintenance, "PORT", 0)
    server = maintenance.serve(
        "127.0.0.1",
        lambda: Store(sensor.data_dir, HARDWARE),
        lambda service: service == "analysis",
    )
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()

    def call(method, path, body=None):
        connection = http.client.HTTPConnection(*server.server_address, timeout=10)
        data = body if isinstance(body, str) else json.dumps(body)
        connection.request(method, path, None if body is None else data)
        response = connection.getresponse()
        answer = json.loads(response.read())
        connection.close()
        return response.status, answer

    yield call
    server.shutdown()
    server.server_close()


def tree(folder):
    """Every file outside the simulated disk, except the sensor's own database."""
    return {
        str(path.relative_to(folder)): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file() and path.parent.name != "state"
    }


def test_files_lists_everything_on_the_disk(sensor, call):
    status, files = call("GET", "/files")

    assert status == 200
    assert [file["path"] for file in files] == [
        "debug/x.log",
        "files/file-0001.bin",
        "files/file-0002.part",
    ]
    assert files[0].keys() == {"path", "size", "modified"}
    assert files[1] == {
        "path": "files/file-0001.bin",
        "modified": "2026-12-25T09:00:00Z",
        "source": "10.0.0.1",
        **sensor.files[0],
    }


def test_score_covers_the_whole_file_in_any_mode_and_changes_nothing(sensor, call):
    call("POST", "/settings", {"entropy_mode": "per_piece", "entropy_piece_size": 2})
    before = (sensor.files, sensor.store.logs(), sensor.store.settings())
    assert before[0][0]["entropy"] == 1.00

    answer = call("GET", "/score?file=file-0001")

    assert answer == (200, {"file": "file-0001", "entropy": 8.00})
    assert (sensor.files, sensor.store.logs(), sensor.store.settings()) == before
    assert call("GET", "/score?file=file-0002")[0] == 409
    assert call("GET", "/score?file=file-9999")[0] == 404
    assert call("POST", "/score", {"file": "file-0001"})[0] == 404


def test_delete_removes_any_file_on_the_disk_even_a_collected_one(sensor, call):
    for path in ("debug/x.log", "files/file-0001.bin", "files/file-0002.part"):
        assert call("POST", "/delete", {"path": path}) == (200, {"deleted": path})
        assert call("POST", "/delete", {"path": path})[0] == 404

    assert sensor.store.disk_files() == {}
    assert sensor.files == []
    assert "deleted files/file-0001.bin" in sensor.messages
    # Its number is never used again.
    sensor.send(whole("c"))
    assert sensor.files[0]["id"] == "file-0003"


def test_paths_outside_the_disk_are_refused_and_nothing_changes(sensor, call, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("keep me")
    (sensor.store.disk / "debug" / "link").symlink_to(outside)
    (sensor.store.disk / "debug" / "folder").symlink_to(tmp_path)
    inside = sensor.store.disk / "debug" / "x.log"
    before, logs = tree(tmp_path), sensor.store.logs()

    for path in (
        "../state/state.db",
        "../../../outside.txt",
        "debug/../../../../outside.txt",
        "debug/../debug/x.log",
        str(outside),
        str(inside),
        "/etc/passwd",
        "debug/link",
        "debug/folder/outside.txt",
        "debug/x.log\0",
    ):
        assert call("POST", "/delete", {"path": path})[0] == 422, path
    for path in ("", ".", "debug", "no-such-file"):
        assert call("POST", "/delete", {"path": path})[0] == 404, path

    assert tree(tmp_path) == before
    assert sensor.store.logs() == logs


def test_reads_and_refusals(sensor, call):
    assert call("GET", "/settings") == (200, sensor.store.settings())
    assert call("GET", "/logs?lines=2") == (200, sensor.store.logs()[-2:])
    assert call("GET", "/health")[1]["disk_size"] == HARDWARE.disk_size
    assert call("POST", "/restart", {"service": "analysis"})[0] == 200
    logs = sensor.store.logs()
    for method, path, body, status in [
        ("GET", "/logs?lines=-1", None, 422),
        ("GET", "/no-such-path", None, 404),
        ("POST", "/no-such-path", {}, 404),
        ("POST", "/restart", {"service": "clock"}, 404),
        ("POST", "/restart", {}, 422),
        ("POST", "/delete", {"path": 5}, 422),
        ("POST", "/settings", {"disk_size": 1}, 422),
        ("POST", "/settings", "not JSON", 422),
        ("POST", "/settings", [], 422),
    ]:
        assert call(method, path, body)[0] == status, (method, path, body)
    assert sensor.store.logs() == logs


@pytest.mark.req("R15")
def test_an_upgrade_a_retry_and_a_roll_back_say_what_happened(sensor, call):
    (sensor.store.disk / "updates" / "upgrade.lock").touch()

    status, answer = call("POST", "/upgrade", {"version": "1.1.0"})
    assert status == 409
    assert answer["error"].startswith("The upgrade to 1.1.0 stopped: updates/upgrade")
    assert answer["error"].endswith("1.0.0 keeps running.")
    state = call("GET", "/version")[1]
    assert (state["installed"], state["running"]) == ("1.0.0", "1.0.0")
    assert state["upgrade"]["state"] == "failed"

    assert call("POST", "/delete", {"path": "updates/upgrade.lock"})[0] == 200
    assert call("POST", "/upgrade", {"version": "1.1.0"}) == (
        200,
        {"message": "1.1.0 is installed and running."},
    )
    assert call("GET", "/version")[1]["upgrade"] is None
    assert call("POST", "/rollback", {}) == (
        200,
        {"message": "Rolled back from 1.1.0. 1.0.0 is installed and running."},
    )
    assert call("POST", "/rollback", {})[0] == 409


def test_no_maintenance_call_can_set_a_starting_version_or_the_link(sensor, call):
    before = call("GET", "/version")
    assert [release["version"] for release in before[1]["releases"]] == [
        "1.0.0",
        "1.1.0",
        "1.2.0",
        "1.3.0",
    ]

    for path, body, status in [
        ("/upgrade", {"version": "0.9.0"}, 404),
        ("/upgrade", {"version": "0.9.0", "force": True}, 404),
        ("/upgrade", {"version": "9.9.9", "force": True}, 404),
        ("/upgrade", {"version": "1.1.0", "force": "yes"}, 422),
        ("/upgrade", {"version": "1.1.0", "start": True}, 422),
        ("/upgrade", {}, 422),
        ("/settings", {"running": "0.9.0"}, 422),
        ("/settings", {"link": "up"}, 422),
        ("/settings", {"link_shown_as": "down"}, 422),
        ("/settings", {"version_label": ""}, 422),
        ("/settings", {"certificate_checks": 0}, 422),
        ("/delete", {"path": "../program/versions.json"}, 422),
        ("/renew", {"name": "sensor-02"}, 422),
        ("/rollback", {"version": "0.9.0"}, 422),
    ]:
        assert call("POST", path, body)[0] == status, (path, body)

    assert call("GET", "/version") == before
    assert sensor.store.hardware.link == "up"


def test_the_certificate_can_be_read_and_an_absent_authority_is_reported(
    sensor, call, monkeypatch
):
    status, answer = call("GET", "/certificate")
    assert status == 200
    assert answer["name"] == "sensor-01"
    assert answer["message"] == "The certificate is valid."
    assert answer["checks"] is True

    monkeypatch.setattr(certificates, "SECONDS_TO_RENEW", 0)
    assert call("POST", "/renew", {}) == (
        503,
        {"error": "The authority did not answer. The certificate did not change."},
    )
    assert call("GET", "/certificate") == (200, answer)
