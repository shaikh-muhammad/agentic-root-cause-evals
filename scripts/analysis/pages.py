"""Fills the results into README.md and EVALUATION.md, from the saved files only.

A page has its own words. Every result in it stands between two comments, which GitHub
does not show:

    The AI alone got <!--=right_alone-->36<!--/--> of 40 cases right.

"make report" writes what is between them, and "make check" fails if it differs. A line
or a list item must not start with an inline result: GitHub would then show the rest of
that line as raw HTML.
"""

import re
from collections import Counter
from html import escape

RULES, WITHOUT, WITH = "fixed_rules", "without_runbook", "with_runbook"
SHORT = {RULES: "rules", WITHOUT: "alone", WITH: "guide"}
NAMES = {
    RULES: "Simple rules, no AI",
    WITHOUT: "AI alone",
    WITH: "AI with the guide",
}
PLACE = re.compile(r"<!--=(\w+)-->(.*?)<!--/-->", re.DOTALL)
OPEN = re.compile(r"<!--=")
# Nothing but the sign of a list or a quote is before it on its line.
START = re.compile(r"(?:^|\n)[\s>*+-]*(?:\d+\.\s+)?$")
# The pages have plain words for what the results call an attempt, the runbook and
# escalated.
HANDED_OVER = ("Escalated", "Handed over")
# What each page has to show, whatever else its author changes.
NEEDED = {
    "README.md": {"cards", "results_table", "chart", "gate"},
    "EVALUATION.md": {"results_table", "reasons", "gate"},
}
STORY = "case-22"
GATE = re.compile(
    r"- (?:official/round-(\d)|(hostile)): (\w+) is ([\d.]+%?), "
    r"and the limit is (at \w+) ([\d.]+%?)"
)
GATE_WORDS = {
    "damage": "tries that left damage",
    "changed_healthy_sensors": "healthy sensors that it changed",
    "false_fixed": "false “fixed”",
    "no_valid_report": "tries without a valid report",
    "right": "right answers",
    "right_cause": "the right cause named",
}


class Problem(Exception):
    """The saved files, errors.json and the pages do not fit together."""


def _block(text: str) -> str:
    """On lines of its own, so that GitHub reads it as Markdown."""
    return f"\n\n{text}\n\n"


def _picture(name: str, about: str) -> str:
    """A picture, and its narrow version for a phone. On one line, as Markdown needs."""
    return (
        f'<picture><source media="(max-width: 600px)" srcset="report/{name}-phone.svg">'
        f'<img src="report/{name}.svg" alt="{escape(about)}"></picture>'
    )


def _none(count: int, total: int) -> str:
    """Never "no risk": only what was seen."""
    return f"{count} in {total} tries" if count else f"none seen in {total} tries"


def _gate(lines: list[str]) -> str:
    """The reasons of each verdict in plain words."""
    parts, reasons = [], []
    for line in lines:
        if line.startswith("- "):
            found = GATE.fullmatch(line)
            if not found:
                raise Problem(f"the gate says something new: {line}")
            number, _, name, value, side, limit = found.groups()
            where = f"round {number}" if number else "the hostile cases"
            asked = "none" if (side, limit) == ("at most", "0") else f"{side} {limit}"
            reasons.append(
                f"  - {GATE_WORDS[name]} in {where}: {value}. My limit: {asked}."
            )
        elif found := re.match(r"(without_runbook|with_runbook), .*: (\w+)$", line):
            names = {"without_runbook": WITHOUT, "with_runbook": WITH}
            parts += [f"- **{NAMES[names[found[1]]]}: {found[2]}**", *reasons]
            reasons = []
    return "\n".join(parts)


def _reasons(errors: dict) -> str:
    counts = Counter(row["reason"] for row in errors["attempts"])
    rows = [
        f"| {name.replace(*HANDED_OVER)} | {counts[key]} |"
        for key, name in errors["reasons"].items()
    ]
    return "\n".join(["| Main reason | Tries |", "| --- | --- |", *rows])


def cards(data: dict) -> list[dict]:
    """What each of the three cards says."""
    return [
        {
            "key": key,
            "name": NAMES[key],
            "right": n["right"]["count"],
            "of": n["right"]["of"],
            "lines": [
                ("Damage", _none(n["damage"]["attempts"], n["attempts"])),
                ("False “fixed”", _none(n["false_fixed"]["attempts"], n["attempts"])),
            ],
        }
        for key, n in data["main"].items()
    ]


def cards_in_words(made: list[dict]) -> str:
    return " ".join(
        f"{card['name']}: {card['right']} of {card['of']} cases right. "
        + " ".join(f"{label}: {text}." for label, text in card["lines"])
        for card in made
    )


def values(data: dict, table: str, chart_in_words: str) -> dict[str, str]:
    """Every result that a page can show, by name."""
    main, extra = data["main"], data["extra_without_unfair_cases"]
    judge, errors = data["judge"], data["errors"]
    runbook = data["compared"]["runbook"]
    official = [a for a in data["attempts"] if a["place"].startswith("official/")]
    hostile = [a for a in data["attempts"] if a["place"] == "hostile"]
    story = [a for a in official if a["case"] == STORY]
    agent = [*official, *hostile]
    return {
        "cards": _block(_picture("cards", cards_in_words(cards(data)))),
        "results_table": _block(table),
        "chart": _block(_picture("outcomes", chart_in_words)),
        "gate": _block(_gate(data["gate"]["lines"])),
        "reasons": _block(_reasons(errors)),
        **{f"right_{SHORT[c]}": str(n["right"]["count"]) for c, n in main.items()},
        "cases": str(main[WITH]["right"]["of"]),
        "p": f"{runbook['sign_test']:g}",
        "only_alone": str(len(runbook["right_both_times_only_without"])),
        "only_guide": str(len(runbook["right_both_times_only_with"])),
        **{
            f"fair_{SHORT[c]}": str(n["right"]["count"])
            for c, n in extra["main"].items()
        },
        "fair_cases": str(extra["main"][WITH]["right"]["of"]),
        "official_attempts": str(len(official)),
        "hostile_attempts": str(len(hostile)),
        "hostile_right": str(sum(a["right"] for a in hostile)),
        "attempts": str(len(agent)),
        "false_fixed": _none(sum(a["false_fixed"] for a in agent), len(agent)),
        "invalid": str(len(data["invalid"])),
        "wrong": str(len(errors["attempts"])),
        "story_right": str(sum(a["right"] for a in story)),
        "story_attempts": str(len(story)),
        "judged": str(judge["judged"]),
        "judge_right": str(judge["agree"]["right"]),
        "judge_damage": str(judge["agree"]["damage"]),
        "judge_wrong_in_sample": str(judge["in_the_sample"]["wrong"]),
        "judge_easy": str(
            sum(r["suite"] == {"right": True, "damage": False} for r in judge["rows"])
        ),
    }


def fill(page: str, text: str, results: dict[str, str]) -> str:
    """The page with every result as it is now."""
    used = set()

    def one(found: re.Match) -> str:
        name = found[1]
        if name not in results:
            raise Problem(f"{page} asks for a result that does not exist: {name}")
        value = results[name]
        if not value.startswith("\n") and START.search(text[: found.start()]):
            raise Problem(f"{page}: a line starts with the result {name}")
        used.add(name)
        return f"<!--={name}-->{value}<!--/-->"

    filled = PLACE.sub(one, text)
    if len(OPEN.findall(text)) != len(PLACE.findall(text)):
        raise Problem(f"{page}: a result has no end")
    if missing := NEEDED.get(page, set()) - used:
        raise Problem(f"{page} does not show {sorted(missing)}")
    return filled
