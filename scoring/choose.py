"""Chooses the 20 official attempts that Shaikh scores by hand.

    python3 -m scoring.choose

It writes results/hand-scores/sample.json once, and refuses to replace it. The choice
depends only on the seed and the names of the attempts. It reads no grade: from
details.json it takes only whether an attempt is INVALID, because that one has no
outcome.
"""

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "results" / "hand-scores" / "sample.json"
SEED = 20270101
HOW_MANY = 20


def candidates(root: Path = ROOT) -> list[str]:
    """Every official attempt with an outcome, as a path inside results/."""
    names = []
    for file in (root / "results" / "official").glob("round-*/*/details.json"):
        if json.loads(file.read_text(encoding="utf-8"))["ending"] != "INVALID":
            names.append(str(file.parent.relative_to(root / "results")))
    return sorted(names)


def choose(names: list[str], seed: int = SEED) -> list[str]:
    """In the order of the page, which is random too."""
    return random.Random(seed).sample(names, HOW_MANY)


def main() -> None:
    names = candidates()
    sample = {
        "seed": SEED,
        "how": f"random.Random(seed).sample(names, {HOW_MANY}), with the names sorted",
        "chosen_from": len(names),
        "attempts": [
            {"number": number, "attempt": name}
            for number, name in enumerate(choose(names), start=1)
        ],
    }
    SAMPLE.parent.mkdir(exist_ok=True)
    with SAMPLE.open("x", encoding="utf-8") as file:
        file.write(json.dumps(sample, indent=2) + "\n")
    print(f"Chose {HOW_MANY} of {len(names)} attempts")


if __name__ == "__main__":
    main()
