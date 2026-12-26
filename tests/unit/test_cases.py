import json
from datetime import timedelta
from pathlib import Path

import pytest
from arc_api import attempts, auth, cases, clock, db
from arc_api.errors import ApiError
from arc_api.main import app
from arc_api.models import Report
from fastapi.testclient import TestClient

EXAMPLES = Path(__file__).parents[1] / "fixtures" / "attempts"
STATES = (
    "open",
    "investigating",
    "waiting_for_approval",
    "resolved",
    "escalated",
    "no_fault_found",
)
ACTIONS = (
    "investigate",
    "propose",
    "approve",
    "resolve",
    "escalate",
    "find_no_fault",
)
# Written out again on purpose, so that a change in the code cannot change the test.
ALLOWED = {
    ("open", "investigate"): "investigating",
    ("investigating", "investigate"): "investigating",
    ("investigating", "propose"): "waiting_for_approval",
    ("investigating", "resolve"): "resolved",
    ("investigating", "escalate"): "escalated",
    ("investigating", "find_no_fault"): "no_fault_found",
    ("waiting_for_approval", "approve"): "investigating",
}


def report_from(sensor_id, version="1.0.0"):
    sensor = {"id": sensor_id, "name": "Wing", "version": version}
    health = {
        "disk_used": 0,
        "disk_size": 1,
        "dropped_total": 0,
        "dropped_recent": 0,
        "missed_files": 0,
        "limited_pieces": 0,
        "checks": [],
    }
    db.store_report(Report(**sensor, health=health, files=[], logs=[]), clock.now())


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """An empty folder of saved attempts."""
    folder = tmp_path / "attempts"
    folder.mkdir()
    monkeypatch.setattr(attempts, "FOLDER", folder)
    return folder


@pytest.fixture
def engineer(tmp_path, monkeypatch, folder):
    monkeypatch.setattr(db, "DB_FILE", tmp_path / "api.db")
    db.prepare(auth.DEMO_USERS)
    report_from("sensor-01")
    client = TestClient(app)
    login = {"username": "engineer", "password": "engineer-demo"}
    assert client.post("/login", json=login).status_code == 200
    return client


def save(folder, name="saved", **changes):
    example = json.loads((EXAMPLES / "scripted-escalation.json").read_text())
    example["condition"] = "without_runbook"
    (folder / f"{name}.json").write_text(json.dumps({**example, **changes}))


def open_case(client, sensor_id="sensor-01"):
    new = {"sensor_id": sensor_id, "description": "Low entropy"}
    response = client.post("/cases", json=new)
    assert response.status_code == 201
    return response.json()["id"]


@pytest.mark.req("R5")
@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("action", ACTIONS)
def test_only_the_listed_state_changes_are_allowed(state, action):
    if (state, action) in ALLOWED:
        assert cases.next_state(state, action) == ALLOWED[state, action]
    else:
        with pytest.raises(ApiError) as error:
            cases.next_state(state, action)
        assert error.value.status == 409


@pytest.mark.req("R5")
@pytest.mark.parametrize("claim", ["not_fixed", "handed_over", None])
def test_any_other_claim_and_no_report_escalate(engineer, folder, claim):
    example = json.loads((EXAMPLES / "scripted-escalation.json").read_text())
    save(folder, report={**example["report"], "claim": claim} if claim else None)
    case_id = open_case(engineer)

    ended = engineer.post(f"/cases/{case_id}/investigate")

    assert ended.json()["state"] == "escalated"
    report = engineer.get(f"/cases/{case_id}/report")
    assert report.status_code == (200 if claim else 404)


def test_a_changed_file_does_not_change_a_started_case(engineer, folder):
    call = {"tool": "restart_service", "arguments": {}}
    proposal = {"number": 1, "after_step": 1, **call}
    save(folder, proposals=[proposal])
    case_id = open_case(engineer)
    before = engineer.post(f"/cases/{case_id}/investigate").json()
    assert before["proposals"] == [{**proposal, "approved": False}]

    save(folder, proposals=[{**proposal, "tool": "delete_files"}])

    assert engineer.get(f"/cases/{case_id}").json() == before


def test_a_sensor_shows_its_latest_case_and_keeps_it_after_a_report(engineer):
    report_from("sensor-02")
    latest = "latest_case_id"
    assert engineer.get("/sensors/sensor-01").json()[latest] is None

    open_case(engineer)
    newest = open_case(engineer)
    open_case(engineer, "sensor-02")
    report_from("sensor-01", version="1.1.0")

    sensor = engineer.get("/sensors/sensor-01").json()
    assert (sensor[latest], sensor["version"]) == (newest, "1.1.0")
    assert engineer.get(f"/cases/{newest}").status_code == 200


def test_a_sensor_without_a_default_attempt_gets_404(engineer, folder):
    save(folder, round=2)
    case_id = open_case(engineer)

    assert engineer.post(f"/cases/{case_id}/investigate").status_code == 404
    assert engineer.get(f"/cases/{case_id}").json()["state"] == "open"


@pytest.mark.req("R6")
def test_a_change_and_its_audit_entry_are_saved_together(engineer, folder):
    call = {"tool": "restart_service", "arguments": {}}
    save(folder, proposals=[{"number": 1, "after_step": 1, **call}])
    case_id = open_case(engineer)
    engineer.post(f"/cases/{case_id}/investigate")
    client = TestClient(app, cookies=engineer.cookies, raise_server_exceptions=False)
    fail = "BEGIN SELECT RAISE(ABORT, 'broken on purpose'); END"

    before = engineer.get("/audit").json()
    with db.connect() as conn:
        conn.execute(f"CREATE TRIGGER no_change BEFORE UPDATE ON cases {fail}")
    approval = client.post(f"/cases/{case_id}/approve", json={"proposal": 1})
    assert approval.status_code == 500
    assert engineer.get("/audit").json() == before

    with db.connect() as conn:
        conn.execute(f"CREATE TRIGGER no_entry BEFORE INSERT ON audit {fail}")
    new = {"sensor_id": "sensor-01", "description": "Second"}
    assert client.post("/cases", json=new).status_code == 500
    sensor = engineer.get("/sensors/sensor-01").json()
    assert sensor["latest_case_id"] == case_id


def test_the_scripted_examples_say_that_they_are_scripted(monkeypatch):
    monkeypatch.setattr(attempts, "FOLDER", EXAMPLES)

    assert [attempt.source for attempt in attempts.load_all()] == ["scripted"] * 3


CALL = {"tool": "restart_service", "arguments": {}}


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param({"proposals": [{"number": 2, "after_step": 0, **CALL}]}, id="gap"),
        pytest.param(
            {"proposals": [{"number": 1, "after_step": 99, **CALL}]}, id="past the end"
        ),
        pytest.param(
            {
                "proposals": [
                    {"number": 1, "after_step": 2, **CALL},
                    {"number": 2, "after_step": 1, **CALL},
                ]
            },
            id="out of order",
        ),
        pytest.param({"source": "ai"}, id="unknown source"),
        pytest.param({"note": "x"}, id="unknown field"),
        pytest.param({"id": "other"}, id="id is the file name"),
    ],
)
def test_a_bad_attempt_file_is_refused_by_name(folder, bad):
    save(folder)
    assert [attempt.id for attempt in attempts.load_all()] == ["saved"]

    save(folder, "broken", **bad)

    with pytest.raises(ValueError, match="broken.json"):
        attempts.load_all()


def test_an_escalation_without_check_first_is_refused(folder):
    example = json.loads((EXAMPLES / "scripted-escalation.json").read_text())
    save(folder, report={**example["report"], "check_first": None})

    with pytest.raises(ValueError, match="check_first"):
        attempts.load_all()


def test_audit_entries_keep_the_time_of_the_action(engineer, monkeypatch):
    later = clock.now() + timedelta(hours=1)
    monkeypatch.setattr(clock, "now", lambda: later)

    open_case(engineer)

    entry = engineer.get("/audit?limit=1").json()[0]
    assert entry["time"] == later.isoformat().replace("+00:00", "Z")
