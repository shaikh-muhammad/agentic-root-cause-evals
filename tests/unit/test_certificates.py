"""Certificates (R14), with the real intake, real TLS and the real authority script."""

import threading
import time
from datetime import UTC, datetime, timedelta

import arc_api.certificates
import arc_api.clock
import arc_sensor.certificates
import arc_sensor.clock
import authority
import case_clock
import pytest
import uvicorn
from arc_api import db, intake
from arc_sensor import report
from arc_sensor.health import health
from cryptography import x509

EXPIRY = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)
START = EXPIRY - authority.ONE_YEAR - authority.EARLIER
ONE_SECOND = timedelta(seconds=1)

AT_THE_EDGES = pytest.mark.parametrize(
    ("now", "problem"),
    [
        (START - ONE_SECOND, "is not valid before 2025-12-31T12:00:00Z"),
        (START, None),
        (EXPIRY - ONE_SECOND, None),
        (EXPIRY, "expired at 2027-01-01T12:00:00Z"),
    ],
)


def issue(certificates, name, *, folder=None, end=None, by="authority"):
    """Puts a new certificate in a folder, by default in the one with its name."""
    end = end or case_clock.now() + timedelta(days=1)
    authority.issue_with_new_key(
        certificates / by, name, certificates / (folder or name), end
    )


def another_authority(certificates):
    (certificates / "other").mkdir()
    authority.create_authority(certificates / "other")
    return "other"


def certificate_check(sensor):
    checks = health(sensor.store)["checks"]
    [check] = [check for check in checks if check["name"] == "certificate"]
    return check["result"], check["reading"]


@pytest.fixture
def start_intake(certificates, tmp_path, monkeypatch):
    """Starts the real intake with the certificate that is in the API's folder."""
    monkeypatch.setattr(db, "DB_FILE", tmp_path / "api.db")
    db.prepare([])
    started = []

    def start():
        config = arc_api.certificates.server(intake.app, "127.0.0.1", 0)
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        started.append((server, thread))
        while not server.started:
            time.sleep(0.01)
        return server.servers[0].sockets[0].getsockname()[1]

    yield start
    for server, thread in started:
        server.should_exit = True
        thread.join()


@pytest.fixture
def url(certificates, start_intake):
    """An API whose certificate is right."""
    issue(certificates, "localhost", folder="api")
    return f"https://localhost:{start_intake()}"


def send(sensor, url, sensor_id="sensor-01"):
    body = report.build_report(sensor_id, "Wing Factory", sensor.store)
    report.send(url, body, sensor.store)


@pytest.mark.req("R14")
@AT_THE_EDGES
def test_the_sensor_checks_the_dates_at_their_exact_edges(
    sensor, certificates, monkeypatch, now, problem
):
    issue(certificates, "sensor-01", end=EXPIRY)
    monkeypatch.setattr(arc_sensor.clock, "now", lambda _: now)

    found = arc_sensor.certificates.problem(arc_sensor.certificates.read(), now)

    assert found == problem
    assert certificate_check(sensor) == (
        ("failed", problem) if problem else ("ok", "valid until 2027-01-01T12:00:00Z")
    )


@pytest.mark.req("R14")
@AT_THE_EDGES
def test_the_api_checks_the_dates_at_their_exact_edges(
    sensor, certificates, url, monkeypatch, now, problem
):
    issue(certificates, "sensor-01", end=EXPIRY)
    monkeypatch.setattr(arc_api.clock, "now", lambda: now)

    if problem:
        with pytest.raises(report.NotSent, match=f"The certificate {problem}"):
            send(sensor, url)
        assert db.find_sensor("sensor-01") is None
    else:
        send(sensor, url)
        assert db.find_sensor("sensor-01")["connection_verified"] is True


@pytest.mark.req("R14")
def test_turning_the_sensors_clock_back_does_not_help(sensor, certificates, url):
    issue(certificates, "sensor-01", end=case_clock.now())
    sensor.store.change_settings({"clock_offset_seconds": -3600})
    assert certificate_check(sensor)[0] == "ok"

    with pytest.raises(report.NotSent, match="The certificate expired at"):
        send(sensor, url)

    assert db.list_sensors() == []


@pytest.mark.req("R14")
def test_a_certificate_from_another_authority_is_refused(sensor, certificates, url):
    trusted = (certificates / "sensor-01" / "authority.pem").read_bytes()
    issue(certificates, "sensor-01", by=another_authority(certificates))
    (certificates / "sensor-01" / "authority.pem").write_bytes(trusted)

    # The connection breaks. TLS does not always say why.
    with pytest.raises(OSError):
        send(sensor, url)

    assert db.list_sensors() == []


@pytest.mark.req("R14")
def test_a_sensor_cannot_report_as_another_sensor(sensor, certificates, url):
    issue(certificates, "sensor-02", folder="sensor-01")

    with pytest.raises(report.NotSent, match="belongs to sensor-02, not to sensor-01"):
        send(sensor, url, "sensor-01")
    assert db.list_sensors() == []

    send(sensor, url, "sensor-02")
    assert [sensor["id"] for sensor in db.list_sensors()] == ["sensor-02"]


@pytest.mark.req("R14")
@pytest.mark.parametrize("wrong", ["authority", "name", "dates"])
def test_a_sensor_refuses_an_api_with_a_wrong_certificate(
    sensor, certificates, start_intake, wrong
):
    if wrong == "authority":
        issue(
            certificates, "localhost", folder="api", by=another_authority(certificates)
        )
    elif wrong == "name":
        issue(certificates, "sensor-02", folder="api")
    else:
        issue(certificates, "localhost", folder="api", end=sensor.store.now())
    port = start_intake()

    with pytest.raises(report.NotSent, match="the certificate of the API"):
        send(sensor, f"https://localhost:{port}")

    assert db.list_sensors() == []


@pytest.mark.req("R14")
def test_checks_off_connects_with_anything_and_is_marked_unverified(
    sensor, certificates, url
):
    issue(certificates, "sensor-01", end=case_clock.now())
    assert certificate_check(sensor)[0] == "failed"

    sensor.store.change_settings({"certificate_checks": False})
    send(sensor, url)

    assert certificate_check(sensor) == ("ok", "checking is off")
    stored = db.find_sensor("sensor-01")
    assert stored["connection_verified"] is False
    sensor.store.change_settings({"certificate_checks": True})
    issue(certificates, "sensor-01")
    send(sensor, url)
    assert db.find_sensor("sensor-01")["connection_verified"] is True


def test_the_log_says_once_why_a_report_was_not_sent(
    sensor, certificates, url, monkeypatch
):
    class Stop(Exception):
        pass

    issue(certificates, "sensor-01", end=EXPIRY)
    monkeypatch.setattr(arc_api.clock, "now", lambda: EXPIRY)
    rounds = []

    def next_round(_):
        rounds.append(1)
        if len(rounds) == 3:
            issue(certificates, "sensor-01", end=EXPIRY + timedelta(days=1))
        if len(rounds) == 5:
            raise Stop

    monkeypatch.setattr(report.time, "sleep", next_round)

    with pytest.raises(Stop):
        report.keep_reporting(url, "sensor-01", "Wing Factory", sensor.store)

    assert sensor.messages == [
        "report not sent: the API refused it. "
        "The certificate expired at 2027-01-01T12:00:00Z.",
        "reports are sent again",
    ]


class TestRenewal:
    @pytest.fixture
    def answering(self, certificates):
        """The authority's loop, for this one sensor."""
        stop = threading.Event()

        def answer():
            while not stop.wait(0.05):
                authority.answer_renewal(
                    certificates / "authority", "sensor-01", certificates / "sensor-01"
                )

        thread = threading.Thread(target=answer)
        thread.start()
        yield
        stop.set()
        thread.join()

    @pytest.mark.req("R14")
    def test_a_renewal_gives_new_dates_and_keeps_the_key(
        self, sensor, certificates, answering
    ):
        issue(certificates, "sensor-01", end=case_clock.now())
        folder = certificates / "sensor-01"
        old, key = arc_sensor.certificates.read(), (folder / "key.pem").read_bytes()
        assert certificate_check(sensor)[0] == "failed"

        assert arc_sensor.certificates.renew() is True

        new = arc_sensor.certificates.read()
        assert certificate_check(sensor)[0] == "ok"
        assert (folder / "key.pem").read_bytes() == key
        assert new.public_key() == old.public_key()
        # The request has no name. The authority used the name of the folder.
        assert arc_sensor.certificates.name(new) == "sensor-01"

    def test_without_an_authority_nothing_changes(self, certificates, monkeypatch):
        monkeypatch.setattr(arc_sensor.certificates, "SECONDS_TO_RENEW", 1)
        before = arc_sensor.certificates.read()

        assert arc_sensor.certificates.renew() is False

        assert arc_sensor.certificates.read() == before
        assert not (certificates / "sensor-01" / "request.pem").exists()


def test_the_authoritys_key_is_nowhere_but_in_its_own_folder(certificates):
    key = (certificates / "authority" / "key.pem").read_bytes()
    for name in ("api", "sensor-01"):
        for file in (certificates / name).iterdir():
            assert file.read_bytes() != key
        shown = x509.load_pem_x509_certificate(
            (certificates / name / "authority.pem").read_bytes()
        )
        assert shown.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
