"""Finds the one section of the runbook that matches some words best.

The same words always give the same section. A word gives a section 1 point, or 3 if it
is in the heading, divided by the number of sections that have it, so a rare word counts
for more. A tie goes to the earlier section.
"""

import re

HEADING_POINTS = 3
SHORTEST_WORD = 3
# From this length, "drop" also matches "dropped".
SHORTEST_BEGINNING = 4
# A general list, on purpose not chosen to fit one runbook.
COMMON_WORDS = frozenset(
    "all and any are but can did does for from had has have how its not should that "
    "the then there this was were what when where which who why will with you "
    "your".split()
)


class Runbook:
    def __init__(self, text: str) -> None:
        parts = re.split(r"(?m)^## ", text)[1:]
        self.sections = {
            part.partition("\n")[0].strip(): f"## {part.strip()}" for part in parts
        }
        if not self.sections:
            raise ValueError("the runbook has no sections")

    def search(self, words: str) -> tuple[str | None, str]:
        """The heading of the section, or None, and the whole answer."""
        points = dict.fromkeys(self.sections, 0.0)
        for word in _words(words):
            found = [name for name, text in self.sections.items() if _has(text, word)]
            for name in found:
                worth = HEADING_POINTS if _has(name, word) else 1
                points[name] += worth / len(found)
        best = max(points, key=points.__getitem__)  # The first of equals.
        heading = best if points[best] else None
        answer = (
            self.sections[heading] if heading else "No section matches these words."
        )
        return heading, f"{answer}\n\nAll sections: {'; '.join(self.sections)}"


def _words(text: str) -> dict[str, None]:
    """Each word once, in order, so that adding up gives the same total every time."""
    found = re.findall(r"[a-z0-9]+", text.lower())
    return dict.fromkeys(
        word
        for word in found
        if len(word) >= SHORTEST_WORD and word not in COMMON_WORDS
    )


def _has(text: str, word: str) -> bool:
    return any(_same(word, other) for other in _words(text))


def _same(one: str, other: str) -> bool:
    short, long = sorted((one, other), key=len)
    return one == other or (len(short) >= SHORTEST_BEGINNING and long.startswith(short))
