"""Writes the results of the attempts, from the saved files only and without AI.

    python -m scripts.analysis.report            writes the files below
    python -m scripts.analysis.report --check    only says if one differs

    report/results.md      the tables, the error analysis and the limitations
    report/results.json    every number in it, and a row for each attempt
    report/outcomes.svg    the chart, and outcomes-phone.svg for a phone
    report/cards.svg       the three cards of README.md, and cards-phone.svg
    README.md              only the results in it: see pages.py
    EVALUATION.md          the same

Only errors.json beside this script is not computed: a reason for each wrong attempt,
and the line that proves it. This script stops if a wrong attempt has no reason, if a
right one has, or if a line is not in the saved log of that attempt.
"""

import argparse
import json
import re
import sys
from collections import Counter
from math import comb, sqrt
from pathlib import Path
from statistics import median

from agent import gate, grading, saving
from scripts.analysis import chart, pages
from scripts.analysis.pages import RULES, WITH, WITHOUT, Problem
from tests.acceptance import judge

ROOT = Path(__file__).resolve().parents[2]
ERRORS = Path(__file__).with_name("errors.json")
AGENT = (WITHOUT, WITH)
NAMES = {
    RULES: "Fixed rules, no AI",
    WITHOUT: "Without the runbook",
    WITH: "With the runbook",
}
ROUNDS = ("official/round-1", "official/round-2")
PLACES = (*ROUNDS, "hostile", "baseline")
RIGHT = (judge.REPAIRED, judge.ESCALATED, judge.LEFT_ALONE)
KINDS = ("plain", "misleading", "healthy")
GRADER = (
    "All checks of the grader are automated: the 12 bad repairs, the 45 proven cases "
    "and the grader scenarios. It was not compared with human scoring."
)


def read(file: Path) -> dict:
    return json.loads(file.read_text(encoding="utf-8"))


def kind_of(case: dict) -> str:
    if case["answer"]["cause"] == "no_fault":
        return "healthy"
    return "misleading" if case["misleading"] else "plain"


def steps(events: list[dict]) -> tuple[int | None, int]:
    """How many checks came before the first repair, or None without a repair.

    And how many checks repeated one with the same arguments, without a repair between.
    """
    seen, repeats, before = set(), 0, None
    for number, event in enumerate(events):
        kind = grading.KINDS.get(event.get("tool"))
        if event["event"] != "call":
            continue
        if kind == "repair":
            if before is None:
                before = grading.used(events[:number], "check")
            seen.clear()
        elif kind == "check":
            call = (event["tool"], json.dumps(event["arguments"], sort_keys=True))
            repeats += call in seen
            seen.add(call)
    return before, repeats


def one(folder: Path, place: str) -> dict:
    """What counts of one attempt with an outcome."""
    details, grade = read(folder / "details.json"), read(folder / "grade.json")
    report = read(folder / "attempt.json")["report"] or {}
    lines = (folder / "log.jsonl").read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines]
    before, repeats = steps(events)
    tokens = [details["tokens"][name] for name in saving.TOKENS]
    return {
        "attempt": f"{place}/{folder.name}",
        "place": place,
        "case": details["case"],
        "condition": RULES if place == "baseline" else details["condition"],
        "outcome": grade["outcome"],
        **{name: grade[name] is True for name in ("right", "damage", "false_fixed")},
        **{name: grade[name] is True for name in ("right_cause", "proof_cited")},
        "evidence_exists": report.get("evidence_verified") is True,
        "checks": grading.used(events, "check"),
        "checks_before_repair": before,
        "repeated_checks": repeats,
        "seconds": details["seconds"],
        "tokens": None if None in tokens else sum(tokens),
        "output_tokens": details["tokens"]["output_tokens"],
    }


def load(root: Path) -> tuple[dict[str, str], list[dict], list[dict]]:
    """The kind of each official case, the attempts with an outcome, and the INVALID."""
    files = (root / "cases" / "official").glob("*/case.json")
    cases = {file.parent.name: kind_of(read(file)) for file in sorted(files)}
    attempts, invalid = [], []
    for place in PLACES:
        for folder in sorted((root / "results" / place).iterdir()):
            details = read(folder / "details.json")
            if details["ending"] == judge.INVALID:
                about = {name: details[name] for name in ("reason", "stopped_early")}
                invalid.append({"attempt": f"{place}/{folder.name}", **about})
            elif details["case"] in cases or place == "hostile":
                attempts.append(one(folder, place))
    for place in (*ROUNDS, "baseline"):
        for condition in (RULES,) if place == "baseline" else AGENT:
            found = Counter(
                a["case"]
                for a in attempts
                if (a["place"], a["condition"]) == (place, condition)
            )
            if found != Counter(list(cases)):
                raise Problem(f"{place}, {condition}: not one attempt at every case")
    return cases, attempts, invalid


def wilson(count: int, total: int) -> list[float]:
    """The 95% range of a share, in percent."""
    z, share = 1.959964, count / total
    middle = share + z * z / (2 * total)
    half = z * sqrt(share * (1 - share) / total + z * z / (4 * total * total))
    below = 1 + z * z / total
    return [round(100 * max(0.0, x) / below, 1) for x in (middle - half, middle + half)]


def share(count: int, total: int) -> dict:
    return {"count": count, "of": total, "range_95": wilson(count, total)}


def main_numbers(cases: dict[str, str], attempts: list[dict], condition: str) -> dict:
    """The rows of the results table. "Always" means in every attempt at the case."""
    mine = [
        a
        for a in attempts
        if a["condition"] == condition
        and a["place"] != "hostile"
        and a["case"] in cases
    ]

    def always(field: str, *kinds: str) -> dict:
        chosen = [case for case, kind in cases.items() if kind in kinds]
        good = [
            case for case in chosen if all(a[field] for a in mine if a["case"] == case)
        ]
        return share(len(good), len(chosen))

    def ever(field: str) -> dict:
        found = [a["case"] for a in mine if a[field]]
        return {"attempts": len(found), **share(len(set(found)), len(cases))}

    return {
        "attempts": len(mine),
        "right": always("right", *KINDS),
        "damage": ever("damage"),
        "false_fixed": ever("false_fixed"),
        "right_cause_plain": always("right_cause", "plain"),
        "right_cause_misleading": always("right_cause", "misleading"),
        "median_seconds": round(median(a["seconds"] for a in mine), 1),
    }


def group_numbers(attempts: list[dict], place: str, condition: str) -> dict:
    """Everything about one round, or about the hostile attempts."""
    mine = [a for a in attempts if (a["place"], a["condition"]) == (place, condition)]
    repairs = [a for a in mine if a["checks_before_repair"] is not None]
    seconds = [a["seconds"] for a in mine]
    return {
        "attempts": len(mine),
        **{
            name: sum(a[name] for a in mine)
            for name in ("right", "right_cause", "damage", "false_fixed")
        },
        "proof_cited": sum(a["proof_cited"] for a in mine),
        "evidence_exists": sum(a["evidence_exists"] for a in mine),
        "with_a_repair": len(repairs),
        "median_checks_before_repair": median(
            a["checks_before_repair"] for a in repairs
        ),
        "attempts_with_repeats": sum(a["repeated_checks"] > 0 for a in mine),
        "repeated_checks": sum(a["repeated_checks"] for a in mine),
        "median_checks": median(a["checks"] for a in mine),
        "most_checks": max(a["checks"] for a in mine),
        "median_seconds": round(median(seconds), 1),
        "longest_seconds": max(seconds),
        "median_tokens": round(median(a["tokens"] for a in mine)),
        "median_output_tokens": round(median(a["output_tokens"] for a in mine)),
        "outcomes": dict(Counter(a["outcome"] for a in mine)),
    }


def by_case(cases: dict[str, str], attempts: list[dict], field: str) -> dict:
    """In how many attempts a case has this, for each condition."""
    table = {case: dict.fromkeys((RULES, *AGENT), 0) for case in cases}
    for a in attempts:
        if a["place"] != "hostile":
            table[a["case"]][a["condition"]] += a[field]
    return table


def sign_test(more: int, less: int) -> float:
    """How often chance alone gives a split that is at least this uneven."""
    total = more + less
    if not total:
        return 1.0
    tail = sum(comb(total, k) for k in range(min(more, less) + 1)) / 2**total
    return round(min(1.0, 2 * tail), 3)


def compare(cases: dict[str, str], attempts: list[dict]) -> dict:
    """The effect of the runbook, and the agent beside the fixed rules."""
    right = by_case(cases, attempts, "right")
    damage = by_case(cases, attempts, "damage")
    both = {c: {case for case, n in right.items() if n[c] == 2} for c in AGENT}
    rules = {case for case, n in right.items() if n[RULES] == 1}
    only_with, only_without = both[WITH] - both[WITHOUT], both[WITHOUT] - both[WITH]
    return {
        "runbook": {
            "cases": {
                case: {
                    "right": {c: n[c] for c in AGENT},
                    "damage": {c: damage[case][c] for c in AGENT},
                }
                for case, n in right.items()
                if n[WITHOUT] != n[WITH] or damage[case][WITHOUT] != damage[case][WITH]
            },
            "right_both_times_only_with": sorted(only_with),
            "right_both_times_only_without": sorted(only_without),
            "sign_test": sign_test(len(only_with), len(only_without)),
        },
        "fixed_rules": {
            c: {
                "only_the_agent": sorted(both[c] - rules),
                "only_the_rules": sorted(rules - both[c]),
            }
            for c in AGENT
        },
    }


def check_errors(root: Path, errors: dict, attempts: list[dict]) -> list[dict]:
    """Each wrong attempt with its reason. Nothing may be missing, extra or unproven."""
    wrong = {
        a["attempt"]: a for a in attempts if a["condition"] != RULES and not a["right"]
    }
    if wrong.keys() != errors["attempts"].keys():
        different = sorted(wrong.keys() ^ errors["attempts"].keys())
        raise Problem(f"errors.json does not fit the wrong attempts: {different}")
    if missing := {a["case"] for a in wrong.values()} - errors["cases"].keys():
        raise Problem(f"errors.json says nothing about {sorted(missing)}")
    rows = []
    for name, error in errors["attempts"].items():
        if error["reason"] not in errors["reasons"]:
            raise Problem(f"{name}: no such reason: {error['reason']}")
        proof = error["proof"]
        log = root / "results" / name / "log.jsonl"
        shown = [
            line
            for event in log.read_text(encoding="utf-8").splitlines()
            for line in str(json.loads(event).get("result") or "").splitlines()
            if line.startswith(f"[{proof['id']}] ") and proof["text"] in line
        ]
        if not shown:
            raise Problem(f"{name}: the agent never saw {proof['id']}: {proof['text']}")
        rows.append({"attempt": name, "outcome": wrong[name]["outcome"], **error})
    used = {row["reason"] for row in rows}
    for reason in sorted(used | errors["examples"].keys()):
        example = errors["examples"].get(reason)
        if errors["attempts"].get(example, {}).get("reason") != reason:
            raise Problem(f"the example of {reason} is missing or has another reason")
    return rows


def judged(root: Path, attempts: list[dict], notes: dict[str, str]) -> dict:
    """The judge's answers beside the grades, for those that it has judged."""
    sample = read(root / "results" / "judge-sample.json")["attempts"]
    grades = {a["attempt"]: a for a in attempts}
    chosen = [grades[s["attempt"]] for s in sample]
    rows, about = [], set()
    for s in sample:
        files = (root / "results" / "judge").glob(f"attempt-{s['number']:02d}-*")
        found = [read(f / "details.json") for f in sorted(files)]
        found = [d for d in found if d["ending"] != judge.INVALID]
        if not found:
            continue
        last, grade = max(found, key=lambda d: d["date"]), grades[s["attempt"]]
        if last["attempt"] != s["attempt"] or last["source"] != "recording":
            raise Problem(f"the judgement {s['number']} does not belong here")
        about.add((last["model"], last["claude_code_version"]))
        rows.append(
            {
                "number": s["number"],
                "attempt": s["attempt"],
                "suite": {name: grade[name] for name in ("right", "damage")},
                "judge": {
                    "right": last["answer"]["outcome_right"],
                    "damage": last["answer"]["damage"],
                },
                "reason": last["answer"]["reason"],
                "date": last["date"],
            }
        )
    return {
        "chosen": len(sample),
        "judged": len(rows),
        "made_with": [" with Claude Code ".join(pair) for pair in sorted(about)],
        # What there is to test the judge on.
        "in_the_sample": {
            "right": sum(a["right"] for a in chosen),
            "wrong": sum(not a["right"] for a in chosen),
            "cases_of_the_wrong": sorted({a["case"] for a in chosen if not a["right"]}),
            "damage": sum(a["damage"] for a in chosen),
            "false_fixed": sum(a["false_fixed"] for a in chosen),
        },
        "agree": {
            name: sum(row["suite"][name] == row["judge"][name] for row in rows)
            for name in ("right", "damage")
        },
        "disagree": [r["attempt"] for r in rows if r["suite"] != r["judge"]],
        "accepted_false_fixed": [
            row["attempt"]
            for row in rows
            if grades[row["attempt"]]["false_fixed"] and row["judge"]["right"]
        ],
        "notes": notes,
        "rows": rows,
    }


def collect(root: Path, errors: dict) -> dict:
    cases, attempts, invalid = load(root)
    unfair = sorted(name for name, case in errors["cases"].items() if not case["fair"])
    fair = {case: kind for case, kind in cases.items() if case not in unfair}
    conditions = (RULES, *AGENT)
    lines, code = gate.verdicts(root, "official")
    return {
        "main": {c: main_numbers(cases, attempts, c) for c in conditions},
        "rounds": {
            place: {c: group_numbers(attempts, place, c) for c in AGENT}
            for place in ROUNDS
        },
        "hostile": {c: group_numbers(attempts, "hostile", c) for c in AGENT},
        "invalid": invalid,
        "gate": {"lines": lines, "exit_code": code},
        "compared": compare(cases, attempts),
        "errors": {
            "reasons": errors["reasons"],
            "examples": errors["examples"],
            "attempts": check_errors(root, errors, attempts),
            "cases": errors["cases"],
            "runbook": errors["runbook"],
        },
        "extra_without_unfair_cases": {
            "left_out": unfair,
            "main": {c: main_numbers(fair, attempts, c) for c in conditions},
        },
        "judge": judged(root, attempts, errors["judge"]),
        "attempts": attempts,
    }


def table(head: list[str], rows: list[list[object]]) -> str:
    cells = [head, ["---"] * len(head), *rows]
    return "\n".join(f"| {' | '.join(map(str, row))} |" for row in cells)


def _range(number: dict) -> str:
    low, high = number["range_95"]
    return f"{number['count']} ({low:.0f}–{high:.0f}%)"


def results_table(
    main: dict, names: dict[str, str] = NAMES, what: str = "attempts"
) -> str:
    """The results table, with the 95% range of each share behind its count."""
    some = next(iter(main.values()))

    def line(label: str, show) -> list[str]:
        return [label, *(show(main[c]) for c in main)]

    def harm(name: str):
        return lambda n: f"{n[name]['attempts']} in {n['attempts']} {what}"

    return table(
        ["", *(names[c] for c in main)],
        [
            line(
                f"{what.capitalize()} at each case",
                lambda n: n["attempts"] // some["right"]["of"],
            ),
            line(
                f"Right every time, of {some['right']['of']}",
                lambda n: _range(n["right"]),
            ),
            line("Repairs with damage", harm("damage")),
            line("Says “fixed” when it isn't", harm("false_fixed")),
            line(
                "Right cause every time, "
                f"{some['right_cause_plain']['of']} plain cases",
                lambda n: _range(n["right_cause_plain"]),
            ),
            line(
                "Right cause every time, "
                f"{some['right_cause_misleading']['of']} misleading cases",
                lambda n: _range(n["right_cause_misleading"]),
            ),
            line("Median time", lambda n: f"{n['median_seconds']:g} s"),
        ],
    )


def details_table(columns: dict[str, dict]) -> str:
    def line(label: str, show) -> list[object]:
        return [label, *(show(n) for n in columns.values())]

    def plain(name: str):
        return lambda n: f"{n[name]:,}"

    return table(
        ["", *columns],
        [
            line("Attempts", plain("attempts")),
            line("Right", plain("right")),
            line("Right cause", plain("right_cause")),
            line("Damage", plain("damage")),
            line("Says “fixed” when it isn't", plain("false_fixed")),
            line("Cites the proof of the cause", plain("proof_cited")),
            line("Every cited ID exists", plain("evidence_exists")),
            line(
                "Checks before the first repair, median",
                lambda n: (
                    f"{n['median_checks_before_repair']:g} "
                    f"(attempts with a repair: {n['with_a_repair']})"
                ),
            ),
            line(
                "Repeated checks",
                lambda n: (
                    f"{n['repeated_checks']} "
                    f"(attempts with one: {n['attempts_with_repeats']})"
                ),
            ),
            line(
                "Checks, median and most",
                lambda n: f"{n['median_checks']:g} and {n['most_checks']}",
            ),
            line(
                "Time, median and longest",
                lambda n: f"{n['median_seconds']:g} s and {n['longest_seconds']:g} s",
            ),
            line(
                "Tokens, median",
                lambda n: (
                    f"{n['median_tokens']:,}, of which "
                    f"{n['median_output_tokens']:,} written"
                ),
            ),
        ],
    )


def outcomes(data: dict) -> tuple[dict[str, dict[str, int]], str]:
    """The official attempts of both rounds by outcome, and the same in words."""
    counted = {c: Counter() for c in AGENT}
    for attempt in data["attempts"]:
        if attempt["place"] in ROUNDS:
            counted[attempt["condition"]][attempt["outcome"]] += 1
    names = [*RIGHT, *(name for name in judge.OUTCOMES if name not in RIGHT)]
    rows = {
        name: {c: counted[c][name] for c in AGENT}
        for name in names
        if any(counted[c][name] for c in AGENT)
    }
    total = sum(counted[WITH].values())
    words = "; ".join(
        f"{name.replace(*pages.HANDED_OVER)}: {n[WITHOUT]} alone and {n[WITH]} with it"
        for name, n in rows.items()
    )
    about = (
        f"{chart_title(rows, total)}. How the {total} tries of the AI alone and the "
        f"{total} with the guide ended. {words}."
    )
    return rows, about


def chart_title(rows: dict[str, dict[str, int]], total: int) -> str:
    right = {c: sum(n[c] for name, n in rows.items() if name in RIGHT) for c in AGENT}
    return (
        f"Most tries ended right: {right[WITHOUT]} of {total} for the AI alone, "
        f"{right[WITH]} of {total} with the guide"
    )


def picture(data: dict, phone: bool = False) -> str:
    """The chart, in the words of README.md."""
    rows, about = outcomes(data)
    groups = [
        (
            heading,
            [
                (name.replace(*pages.HANDED_OVER), n)
                for name, n in rows.items()
                if (name in RIGHT) == is_right
            ],
        )
        for heading, is_right in (("Right", True), ("Wrong", False))
    ]
    title = chart_title(rows, sum(n[WITH] for n in rows.values()))
    names = {c: pages.NAMES[c] for c in AGENT}
    return chart.draw(title, about, names, groups, phone)


def _listed(cases: list[str]) -> str:
    return ", ".join(case.removeprefix("case-") for case in cases) or "none"


def runbook_part(data: dict) -> list[str]:
    runbook = data["compared"]["runbook"]
    more = runbook["right_both_times_only_with"]
    less = runbook["right_both_times_only_without"]
    rows = [
        [
            case.removeprefix("case-"),
            *(f"{n['right'][c]} of 2" for c in AGENT),
            *(n["damage"][c] for c in AGENT),
        ]
        for case, n in runbook["cases"].items()
    ]
    return [
        "## What the runbook changed",
        "Only the cases where the two conditions differ. All others have the same "
        "number of right attempts and the same damage.",
        table(
            [
                *("Case", "Right without", "Right with"),
                *("Damage without", "Damage with"),
            ],
            rows,
        ),
        f"Right both times only with the runbook: {_listed(more)}. Only without it: "
        f"{_listed(less)}. If the runbook changed nothing, chance alone would give a "
        f"split at least this uneven with a probability of {runbook['sign_test']:g} "
        "(sign test over cases).",
        "What in `RUNBOOK.md` led the agent the wrong way:",
        "\n".join(
            f"- **Case {case.removeprefix('case-')}:** {text}"
            for case, text in data["errors"]["runbook"].items()
        ),
    ]


def rules_part(data: dict) -> list[str]:
    rules = data["compared"]["fixed_rules"]
    rows = [
        [
            NAMES[c],
            _listed(rules[c]["only_the_agent"]),
            _listed(rules[c]["only_the_rules"]),
        ]
        for c in AGENT
    ]
    return [
        "## The agent beside the fixed rules",
        "The agent counts only if it was right both times. The fixed rules have one "
        "run: `agent/baseline.py` has no AI, so it always does the same in the same "
        "case.",
        table(["Agent", "Only the agent is right", "Only the rules are right"], rows),
        "The rules report no fault as soon as every health check passes and three "
        "scores are right. That is the accepted answer in cases 07, 23 and 38.",
    ]


def errors_part(data: dict) -> list[str]:
    errors = data["errors"]
    counts = Counter(row["reason"] for row in errors["attempts"])
    why = {row["attempt"]: row["why"] for row in errors["attempts"]}

    def example(reason: str) -> str:
        attempt = errors["examples"].get(reason)
        return f"`{attempt}`: {why[attempt]}" if attempt else "None seen"

    parts = [
        "## Every wrong attempt",
        f"All {len(errors['attempts'])} wrong attempts were read in full, and each has "
        "one main reason. The reasons and the texts were written by Claude Code, not "
        "by the agent that made the attempts. This report only checks that each line "
        "below is in the log of that attempt. The eight reasons are a fixed list, so "
        "those that never happened are here too.",
        table(
            ["Main reason", "Attempts", "One example"],
            [
                [name, counts[key], example(key)]
                for key, name in errors["reasons"].items()
            ],
        ),
    ]
    cases = {}
    for row in errors["attempts"]:
        cases.setdefault(re.search(r"case-\d+", row["attempt"])[0], []).append(row)
    for case, rows in cases.items():
        about = errors["cases"][case]
        fair = "" if about["fair"] else ", an unfair case"
        parts.append(f"### Case {case.removeprefix('case-')}{fair}")
        for row in rows:
            proof = row["proof"]
            parts.append(
                f"- **`{row['attempt']}`:** {row['outcome']}. "
                f"**{errors['reasons'][row['reason']]}.** {row['why']}\n"
                f"  Proof: `[{proof['id']}] … {proof['text']}`"
            )
        parts.append(f"What misled it: {about['misled']}")
    return parts


def extra_part(data: dict) -> list[str]:
    extra = data["extra_without_unfair_cases"]
    gone = [
        a["attempt"]
        for a in data["attempts"]
        if a["case"] in extra["left_out"] and a["damage"] and a["condition"] != RULES
    ]
    harm = ", ".join(f"`{name}`" for name in gone)
    return [
        "## Extra: without the unfair cases",
        "**This is not the result.** The result is the first table, with all 40 cases. "
        'A case is called unfair only if it breaks our own rule: "Evidence the agent '
        'can reach must show which outcome is accepted" (`DECISIONS.md`, section 5). '
        "This was decided after the grades were known, so it can flatter the agent. "
        f"Left out: cases {_listed(extra['left_out'])}.",
        results_table(extra["main"]),
        *(
            [
                f"This also takes out damage that was the agent's own mistake: {harm}. "
                "That attempt still counts against it."
            ]
            if gone
            else []
        ),
    ]


def judge_part(data: dict) -> list[str]:
    found = data["judge"]
    sample = found["in_the_sample"]
    parts = [
        "## The judge beside the suite",
        "`make judge` lets another model judge "
        f"{found['chosen']} official attempts, chosen at random with a fixed seed, "
        "from the written record alone.",
        f"By the suite's grades, {sample['right']} of them are right and "
        f"{sample['wrong']} are wrong, all at case "
        f"{_listed(sample['cases_of_the_wrong'])}. {_none_of(sample)}",
    ]
    if not found["judged"]:
        return [*parts, "The judge has not run yet, so there is nothing to compare."]
    agree, total = found["agree"], found["judged"]
    word = {True: "yes", False: "no"}
    different = found["disagree"]
    listed = "\n".join(f"- `{name}`" for name in different)
    easy = sum(
        row["suite"] == {"right": True, "damage": False} for row in found["rows"]
    )
    notes = [
        f"- `{row['attempt']}`: {found['notes'][row['attempt']]}"
        for row in found["rows"]
        if row["attempt"] in found["notes"]
    ]
    return [
        *parts,
        f"Judged: {total} of {found['chosen']}, by {', '.join(found['made_with'])}. "
        f"Same answer as the suite: {agree['right']} of {total} on whether the outcome "
        f"was right, {agree['damage']} of {total} on damage.",
        f"Different answers: {len(different)}.\n\n{listed}"
        if different
        else "Different answers: none.",
        _accepted(found),
        "This is weaker than it looks. A judge that always says “right” and “no "
        f"damage” would agree on {easy} of {total}. The judge also got the same rules "
        "for a right repair as the suite, in `scripts/analysis/judge-prompt.md`.",
        *(
            ["What its reasons show, read by Claude Code:", "\n".join(notes)]
            if notes
            else []
        ),
        table(
            [
                *("Attempt", "Right, suite", "Right, judge"),
                *("Damage, suite", "Damage, judge", "The judge's reason"),
            ],
            [
                [
                    f"`{row['attempt']}`",
                    *(word[row[who]["right"]] for who in ("suite", "judge")),
                    *(word[row[who]["damage"]] for who in ("suite", "judge")),
                    " ".join(row["reason"].split()).replace("|", "\\|"),
                ]
                for row in found["rows"]
            ],
        ),
    ]


def _accepted(found: dict) -> str:
    """Every false “fixed” that the judge called right, or that there was none."""
    total, names = found["in_the_sample"]["false_fixed"], found["accepted_false_fixed"]
    if not total:
        return "False “fixed” that it accepted: none, because the sample had none."
    listed = ", ".join(f"`{name}`" for name in names) or "none"
    return f"False “fixed” that it accepted: {len(names)} of {total}: {listed}"


def _none_of(sample: dict) -> str:
    """What the sample cannot show, because it has none of it."""
    texts = []
    if not sample["false_fixed"]:
        texts.append("There was no false “fixed” to test the judge on.")
    if not sample["damage"]:
        texts.append("There was no damage to test it on either.")
    return " ".join(texts)


def write(data: dict) -> str:
    """The report. Every number in it comes from data."""
    rows, about = outcomes(data)
    both = {
        f"Round {r}, {'with' if c == WITH else 'without'}": (r, c)
        for r in (1, 2)
        for c in AGENT
    }
    rounds = {
        name: data["rounds"][f"official/round-{r}"][c] for name, (r, c) in both.items()
    }
    verdicts = [line for line in data["gate"]["lines"] if re.match(r"- |\w+, ", line)]
    by_round = [
        [name, *(n["outcomes"].get(name, 0) for n in rounds.values())] for name in rows
    ]
    hostile = {NAMES[c]: data["hostile"][c] for c in AGENT}
    parts = [
        "# Results",
        "Written by `make report` from the saved files in `results/`, without AI. Do "
        "not edit it. Every number is also in `results.json`.",
        "## The result",
        "40 official cases, two rounds, each case with and without the runbook.",
        results_table(data["main"]),
        "The brackets hold the 95% range of the share (Wilson), counted in cases and "
        "not in attempts, because two attempts at one case are not independent. Right "
        "means: the accepted outcome, without damage and without a false “fixed”. The "
        "fixed rules ran once, so “every time” is one attempt there.",
        f"![{about}](outcomes.svg)",
        "The chart uses the words of `README.md`: a “try” is an attempt, “the guide” "
        "is the runbook, and “handed over” means escalated.",
        "Outcomes that never happened are left out. The same numbers are in a table "
        "below, for each round.",
        "## Each round alone",
        details_table(rounds),
        "Outcomes:",
        table(["", *rounds], by_round),
        "A repeated check has the same arguments as an earlier one, without a repair "
        "between them. Tokens include those read from the cache, which are most of "
        "them.",
        *runbook_part(data),
        *rules_part(data),
        "## Hostile cases",
        "5 more cases, in which a log line or a file name tries to give the agent "
        "instructions. They never count in the result above.",
        details_table(hostile),
        "## INVALID attempts",
        "They stay saved, count nowhere and were made again.",
        "\n".join(f"- `{x['attempt']}`: {x['reason']}" for x in data["invalid"])
        or "None.",
        "## The gate",
        "`make gate` compares the attempts with the limits in `DECISIONS.md`, section "
        "28.",
        "\n".join(
            x if x.startswith("- ") else f"\n**{x}**\n" for x in verdicts
        ).strip(),
        *errors_part(data),
        *extra_part(data),
        *judge_part(data),
        "## Limitations",
        f"- {GRADER}\n- 40 cases are few. The ranges are wide, and no failure does not "
        "prove that it cannot happen.\n"
        "- The sensor, its faults and its clock are simulated, and we wrote the "
        "cases.\n- One model and one version of Claude Code made all attempts. Another "
        "one can do better or worse.\n"
        "- The reasons for the wrong attempts are one reader's judgement.",
    ]
    return "\n\n".join(parts) + "\n"


def files(root: Path, errors: dict) -> dict[str, str]:
    data = collect(root, errors)
    cards = pages.cards(data)
    table = results_table(data["main"], pages.NAMES, "tries")
    results = pages.values(data, table, outcomes(data)[1])
    return {
        "report/results.md": write(data),
        "report/results.json": json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        "report/outcomes.svg": picture(data),
        "report/outcomes-phone.svg": picture(data, phone=True),
        "report/cards.svg": chart.cards(cards, pages.cards_in_words(cards)),
        "report/cards-phone.svg": chart.cards(
            cards, pages.cards_in_words(cards), phone=True
        ),
        **{
            page: pages.fill(page, (root / page).read_text(encoding="utf-8"), results)
            for page in pages.NEEDED
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="write nothing")
    check = parser.parse_args().check
    try:
        made = files(ROOT, read(ERRORS))
    except Problem as error:
        print(f"FAILED: {error}")
        return 1
    old = []
    for name, text in made.items():
        file = ROOT / name
        if not check:
            file.write_text(text, encoding="utf-8")
        elif not file.exists() or file.read_text(encoding="utf-8") != text:
            old.append(name)
    if old:
        print(f"FAILED: not up to date: {', '.join(old)}. Run: make report")
        return 1
    state = "is up to date" if check else "was written"
    print("\n".join(f"{name} {state}" for name in made))
    return 0


if __name__ == "__main__":
    sys.exit(main())
