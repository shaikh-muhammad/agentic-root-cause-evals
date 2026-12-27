"""One attempt: its tools, limits, approvals, evidence and log (R16 to R19, R22).

It handles one call at a time and knows nothing about MCP.
"""

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote as url_quote

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from agent.tools import readings
from agent.tools.catalog import DEFAULT_LOG_LINES, LIMITS, PLURAL, TOOLS, Tool
from agent.tools.readings import Line, escape, quote
from agent.tools.runbook import Runbook
from agent.tools.sensor import NoAnswer, Refused, Sensor, utc_text

NO_ANSWER = "The sensor did not answer."
# Without the runbook the work can go on, so a used-up search must not end it.
AT_LIMIT = {
    "check": "Finish your report now.",
    "repair": "Finish your report now.",
    "search": "Continue without the runbook.",
}


@dataclass(frozen=True)
class Result:
    text: str
    ok: bool = True


class Log:
    """JSON Lines. Each event is on the disk before the next thing happens."""

    def __init__(self, path: Path) -> None:
        # "x" refuses a file that exists, so no log is ever overwritten.
        self._file = path.open("x", encoding="utf-8")

    def write(self, event: str, **fields: object) -> None:
        self._file.write(json.dumps({"event": event, **fields}) + "\n")
        self._file.flush()
        os.fsync(self._file.fileno())

    def close(self) -> None:
        self._file.close()


class Attempt:
    def __init__(
        self,
        *,
        sensor_id: str,
        sensor: Sensor,
        clock: Callable[[], str],
        log_file: Path,
        runbook: Runbook | None = None,
        approver: str | None = None,
        helper: Sensor | None = None,
    ) -> None:
        """The approver approves every proposal. Without one, no repair ever runs.

        The helper moves a held case clock. Without one, the clock runs by itself.
        """
        self._sensor, self._clock, self._helper = sensor, clock, helper
        self._runbook, self._approver = runbook, approver
        self.tools = [
            tool for tool in TOOLS if tool.kind != "search" or runbook is not None
        ]
        self._used = dict.fromkeys(LIMITS, 0)
        self._calls = self._proposals = 0
        self._numbers = readings.Numbers()
        self._shown: set[str] = set()
        self._ended = False
        self._started = 0.0
        case_time = clock()  # Without a case clock, stop before there is a log.
        self._log = Log(log_file)
        self._log.write(
            "start",
            sensor=sensor_id,
            limits={PLURAL[kind]: limit for kind, limit in LIMITS.items()},
            runbook=runbook is not None,
            approver=approver,
            real_time=utc_text(datetime.now(UTC)),
            case_time=case_time,
        )

    def close(self) -> None:
        self._log.close()

    def call(self, name: str, arguments: dict | None = None) -> Result:
        """Every call uses up its limit, whatever happens to it afterwards."""
        arguments = {} if arguments is None else arguments
        self._started = time.monotonic()
        tool = next((tool for tool in self.tools if tool.name == name), None)

        def refuse(reason: str, text: str) -> Result:
            return self._end("refusal", name, arguments, text, False, reason=reason)

        if self._ended:
            return refuse("ended", "The report was accepted, so no tool works now.")
        if tool is None:
            return refuse("unknown_tool", f"There is no tool {quote(name)}.")
        if tool.kind in LIMITS:
            limit, kind = LIMITS[tool.kind], PLURAL[tool.kind]
            if self._used[tool.kind] >= limit:
                text = f"All {limit} {kind} are used. {AT_LIMIT[tool.kind]}"
                return refuse("limit", text)
            self._used[tool.kind] += 1
            if not self._helped("/step"):
                more = {"no_answer": True}
                return self._end("call", name, arguments, NO_ANSWER, False, **more)

        problem = _problem(tool, arguments)
        if tool.kind == "report":
            if problem:
                text = f"The report was not accepted. {problem} Correct it."
                return refuse("arguments", text)
            return self._report(arguments)
        if problem:
            return refuse("arguments", f"Nothing was done. {problem}")
        if tool.kind == "search":
            heading, text = self._runbook.search(arguments["words"])
            return self._end("call", name, arguments, text, heading=heading)
        if tool.kind == "repair":
            return self._propose(name, arguments)
        return self._check(name, arguments)

    def _helped(self, path: str) -> bool:
        """/step lets case time pass before a call, /settle ends a repair's effects."""
        if self._helper is not None:
            try:
                self._helper.post(path, {})
            except NoAnswer, Refused:
                return False
        return True

    # Checks

    def _check(self, name: str, arguments: dict) -> Result:
        try:
            intro, lines = self._read(name, arguments)
        except Refused as error:
            text = f"The sensor refused: {escape(str(error))}"
            return self._end("call", name, arguments, text, False)
        except NoAnswer:
            more = {"no_answer": True}
            return self._end("call", name, arguments, NO_ANSWER, False, **more)
        text = "\n".join([*intro, *map(str, lines)])
        shown = [line.id for line in lines]
        result = self._end("call", name, arguments, text, shown=shown)
        self._shown.update(shown)
        return result

    def _read(self, name: str, arguments: dict) -> tuple[list[str], list[Line]]:
        """Lines without an ID, and then the lines with one."""
        get = self._sensor.get
        match name:
            case "read_health":
                answer, sensor_time = get("/health"), get("/time")["time"]
                return [], readings.health(answer, sensor_time, self._clock())
            case "read_settings":
                return [], readings.settings(get("/settings"))
            case "read_logs":
                return self._read_logs(int(arguments.get("lines", DEFAULT_LOG_LINES)))
            case "read_version":
                return [], readings.version(get("/version"))
            case "read_certificate":
                return [], readings.certificate(get("/certificate"))
            case "list_files":
                lines = readings.files(get("/files"), self._numbers)
                return [] if lines else ["The disk has no files."], lines
            case "recalculate_entropy":
                file = url_quote(arguments["file"], safe="")
                return [], readings.score(get(f"/score?file={file}"))
            case "read_traffic":
                return [], readings.traffic(get("/traffic"), self._numbers)
        raise NotImplementedError(name)

    def _read_logs(self, count: int) -> tuple[list[str], list[Line]]:
        # One more than asked for, to know whether there are older ones.
        found = self._sensor.get(f"/logs?lines={count + 1}")
        lines = readings.logs(found[-count:])
        older = "Older lines exist." if len(found) > count else "There are no others."
        return [f"The latest {len(lines)} lines, oldest first. {older}"], lines

    # Repairs

    def _propose(self, name: str, arguments: dict) -> Result:
        """The proposal, the approval and the result are separate events (R17)."""
        self._proposals += 1
        number = self._proposals
        self._log.write(
            "proposal",
            number=number,
            tool=name,
            arguments=arguments,
            case_time=self._clock(),
        )
        if self._approver is None:
            text = f"Proposal {number} was not approved, so nothing was done."
            more = {"reason": "not_approved", "proposal": number}
            return self._end("refusal", name, arguments, text, False, **more)
        self._log.write(
            "approval", proposal=number, by=self._approver, case_time=self._clock()
        )

        more = {"proposal": number}
        ok, text = True, f"Proposal {number} was approved and run. "
        try:
            text += f"The sensor answered: {self._repair(name, arguments)}"
            answered = True
        except Refused as error:
            ok, text = False, f"{text}The sensor refused: {escape(str(error))}"
            answered = True
        except NoAnswer:
            answered = False
        if not (answered and self._helped("/settle")):
            ok, more["no_answer"] = False, True
            text = (
                f"Proposal {number} was approved, but the sensor did not answer. It is "
                "not known whether anything was done."
            )
        return self._end("call", name, arguments, text, ok, **more)

    def _repair(self, name: str, arguments: dict) -> str:
        post = self._sensor.post
        match name:
            case "delete_file":
                post("/delete", {"path": arguments["path"]})
                return f"deleted {quote(arguments['path'], None)}"
            case "change_setting":
                [setting] = arguments
                value = post("/settings", arguments)[setting]
                return f"{setting} is now {readings.setting(value)}"
            case "renew_certificate":
                return escape(post("/renew", {})["message"])
            case "upgrade":
                return escape(post("/upgrade", arguments)["message"])
            case "roll_back":
                return escape(post("/rollback", {})["message"])
            case "restart_service":
                service = post("/restart", arguments)["restarted"]
                return f"restarted the {service} service"
        raise NotImplementedError(name)

    # The end

    def _report(self, report: dict) -> Result:
        report = {**report, "evidence_verified": self._is_verified(report["evidence"])}
        text = "The report was accepted. The work has ended."
        result = self._end("report", "report", report, text)
        self._ended = True
        return result

    def _is_verified(self, evidence: list[str]) -> bool:
        """Every cited ID was shown in this attempt, and there is at least one (R19)."""
        return bool(evidence) and all(
            _without_brackets(cited) in self._shown for cited in evidence
        )

    def _end(
        self,
        event: str,
        tool: str,
        arguments: dict,
        text: str,
        ok: bool = True,
        **more: object,
    ) -> Result:
        """Logs a finished call with exactly the text that the agent gets."""
        self._calls += 1
        # A report is logged as it is saved, with evidence_verified.
        name = "report" if event == "report" else "arguments"
        self._log.write(
            event,
            number=self._calls,
            tool=tool,
            **{name: arguments},
            result=text,
            ok=ok,
            **more,
            case_time=self._clock(),
            duration_ms=round((time.monotonic() - self._started) * 1000),
        )
        return Result(text, ok)


def _without_brackets(cited: str) -> str:
    if cited.startswith("[") and cited.endswith("]"):
        return cited[1:-1]
    return cited


def _problem(tool: Tool, arguments: dict) -> str | None:
    """What is wrong with the arguments, in one line."""
    error = best_match(Draft202012Validator(tool.schema).iter_errors(arguments))
    if error is not None:
        place = "".join(f"{escape(str(part))}: " for part in error.absolute_path)
        return f"{place}{escape(error.message, 300)}."
    if tool.kind == "report" and arguments["action"] == "escalate":
        if not arguments["check_first"]:
            return "check_first: it is required when action is escalate."
    return None
