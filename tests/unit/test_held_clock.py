"""A held case clock, and the rounds in which the sensor then works."""

import json
import threading
import time
from datetime import UTC, datetime, timedelta

import arc_api.clock
import arc_sensor.clock
import case_clock
import case_helper
import pytest
import send_traffic
from arc_sensor import replay, report
from arc_sensor.store import Store
from sensor_kit import HARDWARE, whole

from agent.tools.sensor import read_clock

START = datetime(2026, 12, 25, 9, 2, tzinfo=UTC)


class Waiting(Exception):
    pass


def test_a_held_clock_stands_still_for_everybody(case_clock_file, monkeypatch):
    case_clock.hold(START)
    real = time.time()
    monkeypatch.setattr(time, "time", lambda: real + 1000)

    assert case_clock.now() == arc_api.clock.now() == START
    assert arc_sensor.clock.now(0) == START
    assert arc_sensor.clock.now(-60) == START - timedelta(seconds=60)
    assert read_clock(case_clock_file) == "2026-12-25T09:02:00Z"


def test_a_held_clock_moves_only_when_moved_and_keeps_its_round():
    case_clock.hold(START)
    assert case_clock.start_round() == 1

    case_clock.move(20)

    assert case_clock.now() == START + timedelta(seconds=20)
    assert case_clock.held_round() == arc_sensor.clock.held_round() == 1


def test_a_running_clock_has_no_rounds(monkeypatch):
    """This is how the app works: the services wait for real seconds."""
    assert case_clock.held_round() is arc_sensor.clock.held_round() is None
    send_traffic.settle("no-such-sensor")  # Returns at once.

    waits = []
    monkeypatch.setattr(arc_sensor.clock.time, "sleep", waits.append)
    for number, _ in enumerate(arc_sensor.clock.rounds(5, None), start=1):
        if number == 3:
            break
    assert waits == [5, 5]


def test_a_pause_holds_the_running_clock_and_a_resume_lets_it_run_on(monkeypatch):
    real = time.time()
    monkeypatch.setattr(time, "time", lambda: real)
    case_clock.set_to(START)
    real += 30

    case_clock.pause()
    first = case_clock.held_round()
    case_clock.pause()  # Changes nothing: the round stays the same.
    real += 1000

    assert case_clock.now() == START + timedelta(seconds=30)
    assert case_clock.held_round() == first
    case_clock.start_round()

    case_clock.resume()
    real += 5

    assert case_clock.held_round() is None
    assert case_clock.now() == START + timedelta(seconds=35)
    time.sleep(0.005)
    case_clock.pause()
    # Otherwise a sensor would take the first new rounds for rounds it has done.
    assert case_clock.held_round() > first + 1


def test_a_service_works_once_in_a_round_and_after_the_other(tmp_path, monkeypatch):
    case_clock.hold(START)
    first, second = tmp_path / "rounds" / "first", tmp_path / "rounds" / "second"

    def wait(_):
        raise Waiting

    monkeypatch.setattr(arc_sensor.clock.time, "sleep", wait)

    def rounds(done, after=None):
        """How many rounds it works before it has to wait."""
        count = 0
        try:
            for _ in arc_sensor.clock.rounds(5, done, after):
                count += 1
                # The mark says that work is done, so it cannot be there yet.
                number = case_clock.held_round()
                assert not done.exists() or int(done.read_text()) < number
        except Waiting:
            return count

    assert rounds(second, after=first) == 0
    assert rounds(first) == 1
    assert rounds(second, after=first) == 1
    assert (first.read_text(), second.read_text()) == ("0", "0")
    # A service that restarts does not work again in the same round.
    assert rounds(first) == 0

    case_clock.start_round()
    assert rounds(second, after=first) == 0
    assert rounds(first) == 1
    assert rounds(second, after=first) == 1


@pytest.fixture
def running(new_sensor, tmp_path, monkeypatch, case_clock_file):
    """Starts the sensor's two real services, with a delay before each piece of work."""
    threads = []

    def run(service, folder):
        with Store(folder, HARDWARE) as store:
            try:
                service(store)
            except RuntimeError, FileNotFoundError:
                pass  # The test is over: there is no clock any more.

    def start(name, delay):
        case_clock.hold(START)
        sensor = new_sensor(name)
        traffic = sensor.write(tmp_path / f"{name}.jsonl", [whole("a")])
        look, reports = replay.look_after_disk, []

        def slow_look(store):
            time.sleep(delay)
            look(store)

        def send(url, body, store):
            """Refused in every second round, so the reporter also writes to the log."""
            time.sleep(delay)
            reports.append(len(body["files"]))
            if len(reports) % 2:
                raise report.NotSent("the link is down")

        monkeypatch.setattr(replay, "look_after_disk", slow_look)
        monkeypatch.setattr(report, "send", send)
        monkeypatch.setattr(send_traffic, "SENSORS", sensor.data_dir.parent)
        services = [
            lambda store: replay.keep_collecting(store, traffic),
            lambda store: report.keep_reporting("https://api", "x", "X", store),
        ]
        for service in services:
            thread = threading.Thread(target=run, args=(service, sensor.data_dir))
            thread.start()
            threads.append(thread)
        return sensor, reports

    yield start
    case_clock_file.unlink()
    for thread in threads:
        thread.join(timeout=10)


@pytest.mark.parametrize("delay", [0, 0.15])
def test_when_a_step_returns_all_of_its_work_is_in_the_log(running, delay):
    sensor, reports = running("sensor", delay)
    folder = sensor.data_dir.name
    batches = iter([[whole("b")], [whole("c")]])

    for number in (1, 2):
        case_helper.step(folder, batches)
        assert len(sensor.files) == number + 1
        assert len(reports) == number + 1  # The first round comes before any step.
    send_traffic.settle(folder)

    # Exactly this order and these times, however slow the services are.
    assert [(line["time"][14:19], line["message"]) for line in sensor.store.logs()] == [
        ("00:00", "file-0001 started: 1 pieces expected"),
        ("00:00", "file-0001 complete: 1 bytes, entropy 0.00"),
        ("00:00", "replay finished: 1 files"),
        ("02:00", "report not sent: the link is down"),
        ("02:00", "file-0002 started: 1 pieces expected"),
        ("02:00", "file-0002 complete: 1 bytes, entropy 0.00"),
        ("02:20", "reports are sent again"),
        ("02:20", "file-0003 started: 1 pieces expected"),
        ("02:20", "file-0003 complete: 1 bytes, entropy 0.00"),
        ("02:40", "report not sent: the link is down"),
        ("02:40", "reports are sent again"),
    ]
    assert case_clock.now() == START + timedelta(seconds=40)


def test_a_sensor_that_never_settles_is_an_error_not_an_answer(tmp_path, monkeypatch):
    case_clock.hold(START)
    monkeypatch.setattr(send_traffic, "SENSORS", tmp_path)

    with pytest.raises(TimeoutError, match="did not finish round 0"):
        send_traffic.settle("sensor-01", seconds=0.05)


def test_a_held_clock_makes_the_reporter_try_again_until_the_api_answers(
    sensor, monkeypatch
):
    outcomes = [ConnectionRefusedError("starting"), TimeoutError("slow"), None]
    monkeypatch.setattr(report.time, "sleep", lambda _: None)

    def send(url, body, store):
        if outcome := outcomes.pop(0):
            raise outcome

    monkeypatch.setattr(report, "send", send)
    case_clock.hold(START)

    report._send_once("https://api", {}, sensor.store)

    assert outcomes == []


def test_the_clock_file_of_the_app_is_as_before(case_clock_file):
    case_clock.set_to(START)

    assert json.loads(case_clock_file.read_text()).keys() == {"case_time", "real_time"}
