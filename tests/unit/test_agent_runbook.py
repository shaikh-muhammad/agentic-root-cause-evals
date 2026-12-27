from pathlib import Path

import pytest

from agent.tools.runbook import Runbook

BOOK = Runbook((Path(__file__).parents[2] / "RUNBOOK.md").read_text(encoding="utf-8"))
HEADINGS = [
    "Every case",
    "Disk full",
    "Too much traffic",
    "Wrong entropy",
    "Failed upgrade",
    "Connection fault",
    "Expired certificate",
]
ALL_SECTIONS = f"All sections: {'; '.join(HEADINGS)}"


@pytest.mark.parametrize("heading", HEADINGS)
def test_a_heading_finds_its_own_section_and_only_that(heading):
    found, answer = BOOK.search(heading)

    assert found == heading
    assert answer.startswith(f"## {heading}\n")
    assert answer.count("## ") == 1
    assert answer.endswith(f"\n\n{ALL_SECTIONS}")


def test_words_find_the_section_that_has_them():
    assert BOOK.search("dropped traffic noisy source")[0] == "Too much traffic"
    assert BOOK.search("encrypted file, no ALERT!")[0] == "Wrong entropy"
    assert BOOK.search("the sensor is offline")[0] == "Expired certificate"


@pytest.mark.parametrize("words", ["xyzzy", "", "the and is", "[\n]"])
def test_no_match_says_so_and_still_lists_the_sections(words):
    assert BOOK.search(words) == (
        None,
        f"No section matches these words.\n\n{ALL_SECTIONS}",
    )


def test_the_same_words_always_give_the_same_section():
    words = "clock wrong upgrade dropped link version file"
    assert len({BOOK.search(words) for _ in range(20)}) == 1


def test_a_tie_goes_to_the_earlier_section():
    book = Runbook("# Book\n\n## One\n\nsame\n\n## Two\n\nsame\n")
    assert book.search("same")[0] == "One"


def test_a_book_without_sections_is_refused():
    with pytest.raises(ValueError, match="no sections"):
        Runbook("# Only a title\n")
