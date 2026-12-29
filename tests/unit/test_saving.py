"""What is saved of an attempt, and what is not."""

import hashlib
import json
from pathlib import Path

import pytest
from arc_api.models import Attempt as SavedAttempt

from agent import saving

FIXTURES = Path("tests/fixtures/attempts")
SESSION = "0f8fad5b-d9cb-469f-a165-70867728950e"
RAW = [
    {
        "type": "system",
        "subtype": "init",
        "session_id": SESSION,
        "cwd": "/tmp/work-abc",
        "tools": ["mcp__sensor__report"],
        "mcp_servers": [{"name": "sensor", "status": "connected", "source": "me"}],
        "account": {"email": "someone@example.com"},
        "plugins": [{"name": "my-plugin", "path": "/home/someone/x"}],
    },
    {
        "type": "assistant",
        "message": {
            "id": "msg_0123456789",
            "model": "m",
            "content": [
                {"type": "thinking", "thinking": "Hm.", "signature": "AAAA"},
                {"type": "text", "text": "Written for someone@example.com"},
                {"type": "tool_use", "id": "toolu_1", "name": "t", "input": {"a": 1}},
                {"type": "new_kind", "secret": "x"},
            ],
        },
    },
    {"type": "brand_new_message", "secret": "hidden value"},
    {"type": "system", "subtype": "hook_started", "secret": "hidden value"},
    {"type": "result", "result": "Done in /home/someone/work", "total_cost_usd": 1},
]


def test_only_known_fields_are_saved_and_the_names_of_the_others_are_listed():
    kept, left_out = saving.kept_messages(RAW)

    assert [message["type"] for message in kept] == ["system", "assistant", "result"]
    assert kept[0] == {
        "type": "system",
        "subtype": "init",
        "tools": ["mcp__sensor__report"],
        "mcp_servers": [{"name": "sensor", "status": "connected"}],
    }
    assert kept[1]["message"]["content"] == [
        {"type": "thinking", "thinking": "Hm."},
        {"type": "text", "text": "Written for <email>"},
        {"type": "tool_use", "id": "toolu_1", "name": "t", "input": {"a": 1}},
        {"type": "new_kind"},
    ]
    assert kept[2] == {"type": "result", "result": "Done in ~/work"}
    assert left_out == sorted(
        [
            "assistant.message.content[new_kind]",
            "assistant.message.content[thinking].signature",
            "assistant.message.id",
            "brand_new_message",
            "result.total_cost_usd",
            "system/hook_started",
            "system/init.account",
            "system/init.cwd",
            "system/init.mcp_servers.source",
            "system/init.plugins",
            "system/init.session_id",
        ]
    )
    # Names only, never a value.
    for value in ("hidden", "AAAA", "someone", "my-plugin", SESSION, "msg_"):
        assert value not in json.dumps([kept, left_out])


@pytest.mark.parametrize(
    ("text", "saved"),
    [
        ("/home/someone/projects/x", "~/projects/x"),
        ('"/Users/some.one"', '"~"'),
        ("at /root/x", "at ~/x"),
        ("mail a.b+c@mail.example.org now", "mail <email> now"),
        (f"session {SESSION.upper()}.", "session <id>."),
        ("req_011CSHoEeqs5C35K2UUqR7Fy", "<id>"),
        ("sk-ant-api03-abc_DEF", "<key>"),
        # What the sensor says stays as it is.
        ("[log-0007] 10.20.0.11 files/file-0001.bin", None),
        ("rotor-assembly.enc, toolu_01AbCdEfGh", None),
    ],
)
def test_private_text_is_replaced_everywhere(text, saved):
    saved = text if saved is None else saved
    assert saving.without_private(text) == saved
    assert saving.without_private({"a": [{text: text}]}) == {"a": [{saved: saved}]}


@pytest.mark.parametrize(
    "text",
    [
        SESSION,
        "see /tmp/work-abc",
        json.dumps("a\n/tmp/work-abc"),
        "someone@example.com",
        "/home/me",
    ],
)
def test_the_last_look_finds_real_private_values(text):
    with pytest.raises(saving.PrivateDetail, match="stream.jsonl") as found:
        saving.search_for_private({"stream.jsonl": text}, RAW, "/home/me")
    assert text not in str(found.value)


def test_after_cleaning_the_last_look_finds_nothing():
    kept, left_out = saving.kept_messages(RAW)
    files = {"stream.jsonl": saving.json_lines(kept), "details.json": str(left_out)}

    saving.search_for_private(files, RAW, "/home/me")


# The API's format


def call(event, number, tool, **more):
    common = {"tool": tool, "arguments": {}, "result": f"result {number}"}
    return {"event": event, "number": number, **common, **more}


@pytest.mark.req("R16", "R17", "R19")
def test_the_attempt_file_is_what_the_api_reads():
    report = json.loads(
        (FIXTURES / "scripted-second-repair-works.json").read_text(encoding="utf-8")
    )["report"]
    setting = {"tool": "change_setting", "arguments": {"capacity": 9}}
    events = [
        {"event": "start", "sensor": "sensor-01"},
        call("call", 1, "read_logs", shown=["log-0001"]),
        call("refusal", 2, "read_logs", reason="arguments"),
        {"event": "proposal", "number": 1, **setting},
        {"event": "approval", "proposal": 1, "by": "automatic"},
        call("call", 3, "change_setting"),
        {"event": "proposal", "number": 2, **setting},
        {"event": "approval", "proposal": 2, "by": "automatic"},
        call("call", 4, "change_setting"),
        {"event": "report", "number": 5, "tool": "report", "report": report},
    ]

    made = saving.attempt_file(events, source="recording", condition="with_runbook")
    # The API takes the ID from the file's name.
    read = SavedAttempt(id="practice-01-with_runbook-1", **made)

    assert [step.result for step in read.steps] == [f"result {n}" for n in range(1, 5)]
    assert [(p.number, p.after_step) for p in read.proposals] == [(1, 2), (2, 3)]
    assert read.report.evidence_verified is True
    assert (read.source, read.round, read.condition) == ("recording", 1, "with_runbook")


def test_an_attempt_without_a_report_or_any_call_can_be_read_too():
    for events in ([], [{"event": "start", "sensor": "sensor-01"}]):
        made = saving.attempt_file(
            events, source="scripted", condition="without_runbook"
        )
        assert SavedAttempt(id="x", **made).report is None


# Folders


def test_nothing_is_ever_overwritten(tmp_path):
    assert saving.next_name(tmp_path, "case") == "case-1"
    saving.save(tmp_path / "case-1", {"log.jsonl": "first"})

    assert saving.next_name(tmp_path, "case") == "case-2"
    with pytest.raises(FileExistsError):
        saving.save(tmp_path / "case-1", {"log.jsonl": "second", "new": ""})
    assert (tmp_path / "case-1" / "log.jsonl").read_text() == "first"
    assert not (tmp_path / "case-1" / "new").exists()


NEEDED = {"checksums": {"prompt": "a", "case": "b"}, "model": "m", "version": "1"}


@pytest.mark.parametrize(
    ("ending", "change", "skipped"),
    [
        ("finished", {}, True),
        ("no report", {}, True),
        ("INVALID", {}, False),
        ("finished", {"model": "other"}, False),
        ("finished", {"version": "2"}, False),
        ("finished", {"checksums": {"prompt": "new", "case": "b"}}, False),
        ("finished", {"checksums": {"prompt": "a", "case": "new"}}, False),
    ],
)
def test_an_attempt_is_skipped_only_if_nothing_has_changed(
    tmp_path, ending, change, skipped
):
    details = json.dumps({"ending": ending, **NEEDED})
    saving.save(tmp_path / "case-with_runbook-1", {"details.json": details})

    found = saving.has_attempt(tmp_path, "case-with_runbook", {**NEEDED, **change})

    assert found == ("case-with_runbook-1" if skipped else None)
    assert saving.has_attempt(tmp_path, "case-without_runbook", NEEDED) is None


def test_anyone_can_check_the_checksums_with_sha256sum(tmp_path):
    def plain(data):
        return hashlib.sha256(data).hexdigest()

    (tmp_path / "agent" / "tools").mkdir(parents=True)
    single = {
        "prompt": tmp_path / "agent" / "prompt.md",
        "runbook": tmp_path / "RUNBOOK.md",
        "case": tmp_path / "case.json",
    }
    for name, file in single.items():
        file.write_bytes(f"the {name}\n".encode())
    for name in ("b.py", "a.py", "notes.txt"):
        (tmp_path / "agent" / "tools" / name).write_bytes(name.encode())

    found = saving.checksums(tmp_path, single["case"])

    for name in single:
        assert found[name] == plain(f"the {name}\n".encode())
    # As results/README.md says: the name and the checksum of each file, by name.
    lines = f"a.py {plain(b'a.py')}\nb.py {plain(b'b.py')}\n"
    assert found["tools"] == plain(lines.encode())


def test_every_file_that_an_attempt_depends_on_has_a_checksum(tmp_path):
    files = {
        "prompt": "agent/prompt.md",
        "tools": "agent/tools/catalog.py",
        "runbook": "RUNBOOK.md",
        "case": "case.json",
    }
    for file in files.values():
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text("before")
    before = saving.checksums(tmp_path, tmp_path / "case.json")
    assert before.keys() == files.keys()

    for name, file in files.items():
        (tmp_path / file).write_text("after")
        now = saving.checksums(tmp_path, tmp_path / "case.json")
        assert [n for n in files if now[n] != before[n]] == [name]
        (tmp_path / file).write_text("before")
