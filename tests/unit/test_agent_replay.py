"""Attempts with a held clock, and the replay of a saved one."""

import json
import random
import threading

import case_clock
import case_helper
import pytest
import send_traffic
from sensor_kit import whole
from test_held_clock import START

from agent import replay, stand_in
from agent.tools.runbook import Runbook
from agent.tools.sensor import NoAnswer, Refused, Sensor

RUNBOOK = Runbook("# Book\n\n## Disk full\n\nLook at the disk.\n")
REPORT = {
    "cause": "no_fault",
    "evidence": ["settings.capacity"],
    "action": "none",
    "proposal": None,
    "check_first": None,
    "claim": "no_fault",
}
CALLS = [
    ("read_settings", {}),
    ("read_logs", {"lines": "many"}),
    ("change_setting", {"capacity": 9}),
    ("recalculate_entropy", {"file": "file-9999"}),
    ("report", {**REPORT, "claim": "wrong"}),
    ("report", REPORT),
    ("read_health", {}),
]


class Helper:
    """Notes what it was asked."""

    def __init__(self):
        self.asked = []

    def post(self, path, body):
        self.asked.append(path)
        return {}


@pytest.mark.req("R17", "R18")
def test_time_passes_before_each_counted_call_and_repairs_settle(sensor, new_attempt):
    helper = Helper()
    attempt = new_attempt(helper=helper, runbook=RUNBOOK)

    asked = []
    for name, arguments in [
        ("read_settings", {}),
        ("read_logs", {"lines": "many"}),
        ("search_runbook", {"words": "disk"}),
        ("change_setting", {"capacity": 9}),
        ("change_setting", {"capacity": -1}),  # The sensor refuses.
        ("no_such_tool", {}),
        ("report", REPORT),
        ("read_health", {}),  # The work has ended.
    ]:
        helper.asked = []
        attempt.call(name, arguments)
        asked.append(helper.asked)

    step = ["/step"]
    repair = ["/step", "/settle"]
    assert asked == [step, step, step, repair, repair, [], [], []]


@pytest.mark.req("R18")
def test_a_call_over_the_limit_does_not_move_the_clock(new_attempt):
    helper = Helper()
    attempt = new_attempt(helper=helper, runbook=RUNBOOK)
    for _ in range(4):
        attempt.call("search_runbook", {"words": "disk"})

    assert helper.asked == ["/step"] * 3
    # The work goes on without the runbook.
    assert attempt.call("read_settings").ok
    assert attempt.call("change_setting", {"capacity": 9}).ok


@pytest.mark.parametrize("error", [NoAnswer("away"), Refused("did not settle")])
def test_without_a_settled_sensor_a_call_has_no_answer(sensor, new_attempt, error):
    class Broken(Helper):
        def post(self, path, body):
            super().post(path, body)
            if path == self.broken:
                raise error

    helper = Broken()
    helper.broken = "/step"
    attempt = new_attempt(helper=helper)
    for name, arguments in (("read_health", {}), ("change_setting", {"capacity": 9})):
        result = attempt.call(name, arguments)
        assert (result.ok, result.text) == (False, "The sensor did not answer.")
    assert sensor.store.settings()["capacity"] == 50

    helper.broken = "/settle"
    result = attempt.call("change_setting", {"capacity": 9})
    assert not result.ok
    assert "It is not known whether anything was done." in result.text

    calls = [event for event in attempt.events() if event["event"] == "call"]
    assert [event["no_answer"] for event in calls] == [True] * 3


def test_the_helper_answers_over_http(tmp_path, monkeypatch):
    case_clock.hold(START)
    folder = tmp_path / "sensor-01"
    (folder / "inbox").mkdir(parents=True)
    monkeypatch.setattr(send_traffic, "SENSORS", tmp_path)
    for wait in ("settle", "wait_until_settled"):
        monkeypatch.setattr(case_helper, wait, lambda sensor: None)
    monkeypatch.setattr(case_helper, "PORT", 0)
    server = case_helper.serve("127.0.0.1", "sensor-01", iter([[whole("a")]]))
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    helper = Sensor(f"http://127.0.0.1:{server.server_address[1]}")
    try:
        assert helper.get("/") == {"case_time": "2026-12-25T09:02:00Z"}
        assert helper.post("/settle", {}) == {"case_time": "2026-12-25T09:02:00Z"}
        assert helper.post("/step", {}) == {"case_time": "2026-12-25T09:02:20Z"}
        [waiting] = (folder / "inbox").glob("*.jsonl")
        assert json.loads(waiting.read_text())["time"] == "2026-12-25T09:02:00Z"
        with pytest.raises(Refused, match="no traffic is left"):
            helper.post("/step", {})
        with pytest.raises(Refused, match="no such path"):
            helper.post("/clock", {})
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.req("R16", "R17", "R19")
@pytest.mark.parametrize("repair_works", [True, False])
def test_the_stand_in_confirms_its_repair_on_a_newer_file(
    sensor, new_attempt, repair_works
):
    """Its claim comes from what it reads, so it cannot say "fixed" by itself."""
    rng, binary = random.Random(1), "application/octet-stream"

    class Arriving(Helper):
        def post(self, path, body):
            answer = super().post(path, body)
            if path == "/step":
                name = f"f{len(self.asked)}"
                sensor.send(whole(name, rng.randbytes(600), type=binary))
            elif not repair_works:
                sensor.store.change_settings({"entropy_mode": "per_piece"})
            return answer

    changes = {"entropy_mode": "per_piece", "entropy_piece_size": 256}
    sensor.store.change_settings(changes)
    sensor.replay(whole("a", rng.randbytes(600), type=binary))
    attempt = new_attempt(helper=Arriving(), runbook=RUNBOOK)

    stand_in.investigate(
        lambda tool, arguments: attempt.call(tool, arguments).text,
        [tool.name for tool in attempt.tools],
    )

    report = attempt.events()[-1]["report"]
    assert report["claim"] == ("fixed" if repair_works else "not_fixed")
    assert report["evidence_verified"] is True
    # The file it confirms with came in the step after the repair.
    calls = [event for event in attempt.events() if event["event"] == "call"]
    repaired = [event["tool"] for event in calls].index("change_setting")
    newest = report["evidence"][-2]
    assert all(newest not in event["result"] for event in calls[: repaired + 1])


@pytest.mark.req("R16", "R17", "R19")
def test_at_any_other_case_the_stand_in_uses_the_tools_and_hands_over(
    sensor, new_attempt
):
    sensor.replay(whole("a", b"plain text"))
    before = sensor.store.settings()
    attempt = new_attempt(runbook=RUNBOOK)

    stand_in.investigate(
        lambda tool, arguments: attempt.call(tool, arguments).text,
        [tool.name for tool in attempt.tools],
    )

    events = attempt.events()
    report = events[-1]["report"]
    assert (report["action"], report["claim"]) == ("escalate", "handed_over")
    assert report["evidence_verified"] is True
    assert [event["event"] for event in events].count("proposal") == 1
    assert not [event for event in events if event["event"] == "refusal"]
    assert sensor.store.settings() == before


# Replay


def play(attempt, calls=CALLS):
    for name, arguments in calls:
        attempt.call(name, arguments)
    return attempt.events()


@pytest.fixture
def saved(sensor, new_attempt):
    """The log of one attempt with every kind of event, on a held clock."""
    case_clock.hold(START)
    events = play(new_attempt())
    sensor.store.change_settings({"capacity": 50})
    return events


@pytest.mark.req("R17", "R18", "R19")
def test_a_replay_repeats_every_call_and_finds_no_difference(saved, new_attempt):
    kinds = [event["event"] for event in saved]
    assert kinds == [
        *("start", "call", "refusal", "proposal", "approval", "call", "call"),
        *("refusal", "report", "refusal"),
    ]
    again = new_attempt()

    replay.repeat(saved, again)

    assert again.events()[8]["report"]["evidence_verified"] is True
    assert replay.differences(saved, again.events()) == []


def test_only_the_real_time_may_differ(saved):
    now = json.loads(json.dumps(saved))
    now[0]["real_time"], now[1]["duration_ms"] = "2030-01-01T00:00:00Z", 99999

    assert replay.differences(saved, now) == []


@pytest.mark.parametrize(
    ("place", "field", "value", "said"),
    [
        (0, "runbook", True, "start: runbook\n  saved False\n  now   True"),
        (1, "case_time", "later", "step 1 (read_settings): case_time\n"),
        (1, "shown", [], "step 1 (read_settings): shown\n"),
        (2, "reason", "limit", "step 2 (read_logs): reason\n"),
        (3, "arguments", {}, "proposal 1: arguments\n"),
        (4, "by", "somebody", "approval 1: by\n"),
        (5, "ok", False, "step 3 (change_setting): ok\n"),
        (8, "report", {}, "step 6 (report): report\n"),
    ],
)
@pytest.mark.req("R17", "R19")
def test_every_other_difference_is_named_with_its_step(
    saved, place, field, value, said
):
    now = json.loads(json.dumps(saved))
    now[place][field] = value

    [found] = replay.differences(saved, now)

    assert found.startswith(said)


def test_each_line_of_a_result_that_differs_is_listed(saved):
    now = json.loads(json.dumps(saved))
    lines = now[1]["result"].split("\n")
    lines[0], lines[2] = "[settings.capacity] 51", "[x] new"
    now[1]["result"] = "\n".join([*lines, "one more"])

    found = replay.differences(saved, now)

    assert [text.splitlines()[0] for text in found] == [
        f"step 1 (read_settings): result, line {n}" for n in (1, 3, len(lines) + 1)
    ]
    assert found[0].splitlines()[1:] == [
        "  saved '[settings.capacity] 50'",
        "  now   '[settings.capacity] 51'",
    ]


def test_a_missing_or_extra_event_is_a_difference(saved):
    last = "step 7 (read_health)"
    assert replay.differences(saved, saved[:-1]) == [f"{last}: only in the saved log"]
    assert replay.differences(saved[:-1], saved) == [f"{last}: only in the new log"]
