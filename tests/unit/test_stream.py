"""Reading Claude Code's messages, and how an attempt ends."""

import pytest

from agent import stream
from agent.stream import Reader, Stop, ending

TOOLS = ["mcp__sensor__read_logs", "mcp__sensor__report"]
MODEL = "claude-haiku-5-5"
FIRST = {
    "type": "system",
    "subtype": "init",
    "tools": TOOLS,
    "mcp_servers": [{"name": "sensor", "status": "connected"}],
    "apiKeySource": "none",
    "model": MODEL,
    "claude_code_version": "2.1.358",
}
RESULT = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 3}
REPORT = {"event": "report", "report": {}}
CALL = {"event": "call"}


def answer(model=MODEL, **more):
    return {"type": "assistant", "message": {"model": model, "content": []}, **more}


def read(*messages, scripted=False):
    reader = Reader(tools=TOOLS, model=MODEL, version="2.1.358", scripted=scripted)
    for message in messages:
        reader.read(message)
    return reader


def test_a_normal_stream_is_read_to_its_result():
    allowed = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}}
    warning = {**allowed, "rate_limit_info": {"status": "allowed_warning"}}
    retry = {"type": "system", "subtype": "api_retry", "error": "overloaded"}
    cut = answer(error="max_output_tokens")

    reader = read(
        FIRST, allowed, answer(), warning, retry, {"type": "user"}, cut, RESULT
    )

    assert reader.first is FIRST
    assert reader.result is RESULT


def test_the_order_of_the_tools_and_the_date_of_the_model_do_not_matter():
    dated = f"{MODEL}-20261001"
    read({**FIRST, "tools": TOOLS[::-1], "model": dated}, answer(dated))


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"tools": [*TOOLS, "Bash"]}, r"extra \['Bash'\], missing \[\]"),
        ({"tools": TOOLS[:1]}, r"missing \['mcp__sensor__report'\]"),
        ({"tools": [*TOOLS, TOOLS[0]]}, "the tools differ"),
        ({"mcp_servers": []}, r"the tool servers are \[\]"),
        ({"mcp_servers": [{"name": "sensor", "status": "failed"}]}, "failed"),
        (
            {"mcp_servers": [*FIRST["mcp_servers"], {"name": "x", "status": "y"}]},
            "the tool servers are",
        ),
        ({"apiKeySource": "ANTHROPIC_API_KEY"}, "the API key source is"),
        ({"apiKeySource": None}, "the API key source is None"),
        ({"model": "claude-haiku-5-5-turbo"}, "the model is"),
        ({"model": None}, "the model is None"),
        ({"claude_code_version": "2.1.359"}, "the Claude Code version is"),
        ({"scripted": True}, "do not mix"),
    ],
)
def test_a_wrong_first_message_stops_the_attempt(change, said):
    with pytest.raises(Stop, match=said) as stopped:
        read({**FIRST, **change})
    assert stopped.value.reason == stream.WRONG_SETUP


def test_claude_must_list_its_tools_before_anything_else():
    with pytest.raises(Stop, match="did not list its tools first"):
        read(answer())


def test_a_rehearsal_accepts_only_scripted_messages():
    read({**FIRST, "scripted": True}, scripted=True)
    with pytest.raises(Stop, match="do not mix"):
        read(FIRST, scripted=True)


LIMIT = {"type": "rate_limit_event"}


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        ({**LIMIT, "rate_limit_info": {"status": "rejected"}}, stream.USAGE_LIMIT),
        (
            {
                **LIMIT,
                "rate_limit_info": {
                    "status": "allowed_warning",
                    "overageEnabled": True,
                },
            },
            stream.USAGE_LIMIT,
        ),
        (answer(error="rate_limit"), stream.USAGE_LIMIT),
        (
            {
                "type": "system",
                "subtype": "api_retry",
                "usage_limit": {"rate_limit_type": "seven_day"},
            },
            stream.USAGE_LIMIT,
        ),
        ({**RESULT, "is_error": True, "api_error_status": 429}, stream.USAGE_LIMIT),
        ({**RESULT, "is_error": True, "api_error_status": 500}, stream.BROKEN),
        (
            {**RESULT, "subtype": "error_during_execution", "is_error": True},
            stream.BROKEN,
        ),
        ({**RESULT, "permission_denials": [{"tool_name": "x"}]}, stream.BROKEN),
        ({"type": "system", "subtype": "permission_denied"}, stream.BROKEN),
        (answer("<synthetic>", error="server_error"), stream.BROKEN),
        (answer("claude-opus-5-6"), stream.WRONG_SETUP),
    ],
)
def test_a_problem_later_stops_the_attempt_with_its_reason(message, reason):
    with pytest.raises(Stop) as stopped:
        read(FIRST, message)
    assert stopped.value.reason == reason


def test_the_turn_limit_is_not_a_problem():
    read(FIRST, {**RESULT, "subtype": "error_max_turns", "is_error": True})


def test_the_models_that_answered_are_listed_with_their_full_names():
    dated = f"{MODEL}-20261001"

    assert stream.models([FIRST, answer(dated), answer(dated), RESULT]) == [dated]
    assert stream.models([FIRST, RESULT]) == []


# Every ending


@pytest.mark.req("R18")
@pytest.mark.parametrize(
    ("events", "reason", "expected"),
    [
        ([CALL, REPORT], None, ("finished", None)),
        ([CALL], None, ("no report", None)),
        ([], None, ("no report", None)),
        # A report that was not accepted is a refusal.
        ([{"event": "refusal", "tool": "report"}], None, ("no report", None)),
        ([CALL], stream.USAGE_LIMIT, ("INVALID", "usage limit")),
        ([CALL], stream.BROKEN, ("INVALID", "broken environment")),
        ([CALL], stream.BY_HAND, ("INVALID", "stopped by hand")),
        ([], stream.WRONG_SETUP, ("INVALID", "wrong setup")),
        # The work ended with the report, so what comes later changes nothing.
        ([CALL, REPORT], stream.USAGE_LIMIT, ("finished", None)),
        ([CALL, REPORT], stream.BY_HAND, ("finished", None)),
        # These two spoil the report.
        ([CALL, REPORT], stream.WRONG_SETUP, ("INVALID", "wrong setup")),
        (
            [{**CALL, "no_answer": True}, REPORT],
            None,
            ("INVALID", "no answer from the sensor"),
        ),
    ],
)
def test_every_ending(events, reason, expected):
    assert ending(events, Stop(reason, "") if reason else None) == expected
