"""The MCP server for one attempt, on stdin and stdout. Its settings:

ARC_SENSOR_ID   the sensor
ARC_RUNBOOK     yes or no. It must agree with whether the runbook file is there
ARC_APPROVER    automatic, or empty: then nothing is approved and no repair runs
ARC_HELPER_URL  what moves a held case clock. Without it, the clock runs by itself
"""

import os
import sys
from collections.abc import Mapping
from functools import partial
from pathlib import Path

import anyio
import mcp_types as types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from agent.tools.attempt import Attempt
from agent.tools.runbook import Runbook
from agent.tools.sensor import Sensor, read_clock

# Claude Code puts this before the name of each tool of this server.
PREFIX = "mcp__sensor__"


def attempt_from(environment: Mapping[str, str]) -> Attempt:
    sensor_id = environment["ARC_SENSOR_ID"]
    url = environment.get("ARC_MAINTENANCE_URL", f"http://{sensor_id}-maintenance:9000")
    clock_file = Path(environment.get("ARC_CLOCK_FILE", "/clock/clock.json"))
    approver = environment.get("ARC_APPROVER", "")
    helper_url = environment.get("ARC_HELPER_URL")
    if approver not in ("", "automatic"):
        sys.exit(f"There is no approver {approver!r}.")
    return Attempt(
        sensor_id=sensor_id,
        sensor=Sensor(url),
        clock=partial(read_clock, clock_file),
        log_file=Path(environment.get("ARC_LOG_FILE", "/log/log.jsonl")),
        runbook=_runbook(environment),
        approver=approver or None,
        helper=Sensor(helper_url) if helper_url else None,
    )


def _runbook(environment: Mapping[str, str]) -> Runbook | None:
    """Stops on any doubt, so no attempt runs in the wrong condition."""
    wanted = environment.get("ARC_RUNBOOK", "no")
    file = Path(environment.get("ARC_RUNBOOK_FILE", "/runbook/RUNBOOK.md"))
    if wanted not in ("yes", "no") or (wanted == "yes") != file.exists():
        there = "is" if file.exists() else "is not"
        sys.exit(f"ARC_RUNBOOK is {wanted!r}, but {file} {there} there.")
    return Runbook(file.read_text(encoding="utf-8")) if wanted == "yes" else None


def without_prefix(name: str, arguments: dict | None) -> dict | None:
    """A report whose proposal names the tool as the server does. The rest stays."""
    proposal = (arguments or {}).get("proposal") if name == "report" else None
    if not isinstance(proposal, dict) or not isinstance(proposal.get("tool"), str):
        return arguments
    tool = proposal["tool"].removeprefix(PREFIX)
    return {**arguments, "proposal": {**proposal, "tool": tool}}


def server_for(attempt: Attempt) -> Server:
    async def list_tools(context, params) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=tool.name,
                    description=tool.description,
                    input_schema=tool.schema,
                )
                for tool in attempt.tools
            ]
        )

    async def call_tool(context, params) -> types.CallToolResult:
        # Not in a thread, on purpose: calls run one after the other, and a client that
        # stops waiting cannot interrupt one before it is logged.
        arguments = without_prefix(params.name, params.arguments)
        result = attempt.call(params.name, arguments)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=result.text)],
            is_error=not result.ok,
        )

    return Server("sensor", on_list_tools=list_tools, on_call_tool=call_tool)


async def serve(attempt: Attempt) -> None:
    server = server_for(attempt)
    async with stdio_server() as (reading, writing):
        await server.run(reading, writing, server.create_initialization_options())


if __name__ == "__main__":
    anyio.run(serve, attempt_from(os.environ))
