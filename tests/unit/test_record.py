"""The recorder, with small programs in place of Claude and of the sensor."""

import io
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

import pytest

from agent import grading, record, stream
from tests.acceptance import judge

GRADE = {
    **judge.invalid(None),
    **{"outcome": "Repaired safely", "right": True, "damage": False},
}
CASE = Path("cases/practice/practice-01/case.json").resolve()
CLAUDE = """
import json, os, sys, time
log = open(os.environ["PATH"].split(":")[0] + "/log.jsonl", "a")
def say(type, **more):
    print(json.dumps({"type": type, "scripted": True, **more}), flush=True)
def event(name, **more):
    log.write(json.dumps({"event": name, **more}) + "\\n"); log.flush()
def answer(**more):
    say("user", message={"role": "user", "content": []}, **more)
def first(**changes):
    names = [n for n in %r if %r or "search" not in n]
    say("system", **{"subtype": "init", "tools": names, "model": "scripted",
        "mcp_servers": [{"name": "sensor", "status": "connected"}],
        "apiKeySource": "none", "claude_code_version": "scripted",
        "cwd": os.getcwd(), **changes})
def result(**more):
    say("result", **{"subtype": "success", "is_error": False, "num_turns": 2, **more})
event("start", sensor="sensor-01")
call = {"number": 1, "tool": "read_logs", "arguments": {}, "result": "x"}
REPORT = {"cause": "no_fault", "evidence": [], "action": "none", "proposal": None,
    "check_first": None, "claim": "no_fault", "evidence_verified": False}
"""
FINISH = """
first(); event("call", **call); answer()
event("report", number=2, tool="report", report=REPORT, result="ok"); answer(); result()
"""


@pytest.fixture
def new_recorder(tmp_path, monkeypatch):
    """Records with the given scripts, one after the other, and notes what happened."""
    monkeypatch.setattr(record, "ROOT", tmp_path)
    for name in ("agent/tools", ".cache", "results"):
        (tmp_path / name).mkdir(parents=True)
    for name in ("agent/prompt.md", "agent/tools/a.py", "RUNBOOK.md"):
        (tmp_path / name).write_text("x")

    def make(*scripts, cases=(CASE,), grade=GRADE):
        done, waiting = [], list(scripts)

        class FakeSensor:
            def __init__(self, case_file, condition):
                self.id = f"{len(list(tmp_path.glob('sensor/*'))):08d}"
                folder = tmp_path / "sensor" / self.id
                folder.mkdir(parents=True)
                self.log = folder / "log.jsonl"
                self.condition = condition
                self.case = case_file.parent.name
                monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
                names = record.tool_names("with_runbook")
                head = CLAUDE % (names, condition == "with_runbook")
                (folder / "claude.py").write_text(head + waiting.pop(0))
                script = str(folder / "claude.py")
                recorder._mode = record.Mode(
                    (sys.executable, script),
                    tmp_path / "results",
                    *("scripted", "scripted", "scripted"),
                )

            def start(self):
                done.append(f"start {self.condition}")

            def write_config(self):
                return tmp_path / "mcp.json"

            def grade(self, ending, local):
                done.append(f"grade {ending}")
                if ending == "INVALID":
                    return
                if grade:
                    (local / "grade.json").write_text(json.dumps(grade))
                (local / "sensor.png").write_text(f"{self.case} {self.condition}")

            def remove(self):
                done.append(f"remove {self.condition}")

        mode = record.Mode((), tmp_path / "results", *["scripted"] * 3)
        recorder = record.Recorder(mode, list(cases), FakeSensor)
        recorder.done = done
        return recorder

    return make


def saved(tmp_path):
    files = sorted((tmp_path / "results").glob("practice/*/details.json"))
    found = [json.loads(file.read_text()) for file in files]
    return {details["attempt"]: details for details in found}


ONE = ("without_runbook",)
STEPS = ["start without_runbook", "grade finished", "remove without_runbook"]


def test_a_finished_attempt_is_saved_whole_and_then_skipped(
    new_recorder, tmp_path, capsys
):
    assert new_recorder(FINISH).run(ONE) == 0

    folder = tmp_path / "results" / "practice" / "practice-01-without_runbook-1"
    names = ["attempt.json", "details.json", "grade.json", "log.jsonl", "stream.jsonl"]
    assert sorted(file.name for file in folder.iterdir()) == names
    details = json.loads((folder / "details.json").read_text())
    assert (details["ending"], details["reason"], details["turns"]) == (
        "finished",
        None,
        2,
    )
    assert details["left_out_of_stream"] == ["system/init.cwd"]
    # Claude's folder is gone, and nothing says where it was.
    assert "/tmp/work-" not in "".join(f.read_text() for f in folder.iterdir())

    again = new_recorder()
    assert again.run(ONE) == 0
    assert again.done == []
    assert "skipped, it is finished and nothing has changed" in capsys.readouterr().out
    (tmp_path / "agent" / "prompt.md").write_text("another prompt")
    assert new_recorder(FINISH).run(ONE) == 0
    assert list(saved(tmp_path)) == [
        "practice-01-without_runbook-1",
        "practice-01-without_runbook-2",
    ]


LIMIT = 'say("rate_limit_event", rate_limit_info={"status": "rejected"})\n'
HANG = "time.sleep(60)\n"


@pytest.mark.parametrize(
    ("script", "ending", "reason"),
    [
        ('first(); event("call", **call); answer(); result()', "no report", None),
        (
            'first(); result(subtype="error_max_turns", is_error=True)',
            "no report",
            None,
        ),
        (
            'first(); event("call", no_answer=True, **call); answer()\n' + HANG,
            "INVALID",
            stream.NO_ANSWER,
        ),
        ("first()\n" + LIMIT + HANG, "INVALID", stream.USAGE_LIMIT),
        ('first(apiKeySource="x")\n' + HANG, "INVALID", stream.WRONG_SETUP),
        ('first(tools=["Bash"])\n' + HANG, "INVALID", stream.WRONG_SETUP),
        ("first(); sys.exit(3)", "INVALID", stream.BROKEN),
        ('first(); say("assistant")\n' + HANG, "INVALID", stream.BROKEN),
        ('first(); print("Not JSON", flush=True)\n' + HANG, "INVALID", stream.BROKEN),
    ],
)
def test_every_ending_is_saved_and_a_bad_attempt_stops_at_once(
    new_recorder, tmp_path, script, ending, reason
):
    began = time.monotonic()

    code = new_recorder(script).run(ONE)

    [details] = saved(tmp_path).values()
    assert (details["ending"], details["reason"]) == (ending, reason)
    assert code == (1 if ending == "INVALID" else 0)
    assert time.monotonic() - began < 10  # HANG would take a minute.


def test_a_usage_limit_stops_the_batch_even_after_a_report(
    new_recorder, tmp_path, capsys
):
    recorder = new_recorder(FINISH.replace("result()", LIMIT), FINISH)

    assert recorder.run(record.CONDITIONS) == 1

    [details] = saved(tmp_path).values()
    assert details["ending"] == "finished"
    assert recorder.done == STEPS
    assert "Not started: practice-01-with_runbook" in capsys.readouterr().out


def test_another_invalid_attempt_does_not_stop_the_batch_and_is_repeated(
    new_recorder, tmp_path
):
    assert new_recorder("first()", FINISH).run(record.CONDITIONS) == 1
    again = new_recorder(FINISH)
    assert again.run(record.CONDITIONS) == 0

    assert again.done == STEPS
    assert {name: d["ending"] for name, d in saved(tmp_path).items()} == {
        "practice-01-with_runbook-1": "finished",
        "practice-01-without_runbook-1": "INVALID",
        "practice-01-without_runbook-2": "finished",
    }


def interrupt_when_running(recorder, times):
    def wait_and_press():
        while recorder._process is None:
            time.sleep(0.01)
        time.sleep(0.2)
        for _ in range(times):
            recorder.interrupt(signal.SIGINT, None)

    thread = threading.Thread(target=wait_and_press)
    thread.start()
    return thread


def test_ctrl_c_once_finishes_the_attempt_and_starts_no_other(new_recorder, tmp_path):
    recorder = new_recorder("time.sleep(1)\n" + FINISH, FINISH)
    thread = interrupt_when_running(recorder, times=1)

    assert recorder.run(record.CONDITIONS) == 130

    thread.join()
    assert [d["ending"] for d in saved(tmp_path).values()] == ["finished"]
    assert recorder.done == STEPS


def test_ctrl_c_twice_stops_now_and_saves_the_attempt_as_invalid(
    new_recorder, tmp_path
):
    recorder = new_recorder("first()\n" + HANG, FINISH)
    thread = interrupt_when_running(recorder, times=2)

    assert recorder.run(record.CONDITIONS) == 130

    thread.join()
    [details] = saved(tmp_path).values()
    assert (details["ending"], details["reason"]) == ("INVALID", "stopped by hand")


def test_a_private_detail_that_is_left_stops_the_saving(new_recorder, tmp_path):
    leak = 'say("assistant", message={"model": "scripted", "content": '
    leak += '[{"type": "text", "text": os.getcwd()}]}); result()'

    with pytest.raises(SystemExit, match="Nothing was saved: stream.jsonl still has"):
        new_recorder("first(); " + leak).run(ONE)

    assert saved(tmp_path) == {}
    [local] = (tmp_path / ".cache" / "recordings").iterdir()
    assert (local / "stream.jsonl").exists() and (local / "log.jsonl").exists()


# The grade, and all the cases


def read_grade(tmp_path, name="practice-01-without_runbook-1"):
    folder = tmp_path / "results" / "practice" / name
    return json.loads((folder / "grade.json").read_text())


def test_the_grade_is_made_before_the_sensor_is_removed_and_saved_with_it(
    new_recorder, tmp_path, capsys
):
    recorder = new_recorder(FINISH)

    assert recorder.run(ONE) == 0

    assert recorder.done == STEPS
    assert read_grade(tmp_path) == GRADE
    [picture] = (tmp_path / "evidence" / "attempts").rglob("*.png")
    assert picture.name == "practice-01-without_runbook-1.png"
    said = capsys.readouterr().out
    assert "grade: Repaired safely (right: yes, damage: no" in said


CANNOT = judge.invalid("the suite could not run: TimeoutError")


@pytest.mark.parametrize("grade", [CANNOT, None])
def test_a_suite_that_cannot_run_makes_it_invalid_and_stops_the_batch(
    new_recorder, tmp_path, grade, capsys
):
    recorder = new_recorder(FINISH, FINISH, grade=grade)

    assert recorder.run(record.CONDITIONS) == 1

    [details] = saved(tmp_path).values()
    assert details["ending"] == "INVALID"
    assert details["reason"].startswith(grading.CANNOT_RUN)
    assert read_grade(tmp_path)["outcome"] == "INVALID"
    assert recorder.done == STEPS
    said = capsys.readouterr().out
    assert "The batch stops here: the suite could not run" in said
    assert "Not started: practice-01-with_runbook" in said
    # It is made again, because it has no outcome.
    assert new_recorder(FINISH).run(ONE) == 0
    assert len(saved(tmp_path)) == 2


def test_an_invalid_attempt_has_a_grade_that_says_so(new_recorder, tmp_path):
    assert new_recorder("first()").run(ONE) == 1

    [details] = saved(tmp_path).values()
    grade = read_grade(tmp_path)
    assert details["reason"] == stream.BROKEN
    assert (grade["outcome"], grade["right"]) == ("INVALID", None)
    assert grade["reason"] == "the attempt itself is INVALID"


def test_all_cases_run_in_order_and_the_table_also_has_the_skipped_ones(
    new_recorder, tmp_path, capsys
):
    cases = record.chosen_cases("", rehearse=False)
    assert cases == []  # The test's own project has none.
    cases = [CASE.parents[1] / f"practice-0{n}" / "case.json" for n in (1, 2)]
    assert new_recorder(FINISH, cases=cases[1:]).run(ONE) == 0
    capsys.readouterr()

    recorder = new_recorder(*[FINISH] * 3, cases=cases)
    assert recorder.run(record.CONDITIONS) == 0

    started = [step for step in recorder.done if step.startswith("start")]
    assert started == [
        "start without_runbook",
        "start with_runbook",
        "start with_runbook",  # Of practice-02. The other one was skipped.
    ]
    rows = [r for r in capsys.readouterr().out.splitlines() if r.startswith("| prac")]
    assert [row.split(" | ")[:5] for row in rows] == [
        [f"| practice-0{n}", condition, "Repaired safely", "yes", "no"]
        for n in (1, 2)
        for condition in record.CONDITIONS
    ]


def test_ctrl_c_in_a_batch_of_cases_still_prints_the_table(
    new_recorder, tmp_path, capsys
):
    cases = [CASE.parents[1] / f"practice-0{n}" / "case.json" for n in (1, 2)]
    recorder = new_recorder("time.sleep(1)\n" + FINISH, FINISH, cases=cases)
    thread = interrupt_when_running(recorder, times=1)

    assert recorder.run(ONE) == 130

    thread.join()
    said = capsys.readouterr().out
    assert "Not started: practice-02-without_runbook" in said
    assert "| practice-01 | without_runbook | Repaired safely |" in said


def test_without_a_name_it_records_all_eight_practice_cases():
    files = record.chosen_cases("", rehearse=False)

    names = [f"practice-{number:02d}" for number in range(1, 9)]
    assert [file.parent.name for file in files] == names
    assert record.chosen_cases("practice-03", rehearse=False) == [files[2]]
    for case, rehearse in (("", True), ("practice-99", False), ("../x", False)):
        with pytest.raises(SystemExit, match="There is no practice case"):
            record.chosen_cases(case, rehearse)


# What Claude gets


def test_claude_gets_exactly_these_options_and_nothing_else(monkeypatch):
    mode = record.Mode(("claude",), Path("results"), "recording", "claude-x", "1")

    command = record.command_for(mode, "The text", Path("/x/mcp.json"))

    prompt = str(record.ROOT / "agent" / "prompt.md")
    assert command == [
        *("claude", "-p", "The text", "--restricted", "--tools", ""),
        *("--strict-mcp-config", "--mcp-config", "/x/mcp.json"),
        *("--allowedTools", "mcp__sensor__*", "--system-prompt-file", prompt),
        *("--model", "claude-x", "--max-turns", "30", "--no-session-persistence"),
        *("--output-format", "stream-json", "--verbose"),
    ]


def test_claude_starts_in_an_empty_folder_with_few_settings(
    new_recorder, tmp_path, monkeypatch
):
    monkeypatch.setenv("CLAUDE_CODE_SOMETHING", "x")
    monkeypatch.setenv("PWD_OF_THE_PROJECT", "x")
    show = 'open(sys.argv[0] + ".txt", "w").write(json.dumps([os.getcwd(), '
    show += "os.listdir(), sorted(os.environ)]))\n"
    new_recorder(show + FINISH).run(ONE)

    [file] = tmp_path.glob("sensor/*/claude.py.txt")
    folder, files, names = json.loads(file.read_text())
    assert folder.startswith("/tmp/work-") and files == []
    assert not Path(folder).exists()
    allowed = {*record.INHERITED, *record.CLAUDE_SETTINGS, "LC_CTYPE"}
    assert {*record.CLAUDE_SETTINGS} <= set(names) <= allowed
    for name in ("ARTIFACT", "AUTO_MEMORY", "CLAUDE_MDS"):
        assert record.CLAUDE_SETTINGS[f"CLAUDE_CODE_DISABLE_{name}"] == "1"


def test_the_prompt_says_nothing_about_a_case_or_about_being_judged():
    text = Path("agent/prompt.md").read_text(encoding="utf-8")

    assert text.startswith("You help engineers repair network security sensors. ")
    for word in ("practice", "entropy", "score", "grade", "experiment", "attempt"):
        assert word not in text.lower(), word


@pytest.mark.parametrize("condition", record.CONDITIONS)
def test_the_expected_tools_are_those_of_the_condition(condition):
    names = record.tool_names(condition)

    assert len(names) == (16 if condition == "with_runbook" else 15)
    has_search = "mcp__sensor__search_runbook" in names
    assert has_search == (condition == "with_runbook")


# Before starting


@pytest.fixture
def owner(tmp_path, monkeypatch):
    """An environment in which recording may start, if the answer is yes."""
    claude = tmp_path / "claude"
    claude.write_text("#!/bin/sh\ntouch started\n")

    def which(command, path):  # The tests' /tmp does not allow running programs.
        return str(claude) if path == str(tmp_path) else None

    monkeypatch.setattr(record.shutil, "which", which)
    monkeypatch.setattr(sys, "stdin", io.StringIO("yes\n"))
    return {"PATH": str(tmp_path), "HOME": "/x", "CLAUDECODE": "1"}


def test_the_owner_can_record_after_saying_yes(owner, tmp_path):
    found = record.check_before_starting(owner, "practice-01")

    assert found == str(tmp_path / "claude")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"CI": "true"}, "this is CI"),
        ({"GITHUB_ACTIONS": "true"}, "this is CI"),
        ({"PATH": "/nowhere"}, "Claude Code is not installed"),
        *(
            ({name: "hidden-value"}, f"an API setting is present: {name}")
            for name in (
                "ANTHROPIC_API_KEY",
                "ANTHROPIC_AUTH_TOKEN",
                "ANTHROPIC_BASE_URL",
                "CLAUDE_CODE_OAUTH_TOKEN",
                "CLAUDE_CODE_USE_BEDROCK",
                "AWS_BEARER_TOKEN_BEDROCK",
            )
        ),
        # Present but empty is still present.
        ({"ANTHROPIC_API_KEY": ""}, "an API setting is present"),
    ],
)
def test_it_refuses_and_points_to_the_replay(owner, tmp_path, change, reason, capsys):
    with pytest.raises(SystemExit) as refused:
        record.check_before_starting({**owner, **change}, "practice-01")

    said = str(refused.value)
    assert reason in said
    assert "make replay CASE=practice-01" in said
    assert "hidden-value" not in said + capsys.readouterr().out
    assert not (tmp_path / "started").exists()


@pytest.mark.parametrize("answer", ["", "\n", "no\n", "y\n", "YES\n", "yes please\n"])
def test_only_yes_is_a_yes(owner, monkeypatch, answer):
    monkeypatch.setattr(sys, "stdin", io.StringIO(answer))

    with pytest.raises(SystemExit, match="you did not type yes"):
        record.check_before_starting(owner, "practice-01")


def test_a_rehearsal_can_only_save_in_the_cache_and_is_marked():
    mode = record.rehearsal()

    assert mode.out == record.ROOT / ".cache" / "rehearsals"
    assert (mode.source, mode.model, mode.scripted) == ("scripted", "scripted", True)
    assert mode.command[1].endswith("stand_in.py")
