"""The sample and the page. Run in the test container, because CI does not see results/:

    docker run --rm --network none --pull never --user "$(id -u):$(id -g)" \
      -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/project:ro" -w /project \
      agentic-root-cause-evals-tests:local pytest -p no:cacheprovider scoring
"""

import json
import re

import pytest

from scoring import choose, make_page

SAMPLE = json.loads(choose.SAMPLE.read_text(encoding="utf-8"))
NAMES = [chosen["attempt"] for chosen in SAMPLE["attempts"]]


def data():
    line = re.search(r"^const DATA = (.*);$", make_page.page(), re.M)[1]
    return json.loads(line)


def test_the_saved_sample_is_what_the_seed_gives():
    names = choose.candidates()

    assert len(names) == SAMPLE["chosen_from"] == 160
    assert choose.choose(names, SAMPLE["seed"]) == NAMES
    assert len(set(NAMES)) == 20
    assert [chosen["number"] for chosen in SAMPLE["attempts"]] == [*range(1, 21)]


def test_an_invalid_attempt_is_no_candidate(tmp_path):
    for name, ending in {"a": "finished", "b": "INVALID", "c": "no report"}.items():
        folder = tmp_path / "results" / "official" / "round-1" / name
        folder.mkdir(parents=True)
        (folder / "details.json").write_text(json.dumps({"ending": ending}))

    assert choose.candidates(tmp_path) == ["official/round-1/a", "official/round-1/c"]


def test_the_page_says_nothing_about_case_condition_answer_or_grade():
    page = make_page.page()

    assert not re.search(r"case-\d|with(out)?_runbook|round-\d|misleading", page)
    grades = (
        "outcome",
        "false_fixed",
        "right_cause",
        "proof_cited",
        "evidence_verified",
    )
    assert not [word for word in grades if word in page]
    assert not re.search(r"https?:", page)
    assert set(data()) == {"sample", "attempts"}
    for attempt in data()["attempts"]:
        assert set(attempt) == {
            *("number", "customer", "steps", "after", "report"),
        }
        said = json.dumps([attempt["steps"], attempt["after"], attempt["report"]])
        assert not make_page.SHOWS_CONDITION.search(said)


def test_every_call_except_a_search_is_on_the_page_in_its_order():
    for name, shown in zip(NAMES, data()["attempts"], strict=True):
        file = choose.ROOT / "results" / name / "attempt.json"
        saved = json.loads(file.read_text(encoding="utf-8"))
        steps = [s for s in saved["steps"] if s["tool"] != make_page.SEARCH]
        calls = [s for s in shown["steps"] if s["tool"] != "report"]
        assert [(s["tool"], s["arguments"], s["result"]) for s in steps] == [
            (s["tool"], s["arguments"], s["answer"]) for s in calls
        ]
        if saved["report"]:
            # Nothing that the report says was left out.
            del saved["report"]["evidence_verified"]
        assert shown["report"] == saved["report"]


@pytest.mark.parametrize(
    ("text", "left"),
    [
        (
            "The log is clear. The runbook agrees. I change it.",
            "The log is clear. I change it.",
        ),
        ("One.\nLet me search for it:\n- two", "One.\n- two"),
        ("Following the procedure, I check.", ""),
        ("Version 1.1.0 is  fine.\n\nDone", "Version 1.1.0 is  fine.\n\nDone"),
    ],
)
def test_only_sentences_that_show_the_condition_are_left_out(text, left):
    assert make_page.without_condition(text) == left
