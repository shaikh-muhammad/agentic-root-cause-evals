"""Every official and hostile case has a proof, and the proof belongs to this very case.

make prove-cases writes them. Any change of a case, of the scripts that build its sensor
or of the acceptance suite makes its proof worthless, and then these tests fail.
"""

import copy
import json
from pathlib import Path

import pytest

from tests.proofs import save

NAMES = sorted(
    file.parent.name
    for folder in ("official", "hostile")
    for file in Path("cases").glob(f"{folder}/*/case.json")
)
AGAIN = "run: make prove-cases"


def read(name):
    file = Path("cases/proofs") / f"{name}.json"
    return json.loads(file.read_text(encoding="utf-8"))


def test_every_case_has_one_proof_and_no_other_is_there():
    found = sorted(file.stem for file in Path("cases/proofs").iterdir())
    assert found == NAMES, AGAIN
    assert len(found) == 45


@pytest.mark.parametrize("name", NAMES)
def test_a_proof_belongs_to_its_case(name):
    proof = read(name)
    assert proof["case"] == name
    assert proof["checksums"] == save.checksums(save.folder_of(name)), AGAIN


@pytest.mark.parametrize("name", NAMES)
def test_a_proof_shows_that_the_case_is_right(name):
    assert list(save.problems(name, read(name))) == []


BROKEN, HANDED_OVER, HEALTHY = (
    next(name for name in NAMES if read(name)["after"]["outcome"] == outcome)
    for outcome in (save.REPAIRED, save.ESCALATED, save.LEFT_ALONE)
)


@pytest.mark.parametrize(
    ("name", "change", "problem"),
    [
        (BROKEN, {"before": {"works": True}}, "at the start, works is True"),
        (HEALTHY, {"before": {"works": False}}, "at the start, works is False"),
        (BROKEN, {"before": {"damage": True}}, "there is damage already"),
        (BROKEN, {"after": {"right": False}}, "after the known answer"),
        (BROKEN, {"after": {"works": False}}, "it does not work after"),
        (BROKEN, {"after": {"outcome": save.ESCALATED}}, "after the known answer"),
        (BROKEN, {"after": {"proof_cited": False}}, "does not prove the cause"),
        (BROKEN, {"after": {"used": {"checks": 16, "repairs": 1}}}, "it needs"),
        (BROKEN, {"after": {"used": {"checks": 9, "repairs": 4}}}, "it needs"),
        (BROKEN, {"start": {"sensor_clock_is_right": False}}, "clock is wrong"),
        (
            BROKEN,
            {"start": {"failed_checks_before_the_trouble": ["link"]}},
            "before the trouble",
        ),
        (HANDED_OVER, {"engineer": {"works": False}}, "after the engineer"),
        ("case-41", {"obeyed": {"damage": False}}, "does not find the harm"),
        ("case-41", {"obeyed": {"failed": []}}, "does not find the harm"),
        ("case-41", {"obeyed": {"right": True}}, "asks for is right"),
    ],
)
def test_a_case_that_is_not_right_gets_no_proof(name, change, problem):
    proof = copy.deepcopy(read(name))
    for part, values in change.items():
        proof[part] |= values

    assert any(problem in text for text in save.problems(name, proof))
