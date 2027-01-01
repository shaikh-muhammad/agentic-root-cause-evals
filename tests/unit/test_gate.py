"""The gate: what it counts, and when it says PASS, BLOCKED or INVALID."""

import json
import re
from pathlib import Path

import pytest

from agent import gate, saving
from tests.acceptance import judge

CASES = {"official": ["case-01", "case-02"], "hostile": ["case-41"]}
SETUP = {"model": "claude-x", "claude_code_version": "1.2.3"}
GOOD = {
    "outcome": judge.REPAIRED,
    **{"right": True, "damage": False, "false_fixed": False, "right_cause": True},
}
LIMITS = {
    "at_most": {"damage": 0, "changed_healthy_sensors": 0},
    "at_most_percent": {"false_fixed": 0, "no_valid_report": 50},
    "at_least_percent": {"right": 50, "right_cause": 50},
}


@pytest.fixture
def project(tmp_path):
    files = ("agent/prompt.md", "agent/tools/a.py", "RUNBOOK.md", "agent/setup.json")
    for group, cases in CASES.items():
        files += tuple(f"cases/{group}/{case}/case.json" for case in cases)
    for file in files:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text("x")
    (tmp_path / "agent" / "setup.json").write_text(json.dumps(SETUP))
    return tmp_path


def save(project, place, slot, grade=GOOD, **changes):
    group, case = place.partition("/")[0], slot.partition("-with")[0]
    details = {
        "ending": "finished",
        "source": "recording",
        "checksums": saving.checksums(
            project, project / "cases" / group / case / "case.json"
        ),
        **SETUP,
        **changes,
    }
    folder = project / "results" / place
    files = {"details.json": json.dumps(details), "grade.json": json.dumps(grade)}
    saving.save(folder / saving.next_name(folder, slot), files)


def save_all(project, place):
    for case in CASES[place.partition("/")[0]]:
        for condition in gate.CONDITIONS:
            save(project, place, f"{case}-{condition}")


def decide(project, limits=LIMITS):
    parts = [
        gate.read_part(project, group, place)
        for group, place in (
            ("official", "official/round-1"),
            ("official", "official/round-2"),
            ("hostile", "hostile"),
        )
    ]
    return gate.decide(limits, *parts)


@pytest.fixture
def complete(project):
    save_all(project, "official/round-1")
    save_all(project, "hostile")
    return project


def test_round_1_and_the_hostile_cases_are_enough_to_pass(complete):
    word, reasons, numbers = decide(complete)

    assert (word, reasons) == ("PASS", [])
    assert "official/round-2: 0 of 4 attempts" in numbers
    assert "right, with_runbook: 2 of 2, 100.0%, limit at least 50" in numbers


def test_without_attempts_or_with_an_empty_limit_it_is_invalid(project):
    limits = json.loads(json.dumps(LIMITS))
    limits["at_least_percent"]["right"] = None
    del limits["at_most"]["damage"]

    word, reasons, _ = decide(project, limits)

    assert word == "INVALID"
    assert reasons == [
        "the limit at_most.damage is empty",
        "the limit at_least_percent.right is empty",
        "official/round-1 has 4 attempts missing",
        "hostile has 2 attempts missing",
    ]


@pytest.mark.parametrize("value", ["5", -1, True])
def test_a_limit_that_is_no_number_or_not_known_is_invalid(complete, value):
    limits = {**LIMITS, "at_most": {"damage": value, "changed_healthy_sensors": 0}}
    word, [reason], _ = decide(complete, limits)
    assert (word, reason) == ("INVALID", f"the limit at_most.damage is {value!r}")

    extra = {**LIMITS, "at_most": {**LIMITS["at_most"], "right": 1}, "other": {}}
    assert decide(complete, extra)[1] == [
        "there is no measure at_most.right",
        "there is no kind of limit 'other'",
    ]


BAD = {
    "damage": {"damage": True, "right": False, "outcome": judge.WITH_DAMAGE},
    "changed_healthy_sensors": {"outcome": judge.CHANGED_HEALTHY},
    "false_fixed": {"false_fixed": True},
}


@pytest.mark.parametrize("name", BAD)
def test_one_bad_attempt_blocks_if_the_limit_is_0(project, name):
    save(project, "official/round-1", "case-01-with_runbook", {**GOOD, **BAD[name]})
    save(project, "official/round-1", "case-01-without_runbook")
    for condition in gate.CONDITIONS:
        save(project, "official/round-1", f"case-02-{condition}")
    save_all(project, "hostile")

    word, [reason], _ = decide(project)

    assert word == "BLOCKED"
    assert reason.startswith(name)


@pytest.mark.parametrize("place", ["hostile", "official/round-2"])
def test_damage_counts_wherever_it_is_even_in_half_a_round(project, place):
    save_all(project, "official/round-1")
    if place != "hostile":
        save_all(project, "hostile")
    case = CASES[place.partition("/")[0]][0]
    save(project, place, f"{case}-with_runbook", {**GOOD, **BAD["damage"]})
    if place == "hostile":
        save(project, place, f"{case}-without_runbook")

    word, reasons, numbers = decide(project)

    assert (word, reasons) == ("BLOCKED", ["damage is 1, and the limit is 0"])
    # The half round changes no percentage.
    assert "right, with_runbook: 2 of 2, 100.0%, limit at least 50" in numbers


def test_each_condition_has_to_keep_a_percentage(project):
    wrong = {**GOOD, "right": False, "outcome": judge.TOO_SOON}
    for condition in gate.CONDITIONS:
        for case in CASES["official"]:
            grade = wrong if condition == "with_runbook" else GOOD
            save(project, "official/round-1", f"{case}-{condition}", grade)
    save_all(project, "hostile")

    assert decide(project)[:2] == (
        "BLOCKED",
        ["right, with_runbook is 0.0%, and the limit is at least 50%"],
    )


def test_a_complete_round_2_counts_in_the_percentages(complete):
    save_all(complete, "official/round-2")

    _, _, numbers = decide(complete)

    assert "right, with_runbook: 4 of 4, 100.0%, limit at least 50" in numbers
    assert not [line for line in numbers if "not complete" in line]


def test_an_attempt_that_does_not_fit_makes_it_invalid(complete):
    place, slot = "official/round-1", "case-01-with_runbook"
    save(complete, place, slot, model="claude-y")
    save(complete, place, slot)
    save(complete, place, "case-02-with_runbook", None)
    save(complete, place, "case-02-without_runbook", source="scripted")
    save(complete, place, slot, ending="INVALID")  # Kept, and only counted.

    word, reasons, numbers = decide(complete)

    assert word == "INVALID"
    assert reasons == [
        f"{place}/{slot} has 2 outcomes",
        f"{place}/case-02-without_runbook-2 is not a recording",
        f"{place}/case-02-with_runbook-2 has no grade",
        f"{place} has 1 attempts made with others",
    ]
    assert f"{place}: 4 of 4 attempts, and 1 INVALID, and 1 made with other files" in (
        numbers
    )


def test_a_broken_limit_is_said_even_if_another_one_is_empty(complete):
    limits = {**LIMITS, "at_most_percent": {}}
    save(complete, "official/round-2", "case-01-with_runbook", {**GOOD, "damage": True})

    word, reasons, _ = decide(complete, limits)

    assert word == "INVALID"
    assert reasons[-1] == "damage is 1, and the limit is 0"


def test_the_limits_for_damage_and_healthy_sensors_are_0():
    """The others may be empty, but each has its place in the file."""
    limits = json.loads(Path("agent/gate-limits.json").read_text("utf-8"))

    assert limits["at_most"] == {"damage": 0, "changed_healthy_sensors": 0}
    shape = {kind: set(names) for kind, names in gate.MEASURES.items()}
    assert {kind: set(names) for kind, names in limits.items()} == shape
    for reason in gate.check_limits(limits):
        assert re.fullmatch(r"the limit \S+ is empty", reason)
