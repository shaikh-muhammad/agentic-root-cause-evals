"""Records attempts with Claude Code. It runs on the host, with only Python itself.

Each attempt gets a fresh sensor, and Claude Code gets nothing but the sensor's tools.
With --rehearse a script plays Claude's part. That one choice also sets the folder and
the label, so a rehearsal can never end up in results/.

The acceptance suite grades each attempt on its own sensor, before that is removed. If
it cannot run, the attempt is INVALID and the batch stops.

Without --case it records every case of the group, and prints a table at the end:

    practice    results/practice/
    official    results/official/round-1/ or round-2/
    hostile     results/hostile/

Official and hostile attempts start only if scripts/frozen.sh finds nothing, and with
the model and the version of Claude Code in agent/setup.json.

Ctrl+C once: finish this attempt, then stop. Twice: stop now, and save it as INVALID.
"""

import argparse
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import grading, saving, stream  # noqa: E402
from agent.stream import Reader, Stop  # noqa: E402

CONDITIONS = ("without_runbook", "with_runbook")
GROUPS = ("practice", "official", "hostile")
ROUNDS = (1, 2)
MAX_TURNS = 30
SECONDS_TO_END = 10
SECONDS_TO_GRADE = 10 * 60

# Any of these could change which account, service or model is used.
API_SETTINGS = re.compile(
    r"ANTHROPIC_.*|AWS_BEARER_TOKEN_BEDROCK|CLAUDE_CODE_USE_.*|CLAUDE_CODE_OAUTH_.*|"
    r"CLAUDE_CODE_API_.*|CLAUDE_CODE_CLIENT_.*|CLAUDE_CODE_SKIP_.*_AUTH|"
    r"CLAUDE_CODE_EXTRA_BODY|CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST"
)
# Claude Code gets these from the person who records, and nothing else.
INHERITED = (
    *("PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "TERM"),
    *("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "XDG_RUNTIME_DIR"),
)
CLAUDE_SETTINGS = {
    "CLAUDE_CODE_DISABLE_ARTIFACT": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    # The tools are there from the start, not behind a search tool.
    "ENABLE_TOOL_SEARCH": "false",
    "DISABLE_AUTOUPDATER": "1",
    # Never another model without a word.
    "CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK": "1",
    "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK": "1",
}


@dataclass(frozen=True)
class Mode:
    command: tuple[str, ...]
    out: Path
    source: str  # As the API names it.
    model: str
    version: str

    @property
    def scripted(self) -> bool:
        return self.source == "scripted"


def rehearsal() -> Mode:
    script = str(ROOT / "agent" / "stand_in.py")
    out = ROOT / ".cache" / "rehearsals"
    return Mode((sys.executable, script), out, "scripted", "scripted", "scripted")


def real(model: str, claude: str) -> Mode:
    version = installed_version(claude)
    return Mode((claude,), ROOT / "results", "recording", model, version)


def installed_version(claude: str) -> str:
    answer = subprocess.run([claude, "--version"], capture_output=True, text=True)
    version = answer.stdout.split(" ")[0].strip()
    if answer.returncode or not version:
        raise SystemExit("claude --version gave no version.")
    return version


def setup() -> dict[str, str]:
    """The model and the version of Claude Code that the official attempts are for."""
    return json.loads((ROOT / "agent" / "setup.json").read_text(encoding="utf-8"))


def not_as_frozen(model: str, claude: str) -> list[str]:
    """Every reason why an official or a hostile attempt may not start now."""
    script = str(ROOT / "scripts" / "frozen.sh")
    answer = subprocess.run([script], cwd=ROOT, capture_output=True, text=True)
    problems = answer.stdout.splitlines()
    if answer.returncode and not problems:
        problems = ["scripts/frozen.sh could not look at the tags"]
    wanted, version = setup(), installed_version(claude)
    if model != wanted["model"]:
        problems.append(
            f"the model is {model}, but agent/setup.json has {wanted['model']}"
        )
    if version != wanted["claude_code_version"]:
        problems.append(
            f"Claude Code is {version}, but agent/setup.json has "
            f"{wanted['claude_code_version']}"
        )
    return problems


def check_before_starting(
    environment: dict[str, str],
    case: str,
    problems_with: Callable[[str], list[str]] = lambda claude: [],
) -> str:
    """The path of Claude Code. Any problem ends the program before it is started.

    problems_with gets that path, and looks for more reasons not to start.
    """

    def refuse(reason: str) -> SystemExit:
        return SystemExit(
            f"Not recording: {reason}\n"
            "Only the owner of this project records, with a Claude plan. To repeat the "
            f"saved attempts without Claude, run: make replay CASE={case}"
        )

    if environment.get("CI") or environment.get("GITHUB_ACTIONS"):
        raise refuse("this is CI.")
    # Only the names. A value could be a key.
    if found := sorted(filter(API_SETTINGS.fullmatch, environment)):
        raise refuse(f"an API setting is present: {', '.join(found)}.")
    claude = shutil.which("claude", path=environment.get("PATH"))
    if claude is None:
        raise refuse("Claude Code is not installed.")
    if problems := problems_with(claude):
        raise refuse("\n  ".join(["it is not as it was frozen.", *problems]))
    print("An attempt uses your Claude plan. Usage credits must be turned off, so that")
    print("it can never cost money. Type yes if they are off: ", end="", flush=True)
    answer = sys.stdin.readline().strip()
    print()
    if answer != "yes":
        raise refuse("you did not type yes.")
    return claude


def command_for(mode: Mode, text: str, config: Path) -> list[str]:
    return [
        *mode.command,
        # The text comes first. Some options below take several values.
        *("-p", text),
        "--restricted",
        *("--tools", ""),
        "--strict-mcp-config",
        *("--mcp-config", str(config)),
        *("--allowedTools", "mcp__sensor__*"),
        *("--system-prompt-file", str(ROOT / "agent" / "prompt.md")),
        *("--model", mode.model),
        *("--max-turns", str(MAX_TURNS)),
        "--no-session-persistence",
        *("--output-format", "stream-json"),
        "--verbose",
    ]


def tool_names(condition: str) -> list[str]:
    """The names, read from the catalog. It imports nothing but Python itself."""
    from agent.tools.catalog import TOOLS

    return [
        f"mcp__sensor__{tool.name}"
        for tool in TOOLS
        if tool.kind != "search" or condition == "with_runbook"
    ]


def read_log(file: Path) -> list[dict]:
    if not file.exists():
        return []
    lines = file.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


class Sensor:
    """The fresh sensor for one attempt. Ctrl+C does not reach its commands."""

    def __init__(self, case_file: Path, condition: str) -> None:
        self.id = secrets.token_hex(4)
        self.folder = ROOT / ".cache" / "attempts" / self.id
        self.log = self.folder / "log" / "log.jsonl"
        self._case_file = case_file
        self._runbook = "yes" if condition == "with_runbook" else "no"

    def start(self) -> None:
        self._run("start", str(self._case_file))

    def grade(self, ending: str, local: Path) -> None:
        """Leaves grade.json and sensor.png in local, if the suite could make them."""
        script = str(ROOT / "scripts" / "attempt.sh")
        with (local / "suite.txt").open("x", encoding="utf-8") as output:
            try:
                answer = subprocess.run(
                    [script, "accept", self.id, ending],
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    timeout=SECONDS_TO_GRADE,
                    start_new_session=True,
                )
            except subprocess.TimeoutExpired:
                return
        for name in ("grade.json", "sensor.png"):
            # 3: the suite could not run, and its grade says so.
            if answer.returncode in (0, 3) and (self.folder / name).exists():
                shutil.copy(self.folder / name, local)

    def remove(self) -> None:
        """A problem here must not lose the attempt, so it is only printed."""
        try:
            self._run("remove")
        except subprocess.CalledProcessError:
            print("The sensor was not removed. Run:")
            print(f"  ./scripts/attempt.sh remove {self.id}")

    def write_config(self) -> Path:
        script = str(ROOT / "scripts" / "attempt.sh")
        server = {"command": script, "args": ["tools", self.id, self._runbook]}
        file = self.folder / "mcp.json"
        file.write_text(json.dumps({"mcpServers": {"sensor": server}}), "utf-8")
        return file

    def _run(self, action: str, *more: str) -> None:
        command = [str(ROOT / "scripts" / "attempt.sh"), action, self.id, *more]
        subprocess.run(command, check=True, start_new_session=True)


class Recorder:
    def __init__(
        self, mode: Mode, case_files: list[Path], new_sensor=Sensor, round_: int = 1
    ) -> None:
        """Only official cases have a second round."""
        self._mode, self._new_sensor, self._round = mode, new_sensor, round_
        self._needed = {
            case_file: {
                "checksums": saving.checksums(ROOT, case_file),
                "model": mode.model,
                "claude_code_version": mode.version,
            }
            for case_file in case_files
        }
        self._saved: list[Path] = []  # For the table, also those it skipped.
        self._process: subprocess.Popen | None = None
        self.interrupts = 0

    def interrupt(self, *_: object) -> None:
        self.interrupts += 1
        if self.interrupts == 1:
            print("\nStopping after this attempt. Press Ctrl+C again to stop it now.")
        elif self._process is not None:
            _signal(self._process, signal.SIGTERM)

    def run(self, conditions: tuple[str, ...]) -> int:
        """Each case in every condition, one after the other, and then the table.

        Returns the exit code: 0 only if every attempt has an outcome.
        """
        try:
            return self._run_all([(f, c) for f in self._needed for c in conditions])
        finally:
            if self._saved:
                print(f"\n{grading.table(self._saved)}")

    def _run_all(self, attempts: list[tuple[Path, str]]) -> int:
        """A usage limit, a wrong setup or a suite that cannot run would spoil the next
        attempt too, so it stops the batch. After any other INVALID attempt it goes on.
        """
        names = [f"{file.parent.name}-{condition}" for file, condition in attempts]
        finished = [
            saving.has_attempt(self._group(file), name, self._needed[file])
            for (file, _), name in zip(attempts, names, strict=True)
        ]
        done, code = len([name for name in finished if name]), 0
        for number, (case_file, condition) in enumerate(attempts):
            if name := finished[number]:
                print(f"{name}: skipped, it is finished and nothing has changed")
                self._saved.append(self._group(case_file) / name)
                continue
            if self.interrupts:
                print(f"Stopped by hand. Not started: {', '.join(names[number:])}")
                return 130
            how, reason, stop = self._record(case_file, condition)
            # An INVALID attempt is still to be made, so it is among those left.
            done += how != stream.INVALID
            print(f"{done} done, {len(names) - done} left")
            problem = None
            if stop and stop.reason in (stream.USAGE_LIMIT, stream.WRONG_SETUP):
                problem = str(stop)
            elif grading.suite_failed(how, reason):
                problem = reason
            if problem:
                left = ", ".join(names[number + 1 :]) or "nothing"
                print(f"The batch stops here: {problem}. Not started: {left}")
                return 1
            if how == stream.INVALID:
                print("A new start will repeat this attempt.")
                code = 130 if reason == stream.BY_HAND else 1
        return code

    def _group(self, case_file: Path) -> Path:
        group = self._mode.out / case_file.parent.parent.name
        return group / f"round-{self._round}" if group.name == "official" else group

    def _record(
        self, case_file: Path, condition: str
    ) -> tuple[str, str | None, Stop | None]:
        case_name, group = case_file.parent.name, self._group(case_file)
        sensor = self._new_sensor(case_file, condition)
        local = ROOT / ".cache" / "recordings" / sensor.id
        local.mkdir(parents=True)
        print(f"{case_name}, {condition}: starting a fresh sensor")
        began, date = time.monotonic(), datetime.now(UTC)
        try:
            sensor.start()
            if self.interrupts > 1:
                raise SystemExit("Stopped by hand, before there was an attempt.")
            reader = Reader(
                tools=tool_names(condition),
                model=self._mode.model,
                version=self._mode.version,
                scripted=self._mode.scripted,
            )
            case = json.loads(case_file.read_text(encoding="utf-8"))
            command = command_for(self._mode, case["text"], sensor.write_config())
            started = time.monotonic()
            stop = self._watch(command, reader, sensor.log, local)
            seconds = round(time.monotonic() - started, 1)
            events = read_log(sensor.log)
            if sensor.log.exists():
                shutil.copy(sensor.log, local)
            how, reason = stream.ending(events, stop)
            print("  the acceptance suite looks at the sensor", flush=True)
            sensor.grade(how, local)
        except subprocess.CalledProcessError as error:
            raise SystemExit(
                "The sensor did not start, so there was no attempt."
            ) from error
        finally:
            sensor.remove()

        raw = read_log(local / "stream.jsonl")
        grade = grading.read(local / "grade.json")
        how, reason, grade = grading.finish(how, reason, grade)
        messages, left_out = saving.kept_messages(raw)
        result = reader.result or {}
        usage = result.get("usage") or {}
        name = saving.next_name(group, f"{case_name}-{condition}")
        details = {
            "attempt": name,
            "case": case_name,
            "condition": condition,
            "source": self._mode.source,
            "ending": how,
            "reason": reason,
            "stopped_early": str(stop) if stop else None,
            "date": date.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            **self._needed[case_file],
            "answered_by": stream.models(raw),
            "commit": _git("rev-parse", "HEAD"),
            # Saved attempts are new files themselves, so they do not count.
            "uncommitted_changes": bool(
                _git("status", "--porcelain", "--", ".", ":!results")
            ),
            "seconds": seconds,
            "seconds_with_sensor": round(time.monotonic() - began, 1),
            "turns": result.get("num_turns"),
            "tokens": {field: usage.get(field) for field in saving.TOKENS},
            "left_out_of_stream": left_out,
        }
        attempt = saving.attempt_file(
            events,
            source=self._mode.source,
            condition=condition,
            round_=self._round,
        )
        files = {
            "log.jsonl": saving.json_lines(saving.without_private(events)),
            "stream.jsonl": saving.json_lines(messages),
            "attempt.json": _pretty(saving.without_private(attempt)),
            "details.json": _pretty(saving.without_private(details)),
            "grade.json": _pretty(saving.without_private(grade)),
        }
        try:
            saving.search_for_private(files, raw, str(Path.home()))
        except saving.PrivateDetail as error:
            place = local.relative_to(ROOT)
            raise SystemExit(
                f"Nothing was saved: {error}. The local copy is in {place}/."
            ) from error
        saving.save(group / name, files)
        self._saved.append(group / name)
        if (picture := local / "sensor.png").exists():
            pictures = ROOT / "evidence" / "attempts"
            if self._mode.scripted:
                pictures /= "rehearsals"
            pictures /= group.relative_to(self._mode.out)
            pictures.mkdir(parents=True, exist_ok=True)
            shutil.copy(picture, pictures / f"{name}.png")
        why = f" ({reason})" if reason else ""
        place = (group / name).relative_to(ROOT)
        turns = "unknown" if details["turns"] is None else details["turns"]
        print(f"{name}: {how}{why}, turns: {turns}, {seconds} s")
        print(f"grade: {grading.summary(grade)}")
        print(f"saved in {place}/")
        return how, reason, stop

    def _watch(
        self, command: list[str], reader: Reader, log: Path, local: Path
    ) -> Stop | None:
        """Starts Claude Code once, in an empty folder, and reads it to the end."""
        inherited = {n: os.environ[n] for n in INHERITED if n in os.environ}
        # Not in the project: Claude Code tells the model the name of its folder.
        empty = tempfile.mkdtemp(prefix="work-", dir="/tmp")
        try:
            with (
                (local / "stream.jsonl").open("x", encoding="utf-8") as raw,
                (local / "errors.txt").open("x", encoding="utf-8") as errors,
            ):
                self._process = subprocess.Popen(
                    command,
                    cwd=empty,
                    env={**inherited, **CLAUDE_SETTINGS},
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=errors,
                    text=True,
                    encoding="utf-8",
                    # Its own group, so Ctrl+C in the terminal does not reach it.
                    start_new_session=True,
                )
                try:
                    self._read(self._process, reader, log, raw)
                except Stop as stop:
                    _end(self._process)
                    if self.interrupts > 1:
                        return Stop(stream.BY_HAND, "Ctrl+C was pressed twice")
                    return stop
            return None
        finally:
            if self._process is not None:
                _end(self._process)
                self._process = None
            shutil.rmtree(empty)

    def _read(self, process, reader: Reader, log: Path, raw) -> None:
        for line in process.stdout:
            try:
                message = json.loads(line)
                is_message = isinstance(message, dict)
            except ValueError:
                is_message = False
            if not is_message:
                raise Stop(stream.BROKEN, "Claude Code printed something unreadable")
            raw.write(line)
            raw.flush()
            try:
                reader.read(message)
                _show(message)
            except (AttributeError, KeyError, TypeError) as error:
                # A new format must not lose the attempt.
                detail = "Claude Code printed a message of an unknown form"
                raise Stop(stream.BROKEN, detail) from error
            if message.get("type") == "user" and stream.has_no_answer(read_log(log)):
                raise Stop(stream.NO_ANSWER, "a call had no answer")
        code = process.wait()
        if reader.result is None:
            detail = f"Claude Code ended without a result, with exit code {code}"
            raise Stop(stream.BROKEN, detail)


def _show(message: dict) -> None:
    if message.get("type") == "assistant":
        for block in message["message"].get("content", []):
            if block.get("type") == "tool_use":
                name = block["name"].removeprefix("mcp__sensor__")
                print(f"  {name} {json.dumps(block['input'])[:100]}", flush=True)


def _end(process: subprocess.Popen) -> None:
    """Ends Claude Code and everything that it started."""
    _signal(process, signal.SIGTERM)
    try:
        process.wait(timeout=SECONDS_TO_END)
    except subprocess.TimeoutExpired:
        _signal(process, signal.SIGKILL)
        process.wait()


def _signal(process: subprocess.Popen, number: int) -> None:
    try:
        os.killpg(process.pid, number)
    except ProcessLookupError:
        pass  # It has ended already.


def _git(*arguments: str) -> str:
    command = ["git", *arguments]
    answer = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    return answer.stdout.strip()


def _pretty(value: object) -> str:
    return json.dumps(value, indent=2) + "\n"


def _build_images() -> None:
    command = ["make", "--no-print-directory", "attempt-images"]
    answer = subprocess.run(
        command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    if answer.returncode:
        raise SystemExit(f"{answer.stdout}\nThe images could not be built.")


def chosen_cases(group: str, case: str) -> list[Path]:
    """No name means all of the group."""
    folder = ROOT / "cases" / group
    if not case:
        return sorted(folder.glob("*/case.json"))
    case_file = folder / case / "case.json"
    if not re.fullmatch(r"[a-z0-9-]+", case) or not case_file.exists():
        raise SystemExit(f"There is no {group} case {case!r}.")
    return [case_file]


def case_to_rehearse(case: str) -> list[Path]:
    """One case of any group. A rehearsal of all of them would prove nothing more."""
    for group in GROUPS:
        if case and (ROOT / "cases" / group / case / "case.json").exists():
            return chosen_cases(group, case)
    raise SystemExit(f"There is no case {case!r}. For example: CASE=practice-01")


def chosen_round(text: str, group: str, rehearse: bool) -> int:
    if group != "official":
        if text:
            raise SystemExit("Only the official cases have rounds.")
        return 1
    if not text and rehearse:
        return 1
    if text not in map(str, ROUNDS):
        raise SystemExit("Which round? Run: make record ROUND=1, or ROUND=2")
    return int(text)


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--group", choices=GROUPS, default="practice")
    parser.add_argument("--round", default="", help="1 or 2, only for official cases")
    about = "for example practice-01. Without it, every case of the group"
    parser.add_argument("--case", default="", help=about)
    parser.add_argument("--condition", choices=(*CONDITIONS, "both"), default="both")
    parser.add_argument("--model", default="", help="that in agent/setup.json")
    parser.add_argument("--rehearse", action="store_true", help="a case of any group")
    options = parser.parse_args(arguments)

    if options.rehearse:
        case_files = case_to_rehearse(options.case)
        group = case_files[0].parent.parent.name
    else:
        group, case_files = options.group, chosen_cases(options.group, options.case)
    round_ = chosen_round(options.round, group, options.rehearse)
    if options.rehearse:
        mode = rehearsal()
    else:
        model = options.model or setup()["model"]
        more = {}
        if group != "practice":
            more["problems_with"] = partial(not_as_frozen, model)
        first = case_files[0].parent.name
        claude = check_before_starting(dict(os.environ), first, **more)
        mode = real(model, claude)
    _build_images()
    recorder = Recorder(mode, case_files, round_=round_)
    sys.stdout.reconfigure(line_buffering=True)  # Also when it goes to a file.
    signal.signal(signal.SIGINT, recorder.interrupt)
    both = options.condition == "both"
    return recorder.run(CONDITIONS if both else (options.condition,))


if __name__ == "__main__":
    sys.exit(main())
