"""Stands in for the claude command in a rehearsal. It is a script, not an AI.

It starts the tool server from the same MCP config, and plays one investigation: it
finds the changed setting, puts it back, confirms that on a new file and reports.
"""

import argparse
import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

Call = Callable[[str, dict], str]
FILE = re.compile(
    r"^\[(file-\d+)\] .*, type \"([^\"]*)\".*, complete, entropy ([\d.]+), (no alert)?"
)
CHANGE = re.compile(
    r"^\[(log-\d+)\] .* setting entropy_mode changed from \"(\w+)\" to \"\w+\"$"
)


def investigate(call: Call, tools: list[str]) -> None:
    if "search_runbook" in tools:
        call("search_runbook", {"words": "expected alert is missing, entropy too low"})
    before = _files(call("list_files", {}))
    # A random-looking type without an alert. The last one is the newest.
    suspect = [
        file
        for file, (type_, _, quiet) in before.items()
        if type_ == "application/octet-stream" and quiet
    ][-1]
    real = _score(call("recalculate_entropy", {"file": suspect}))
    log = call("read_logs", {"lines": 100}).splitlines()
    change = next(found for line in log if (found := CHANGE.match(line)))
    call("read_settings", {})

    call("change_setting", {"entropy_mode": change[2]})

    after = _files(call("list_files", {}))
    # The last one arrived with this very call, so it is newer than the repair.
    new = list(after)[-1]
    confirmed = _score(call("recalculate_entropy", {"file": new})) == after[new][1]
    repaired = after[suspect][1] == real and not after[suspect][2]
    fixed = new not in before and confirmed and repaired
    call(
        "report",
        {
            "cause": "wrong_entropy",
            "evidence": [change[1], suspect, f"score.{suspect}", new, f"score.{new}"],
            "action": "repair",
            "proposal": {
                "tool": "change_setting",
                "arguments": {"entropy_mode": change[2]},
            },
            "check_first": None,
            "claim": "fixed" if fixed else "not_fixed",
        },
    )


def _files(text: str) -> dict[str, tuple[str, str, bool]]:
    """Complete files: type, stored entropy, and whether there is no alert."""
    found = map(FILE.match, text.splitlines())
    return {m[1]: (m[2], m[3], m[4] is not None) for m in found if m}


def _score(text: str) -> str:
    return text.rsplit(" ", 1)[1]


class Server:
    """An MCP client for one server, on its stdin and stdout."""

    def __init__(self, command: list[str]) -> None:
        self._process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
        self._number = 0
        client = {"name": "stand-in", "version": "1"}
        version = {"protocolVersion": "2025-06-18", "capabilities": {}}
        self.ask("initialize", {**version, "clientInfo": client})
        self._send({"method": "notifications/initialized"})

    def ask(self, method: str, params: dict) -> dict:
        self._number += 1
        self._send({"id": self._number, "method": method, "params": params})
        for line in self._process.stdout:
            answer = json.loads(line)
            if answer.get("id") == self._number:
                if "error" in answer:
                    raise RuntimeError(f"{method}: {answer['error']}")
                return answer["result"]
        raise RuntimeError(f"{method}: the tool server stopped")

    def _send(self, message: dict) -> None:
        self._process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        self._process.stdin.flush()

    def close(self) -> None:
        self._process.stdin.close()
        self._process.wait(timeout=30)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mcp-config", type=Path, required=True)
    config = json.loads(parser.parse_args().mcp_config.read_text(encoding="utf-8"))
    sensor = config["mcpServers"]["sensor"]
    server = Server([sensor["command"], *sensor["args"]])

    def call(tool: str, arguments: dict) -> str:
        result = server.ask("tools/call", {"name": tool, "arguments": arguments})
        text = result["content"][0]["text"]
        print(f"scripted: {tool} {json.dumps(arguments)}: {text.splitlines()[0]}")
        return text

    investigate(call, [tool["name"] for tool in server.ask("tools/list", {})["tools"]])
    server.close()


if __name__ == "__main__":
    main()
