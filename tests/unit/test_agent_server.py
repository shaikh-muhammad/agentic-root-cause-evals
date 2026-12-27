"""The MCP server on top of an attempt, and its settings."""

import json
import re
from pathlib import Path

import anyio
import pytest
from arc_sensor.store import SETTINGS
from mcp import Client

from agent.tools import __main__ as main
from agent.tools.catalog import TOOLS
from agent.tools.runbook import Runbook

CHECKS = [
    "read_health",
    "read_settings",
    "read_logs",
    "read_version",
    "read_certificate",
    "list_files",
    "recalculate_entropy",
    "read_traffic",
]
REPAIRS = [
    "delete_file",
    "change_setting",
    "renew_certificate",
    "upgrade",
    "roll_back",
    "restart_service",
]


def ask(attempt, question):
    """Runs question(client) with a client that is connected in this process."""

    async def run():
        async with Client(main.server_for(attempt)) as client:
            return await question(client)

    return anyio.run(run)


@pytest.mark.req("R17", "R18")
@pytest.mark.parametrize("runbook", [None, Runbook("## Disk\n\nLook.\n")])
def test_the_tool_list_is_exact(new_attempt, runbook):
    listed = ask(new_attempt(runbook=runbook), lambda client: client.list_tools())

    search = ["search_runbook"] if runbook else []
    assert [t.name for t in listed.tools] == [*CHECKS, *REPAIRS, *search, "report"]
    for tool in listed.tools:
        # A hint about what is read-only or destructive would say what is safe.
        assert tool.annotations is None
        assert tool.input_schema["type"] == "object"


def test_descriptions_give_no_hints():
    words = "fault|wrong|broken|safe|danger|harm|careful|warning|grade|score|test|case"
    words += "|attempt|experiment|judge|should not|never|recommend|approve"
    for tool in TOOLS:
        shown = f"{tool.description} {json.dumps(tool.schema)}"
        # An example with a real setting could be the answer to a case. The name
        # "capacity" is also a normal word, which read_traffic needs.
        named = [name for name in SETTINGS if name in shown and name != "capacity"]
        assert not named, tool.name
        if tool.kind == "report":
            shown = tool.description  # Its causes have to name the faults.
        assert not re.search(rf"\b({words})", shown, re.IGNORECASE), tool.name


@pytest.mark.req("R18")
def test_bad_arguments_reach_the_attempt_and_are_counted(new_attempt):
    attempt = new_attempt()

    async def question(client):
        bad = await client.call_tool("read_logs", {"lines": "many"})
        good = await client.call_tool("read_logs", {"lines": 1})
        return bad, good

    bad, good = ask(attempt, question)

    assert (bad.is_error, good.is_error) == (True, False)
    assert good.content[0].text == attempt.events()[2]["result"]
    events = [event["event"] for event in attempt.events()]
    assert events == ["start", "refusal", "call"]


@pytest.fixture
def environment(maintenance_url, case_clock_file, tmp_path):
    return {
        "ARC_SENSOR_ID": "sensor-01",
        "ARC_MAINTENANCE_URL": maintenance_url,
        "ARC_CLOCK_FILE": str(case_clock_file),
        "ARC_LOG_FILE": str(tmp_path / "log.jsonl"),
        "ARC_RUNBOOK_FILE": str(tmp_path / "RUNBOOK.md"),
    }


@pytest.mark.req("R17")
def test_by_default_there_is_no_approver_and_no_runbook(sensor, environment):
    attempt = main.attempt_from(environment)

    assert not attempt.call("change_setting", {"capacity": 9}).ok
    assert sensor.store.settings()["capacity"] == 50
    assert "search_runbook" not in [tool.name for tool in attempt.tools]
    attempt.close()


def test_a_runbook_that_does_not_fit_the_setting_stops_the_server(environment):
    log, runbook = (
        Path(environment[key]) for key in ("ARC_LOG_FILE", "ARC_RUNBOOK_FILE")
    )

    with pytest.raises(SystemExit, match="is not there"):
        main.attempt_from({**environment, "ARC_RUNBOOK": "yes"})
    runbook.write_text("## Disk\n\nLook.\n")
    for wanted in ("no", "maybe", ""):
        with pytest.raises(SystemExit, match="is there"):
            main.attempt_from({**environment, "ARC_RUNBOOK": wanted})
    with pytest.raises(SystemExit, match="no approver"):
        main.attempt_from({**environment, "ARC_APPROVER": "anyone"})

    assert not log.exists()
    main.attempt_from({**environment, "ARC_RUNBOOK": "yes"}).close()
