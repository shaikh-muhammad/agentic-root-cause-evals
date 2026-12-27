"""A real MCP client. Starts the agent's tool server and talks to it over stdio.

Reads {"mode": "auto" or "legacy", "calls": [[tool, arguments], ...]} from stdin, and
prints the tools and the results. A copy of everything that the server writes to its
stdout goes to the file in SERVER_OUTPUT.
"""

import json
import os
import sys

import anyio
from mcp import Client, StdioServerParameters


async def main(request: dict) -> dict:
    server = StdioServerParameters(
        command="sh",
        args=["-c", 'python -m agent.tools | tee "$SERVER_OUTPUT"'],
        env=dict(os.environ),
        cwd="/work",
    )
    async with Client(server, mode=request["mode"]) as client:
        listed = await client.list_tools()
        results = [
            await client.call_tool(tool, arguments)
            for tool, arguments in request["calls"]
        ]
        return {
            "server": client.server_info.name,
            "instructions": client.instructions,
            "tools": [
                tool.model_dump(mode="json", by_alias=True, exclude_none=True)
                for tool in listed.tools
            ],
            "results": [
                {
                    "text": "".join(block.text for block in result.content),
                    "is_error": result.is_error,
                }
                for result in results
            ],
        }


print(json.dumps(anyio.run(main, json.load(sys.stdin))))
