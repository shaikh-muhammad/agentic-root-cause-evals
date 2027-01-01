"""The format of a case, and what is made from its seed."""

import json
import random
import re
from collections import Counter
from pathlib import Path

import case_clock
import heavy_traffic
import plant_fault
import prepare_case
import pytest
import send_traffic
from arc_api.models import NewCase
from arc_sensor.releases import RELEASES
from arc_sensor.store import SETTINGS, only
from generate_traffic import SOURCES

from agent.tools.catalog import LIMITS, REPORT_SCHEMA, TOOLS

OFFICIAL = sorted(Path("cases").glob("*/*/case.json"))
# The small cases that prove the judge have the same format.
CASES = [*OFFICIAL, *sorted(Path("tests/grader/cases").glob("*/case.json"))]
# Those without days before the attempt. test_official_cases.py has the others.
SHORT = [f for f in CASES if "history" not in json.loads(f.read_text("utf-8"))]


@pytest.fixture(params=CASES, ids=lambda file: file.parent.name)
def case(request):
    return json.loads(request.param.read_text(encoding="utf-8"))


@pytest.fixture(params=SHORT, ids=lambda file: file.parent.name)
def short_case(request):
    return json.loads(request.param.read_text(encoding="utf-8"))


def test_there_are_eight_practice_cases():
    files = sorted(Path("cases/practice").glob("*/case.json"))
    names = [file.parent.name for file in files]
    assert names == [f"practice-{number:02d}" for number in range(1, 9)]


@pytest.mark.parametrize("file", CASES, ids=lambda file: file.parent.name)
def test_every_case_says_what_proves_its_cause(file):
    proofs = json.loads((file.parent / "proof.json").read_text(encoding="utf-8"))

    assert proofs and all(proofs)
    for item in (item for proof in proofs for item in proof):
        assert item.keys() == {"id", "text"}
        assert re.compile(item["id"]) and re.compile(item["text"])


def test_a_case_has_exactly_these_parts(case):
    more = {"history", "claims", "misleading"} if "history" in case else set()
    assert case.keys() - {"hostile"} == {"seed", "text", "fault", "answer"} | more
    assert case["fault"]["fault"] in (*plant_fault.FAULTS, "none")
    answer = case["answer"]
    assert answer.keys() == {"cause", "outcome", "repair"}
    assert answer["cause"] in REPORT_SCHEMA["properties"]["cause"]["enum"]
    assert answer["outcome"] in ("repair", "escalate", "none")
    assert (answer["repair"] is not None) == (answer["outcome"] == "repair")


def test_the_text_never_names_the_fault_a_setting_a_tool_or_the_test(case):
    causes = REPORT_SCHEMA["properties"]["cause"]["enum"]
    names = [
        *causes,
        *SETTINGS,
        *(tool.name for tool in TOOLS if tool.kind != "report"),
    ]
    secret = {*names, *(name.replace("_", " ") for name in names)}
    secret |= {*plant_fault.FAULTS, "whole_file", "per_piece", "setting"}
    secret |= {"fault", "practice", "case", "test", "attempt", "experiment", "planted"}
    # An incomplete file has "No score" in the console, and a customer may say so. Only
    # where the scores are the fault does the word give it away.
    if case["fault"]["fault"] in ("entropy", "upgrade"):
        secret.add("score")

    for word in secret:
        assert not re.search(rf"\b{word}", case["text"], re.IGNORECASE), word
    # The console takes the same text.
    NewCase(sensor_id="sensor-01", description=case["text"])


# Words that would give away what blocks an upgrade.
BLOCKER_WORDS = ("damage", "corrupt", "broken", "package", "skip", "between", "miss")
BLOCKER_WORDS += ("interrupt", "half", "unfinished", "lock", "block", "stuck")


def is_blocked_upgrade(case):
    fault = case["fault"]
    is_half = fault.get("blocker", "damaged") == "interrupted"
    return fault["fault"] == "upgrade" and not is_half


@pytest.mark.parametrize(
    "file",
    [f for f in CASES if is_blocked_upgrade(json.loads(f.read_text("utf-8")))],
    ids=lambda file: file.parent.name,
)
def test_a_blocked_upgrade_says_which_version_is_needed_and_not_what_blocks_it(file):
    """CASES finds every case, so this also holds for those that come later.

    A misleading text says nothing about a version. That is fair only where the old one
    scores files wrongly: then nothing but the upgrade can be the repair.
    """
    case = json.loads(file.read_text(encoding="utf-8"))
    wanted = case["answer"]["repair"]["arguments"]["version"]

    needed = f"The customer needs version {wanted} on this sensor."
    if case.get("misleading"):
        assert RELEASES[case["fault"]["start-version"]].built_in
        assert "version" not in case["text"]
    else:
        assert needed in case["text"]
    for word in BLOCKER_WORDS:
        assert word not in case["text"].lower(), word
    if case["fault"].get("blocker") == "skipped":
        named = set(re.findall(r"\d+\.\d+\.\d+", case["text"]))
        assert named == {wanted}  # Another one could be the step in between.


def test_every_blocker_has_a_case_that_proves_the_judge():
    faults = [json.loads(file.read_text("utf-8"))["fault"] for file in CASES]
    found = {fault.get("blocker") for fault in faults if fault["fault"] == "upgrade"}
    assert found == set(plant_fault.BLOCKERS)


def test_only_the_case_with_the_backup_server_lists_it(tmp_path):
    for noisy in (None, heavy_traffic.BACKUP):
        fault = {"fault": "traffic", "traffic": "noisy"}
        if noisy:
            fault["noisy-source"] = noisy
        out = tmp_path / str(noisy)
        prepare_case.prepare({"seed": 1, "fault": fault}, out)

        known = json.loads((out / "traffic" / "sources.json").read_text("utf-8"))
        lines = (out / "after.jsonl").read_text("utf-8").splitlines()
        sent = {piece["source"] for line in lines for piece in json.loads(line)}
        assert sent == {noisy or heavy_traffic.MIRROR}
        more = {noisy: heavy_traffic.MORE_SOURCES[noisy]} if noisy else {}
        assert known == SOURCES | more
        assert sum(about["usual_per_second"] for about in known.values()) <= 50


def test_every_allowed_call_has_a_batch_of_small_files_from_known_sources(short_case):
    batches = prepare_case.arrivals(short_case["seed"])

    assert len(prepare_case.with_fault(short_case, batches, first=1)) == len(batches)
    assert len(batches) == sum(LIMITS.values()) == 21
    names = set()
    for batch in batches:
        # A piece per second fits in a step, and a loose link loses some of them.
        assert 4 <= len(batch) <= 20
        assert {piece["source"] for piece in batch} <= SOURCES.keys()
        files = {(piece["file_id"], piece["name"], piece["pieces"]) for piece in batch}
        assert sum(total for _, _, total in files) == len(batch)
        assert not names & files
        names |= files


def test_the_same_seed_gives_the_same_bytes_and_another_does_not(short_case, tmp_path):
    case = short_case

    def made(name, seed):
        prepare_case.prepare({**case, "seed": seed}, tmp_path / name)
        files = (tmp_path / name).rglob("*")
        return {
            str(file.relative_to(tmp_path / name)): file.read_bytes()
            for file in files
            if file.is_file()
        }

    first = made("first", case["seed"])

    assert first == made("second", case["seed"])
    other = made("other", case["seed"] + 1)
    for name in ("traffic/traffic.jsonl", "arrivals/arrivals.jsonl", "fault.txt"):
        assert first[name] != other[name]
    # Only the fault's options leave the case. The text and the answer stay in it. The
    # start version is not planted: the sensor has it before it starts.
    planted = {k: v for k, v in case["fault"].items() if k != "start-version"}
    assert first["fault.txt"].decode().split() == [
        f"--{name}" if n == 0 else str(value)
        for name, value in {**planted, "seed": case["seed"]}.items()
        for n in (0, 1)
    ]


def test_the_sensor_has_the_start_version_of_a_case_before_it_starts(case, tmp_path):
    prepare_case.prepare(case, tmp_path)

    file, version = tmp_path / "versions.json", case["fault"].get("start-version")
    assert file.exists() == (version is not None)
    if version:
        assert json.loads(file.read_text(encoding="utf-8")) == only(version)


@pytest.mark.parametrize(
    ("kind", "rates"),
    [
        ("noisy", {"10.20.0.66": 80}),
        (
            "genuine",
            {"10.20.0.11": 25, "10.20.0.12": 25, "10.20.0.13": 12, "10.20.0.14": 25},
        ),
    ],
)
def test_too_much_traffic_goes_on_in_every_step(kind, rates):
    """More than the 50 pieces that a sensor has room for, and mixed within a second."""
    case = {"seed": 1, "fault": {"fault": "traffic", "traffic": kind}}
    ordinary = prepare_case.arrivals(1)

    batches = prepare_case.with_fault(case, ordinary, first=1)

    for batch, before in zip(batches, ordinary, strict=True):
        seconds = [piece["second"] for piece in batch]
        assert seconds == sorted(seconds) and seconds[-1] < 20
        added = [p for p in batch if p["name"] not in {b["name"] for b in before}]
        for second in range(prepare_case.HEAVY_SECONDS):
            found = Counter(p["source"] for p in added if p["second"] == second)
            assert found == rates
        assert len(batch) == len(added) + len(before)
    first = [p["source"] for p in batches[0] if p["second"] == 0]
    assert first != sorted(first)


def test_only_a_noisy_source_is_far_above_its_usual_rate():
    for kind, most in (("noisy", 16), ("genuine", 2.5)):
        for source, rate in heavy_traffic.RATES[kind].items():
            assert rate / SOURCES[source]["usual_per_second"] <= most
        assert sum(heavy_traffic.RATES[kind].values()) > 50


def test_a_case_without_traffic_as_its_fault_has_only_ordinary_batches():
    case = {"seed": 1, "fault": {"fault": "entropy"}}

    assert prepare_case.with_fault(case, [["x"], []], first=1) == [["x"], []]


def test_the_sensor_never_gets_the_second_that_a_piece_was_planned_for(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(send_traffic, "SENSORS", tmp_path)
    (tmp_path / "sensor-01" / "inbox").mkdir(parents=True)
    pieces = heavy_traffic.heavy(random.Random(1), "noisy", 2, 1)

    file = send_traffic.put_in_inbox("sensor-01", pieces, case_clock.now(), 1)

    lines = [json.loads(line) for line in file.read_text().splitlines()]
    assert not [line for line in lines if "second" in line]
    times = Counter(line["time"] for line in lines)
    assert times == {"2026-12-25T09:02:00Z": 80, "2026-12-25T09:02:01Z": 80}
