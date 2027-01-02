"""The scripts that decide what may run: what is frozen, the baseline on many cases, and
the replay of all. They are the real ones, in a small project of their own.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
COVERED = {
    "app/api/main.py": "app-v1",
    "tests/acceptance/judge.py": "app-v1",
    "RUNBOOK.md": "runbook-v1",
    "cases/history.py": "cases-v1",
    "cases/official/case-01/case.json": "cases-v1",
    "scripts/attempt.sh": "cases-v1",
    "docker-compose.yml": "cases-v1",
    "docker-compose.attempt.yml": "cases-v1",
    "tests/environment/Dockerfile": "cases-v1",
    "agent/prompt.md": "agent-v1",
    "agent/setup.json": "agent-v1",
    "agent/tools/catalog.py": "agent-v1",
}
TAGS = ("app-v1", "runbook-v1", "cases-v1", "agent-v1")


def write(folder, files):
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)


def run(folder, script, *arguments, **settings):
    answer = subprocess.run(
        [folder / "scripts" / script, *arguments],
        env={**os.environ, **settings},
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    return answer.returncode, answer.stdout.splitlines(), answer.stderr


@pytest.fixture
def git(tmp_path):
    """A project in which all is frozen and committed."""

    def git(*arguments):
        names = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
        for role in ("AUTHOR", "COMMITTER"):
            names |= {f"GIT_{role}_NAME": "x", f"GIT_{role}_EMAIL": "x@example.com"}
        command = ["git", "-c", "init.defaultBranch=main", *arguments]
        subprocess.run(
            command,
            cwd=tmp_path,
            env={**os.environ, **names},
            check=True,
            capture_output=True,
        )

    write(tmp_path, {**dict.fromkeys(COVERED, "as it was"), "README.md": "x"})
    write(tmp_path, {".gitignore": "/.cache/\n", "results/README.md": "x"})
    shutil.copy(SCRIPTS / "frozen.sh", tmp_path / "scripts")
    git("init")
    git("add", ".")
    git("commit", "-m", "All")
    for tag in TAGS:
        git("tag", tag)
    return git


def commit(git):
    git("add", ".")
    git("commit", "-m", "A change")


def test_a_project_that_is_frozen_and_committed_has_no_problem(git, tmp_path):
    assert run(tmp_path, "frozen.sh") == (0, [], "")

    # What no tag covers may change, and a saved attempt is a new file.
    write(tmp_path, {"README.md": "y"})
    commit(git)
    new = ("results/official/round-1/a/log.jsonl", ".cache/x")
    write(tmp_path, dict.fromkeys(new, "new"))
    assert run(tmp_path, "frozen.sh") == (0, [], "")


@pytest.mark.parametrize("tag", TAGS)
def test_a_missing_tag_is_a_problem(git, tmp_path, tag):
    git("tag", "--delete", tag)

    assert run(tmp_path, "frozen.sh") == (1, [f"the tag {tag} is missing"], "")


@pytest.mark.parametrize(("file", "tag"), COVERED.items())
def test_a_frozen_file_that_changed_is_a_problem_even_if_committed(
    git, tmp_path, file, tag
):
    write(tmp_path, {file: "changed"})
    said = f"{file} is not as it was at {tag}"
    uncommitted = [said, f"{file} has an uncommitted change"]
    assert run(tmp_path, "frozen.sh") == (1, uncommitted, "")

    commit(git)
    assert run(tmp_path, "frozen.sh") == (1, [said], "")


def test_a_new_or_deleted_frozen_file_is_a_problem(git, tmp_path):
    write(tmp_path, {"agent/tools/new.py": "x"})
    (tmp_path / "cases" / "history.py").unlink()
    commit(git)

    assert run(tmp_path, "frozen.sh")[:2] == (
        1,
        [
            "cases/history.py is not as it was at cases-v1",
            "agent/tools/new.py is not as it was at agent-v1",
        ],
    )


def test_an_uncommitted_change_outside_the_results_is_a_problem(git, tmp_path):
    write(tmp_path, {"README.md": "y", "notes/new.txt": "x", "results/new.txt": "x"})

    assert run(tmp_path, "frozen.sh")[:2] == (
        1,
        [
            "README.md has an uncommitted change",
            "notes/new.txt has an uncommitted change",
        ],
    )


# The baseline


@pytest.fixture
def baselines(tmp_path):
    """Notes what would run. Nothing does."""
    names = ["practice/practice-01", "official/case-01", "official/case-02"]
    cases = [f"cases/{name}/case.json" for name in (*names, "hostile/case-41")]
    write(tmp_path, dict.fromkeys(cases, "{}"))
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPTS / "baselines.sh", tmp_path / "scripts")
    programs = {
        "scripts/baseline.sh": '#!/bin/sh\necho "$@" >>ran.txt\nexit "$SUITE"\n',
        "scripts/frozen.sh": "#!/bin/sh\n"
        '[ -z "$PROBLEM" ] || { echo "$PROBLEM"; exit 1; }\n',
        "commands/make": "#!/bin/sh\necho images >>ran.txt\n",
    }
    write(tmp_path, programs)
    for name in programs:
        (tmp_path / name).chmod(0o755)

    def start(*case, problem="", suite="0"):
        (tmp_path / "ran.txt").write_text("")
        path = f"{tmp_path / 'commands'}:{os.environ['PATH']}"
        settings = {"PATH": path, "PROBLEM": problem, "SUITE": suite}
        code, _, errors = run(tmp_path, "baselines.sh", *case, **settings)
        return code, (tmp_path / "ran.txt").read_text().splitlines(), errors

    return start


MISSING = "the tag agent-v1 is missing"


@pytest.mark.parametrize("case", ["", "case-01", "case-41"])
def test_the_baseline_runs_on_no_official_or_hostile_case_before_the_freeze(
    baselines, case
):
    code, ran, errors = baselines(case, problem=MISSING)

    assert (code, ran) == (1, [])
    assert MISSING in errors


def test_the_baseline_runs_on_a_practice_case_at_any_time(baselines):
    ran = ["images", "cases/practice/practice-01/case.json results"]
    assert baselines("practice-01", problem=MISSING) == (0, ran, "")


def test_without_a_name_the_baseline_takes_every_official_case(baselines):
    official = [f"cases/official/case-0{n}/case.json results" for n in (1, 2)]
    assert baselines("") == (0, ["images", *official], "")
    # A suite that cannot run stops it.
    assert baselines("", suite="1")[:2] == (1, ["images", official[0]])


@pytest.mark.parametrize("case", ["case-99", "../official/case-01", "*", "case-0?"])
def test_the_baseline_refuses_an_unknown_case(baselines, case):
    code, ran, errors = baselines(case)

    assert (code, ran) == (2, [])
    assert "There is no case" in errors


# The replay of all


@pytest.fixture
def replay_all(tmp_path):
    """Its replay.sh says what it was asked for, and fails for the case BAD."""
    cases = ("practice/practice-01", "official/case-01", "official/case-02")
    for name in (*cases, "hostile/case-41"):
        (tmp_path / "cases" / name).mkdir(parents=True)
    (tmp_path / "results" / "practice").mkdir(parents=True)
    replay = """#!/bin/sh
if [ "$CASE" = "$BAD" ]; then echo "1 replayed, 1 failed, 0 skipped"; exit 1; fi
if [ "$CASE" = "$OLD" ]; then
  echo "$CASE: skipped, it is INVALID"
  echo "Nothing was replayed. All 1 saved attempts were skipped."
  exit 1
fi
echo "SAME: 1 calls"
echo "1 replayed, 0 failed, 0 skipped"
"""
    write(tmp_path, {"scripts/replay.sh": replay})
    (tmp_path / "scripts" / "replay.sh").chmod(0o755)
    shutil.copy(SCRIPTS / "replay-all.sh", tmp_path / "scripts")

    def start(*groups, bad="", old=""):
        return run(tmp_path, "replay-all.sh", *groups, BAD=bad, OLD=old)[:2]

    return start


ALL = ("practice", "official", "hostile")


def test_all_groups_are_replayed_and_a_case_without_attempts_is_counted(
    replay_all, tmp_path
):
    for place in (
        "official/round-2/case-02-with_runbook-1",
        "hostile/case-41-without_runbook-1",
    ):
        (tmp_path / "results" / place).mkdir(parents=True)

    code, said = replay_all(*ALL)

    good = "1 replayed, 0 failed, 0 skipped"
    assert (code, said) == (
        0,
        [
            "1 cases have no saved attempt yet",
            *(f"{case}: {good}" for case in ("practice-01", "case-02", "case-41")),
            "3 saved attempts gave the same calls. 0 cases failed.",
        ],
    )
    assert replay_all("practice") == (
        0,
        [
            f"practice-01: {good}",
            "1 saved attempts gave the same calls. 0 cases failed.",
        ],
    )


def test_a_difference_fails_the_replay_of_all_and_a_skipped_one_is_listed(
    replay_all, tmp_path
):
    place = tmp_path / "results" / "official" / "round-1" / "case-01-with_runbook-1"
    place.mkdir(parents=True)

    code, said = replay_all(*ALL, bad="case-01", old="practice-01")

    assert code == 1
    assert "practice-01: skipped, it is INVALID" in said
    assert "FAILED case-01. The end of evidence/replays/case-01.txt:" in said
    assert "0 saved attempts gave the same calls. 1 cases failed." in said


def test_an_unknown_group_is_refused(replay_all):
    assert replay_all("other")[0] == 2
