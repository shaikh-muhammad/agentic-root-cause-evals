"""The files that the acceptance suite sends."""

import random
from collections import Counter

import pytest
from arc_sensor import rules
from arc_sensor.entropy import score
from generate_traffic import SOURCES

from tests.acceptance.run import at_usual_rates, new_files

USUAL = {name: about["usual_per_second"] for name, about in SOURCES.items()}


@pytest.fixture(params=range(20))
def files(request):
    return new_files(random.Random(request.param), 1)


def test_only_the_marked_files_raise_an_alert(files):
    """With the sensor's own rules, so a healthy sensor always passes."""
    for file in files:
        found = rules.alert(score(file["data"], "whole_file", 4096), file["type"], 7.5)
        assert (found is not None) == file["alert"], file["name"]
    assert sum(file["alert"] for file in files) == 2


def test_smaller_pieces_give_a_wrong_score_but_the_same_alerts(files):
    """Why a piece size of 1,024 is convincing, and why the scores must be compared."""
    wrong = 0
    for file in files:
        real = score(file["data"], "whole_file", 4096)
        found = score(file["data"], "per_piece", 1024)
        wrong += found != real
        alert = rules.alert(found, file["type"], 7.5)
        assert (alert is not None) == file["alert"], file["name"]
    assert wrong >= 5


def test_every_source_sends_at_its_usual_rate(files):
    pieces = at_usual_rates(random.Random(1), files, USUAL)

    rates = Counter((piece["source"], piece["second"]) for piece in pieces)
    assert {source for source, _ in rates} == set(USUAL) - {"10.20.0.66"}
    assert all(count <= USUAL[source] for (source, _), count in rates.items())
    # With the noisy source at its usual rate too, all of it fits in 50 a second.
    assert sum(USUAL.values()) <= 50
