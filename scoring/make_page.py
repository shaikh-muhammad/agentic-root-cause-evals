"""Makes the page on which Shaikh scores 20 attempts without knowing their grades.

    python3 -m scoring.make_page

It writes evidence/hand-scoring.html, one file that needs no internet. An attempt is
only a number there. The page never gets the name of the case, the condition, the
expected answer or a grade, and this script does not read grade.json.

A search in the runbook would show the condition. So the page leaves out these calls,
and every sentence of the AI that mentions them, and says so at the top.
"""

import hashlib
import json
import re
from pathlib import Path

from scoring.choose import ROOT, SAMPLE

TEMPLATE = Path(__file__).with_name("page.html")
PAGE = ROOT / "evidence" / "hand-scoring.html"
PLACE = "/*ATTEMPTS*/null"

SEARCH = "search_runbook"
# Only attempts with the runbook use these words.
SHOWS_CONDITION = re.compile(
    r"runbook|playbook|guidance|procedure|\bsections?\b|\bsearch", re.I
)
SENTENCES = re.compile(r"(?<=[.!?:])\s+|\n+")


class CannotShow(Exception):
    """The saved files do not fit together, so the page would be wrong."""


def without_condition(text: str) -> str:
    """Leaves out the sentences that show the condition, and keeps the rest as it is."""
    kept, start = [], 0
    for gap in [*SENTENCES.finditer(text), None]:
        sentence = text[start : gap.start() if gap else len(text)]
        if not SHOWS_CONDITION.search(sentence):
            kept.append(sentence + (gap[0] if gap else ""))
        start = gap.end() if gap else start
    return "".join(kept).strip()


def _clean(value: object) -> object:
    if isinstance(value, str):
        return without_condition(value)
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {name: _clean(item) for name, item in value.items()}
    return value


def _answer(content: object) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(block["text"] for block in content if block["type"] == "text")


def _blocks(stream: Path) -> list[dict]:
    lines = stream.read_text(encoding="utf-8").splitlines()
    messages = [json.loads(line) for line in lines]
    blocks = []
    for message in messages:
        if message["type"] in ("assistant", "user"):
            blocks += message["message"]["content"]
    return blocks


def attempt(number: int, folder: Path, text: str) -> dict:
    """What the page shows of one attempt. The text is the customer's."""
    saved = json.loads((folder / "attempt.json").read_text(encoding="utf-8"))
    blocks = _blocks(folder / "stream.jsonl")
    answers = {
        block["tool_use_id"]: _answer(block["content"])
        for block in blocks
        if block["type"] == "tool_result"
    }
    steps, wrote, calls = [], [], []
    for block in blocks:
        if block["type"] == "text":
            wrote.append(without_condition(block["text"]))
        elif block["type"] == "tool_use":
            tool = block["name"].removeprefix("mcp__sensor__")
            answer = answers.get(block["id"], "")
            if tool != "report":
                calls.append((tool, answer))
            if tool == SEARCH:
                continue
            step = {"wrote": "\n\n".join(filter(None, wrote)), "tool": tool}
            if tool != "report":
                step |= {"arguments": block["input"], "answer": answer}
            steps.append(step)
            wrote = []
    # The same calls and answers as in the log of the tool server.
    if calls != [(step["tool"], step["result"]) for step in saved["steps"]]:
        raise CannotShow(f"{folder.name}: stream.jsonl and attempt.json differ")
    report = saved["report"]
    if report:
        # Our code adds evidence_verified. It is not what the AI said.
        report = {k: v for k, v in report.items() if k != "evidence_verified"}
    return {
        "number": number,
        "customer": text,
        "steps": steps,
        "after": "\n\n".join(filter(None, wrote)),
        "report": _clean(report),
    }


def page(sample_file: Path = SAMPLE, root: Path = ROOT) -> str:
    sample = sample_file.read_bytes()
    attempts = []
    for chosen in json.loads(sample)["attempts"]:
        folder = root / "results" / chosen["attempt"]
        name = re.match(r"case-\d+", folder.name)[0]
        case = root / "cases" / "official" / name / "case.json"
        text = json.loads(case.read_text(encoding="utf-8"))["text"]
        attempts.append(attempt(chosen["number"], folder, text))
    data = {"sample": hashlib.sha256(sample).hexdigest(), "attempts": attempts}
    # So that no text in an attempt can end the script.
    script = json.dumps(data).replace("<", "\\u003c")
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(PLACE) != 1:
        raise CannotShow("page.html has no place for the attempts")
    return template.replace(PLACE, script)


def main() -> None:
    PAGE.parent.mkdir(exist_ok=True)
    PAGE.write_text(page(), encoding="utf-8")
    print(f"file://{PAGE}")


if __name__ == "__main__":
    main()
