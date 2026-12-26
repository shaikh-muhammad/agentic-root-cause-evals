"""The authority that issues every certificate. It runs in a container of its own.

    serve                 creates what is missing, then answers renewals
    create OUT            another authority, for tests
    issue NAME OUT        a new key and certificate, for tests

Its key stays in its own volume. The API and the sensors never get it. Each of them has
a folder that only it shares with the authority: a renewal is a request in that folder,
and the authority signs it for the name of the folder. So nobody can get a certificate
with another name. Dates come from the case clock.
"""

import argparse
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import case_clock
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

AUTHORITY = Path("/authority")
CERTIFICATES = Path("/certificates")
NAMES = ("api", "sensor-01", "sensor-02")
ONE_YEAR = timedelta(days=365)
# A sensor's clock can be a little behind.
EARLIER = timedelta(days=1)


def create_authority(folder: Path) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Sensor authority")])
    now = case_clock.now()
    certificate = _sign(name, name, key.public_key(), key, now - EARLIER, 10 * ONE_YEAR)
    # Members of the group may read it. Only the container that plants faults and runs
    # the live tests is a member and has this folder.
    _write(folder / "key.pem", _key_text(key), 0o640)
    _write(folder / "authority.pem", certificate, 0o644)


def issue(
    folder: Path, name: str, public_key: ec.EllipticCurvePublicKey, end: datetime
) -> bytes:
    """A certificate signed by the authority in this folder, valid until end."""
    key = serialization.load_pem_private_key((folder / "key.pem").read_bytes(), None)
    issuer = x509.load_pem_x509_certificate((folder / "authority.pem").read_bytes())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    start = end - ONE_YEAR - EARLIER
    length = ONE_YEAR + EARLIER
    return _sign(subject, issuer.subject, public_key, key, start, length, name)


def issue_with_new_key(authority: Path, name: str, out: Path, end: datetime) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    _write(out / "key.pem", _key_text(key), 0o600)
    _write(out / "authority.pem", (authority / "authority.pem").read_bytes(), 0o644)
    _write(
        out / "certificate.pem", issue(authority, name, key.public_key(), end), 0o644
    )


def replace_certificate(folder: Path, certificate: bytes) -> None:
    _write(folder / "certificate.pem", certificate, 0o644)


def answer_renewal(authority: Path, name: str, folder: Path) -> None:
    waiting = folder / "request.pem"
    try:
        request = x509.load_pem_x509_csr(waiting.read_bytes())
    except FileNotFoundError:
        return
    except ValueError:
        print(f"{name}: refused a request that cannot be read")
        waiting.unlink(missing_ok=True)
        return
    if request.is_signature_valid:
        end = case_clock.now() + ONE_YEAR
        certificate = issue(authority, name, request.public_key(), end)
        replace_certificate(folder, certificate)
        print(f"{name}: renewed")
    else:
        print(f"{name}: refused a request with a wrong signature")
    waiting.unlink(missing_ok=True)


def serve() -> None:
    if not (AUTHORITY / "authority.pem").exists():
        create_authority(AUTHORITY)
    for name in NAMES:
        if not (CERTIFICATES / name / "certificate.pem").exists():
            end = case_clock.now() + ONE_YEAR
            issue_with_new_key(AUTHORITY, name, CERTIFICATES / name, end)
            print(f"{name}: issued")
    (AUTHORITY / "ready").touch()
    while True:
        for name in NAMES:
            answer_renewal(AUTHORITY, name, CERTIFICATES / name)
        time.sleep(0.2)


def _sign(
    subject: x509.Name,
    issuer: x509.Name,
    public_key: ec.EllipticCurvePublicKey,
    key: ec.EllipticCurvePrivateKey,
    start: datetime,
    length: timedelta,
    name: str | None = None,
) -> bytes:
    """Without a name, it is the certificate of an authority."""
    start = start.replace(microsecond=0)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(start + length)
        .add_extension(x509.BasicConstraints(name is None, None), critical=True)
    )
    if name is not None:
        names = x509.SubjectAlternativeName([x509.DNSName(name)])
        builder = builder.add_extension(names, critical=False)
    certificate = builder.sign(key, hashes.SHA256())
    return certificate.public_bytes(serialization.Encoding.PEM)


def _key_text(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def _write(path: Path, data: bytes, mode: int) -> None:
    """Renamed into place, so nobody reads half a file. The mode is never wider."""
    new = path.with_suffix(".tmp")
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "wb") as f:
        f.write(data)
    new.replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve")
    commands.add_parser("create").add_argument("out", type=Path)
    new = commands.add_parser("issue")
    new.add_argument("name")
    new.add_argument("out", type=Path)
    new.add_argument("--authority", type=Path, default=AUTHORITY)
    new.add_argument("--ends-in", type=int, default=3600, help="seconds from now")
    arguments = parser.parse_args()
    if arguments.command == "serve":
        serve()
    arguments.out.mkdir(parents=True, exist_ok=True)
    if arguments.command == "create":
        create_authority(arguments.out)
    else:
        end = case_clock.now() + timedelta(seconds=arguments.ends_in)
        issue_with_new_key(arguments.authority, arguments.name, arguments.out, end)
