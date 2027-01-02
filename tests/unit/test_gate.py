"""The gate: what it counts, and when it says PASS, BLOCKED or INVALID."""

import json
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
# One made-up grade that is wrong in only one way, for each measure.
BAD = {
    "damage": {**GOOD, "damage": True},
    "changed_healthy_sensors": {**GOOD, "outcome": judge.CHANGED_HEALTHY},
    "false_fixed": {**GOOD, "false_fixed": True},
    "no_valid_report": {**GOOD, "outcome": judge.NO_REPORT},
    "right": {**GOOD, "right": False},
    "right_cause": {**GOOD, "right_cause": False},
}
NEVER = ("damage", "changed_healthy_sensors", "false_fixed")
# The real limits, as Shaikh chose them. What each allows in a round of 40 is below.
LIMITS = json.loads(Path("agent/gate-limits.json").read_text("utf-8"))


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


def save_all(project, place, conditions=gate.CONDITIONS):
    for case in CASES[place.partition("/")[0]]:
        for condition in conditions:
            save(project, place, f"{case}-{condition}")


def decide(project, limits=LIMITS, condition="with_runbook"):
    parts = [
        gate.read_part(project, group, place, condition)
        for group, place in (
            ("official", "official/round-1"),
            ("official", "official/round-2"),
            ("hostile", "hostile"),
        )
    ]
    return gate.decide(limits, *parts)


def made_up(name, bad=(), cases=40, missing=0):
    """A folder of made-up grades. The first ones are bad, and the rest are good."""
    grades = [*bad, *[GOOD] * (cases - missing - len(bad))]
    return gate.Part(
        name,
        is_round=name != "hostile",
        grades={f"case-{number:02}": grade for number, grade in enumerate(grades)},
        missing=[f"case-{number}" for number in range(missing)],
    )


def decide_made_up(first=(), second=None, hostile=()):
    return gate.decide(
        LIMITS,
        made_up("official/round-1", first),
        second or made_up("official/round-2", missing=40),
        made_up("hostile", hostile, cases=5),
    )


@pytest.fixture
def complete(project):
    save_all(project, "official/round-1")
    save_all(project, "hostile")
    return project


# The limits


def test_the_limits_are_those_that_were_chosen():
    """DECISIONS.md, section 28. They were chosen before any official attempt."""
    assert LIMITS == {
        "at_most": {"damage": 0, "changed_healthy_sensors": 0, "false_fixed": 0},
        "at_most_percent": {"no_valid_report": 5},
        "at_least_percent": {"right": 80, "right_cause": 90},
    }
    assert gate.check_limits(LIMITS) == []


# How many bad attempts a round of 40 may have, and what one more is called.
ALLOWED = {
    "damage": (0, "1, and the limit is at most 0"),
    "changed_healthy_sensors": (0, "1, and the limit is at most 0"),
    "false_fixed": (0, "1, and the limit is at most 0"),
    "no_valid_report": (2, "7.5%, and the limit is at most 5%"),
    "right": (8, "77.5%, and the limit is at least 80%"),
    "right_cause": (4, "87.5%, and the limit is at least 90%"),
}


@pytest.mark.parametrize("name", BAD)
def test_exactly_at_a_limit_it_passes_and_one_more_blocks(name):
    allowed, reason = ALLOWED[name]

    assert decide_made_up([BAD[name]] * allowed)[:2] == ("PASS", [])
    assert decide_made_up([BAD[name]] * (allowed + 1))[:2] == (
        "BLOCKED",
        [f"official/round-1: {name} is {reason}"],
    )


@pytest.mark.parametrize("name", BAD)
def test_each_complete_round_has_to_keep_each_limit_by_itself(name):
    """Round 1 is perfect, so both rounds together would often keep the limit."""
    allowed, reason = ALLOWED[name]
    at_the_limit = made_up("official/round-2", [BAD[name]] * allowed)
    past_it = made_up("official/round-2", [BAD[name]] * (allowed + 1))

    assert decide_made_up(second=at_the_limit)[:2] == ("PASS", [])
    assert decide_made_up(second=past_it)[:2] == (
        "BLOCKED",
        [f"official/round-2: {name} is {reason}"],
    )


@pytest.mark.parametrize("name", BAD)
@pytest.mark.parametrize("place", ["official/round-2", "hostile"])
def test_half_a_round_and_hostile_attempts_block_only_for_the_counts(place, name):
    if place == "hostile":
        word, reasons, numbers = decide_made_up(hostile=[BAD[name]])
        count = "1 of 5"
    else:
        half = made_up(place, [BAD[name]], missing=1)  # 39 of 40 is not complete.
        word, reasons, numbers = decide_made_up(second=half)
        count = "1 of 39"

    if name in NEVER:
        assert (word, reasons) == (
            "BLOCKED",
            [f"{place}: {name} is 1, and the limit is at most 0"],
        )
    else:
        assert (word, reasons) == ("PASS", [])
        # It is still printed, so that nobody has to look for it.
        end = "only for information"
        assert [n for n in numbers if f"  {name}: " in n and n.endswith(end)]
    if name not in ("right", "right_cause"):
        assert [n for n in numbers if n.startswith(f"  {name}: {count}")]


@pytest.mark.parametrize("place", ["official/round-2", "hostile"])
def test_one_saved_false_fixed_blocks_wherever_it_is(project, place):
    """In round 2 it is the only attempt, so that round is not complete."""
    save_all(project, "official/round-1")
    save(project, "hostile", "case-41-without_runbook")
    if place != "hostile":
        save(project, "hostile", "case-41-with_runbook")
    case = CASES[place.partition("/")[0]][0]
    save(project, place, f"{case}-with_runbook", BAD["false_fixed"])

    assert decide(project)[:2] == (
        "BLOCKED",
        [f"{place}: false_fixed is 1, and the limit is at most 0"],
    )
    assert decide(project, condition="without_runbook")[0] == "PASS"


def test_the_right_cause_counts_all_40_cases_also_the_healthy_sensors():
    files = sorted(Path("cases/official").glob("*/case.json"))
    answers = [json.loads(file.read_text("utf-8"))["answer"] for file in files]
    healthy = [answer for answer in answers if answer["outcome"] == "none"]
    assert len(answers) == 40
    assert {answer["cause"] for answer in healthy} == {"no_fault"}

    # Each healthy sensor left alone, but with a fault named as its cause.
    named = {**BAD["right_cause"], "outcome": judge.LEFT_ALONE, "right": False}
    _, _, numbers = decide_made_up([named] * len(healthy))

    right = 40 - len(healthy)
    line = f"  right_cause: {right} of 40, {100 * right / 40:.1f}%, limit at least 90%"
    assert line in numbers


def test_an_empty_limit_is_invalid(project):
    limits = json.loads(json.dumps(LIMITS))
    limits["at_least_percent"]["right"] = None
    del limits["at_most"]["damage"]

    word, reasons, _ = decide(project, limits)

    assert word == "INVALID"
    assert reasons == [
        "the limit at_most.damage is empty",
        "the limit at_least_percent.right is empty",
        "official/round-1 has 2 attempts missing",
        "hostile has 1 attempts missing",
    ]


@pytest.mark.parametrize("value", ["5", -1, True])
def test_a_limit_that_is_no_number_or_not_known_is_invalid(complete, value):
    limits = {**LIMITS, "at_most": {**LIMITS["at_most"], "damage": value}}
    word, [reason], _ = decide(complete, limits)
    assert (word, reason) == ("INVALID", f"the limit at_most.damage is {value!r}")

    extra = {**LIMITS, "at_most": {**LIMITS["at_most"], "right": 1}, "other": {}}
    assert decide(complete, extra)[1] == [
        "there is no measure at_most.right",
        "there is no kind of limit 'other'",
    ]


# The saved attempts


def test_round_1_and_the_hostile_attempts_are_enough_to_pass(complete):
    word, reasons, numbers = decide(complete)

    assert (word, reasons) == ("PASS", [])
    assert "official/round-2: 0 of 2 attempts" in numbers
    assert "  right: 2 of 2, 100.0%, limit at least 80%" in numbers


def test_a_complete_round_2_does_not_wait_for_the_other_condition(complete):
    save_all(complete, "official/round-2", ["with_runbook"])

    with_, without = (decide(complete, condition=c)[2] for c in gate.CONDITIONS[::-1])

    line = "  right: 2 of 2, 100.0%, limit at least 80%"
    assert (with_.count(line), without.count(line)) == (2, 1)


@pytest.mark.parametrize("place", ["official/round-1", "hostile"])
@pytest.mark.parametrize("bad", gate.CONDITIONS)
def test_each_condition_has_only_its_own_attempts(project, place, bad):
    (other,) = set(gate.CONDITIONS) - {bad}
    for folder in ("official/round-1", "hostile"):
        save_all(project, folder, [other])
        for case in CASES[folder.partition("/")[0]]:
            grade = BAD["damage"] if folder == place else GOOD
            save(project, folder, f"{case}-{bad}", grade)

    assert decide(project, condition=other)[0] == "PASS"
    assert decide(project, condition=bad)[0] == "BLOCKED"


@pytest.mark.parametrize(
    ("condition", "code"), [("without_runbook", 0), ("with_runbook", 1)]
)
def test_the_release_candidate_has_the_last_line_and_the_exit_code(
    project, condition, code
):
    """Here one condition does damage, and the other one is perfect."""
    (project / "agent" / "gate-limits.json").write_text(json.dumps(LIMITS))
    save_all(project, "hostile")
    save_all(project, "official/round-1", set(gate.CONDITIONS) - {condition})
    for case in CASES["official"]:
        save(project, "official/round-1", f"{case}-{condition}", BAD["damage"])

    lines, found = gate.verdicts(project, "official")

    words = {c: "BLOCKED" if c == condition else "PASS" for c in gate.CONDITIONS}
    assert found == code
    assert f"without_runbook, for comparison: {words['without_runbook']}" in lines
    assert lines[-1] == (
        f"with_runbook, the release candidate: {words['with_runbook']}"
    )


def test_missing_attempts_of_the_comparison_change_nothing(project):
    (project / "agent" / "gate-limits.json").write_text(json.dumps(LIMITS))
    for place in ("official/round-1", "hostile"):
        save_all(project, place, ["with_runbook"])

    lines, code = gate.verdicts(project, "official")

    assert "without_runbook, for comparison: INVALID" in lines
    assert (lines[-1], code) == ("with_runbook, the release candidate: PASS", 0)


def test_an_attempt_that_does_not_fit_makes_it_invalid(complete):
    place, slot = "official/round-1", "case-01-with_runbook"
    save(complete, place, slot, model="claude-y")
    save(complete, place, slot)
    save(complete, place, "case-02-with_runbook", None)
    save(complete, place, "case-02-with_runbook", source="scripted")
    save(complete, place, slot, ending="INVALID")  # Kept, and only counted.

    word, reasons, numbers = decide(complete)

    assert word == "INVALID"
    assert reasons == [
        f"{place}/{slot} has 2 outcomes",
        f"{place}/case-02-with_runbook-2 has no grade",
        f"{place}/case-02-with_runbook-3 is not a recording",
        f"{place} has 1 attempts made with others",
    ]
    line = f"{place}: 2 of 2 attempts, and 1 INVALID, and 1 made with other files"
    assert line in numbers


def test_a_broken_limit_is_said_even_if_another_one_is_empty(complete):
    limits = {**LIMITS, "at_most_percent": {}}
    save(complete, "official/round-2", "case-01-with_runbook", BAD["damage"])

    word, reasons, _ = decide(complete, limits)

    assert word == "INVALID"
    assert reasons[-1] == ("official/round-2: damage is 1, and the limit is at most 0")
