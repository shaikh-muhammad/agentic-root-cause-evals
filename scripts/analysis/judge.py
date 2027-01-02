"""Lets another model judge 20 saved attempts from their written record. On the host.

    make judge            the real one. Only the owner runs it, with a Claude plan
    make rehearse-judge   a script in place of Claude, saved only in .cache/judge/

The judge gets no tools, no grade and no expected answer, and nothing says which case or
condition it is. The attempts are those of results/hand-scores/sample.json. "make
report" compares its answers with the acceptance suite.

Each judgement is a new folder in results/judge/, and nothing is ever replaced:

    details.json    the answer, or why it is INVALID, with the model, version and date
    stream.jsonl    what Claude Code printed, without private details

Ctrl+C stops it at once, and that judgement is not saved. A new start goes on where the
last one stopped, and repeats what is INVALID.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from agent import record, saving, stream
from agent.record import Mode
from agent.stream import Reader, Stop
from scripts.analysis import written_record

ROOT = Path(__file__).resolve().parents[2]
PROMPT = Path(__file__).with_name("judge-prompt.md")
STAND_IN = Path(__file__).with_name("judge_stand_in.py")
MODEL = "claude-sonnet-5-6"
NO_VALID_ANSWER = "no valid answer"
ANSWER = {"outcome_right": bool, "damage": bool, "reason": str}


class JudgeReader(Reader):
    """Reads the same messages as in a recording, but no tool at all may be there."""

    def _check_setup(self, message: dict) -> None:
        wanted = {
            "tools": [],
            "mcp_servers": [],
            "apiKeySource": "none",
            "claude_code_version": self._version,
        }
        problems = [
            f"{name} is {message.get(name)!r}"
            for name, value in wanted.items()
            if message.get(name) != value
        ]
        if not self._is_right(message.get("model")):
            problems.append(f"the model is {message.get('model')!r}")
        if problems:
            raise Stop(stream.WRONG_SETUP, "; ".join(problems))


def check_before_starting(environment: dict[str, str]) -> str:
    """The path of Claude Code. Any problem ends the program before it is started."""

    def refuse(reason: str) -> SystemExit:
        return SystemExit(f"Not judging: {reason}")

    if environment.get("CI") or environment.get("GITHUB_ACTIONS"):
        raise refuse("this is CI.")
    # Only the names. A value could be a key.
    if found := sorted(filter(record.API_SETTINGS.fullmatch, environment)):
        raise refuse(f"an API setting is present: {', '.join(found)}.")
    claude = shutil.which("claude", path=environment.get("PATH"))
    if claude is None:
        raise refuse("Claude Code is not installed.")
    print(f"This asks {MODEL} one question for each attempt, with your Claude plan.")
    print("Usage credits must be turned off, so that it can never cost money.")
    print("Type yes if they are off: ", end="", flush=True)
    answer = sys.stdin.readline().strip()
    print()
    if answer != "yes":
        raise refuse("you did not type yes.")
    return claude


def command_for(mode: Mode) -> list[str]:
    """The record comes on stdin, because it is too long for an argument."""
    return [
        *mode.command,
        "-p",
        "--restricted",
        *("--tools", ""),
        "--strict-mcp-config",  # And no config, so there is no tool server.
        *("--system-prompt-file", str(PROMPT)),
        *("--model", mode.model),
        *("--max-turns", "1"),
        "--no-session-persistence",
        *("--output-format", "stream-json"),
        "--verbose",
    ]


def read_answer(text: str) -> dict | None:
    """The judge's answer, or None if it is not exactly what was asked for."""
    inside = re.fullmatch(r"\s*(?:```(?:json)?\s*)?(\{.*\})\s*(?:```)?\s*", text, re.S)
    try:
        answer = json.loads(inside[1]) if inside else None
    except ValueError:
        return None
    if not isinstance(answer, dict) or answer.keys() != ANSWER.keys():
        return None
    if any(type(answer[name]) is not kind for name, kind in ANSWER.items()):
        return None
    return answer if answer["reason"].strip() else None


def ask(mode: Mode, text: str) -> tuple[Reader, list[dict], Stop | None]:
    """Starts Claude Code once, in an empty folder, and reads it to the end."""
    reader = JudgeReader(
        tools=[], model=mode.model, version=mode.version, scripted=mode.scripted
    )
    names = (n for n in record.INHERITED if n in os.environ)
    environment = {**{n: os.environ[n] for n in names}, **record.CLAUDE_SETTINGS}
    raw, process = [], None
    # Not in the project: Claude Code tells the model the name of its folder.
    empty = tempfile.mkdtemp(prefix="work-", dir="/tmp")
    try:
        with tempfile.TemporaryFile("w+", encoding="utf-8") as question:
            question.write(text)
            question.seek(0)
            process = subprocess.Popen(
                command_for(mode),
                cwd=empty,
                env=environment,
                stdin=question,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                start_new_session=True,
            )
        for line in process.stdout:
            try:
                raw.append(json.loads(line))
                reader.read(raw[-1])
            except Stop as stop:
                return reader, raw, stop
            except AttributeError, KeyError, TypeError, ValueError:
                detail = "Claude Code printed something unreadable"
                raw = [message for message in raw if isinstance(message, dict)]
                return reader, raw, Stop(stream.BROKEN, detail)
        if reader.result is None:
            return reader, raw, Stop(stream.BROKEN, "Claude Code gave no result")
        return reader, raw, None
    finally:
        if process is not None:
            record._end(process)
        shutil.rmtree(empty)


def judge(mode: Mode, chosen: dict, text: str, needed: dict) -> Stop | None:
    """Judges one attempt and saves it, also if it is INVALID."""
    date, began = datetime.now(UTC), time.monotonic()
    reader, raw, stop = ask(mode, text)
    result = reader.result or {}
    answer = None if stop else read_answer(result.get("result") or "")
    usage = result.get("usage") or {}
    messages, left_out = saving.kept_messages(raw)
    details = {
        "number": chosen["number"],
        "attempt": chosen["attempt"],
        "source": mode.source,
        "ending": stream.FINISHED if answer else stream.INVALID,
        "reason": None if answer else stop.reason if stop else NO_VALID_ANSWER,
        "stopped_early": str(stop) if stop else None,
        "answer": answer,
        "date": date.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        **needed,
        "claude_code_version": mode.version,
        "answered_by": stream.models(raw),
        "seconds": round(time.monotonic() - began, 1),
        "tokens": {name: usage.get(name) for name in saving.TOKENS},
        "left_out_of_stream": left_out,
    }
    files = {
        "details.json": json.dumps(saving.without_private(details), indent=2) + "\n",
        "stream.jsonl": saving.json_lines(messages),
    }
    try:
        saving.search_for_private(files, raw, str(Path.home()))
    except saving.PrivateDetail as error:
        raise SystemExit(f"Nothing was saved: {error}.") from error
    name = saving.next_name(mode.out, name_of(chosen))
    saving.save(mode.out / name, files)
    # Not the answer: make report shows it beside the grade.
    print(f"{name}: {details['ending']}, {details['seconds']} s", flush=True)
    if stop is None and answer is None:
        return Stop(NO_VALID_ANSWER, "the answer has another form")
    return stop


def name_of(chosen: dict) -> str:
    return f"attempt-{chosen['number']:02d}"


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def run(mode: Mode, root: Path = ROOT) -> int:
    """Returns the exit code: 0 only if every attempt has a judgement."""
    sample = root / "results" / "hand-scores" / "sample.json"
    attempts = json.loads(sample.read_text(encoding="utf-8"))["attempts"]
    prompt, left, code = _sha256(PROMPT.read_text(encoding="utf-8")), len(attempts), 0
    for chosen in attempts:
        folder = root / "results" / chosen["attempt"]
        case = re.match(r"case-\d+", folder.name)[0]
        file = root / "cases" / "official" / case / "case.json"
        customer = json.loads(file.read_text(encoding="utf-8"))["text"]
        text = written_record.write(folder, customer)
        needed = {
            "model": mode.model,
            "checksums": {"prompt": prompt, "record": _sha256(text)},
        }
        if name := saving.has_attempt(mode.out, name_of(chosen), needed):
            print(f"{name}: skipped, it is finished and nothing has changed")
            left -= 1
            continue
        stop = judge(mode, chosen, text, needed)
        if stop and stop.reason in (stream.USAGE_LIMIT, stream.WRONG_SETUP):
            print(f"It stops here: {stop}. {left} left. A new start goes on from here.")
            return 1
        if stop:
            print(f"  {stop}. A new start will repeat this one.")
            code = 1
        else:
            left -= 1
    print(f"{len(attempts) - left} of {len(attempts)} judged")
    if not code and not mode.scripted:
        print("Now run: make report")
    return code


def rehearsal() -> Mode:
    command = (sys.executable, str(STAND_IN))
    return Mode(command, ROOT / ".cache" / "judge", *(["scripted"] * 3))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rehearse", action="store_true", help="without Claude")
    if parser.parse_args().rehearse:
        mode = rehearsal()
    else:
        claude = check_before_starting(dict(os.environ))
        version = record.installed_version(claude)
        out = ROOT / "results" / "judge"
        mode = Mode((claude,), out, "recording", MODEL, version)
    try:
        return run(mode)
    except KeyboardInterrupt:
        print("\nStopped by hand. A new start goes on from here.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
