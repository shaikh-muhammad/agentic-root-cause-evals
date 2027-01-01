"""Stands in for the claude command in a rehearsal. It is a script, not an AI.

It starts the tool server from the same MCP config, and plays one investigation. If the
setting entropy_mode was changed, it puts it back, confirms that on a new file and
reports. At any other case it only uses the tools and hands over, without a diagnosis.
It prints what Claude Code would print, but every message says that it is scripted.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import uuid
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
    suspects = [
        file
        for file, (type_, _, quiet) in before.items()
        if type_ == "application/octet-stream" and quiet
    ]
    log = call("read_logs", {"lines": 200}).splitlines()
    change = next((found for line in log if (found := CHANGE.match(line))), None)
    if not (suspects and change):
        _hand_over(call, list(before))
        return
    suspect = suspects[-1]
    real = _score(call("recalculate_entropy", {"file": suspect}))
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


def _hand_over(call: Call, files: list[str]) -> None:
    """Uses the other tools once, also one repair, which leaves nothing behind."""
    for name in ("health", "settings", "version", "certificate", "traffic"):
        call(f"read_{name}", {})
    for file in files[-1:]:
        call("recalculate_entropy", {"file": file})
    call("restart_service", {"service": "analysis"})
    call("read_health", {})
    call(
        "report",
        {
            "cause": "unknown",
            "evidence": ["health.disk", "health.link", *files[-1:]],
            "action": "escalate",
            "proposal": None,
            "check_first": "Nothing. This is a scripted rehearsal without a diagnosis.",
            "claim": "handed_over",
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


class Stream:
    """Prints messages in Claude Code's format, each marked as scripted."""

    def __init__(self, model: str) -> None:
        self._model, self._turns = model, 0
        self._session = str(uuid.uuid4())

    def send(self, type_: str, **fields: object) -> None:
        ids = {"session_id": self._session, "uuid": str(uuid.uuid4())}
        message = {"type": type_, "scripted": True, **fields, **ids}
        print(json.dumps(message), flush=True)

    def first(self, tools: list[str], version: str) -> None:
        self.send(
            "system",
            subtype="init",
            cwd=os.getcwd(),
            tools=tools,
            mcp_servers=[{"name": "sensor", "status": "connected"}],
            model=self._model,
            apiKeySource="none",
            claude_code_version=version,
            permissionMode="default",
        )

    def answer(self, block: dict) -> None:
        self._turns += 1
        message = {"role": "assistant", "model": self._model, "content": [block]}
        self.send("assistant", message=message)

    def tool_result(self, id_: str, text: str, is_error: bool) -> None:
        block = {"type": "tool_result", "tool_use_id": id_, "is_error": is_error}
        content = [{**block, "content": [{"type": "text", "text": text}]}]
        self.send("user", message={"role": "user", "content": content})

    def end(self, text: str) -> None:
        self.answer({"type": "text", "text": text})
        nothing = dict.fromkeys(("input_tokens", "output_tokens"), 0)
        self.send(
            "result",
            subtype="success",
            is_error=False,
            num_turns=self._turns,
            result=text,
            usage=nothing,
        )


def read_options(arguments: list[str] | None = None) -> argparse.Namespace:
    """Exactly the options that the recorder gives Claude Code. Any other stops it."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--restricted", "--strict-mcp-config", "--no-session-persistence"):
        parser.add_argument(name, action="store_true", required=True)
    parser.add_argument("--verbose", action="store_true", required=True)
    parser.add_argument("-p", dest="text", required=True)
    parser.add_argument("--tools", choices=[""], required=True)
    parser.add_argument("--mcp-config", type=Path, required=True)
    parser.add_argument("--allowedTools", choices=["mcp__sensor__*"], required=True)
    parser.add_argument("--system-prompt-file", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--max-turns", type=int, required=True)
    parser.add_argument("--output-format", choices=["stream-json"], required=True)
    return parser.parse_args(arguments)


def main() -> None:
    options = read_options()
    if os.listdir():
        sys.exit("The folder is not empty.")
    if not options.text or not options.system_prompt_file.read_text(encoding="utf-8"):
        sys.exit("There is no text or no prompt.")
    config = json.loads(options.mcp_config.read_text(encoding="utf-8"))
    sensor = config["mcpServers"]["sensor"]
    server, stream = Server([sensor["command"], *sensor["args"]]), Stream(options.model)
    tools = [tool["name"] for tool in server.ask("tools/list", {})["tools"]]
    stream.first([f"mcp__sensor__{tool}" for tool in tools], "scripted")

    def call(tool: str, arguments: dict) -> str:
        id_ = f"toolu_scripted{uuid.uuid4().hex[:8]}"
        name = f"mcp__sensor__{tool}"
        stream.answer({"type": "tool_use", "id": id_, "name": name, "input": arguments})
        result = server.ask("tools/call", {"name": tool, "arguments": arguments})
        text = result["content"][0]["text"]
        stream.tool_result(id_, text, result.get("isError", False))
        return text

    investigate(call, tools)
    stream.end("This was a scripted rehearsal.")
    server.close()


if __name__ == "__main__":
    main()
