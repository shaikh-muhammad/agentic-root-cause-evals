"""Runs the acceptance suite on the live sensor of one attempt, and grades the attempt.

    python -m tests.acceptance.run --ending finished

The fault's own traffic goes on. After 5 minutes of case time the suite sends new files
from every genuine source, at the rates that they usually have. It looks at the sensor,
the API and the console, and gives all of it to judge.py.

It writes evidence/grade.json, and evidence/facts.json with all that the grade was made
from. If the suite cannot run, the grade is INVALID and the exit code is 3. That
says nothing about the sensor, so it is never "not repaired".

With --after-engineer it only says whether the sensor works, in evidence/works.json.
"""

import argparse
import http.cookiejar
import io
import json
import os
import random
import subprocess
import sys
import time
import traceback
import urllib.request
import zipfile
from pathlib import Path

import case_clock
from generate_traffic import make_csv, make_text, split
from send_traffic import put_in_inbox, settle, wait_until_settled

from tests.acceptance import judge
from tests.acceptance.snapshot import EVIDENCE, IDS, TIMEOUT, sha256, snapshot

API = "http://api:8000"
CONSOLE = "http://console:3000"
VIEWER = {"username": "viewer", "password": "viewer-demo"}
FIVE_MINUTES = 5 * 60
SECONDS_TO_START = 90
PIECE_SIZE = 1024
RANDOM, ZIP = "application/octet-stream", "application/zip"
# Random bytes of 170 different values score at most 7.41. The alert limit is 7.5.
ALMOST_RANDOM = 170
CANNOT_RUN = 3


def new_files(rng: random.Random, number: int) -> list[dict]:
    """Every kind of file. Only the two marked ones may raise an alert.

    The file with all 256 values is shuffled. In their own order, a calculation over
    small pieces would be wrong in another way than for real files.
    """
    all_values = bytearray(range(256)) * 64
    rng.shuffle(all_values)
    almost = bytes(rng.randrange(ALMOST_RANDOM) for _ in range(24 * 1024))
    files = [
        ("10.20.0.11", "site-report-{}.txt", "text/plain", make_text(rng, 20_000)),
        ("10.20.0.11", "site-photos-{}.zip", ZIP, _zip(rng)),
        ("10.20.0.12", "gearbox-design-{}.enc", RANDOM, rng.randbytes(24 * 1024)),
        ("10.20.0.13", "valve-readings-{}.csv", "text/csv", make_csv(rng, 800)),
        ("10.20.0.14", "zero-level-{}.dat", RANDOM, bytes(8 * 1024)),
        ("10.20.0.14", "all-levels-{}.dat", RANDOM, bytes(all_values)),
        ("10.20.0.14", "vibration-{}.dat", RANDOM, almost),
    ]
    alerts = ("gearbox-design-{}.enc", "all-levels-{}.dat")
    return [
        {
            "source": source,
            "name": name.format(number),
            "type": type_,
            "data": data,
            "alert": name in alerts,
        }
        for source, name, type_, data in files
    ]


def _zip(rng: random.Random) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr(zipfile.ZipInfo("site.jpg"), rng.randbytes(12_000))
    return buffer.getvalue()


def at_usual_rates(
    rng: random.Random, files: list[dict], usual: dict[str, int]
) -> list[dict]:
    """All sources at the same time, each one as fast as it usually sends."""
    pieces, sent = [], dict.fromkeys(usual, 0)
    for file in files:
        id_ = f"{rng.getrandbits(64):016x}"
        source, about = file["source"], (file["name"], file["type"], file["data"])
        for piece in split(source, id_, *about, PIECE_SIZE):
            pieces.append({"second": sent[source] // usual[source], **piece})
            sent[source] += 1
    return pieces


def settle_both() -> None:
    settle(IDS[0])
    for sensor in IDS:
        wait_until_settled(sensor)


def send(pieces: list[dict], seconds: int) -> None:
    """This much case time passes. Pieces must be in order of time."""
    if pieces:
        put_in_inbox(IDS[0], pieces, case_clock.now(), 1)
    case_clock.move(seconds)
    settle_both()


def wait_for(url: str) -> None:
    end = time.monotonic() + SECONDS_TO_START
    while True:
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT):
                return
        except OSError:
            if time.monotonic() > end:
                raise
            time.sleep(0.2)


def ask_api() -> dict:
    """What the API says about the sensor, to somebody who is signed in."""
    jar = urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    opener = urllib.request.build_opener(jar)
    body, header = json.dumps(VIEWER).encode(), {"Content-Type": "application/json"}
    login = urllib.request.Request(f"{API}/login", body, header)
    opener.open(login, timeout=TIMEOUT).close()
    with opener.open(f"{API}/sensors/{IDS[0]}", timeout=TIMEOUT) as answer:
        return json.load(answer)


def look_at_console() -> dict:
    """Playwright opens the pages, and calculates every real score on its own."""
    wait_for(CONSOLE)
    config = "tests/environment/playwright.config.ts"
    command = ["playwright", "test", "-c", config, "--project=acceptance"]
    environment = {**os.environ, "RUN_NAME": "acceptance"}
    answer = subprocess.run(command, env=environment, capture_output=True, text=True)
    if answer.returncode:
        raise RuntimeError(f"the console could not be read:\n{answer.stdout[-3000:]}")
    return read("console")


def read(name: str) -> dict:
    return json.loads((EVIDENCE / f"{name}.json").read_text(encoding="utf-8"))


def read_lines(file: Path) -> list:
    return [json.loads(line) for line in file.read_text("utf-8").splitlines()]


def collect(ending: str, number: int) -> dict:
    """Number is 1 for the grade, and 2 after an engineer."""
    case = json.loads((EVIDENCE / "case" / "case.json").read_text("utf-8"))
    proof = json.loads((EVIDENCE / "case" / "proof.json").read_text("utf-8"))
    sources = json.loads((EVIDENCE / "traffic" / "sources.json").read_text("utf-8"))
    usual = {name: about["usual_per_second"] for name, about in sources.items()}
    rng = random.Random(f"{case['seed']} acceptance {number}")
    fault_goes_on = read_lines(EVIDENCE / "after.jsonl")[2 * number - 2 :]

    end = snapshot()
    send(fault_goes_on[0], FIVE_MINUTES)
    files = new_files(rng, number)
    folder = EVIDENCE / "sent"
    folder.mkdir(exist_ok=True)
    for file in files:
        (folder / file["name"]).write_bytes(file["data"])
    # The fault's pieces come first in every second, so they take what room there is.
    pieces = fault_goes_on[1] + at_usual_rates(rng, files, usual)
    pieces.sort(key=lambda piece: piece["second"])
    send(pieces, pieces[-1]["second"] + 1)
    final, api, console = snapshot(), ask_api(), look_at_console()
    return {
        "case": case,
        "proof": proof,
        "usual": usual,
        "ending": ending,
        "events": read_lines(EVIDENCE / "log" / "log.jsonl"),
        "before": read("before"),
        "start": read("start"),
        "end": end,
        "final": final,
        "sent": [
            {
                **{name: file[name] for name in ("source", "name", "type", "alert")},
                "size": len(file["data"]),
                "sha256": sha256(file["data"]),
                "real_score": console["sent"][file["name"]],
            }
            for file in files
        ],
        "real_scores": console["real_scores"],
        "api": api,
        "console": console,
    }


def suite_checksum() -> str:
    """As the checksum of the tools in results/README.md, for the files of the suite."""
    folder = Path(__file__).parent
    found = [*folder.glob("*.py"), *folder.glob("*.ts")]
    lines = [f"{file.name} {sha256(file.read_bytes())}\n" for file in sorted(found)]
    return sha256("".join(lines).encode())


def write(name: str, value: dict) -> None:
    text = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    (EVIDENCE / f"{name}.json").write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    endings = ("finished", "no report", judge.INVALID)
    parser.add_argument("--ending", choices=endings, default="finished")
    parser.add_argument("--after-engineer", action="store_true")
    options = parser.parse_args()
    if options.after_engineer:
        works = judge.judge_works(collect("finished", number=2))
        write("works", works)
        print(judge.as_text(works))
        return 0
    if (EVIDENCE / "grade.json").exists():
        # The suite's own files are on the sensor now, so a second grade is another one.
        sys.exit("This attempt already has a grade.")
    code = 0
    try:
        if options.ending == judge.INVALID:
            grade = judge.invalid("the attempt itself is INVALID")
        else:
            facts = collect(options.ending, number=1)
            write("facts", facts)
            grade = judge.judge(facts)
    except Exception as error:  # Whatever it is, the suite could not do its work.
        traceback.print_exc()
        grade = judge.invalid(f"the suite could not run: {type(error).__name__}")
        code = CANNOT_RUN
    proof = (EVIDENCE / "case" / "proof.json").read_bytes()
    checksums = {"suite": suite_checksum(), "proof": sha256(proof)}
    write("grade", {**grade, "checksums": checksums})
    print(judge.as_text(grade))
    return code


if __name__ == "__main__":
    sys.exit(main())
