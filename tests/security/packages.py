"""Decides whether known problems in our packages fail "make test-security".

    python -m tests.security.packages list    every package in the lock files
    python -m tests.security.packages judge   reads the scans in /out, prints a table

A high or critical problem fails if there is a fix for it. If there is none yet, it must
be in no-fix-yet.json with a reason. Smaller problems are only counted.
scripts/package-check.sh makes the scans.
"""

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
OUT = Path("/out")
SCANS = ("lock-files", "api-image", "sensor-image", "console-image")
PYTHON_LOCKS = (
    "app/api/requirements.lock",
    "app/sensor/requirements.lock",
    "tests/environment/requirements.lock",
)
NPM_LOCKS = ("app/web/package-lock.json", "tests/environment/package-lock.json")
SERIOUS = ("Critical", "High")


def packages(root: Path) -> list[str]:
    """As package URLs, which the scanner reads. With those that only tests use."""
    found = set()
    for lock in PYTHON_LOCKS:
        text = (root / lock).read_text(encoding="utf-8")
        for name, version in re.findall(r"^([\w.-]+)==([^\s\\]+)", text, re.MULTILINE):
            found.add(f"pkg:pypi/{re.sub(r'[-_.]+', '-', name).lower()}@{version}")
    for lock in NPM_LOCKS:
        entries = json.loads((root / lock).read_text(encoding="utf-8"))["packages"]
        for path, entry in entries.items():
            if path:  # The empty one is the project itself.
                name = quote(path.rpartition("node_modules/")[2], safe="/")
                found.add(f"pkg:npm/{name}@{entry['version']}")
    return sorted(found)


@dataclass
class Problem:
    id: str
    package: str
    version: str
    severity: str
    fixed_in: str | None
    where: set[str] = field(default_factory=set)


def problems(scans: dict[str, dict]) -> list[Problem]:
    """Each problem once, although many packages come from the same source package."""
    found: dict[tuple, Problem] = {}
    for where, scan in scans.items():
        for match in scan["matches"]:
            problem, artifact = match["vulnerability"], match["artifact"]
            source = (artifact.get("upstreams") or [{"name": artifact["name"]}])[0]
            fix = problem["fix"]
            fixed = None
            if fix["state"] == "fixed":
                fixed = ", ".join(fix["versions"]) or "a newer version"
            key = (problem["id"], source["name"], fixed)
            one = found.setdefault(
                key, Problem(*key[:2], artifact["version"], problem["severity"], fixed)
            )
            one.where.add(where)
    return sorted(
        found.values(), key=lambda one: (one.severity, one.package, one.id, one.version)
    )


def judge(
    found: list[Problem], accepted: list[dict]
) -> tuple[list[str], list[str], list[str]]:
    """What fails, what is accepted, and which entries of the list are not needed."""
    reasons = {
        (id_, entry["package"]): entry["reason"].strip()
        for entry in accepted
        for id_ in entry["problems"]
    }
    failed, allowed, used = [], [], set()
    for one in found:
        if one.severity not in SERIOUS:
            continue
        key = (one.id, one.package)
        where = ", ".join(sorted(one.where))
        line = f"{one.severity:8}  {one.package} {one.version}  {one.id}  ({where})"
        if one.fixed_in:
            failed.append(f"{line}: fixed in {one.fixed_in}")
        elif not reasons.get(key):
            failed.append(f"{line}: no fix yet, and no reason in no-fix-yet.json")
        else:
            used.add(key)
            allowed.append(f"{line}: {reasons[key]}")
    unused = [f"{id_} in {package}" for id_, package in sorted(set(reasons) - used)]
    return failed, allowed, unused


def main(command: str) -> int:
    if command == "list":
        print("\n".join(packages(ROOT)))
        return 0
    scans = {
        name: json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))
        for name in SCANS
    }
    listed = json.loads((ROOT / "tests/security/no-fix-yet.json").read_text("utf-8"))
    found = problems(scans)
    failed, allowed, unused = judge(found, listed["accepted"])
    smaller = Counter(one.severity for one in found if one.severity not in SERIOUS)
    lines = [
        f"Packages in the lock files: {len(packages(ROOT))}. Images: 3.",
        f"Accepted, because there is no fix yet: {len(allowed)}",
        *(f"  {line}" for line in allowed),
        "Smaller problems, only counted: "
        + (", ".join(f"{n} {name}" for name, n in smaller.most_common()) or "none"),
        *(f"No longer needed in no-fix-yet.json: {one}" for one in unused),
        *(f"FAILED  {line}" for line in failed),
        f"{'FAILED' if failed else 'PASSED'} package check: "
        f"{len(failed)} high or critical problems to solve",
    ]
    (OUT / "result.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
