"""Which saved attempts are replayed, and what counts as passed."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agent import replay_saved, saving

WORK = Path(__file__).resolve().parents[2]
CONDITIONS = ("with_runbook", "without_runbook")
COMMIT = "81aa913d75702c14b5da0834f43ad325558564b0"
FILES = {
    "prompt": "agent/prompt.md",
    "tools": "agent/tools/catalog.py",
    "runbook": "RUNBOOK.md",
    "case": "cases/practice/practice-01/case.json",
}


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(replay_saved, "ROOT", tmp_path)
    for file in FILES.values():
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text("as it was")
    return tmp_path


def save(project, name, **changes):
    details = {
        "ending": "finished",
        "checksums": saving.checksums(project, project / FILES["case"]),
        "commit": COMMIT,
        "uncommitted_changes": False,
        **changes,
    }
    files = {"log.jsonl": "{}\n", "details.json": json.dumps(details)}
    saving.save(project / "results" / "practice" / name, files)


def chosen(name, runbook):
    log = f"results/practice/{name}/log.jsonl"
    return ("replay", name, FILES["case"], runbook, log)


def choose():
    return list(replay_saved.choose("practice-01", "results"))


def test_attempts_that_fit_are_replayed_in_their_own_condition(project):
    save(project, "practice-01-with_runbook-1")
    save(project, "practice-01-without_runbook-1")
    save(project, "practice-011-with_runbook-1")

    assert choose() == [
        chosen("practice-01-with_runbook-1", "yes"),
        chosen("practice-01-without_runbook-1", "no"),
    ]


@pytest.mark.parametrize("changed", FILES)
def test_an_attempt_from_before_a_change_is_skipped(project, changed):
    save(project, "practice-01-with_runbook-1")
    (project / FILES[changed]).write_text("changed")

    assert choose() == [
        (
            "skip",
            "practice-01-with_runbook-1",
            f"changed since it was made: {changed}. It was made at commit {COMMIT}",
        )
    ]


def test_only_the_attempts_from_before_a_change_are_skipped(project):
    save(project, "practice-01-with_runbook-1", uncommitted_changes=True)
    for changed in ("prompt", "tools"):
        (project / FILES[changed]).write_text("changed")
    save(project, "practice-01-with_runbook-2")

    assert choose() == [
        (
            "skip",
            "practice-01-with_runbook-1",
            "changed since it was made: prompt, tools. It was made at commit "
            f"{COMMIT}, with uncommitted changes",
        ),
        chosen("practice-01-with_runbook-2", "yes"),
    ]


def test_an_invalid_attempt_or_one_without_details_is_skipped(project):
    save(project, "practice-01-with_runbook-1", ending="INVALID")
    save(project, "practice-01-with_runbook-2")
    folder = project / "results" / "practice" / "practice-01-with_runbook-2"
    (folder / "details.json").unlink()
    save(project, "practice-01-with_notes-1")

    assert choose() == [
        ("skip", "practice-01-with_notes-1", "its name has no condition"),
        ("skip", "practice-01-with_runbook-1", "it is INVALID"),
        ("skip", "practice-01-with_runbook-2", "it has no details.json"),
    ]


@pytest.mark.parametrize("case", ["", "practice-99", "../practice/practice-01", "*"])
def test_an_unknown_case_is_refused(project, case):
    with pytest.raises(SystemExit, match="There is no case"):
        list(replay_saved.choose(case, "results"))


@pytest.fixture
def replay(project, tmp_path_factory):
    """Runs the real script. Its docker makes the real choice, and its sensors only note
    what happens to them.
    """
    scripts = project / "scripts"
    scripts.mkdir()
    shutil.copy(WORK / "scripts" / "replay.sh", scripts)
    commands = tmp_path_factory.mktemp("commands")
    choice = (
        "import sys; from pathlib import Path; from agent import replay_saved; "
        f"replay_saved.ROOT = Path({str(project)!r}); replay_saved.main()"
    )
    docker = f"""#!/bin/sh
while [ "$1" != agent.replay_saved ]; do shift; done
shift
cd '{WORK}' && exec '{sys.executable}' -c "{choice}" "$@"
"""
    attempt = """#!/bin/sh
echo "$1 $4" | sed 's/ $//' >>done.txt
[ "$1" != replay ] || { cat >/dev/null; exit "$SAME"; }
"""
    for file, text in {
        commands / "docker": docker,
        scripts / "attempt.sh": attempt,
    }.items():
        file.write_text(text)
        file.chmod(0o755)

    def run(*, same=True):
        (project / "done.txt").write_text("")
        path = f"{commands}:{os.environ['PATH']}"
        settings = {"CASE": "practice-01", "PATH": path, "SAME": str(int(not same))}
        answer = subprocess.run(
            [scripts / "replay.sh"],
            env={**os.environ, **settings},
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
        )
        assert answer.stderr == ""
        done = (project / "done.txt").read_text().splitlines()
        return answer.returncode, done, answer.stdout.splitlines()

    return run


def test_every_chosen_attempt_gets_its_own_sensor_and_a_difference_fails(
    project, replay
):
    save(project, "practice-01-with_runbook-1")
    save(project, "practice-01-with_runbook-2", ending="INVALID")
    save(project, "practice-01-without_runbook-1")
    logs = [f"results/practice/practice-01-{name}-1/log.jsonl" for name in CONDITIONS]

    code, done, said = replay()

    assert code == 0
    assert done == [
        step for log in logs for step in ("start", f"replay {log}", "remove")
    ]
    assert said == [
        "practice-01-with_runbook-1: replaying",
        "practice-01-with_runbook-2: skipped, it is INVALID",
        "practice-01-without_runbook-1: replaying",
        "2 replayed, 0 failed, 1 skipped",
    ]
    code, done, said = replay(same=False)
    assert (code, len(done), said[-1]) == (1, 6, "2 replayed, 2 failed, 1 skipped")


def test_if_all_are_skipped_nothing_has_passed(project, replay):
    save(project, "practice-01-with_runbook-1", ending="INVALID")

    code, done, said = replay()

    assert (code, done) == (1, [])
    assert said[-1] == "Nothing was replayed. All 1 saved attempts were skipped."


def test_without_any_saved_attempt_it_says_so_and_fails(replay):
    said = ["There is no saved attempt at practice-01 in results."]
    assert replay() == (1, [], said)
