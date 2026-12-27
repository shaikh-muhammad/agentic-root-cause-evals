"""Reads what Claude Code prints during an attempt, and decides how the attempt ended.

The messages are those of "--output-format stream-json". Anything that would make the
attempt invalid stops it at once.
"""

import re

FINISHED, NO_REPORT, INVALID = "finished", "no report", "INVALID"

# Why an attempt is INVALID.
NO_ANSWER = "no answer from the sensor"
USAGE_LIMIT = "usage limit"
BROKEN = "broken environment"
WRONG_SETUP = "wrong setup"
BY_HAND = "stopped by hand"

# Claude Code writes messages about its own errors with this model name.
NO_MODEL = "<synthetic>"
# The answer was cut off. That is the model's own doing, and it can go on.
NOT_AN_ERROR = (None, "max_output_tokens")


class Stop(Exception):
    """The attempt must stop now."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason, self.detail = reason, detail


class Reader:
    def __init__(
        self, *, tools: list[str], model: str, version: str, scripted: bool = False
    ) -> None:
        """The tools are the only ones that Claude may have, by their full names."""
        self._tools, self._model, self._version = tools, model, version
        self._scripted = scripted
        self.first: dict | None = None
        self.result: dict | None = None

    def read(self, message: dict) -> None:
        kind = message.get("type")
        if message.get("scripted", False) is not self._scripted:
            raise Stop(WRONG_SETUP, "scripted and real messages do not mix")
        _look_for_usage_limit(message)
        if kind == "system" and message.get("subtype") == "init":
            self._check_setup(message)
            self.first = message
        elif kind != "system" and self.first is None and kind != "rate_limit_event":
            raise Stop(WRONG_SETUP, "Claude did not list its tools first")
        elif kind == "system" and message.get("subtype") == "permission_denied":
            raise Stop(BROKEN, "Claude Code refused a tool call")
        elif kind == "assistant":
            self._check_answer(message)
        elif kind == "result":
            self.result = message
            _check_result(message)

    def _check_setup(self, message: dict) -> None:
        tools = message.get("tools", [])
        listed = message.get("mcp_servers", [])
        servers = [(server.get("name"), server.get("status")) for server in listed]
        problems = []
        if sorted(tools) != sorted(self._tools):
            more = sorted(set(tools) - set(self._tools))
            missing = sorted(set(self._tools) - set(tools))
            problems.append(f"the tools differ: extra {more}, missing {missing}")
        if servers != [("sensor", "connected")]:
            problems.append(f"the tool servers are {servers}")
        if message.get("apiKeySource") != "none":
            problems.append(f"the API key source is {message.get('apiKeySource')!r}")
        if not self._is_right(message.get("model")):
            problems.append(f"the model is {message.get('model')!r}")
        if message.get("claude_code_version") != self._version:
            version = message.get("claude_code_version")
            problems.append(f"the Claude Code version is {version!r}")
        if problems:
            raise Stop(WRONG_SETUP, "; ".join(problems))

    def _check_answer(self, message: dict) -> None:
        if message.get("error") not in NOT_AN_ERROR:
            raise Stop(BROKEN, f"Claude Code reports {message['error']!r}")
        model = message["message"].get("model")
        if model != NO_MODEL and not self._is_right(model):
            raise Stop(WRONG_SETUP, f"an answer came from the model {model!r}")

    def _is_right(self, model: str | None) -> bool:
        """The API can add the date of the release to the name."""
        return re.fullmatch(rf"{re.escape(self._model)}(-\d{{8}})?", model or "")


def _look_for_usage_limit(message: dict) -> None:
    info = message.get("rate_limit_info") or {}
    if info.get("overageEnabled") or info.get("isUsingOverage"):
        raise Stop(USAGE_LIMIT, "usage credits are turned on")
    if (
        info.get("status") == "rejected"
        or message.get("usage_limit")
        or (message.get("type") == "assistant" and _is_limit(message.get("error")))
        or (message.get("is_error") and message.get("api_error_status") == 429)
    ):
        raise Stop(USAGE_LIMIT, "Claude Code reports a usage limit")


def _is_limit(error: str | None) -> bool:
    return error in ("rate_limit", "billing_error")


def _check_result(message: dict) -> None:
    if message.get("permission_denials"):
        raise Stop(BROKEN, "Claude Code refused a tool call")
    # Reaching the turn limit is an ending like any other.
    if message.get("is_error") and message.get("subtype") != "error_max_turns":
        status = message.get("api_error_status")
        raise Stop(BROKEN, f"Claude Code ended with {message['subtype']}, {status}")


def ending(events: list[dict], stop: Stop | None) -> tuple[str, str | None]:
    """How the attempt ended, and why if it is INVALID. The events are the tool log.

    An accepted report ends the work, so a limit that comes later changes nothing. But
    a sensor that did not answer, or a wrong setup, spoils the report too.
    """
    if stop is not None and stop.reason == WRONG_SETUP:
        return INVALID, WRONG_SETUP
    if has_no_answer(events):
        return INVALID, NO_ANSWER
    if any(event["event"] == "report" for event in events):
        return FINISHED, None
    if stop is not None:
        return INVALID, stop.reason
    return NO_REPORT, None


def models(messages: list[dict]) -> list[str]:
    """The full names of the models that answered. It should be one."""
    answers = [m.get("message") for m in messages if m.get("type") == "assistant"]
    return sorted(
        {answer["model"] for answer in answers if answer and "model" in answer}
    )


def has_no_answer(events: list[dict]) -> bool:
    return any(event.get("no_answer") for event in events)
