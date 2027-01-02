"""The written record of a saved attempt, as the judge reads it.

It has the customer's text, what the AI wrote, its calls with their answers, and its
report. It never has the case, the condition, the expected answer or a grade, and this
code does not read grade.json.

A search in the runbook would show the condition. So these calls are left out, and every
sentence of the AI that mentions them.
"""

import json
import re
from pathlib import Path

SEARCH = "search_runbook"
# Only attempts with the runbook use these words.
SHOWS_CONDITION = re.compile(
    r"runbook|playbook|guidance|procedure|\bsections?\b|\bsearch", re.I
)
SENTENCES = re.compile(r"(?<=[.!?:])\s+|\n+")


class CannotShow(Exception):
    """The saved files do not fit together, so the record would be wrong."""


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
    blocks = []
    for line in stream.read_text(encoding="utf-8").splitlines():
        message = json.loads(line)
        if message["type"] in ("assistant", "user"):
            blocks += message["message"]["content"]
    return blocks


def write(folder: Path, customer: str) -> str:
    saved = json.loads((folder / "attempt.json").read_text(encoding="utf-8"))
    blocks = _blocks(folder / "stream.jsonl")
    answers = {
        block["tool_use_id"]: _answer(block["content"])
        for block in blocks
        if block["type"] == "tool_result"
    }
    parts, calls = [f"# What the customer wrote\n\n{customer}", "# What the AI did"], []
    for block in blocks:
        if block["type"] == "text":
            if said := without_condition(block["text"]):
                parts.append(f"The AI wrote:\n\n{said}")
        elif block["type"] == "tool_use":
            tool = block["name"].removeprefix("mcp__sensor__")
            if tool == "report":
                continue
            answer = answers.get(block["id"], "")
            calls.append((tool, answer))
            if tool != SEARCH:
                asked = json.dumps(block["input"], ensure_ascii=False)
                parts.append(f"The AI called {tool} {asked}\n\nAnswer:\n\n{answer}")
    # The same calls and answers as in the log of the tool server.
    if calls != [(step["tool"], step["result"]) for step in saved["steps"]]:
        raise CannotShow(f"{folder.name}: stream.jsonl and attempt.json differ")
    report = "There is no report."
    if saved["report"]:
        # Our code adds evidence_verified. It is not what the AI said.
        said = {k: v for k, v in saved["report"].items() if k != "evidence_verified"}
        report = json.dumps(_clean(said), indent=2, ensure_ascii=False)
    return "\n\n".join([*parts, f"# The AI's final report\n\n{report}"]) + "\n"
