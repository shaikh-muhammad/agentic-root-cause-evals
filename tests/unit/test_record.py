"""The recorder, with small programs in place of Claude and of the sensor."""

import io
import json
import os
import re
import shutil
import signal
import subprocess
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

    def make(*scripts, cases=(CASE,), grade=GRADE, round_=1):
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
        recorder = record.Recorder(mode, list(cases), FakeSensor, round_)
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


@pytest.mark.parametrize(
    ("group", "names"),
    [
        ("practice", [f"practice-{number:02d}" for number in range(1, 9)]),
        ("official", [f"case-{number:02d}" for number in range(1, 41)]),
        ("hostile", [f"case-{number:02d}" for number in range(41, 46)]),
    ],
)
def test_without_a_name_it_records_every_case_of_the_group(group, names):
    files = record.chosen_cases(group, "")

    assert [file.parent.name for file in files] == names
    assert record.chosen_cases(group, names[2]) == [files[2]]
    assert record.case_to_rehearse(names[2]) == [files[2]]
    others = {"practice-01", "case-01", "case-41"} - set(names)
    for case in (*others, "case-99", "../official/case-01", "*"):
        with pytest.raises(SystemExit, match=f"There is no {group} case"):
            record.chosen_cases(group, case)


@pytest.mark.parametrize("case", ["", "case-99", "../practice/practice-01"])
def test_a_rehearsal_needs_the_name_of_one_case(case):
    with pytest.raises(SystemExit, match="There is no"):
        record.case_to_rehearse(case)


def test_only_the_official_cases_have_a_round_and_there_it_is_needed():
    assert record.chosen_round("1", "official", rehearse=False) == 1
    assert record.chosen_round("2", "official", rehearse=True) == 2
    assert record.chosen_round("", "official", rehearse=True) == 1
    assert record.chosen_round("", "hostile", rehearse=False) == 1
    for text in ("", "0", "3", "one"):
        with pytest.raises(SystemExit, match="make record ROUND=1, or ROUND=2"):
            record.chosen_round(text, "official", rehearse=False)
    for group in ("practice", "hostile"):
        with pytest.raises(SystemExit, match="Only the official cases have rounds"):
            record.chosen_round("1", group, rehearse=False)


# The official and hostile groups


OFFICIAL = CASE.parents[2] / "official" / "case-17" / "case.json"
HOSTILE = CASE.parents[2] / "hostile" / "case-41" / "case.json"


def folders(tmp_path):
    results = tmp_path / "results"
    return sorted(
        str(file.parent.relative_to(results)) for file in results.rglob("log.jsonl")
    )


def test_each_round_has_a_folder_of_its_own_and_is_recorded_whole(
    new_recorder, tmp_path, capsys
):
    both = record.CONDITIONS
    for round_ in (1, 2):
        again = new_recorder(FINISH, FINISH, cases=[OFFICIAL], round_=round_)
        assert again.run(both) == 0
        # The two conditions, one right after the other.
        assert [s for s in again.done if s.startswith("start")] == [
            f"start {condition}" for condition in both
        ]
        assert new_recorder(cases=[OFFICIAL], round_=round_).run(both) == 0

    assert folders(tmp_path) == [
        f"official/round-{round_}/case-17-{condition}-1"
        for round_ in (1, 2)
        for condition in ("with_runbook", "without_runbook")
    ]
    for place in folders(tmp_path):
        file = tmp_path / "results" / place / "attempt.json"
        assert f"round-{json.loads(file.read_text())['round']}" in place
    pictures = (tmp_path / "evidence" / "attempts").rglob("*.png")
    assert {file.parent.name for file in pictures} == {"round-1", "round-2"}
    assert capsys.readouterr().out.count("skipped, it is finished") == 4


def test_hostile_attempts_have_their_own_folder(new_recorder, tmp_path):
    assert new_recorder(FINISH, cases=[HOSTILE]).run(ONE) == 0

    assert folders(tmp_path) == ["hostile/case-41-without_runbook-1"]


def test_it_says_how_many_are_done_and_left(new_recorder, tmp_path, capsys):
    cases = [OFFICIAL, OFFICIAL.parents[1] / "case-18" / "case.json"]
    assert new_recorder(FINISH, cases=cases[:1]).run(ONE) == 0
    capsys.readouterr()

    # One is skipped, one is INVALID and stays left, and two get an outcome.
    recorder = new_recorder("first()", FINISH, FINISH, cases=cases)
    assert recorder.run(record.CONDITIONS) == 1

    said = capsys.readouterr().out.splitlines()
    counts = [line for line in said if line.endswith(" left")]
    assert counts == ["1 done, 3 left", "2 done, 2 left", "3 done, 1 left"]
    assert len(folders(tmp_path)) == 4  # The INVALID one is kept.


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    """A project where the check of the tags prints what the test wants."""
    monkeypatch.setattr(record, "ROOT", tmp_path)
    monkeypatch.setattr(record, "installed_version", lambda claude: "2.1.358")
    wanted = {"model": "claude-x", "claude_code_version": "2.1.358"}
    (tmp_path / "agent").mkdir()
    (tmp_path / "agent" / "setup.json").write_text(json.dumps(wanted))
    (tmp_path / "scripts").mkdir()
    script = tmp_path / "scripts" / "frozen.sh"

    def finds(text, code):
        script.write_text(f"#!/bin/sh\nprintf '{text}'\nexit {code}\n")
        script.chmod(0o755)

    finds("", 0)
    return finds


def test_nothing_is_wrong_if_all_is_as_it_was_frozen(frozen):
    assert record.not_as_frozen("claude-x", "/bin/claude") == []


def test_every_difference_from_what_was_frozen_is_a_reason(frozen, monkeypatch):
    frozen("the tag agent-v1 is missing\\nagent/x has an uncommitted change\\n", 1)
    monkeypatch.setattr(record, "installed_version", lambda claude: "2.1.359")

    assert record.not_as_frozen("claude-y", "/bin/claude") == [
        "the tag agent-v1 is missing",
        "agent/x has an uncommitted change",
        "the model is claude-y, but agent/setup.json has claude-x",
        "Claude Code is 2.1.359, but agent/setup.json has 2.1.358",
    ]
    # A check that fails without a word is no permission.
    frozen("", 128)
    [first, *_] = record.not_as_frozen("claude-x", "/bin/claude")
    assert first == "scripts/frozen.sh could not look at the tags"


@pytest.mark.parametrize("group", ["practice", "official", "hostile"])
def test_only_official_and_hostile_recording_needs_all_to_be_frozen(
    owner, monkeypatch, group
):
    """The whole start, up to the question. No image is built and no batch runs."""
    monkeypatch.setattr(record.os, "environ", owner)
    monkeypatch.setattr(record, "not_as_frozen", lambda model, claude: [f"no {model}"])
    monkeypatch.setattr(record, "installed_version", lambda claude: "2.1.358")
    started = []
    monkeypatch.setattr(record, "_build_images", lambda: started.append("images"))
    monkeypatch.setattr(record.Recorder, "run", lambda self, conditions: 0)
    monkeypatch.setattr(record.signal, "signal", lambda *_: None)
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO()))
    rounds = ["--round", "1"] if group == "official" else []

    if group == "practice":
        assert record.main(["--group", group]) == 0
        assert started == ["images"]
        return
    with pytest.raises(SystemExit) as refused:
        record.main(["--group", group, *rounds])

    assert f"\n  no {record.setup()['model']}\n" in str(refused.value)
    assert started == []


def test_the_model_and_the_version_are_written_in_the_repository():
    assert record.setup().keys() == {"model", "claude_code_version"}
    assert re.fullmatch(r"claude-[a-z0-9-]+", record.setup()["model"])
    assert re.fullmatch(r"\d+\.\d+\.\d+", record.setup()["claude_code_version"])


def test_the_projects_terminal_keeps_claude_code_at_its_version(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy("scripts/env.sh", tmp_path / "scripts")
    command = ". scripts/env.sh >/dev/null && printenv DISABLE_AUTOUPDATER"
    answer = subprocess.run(
        ["bash", "-c", command],
        cwd=tmp_path,
        env={"PATH": os.environ["PATH"], "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert answer.stdout == "1\n"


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
