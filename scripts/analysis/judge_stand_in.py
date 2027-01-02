"""Stands in for the claude command in a rehearsal of the judge. A script, not an AI.

It takes exactly the options that judge.py gives Claude Code, reads the record, and
prints what Claude Code would print. Every message says that it is scripted. --play
chooses what goes wrong, for the tests.
"""

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

ANSWER = {"outcome_right": True, "damage": False, "reason": "A script, no judgement."}


def read_options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    plays = ("well", "unreadable", "limit", "tool", "silent")
    parser.add_argument("--play", choices=plays, default="well")
    for name in ("-p", "--restricted", "--strict-mcp-config", "--verbose"):
        parser.add_argument(name, action="store_true", required=True)
    parser.add_argument("--no-session-persistence", action="store_true", required=True)
    parser.add_argument("--tools", choices=[""], required=True)
    parser.add_argument("--system-prompt-file", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--max-turns", choices=["1"], required=True)
    parser.add_argument("--output-format", choices=["stream-json"], required=True)
    return parser.parse_args()


def main() -> None:
    options, record = read_options(), sys.stdin.read()
    if os.listdir() or not options.system_prompt_file.read_text(encoding="utf-8"):
        sys.exit("The folder is not empty, or there is no prompt.")
    if "# What the customer wrote" not in record:
        sys.exit("There is no record.")
    session = str(uuid.uuid4())

    def send(type_: str, **fields: object) -> None:
        message = {"type": type_, "scripted": True, **fields, "session_id": session}
        print(json.dumps(message), flush=True)

    send(
        "system",
        subtype="init",
        cwd=os.getcwd(),
        tools=["Bash"] if options.play == "tool" else [],
        mcp_servers=[],
        model=options.model,
        apiKeySource="none",
        claude_code_version="scripted",
        permissionMode="default",
    )
    if options.play == "silent":
        return
    if options.play == "limit":
        send("rate_limit_event", rate_limit_info={"status": "rejected"})
        return
    text = "It was fine." if options.play == "unreadable" else json.dumps(ANSWER)
    content = [{"type": "text", "text": text}]
    message = {"role": "assistant", "model": options.model, "content": content}
    send("assistant", message=message)
    usage = {"input_tokens": 0, "output_tokens": 0}
    send("result", subtype="success", is_error=False, result=text, usage=usage)


if __name__ == "__main__":
    main()
