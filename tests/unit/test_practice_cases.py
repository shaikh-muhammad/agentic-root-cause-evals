"""The format of a case, and what is made from its seed."""

import json
import re
from pathlib import Path

import plant_fault
import prepare_case
import pytest
from arc_api.models import NewCase
from arc_sensor.store import SETTINGS
from generate_traffic import SOURCES

from agent.tools.catalog import LIMITS, REPORT_SCHEMA, TOOLS

CASES = sorted(Path("cases").glob("*/*/case.json"))


@pytest.fixture(params=CASES, ids=lambda file: file.parent.name)
def case(request):
    return json.loads(request.param.read_text(encoding="utf-8"))


def test_there_is_a_practice_case():
    assert "practice-01" in [file.parent.name for file in CASES]


def test_a_case_has_exactly_these_parts(case):
    assert case.keys() == {"seed", "text", "fault", "answer"}
    assert case["fault"]["fault"] in plant_fault.FAULTS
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
    secret |= {*plant_fault.FAULTS, "whole_file", "per_piece", "score", "setting"}
    secret |= {"fault", "practice", "case", "test", "attempt", "experiment", "planted"}

    for word in secret:
        assert not re.search(rf"\b{word}", case["text"], re.IGNORECASE), word
    # The console takes the same text.
    NewCase(sensor_id="sensor-01", description=case["text"])


def test_every_allowed_call_has_a_batch_of_small_files_from_known_sources(case):
    batches = prepare_case.arrivals(case["seed"])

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


def test_the_same_seed_gives_the_same_bytes_and_another_does_not(case, tmp_path):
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
    # Only the fault's options leave the case. The text and the answer stay in it.
    assert first["fault.txt"].decode().split() == [
        f"--{name}" if n == 0 else str(value)
        for name, value in {**case["fault"], "seed": case["seed"]}.items()
        for n in (0, 1)
    ]
