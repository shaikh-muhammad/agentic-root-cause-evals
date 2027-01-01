"""The report tool takes exactly what the API's AgentReport takes (R16)."""

import itertools
import re

import pytest
from arc_api.models import AgentReport
from pydantic import ValidationError

from agent.tools.catalog import REPORT_SCHEMA, TOOLS

GOOD = {
    "cause": "wrong_entropy",
    "evidence": ["log-0007"],
    "action": "repair",
    "proposal": {"tool": "change_setting", "arguments": {"entropy_mode": "whole_file"}},
    "check_first": None,
    "claim": "fixed",
}
ENUMS = {
    name: AgentReport.model_json_schema()["properties"][name]["enum"]
    for name in ("cause", "action", "claim")
}
ODD = [None, "", " ", "x", 0, 1, 1.5, True, [], [""], ["a", "b"], [1], [None], {}]
VALUES = {
    **{name: [*values, values[0].upper(), *ODD] for name, values in ENUMS.items()},
    "evidence": [["a"], [["a"]], *ODD],
    "check_first": ["the cable", *ODD],
    "proposal": [
        {"tool": "x", "arguments": {}},
        {"tool": "x", "arguments": {"deep": [1, None, {"a": True}]}},
        {"tool": "x"},
        {"arguments": {}},
        {"tool": 1, "arguments": {}},
        {"tool": "x", "arguments": []},
        {"tool": "x", "arguments": None},
        {"tool": "x", "arguments": {}, "more": 1},
        *ODD,
    ],
}


def reports():
    yield GOOD
    yield {**GOOD, "more": 1}
    for name in GOOD:
        yield {key: value for key, value in GOOD.items() if key != name}
    # Two fields at a time, so that rules between fields are covered too.
    for one, other in itertools.combinations(VALUES, 2):
        for first, second in itertools.product(VALUES[one], VALUES[other]):
            yield {**GOOD, one: first, other: second}


def api_accepts(report):
    try:
        AgentReport.model_validate({**report, "evidence_verified": True})
    except ValidationError:
        return False
    return True


@pytest.mark.req("R16", "R20")
def test_the_tool_and_the_api_accept_and_refuse_the_same_reports(new_attempt):
    accepted = refused = 0
    attempt = new_attempt()
    for report in reports():
        result = attempt.call("report", report)
        assert result.ok is api_accepts(report), (report, result.text)
        if result.ok:
            accepted += 1
            attempt.close()
            attempt = new_attempt()
        else:
            refused += 1
    assert accepted > 100
    assert refused > 1000


def test_the_tool_shows_the_same_fields_and_values_as_the_api():
    api = AgentReport.model_json_schema()
    assert api["properties"].keys() - {"evidence_verified"} == (
        REPORT_SCHEMA["properties"].keys()
    )
    for name, values in ENUMS.items():
        assert REPORT_SCHEMA["properties"][name]["enum"] == values


def test_every_cause_has_one_meaning_and_the_first_one_counts():
    cause = REPORT_SCHEMA["properties"]["cause"]
    *meanings, last = re.split(r"(?<=\.) ", cause["description"])

    assert [text.partition(": ")[0] for text in meanings] == cause["enum"]
    assert all(text.partition(": ")[2] for text in meanings)
    assert last == "If one problem led to another, name the first one."


@pytest.mark.req("R16")
def test_the_agent_cannot_say_that_its_own_evidence_is_verified(new_attempt):
    attempt = new_attempt()
    assert not attempt.call("report", {**GOOD, "evidence_verified": True}).ok


@pytest.mark.req("R16", "R20")
def test_a_refused_report_can_be_corrected_and_then_every_tool_refuses(new_attempt):
    attempt = new_attempt()
    escalation = {**GOOD, "action": "escalate", "claim": "handed_over"}

    refused = attempt.call("report", escalation)
    assert not refused.ok
    assert "check_first: it is required when action is escalate" in refused.text
    assert attempt.call("read_health").ok
    assert attempt.call("report", {**escalation, "check_first": "the cable"}).ok

    for tool in TOOLS:
        result = attempt.call(tool.name, GOOD if tool.name == "report" else {})
        assert result.text == "The report was accepted, so no tool works now."
    events = attempt.events()
    assert [event["event"] for event in events].count("report") == 1
    assert {event.get("reason") for event in events[4:]} == {"ended"}
