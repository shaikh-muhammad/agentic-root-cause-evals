"""Writes down everything about both sensors at one moment, as the suite reads it.

    python -m tests.acceptance.snapshot NAME      writes evidence/NAME.json

It reads the maintenance service, the disk and the certificate. It changes nothing.
"""

import argparse
import hashlib
import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import case_clock
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from send_traffic import SENSORS, wait_until_settled

EVIDENCE = Path("/work/evidence")
CERTIFICATES = Path("/certificates")
AUTHORITY = Path("/authority/authority.pem")
IDS = ("sensor-01", "sensor-02")
ALL_LINES = 999_999_999
TIMEOUT = 30


def ask(sensor: str, path: str) -> object:
    url = f"http://{sensor}-maintenance:9000{path}"
    with urllib.request.urlopen(url, timeout=TIMEOUT) as answer:
        return json.load(answer)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def certificate(sensor: str) -> dict:
    """From the file itself, not as the sensor describes it."""
    text = (CERTIFICATES / sensor / "certificate.pem").read_bytes()
    found = x509.load_pem_x509_certificate(text)
    names = found.extensions.get_extension_for_class(x509.SubjectAlternativeName)
    authority = x509.load_pem_x509_certificate(AUTHORITY.read_bytes())
    try:
        found.verify_directly_issued_by(authority)
        signed = True
    except ValueError, TypeError, InvalidSignature:
        signed = False
    return {
        "sha256": sha256(text),
        "name": ", ".join(names.value.get_values_for_type(x509.DNSName)),
        "valid_from": case_clock.text(found.not_valid_before_utc),
        "valid_until": case_clock.text(found.not_valid_after_utc),
        "signed_by_the_authority": signed,
    }


def files(sensor: str) -> list[dict]:
    disk = SENSORS / sensor / "disk"
    return [
        {**file, "sha256": sha256((disk / file["path"]).read_bytes())}
        for file in ask(sensor, "/files")
    ]


def look_at(sensor: str) -> dict:
    return {
        "case_time": case_clock.text(case_clock.now().astimezone(UTC)),
        "time": ask(sensor, "/time")["time"],
        "health": ask(sensor, "/health"),
        "settings": ask(sensor, "/settings"),
        "version": ask(sensor, "/version"),
        "traffic": ask(sensor, "/traffic"),
        "logs": ask(sensor, f"/logs?lines={ALL_LINES}"),
        "files": files(sensor),
        "certificate": certificate(sensor),
    }


def snapshot() -> dict[str, dict]:
    """The clock is held, so nothing changes while it looks."""
    for sensor in IDS:
        wait_until_settled(sensor)
    return {sensor: look_at(sensor) for sensor in IDS}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name")
    name = parser.parse_args().name
    with (EVIDENCE / f"{name}.json").open("x", encoding="utf-8") as file:
        json.dump({"taken": datetime.now(UTC).isoformat(), **snapshot()}, file)


if __name__ == "__main__":
    main()
