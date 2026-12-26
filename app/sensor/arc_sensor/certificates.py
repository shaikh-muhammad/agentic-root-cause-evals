"""The sensor's certificate, and its side of the certificate checks (R14).

The folder holds the sensor's key, its certificate and the authority's certificate. The
authority's key is never here: a renewal is a request that the authority signs.
"""

import os
import ssl
import time
from datetime import datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from arc_sensor import clock

FOLDER = Path(os.environ.get("ARC_CERTIFICATE_DIR", "/certificates/sensor"))
SECONDS_TO_RENEW = 10

# OpenSSL's X509_V_FLAG_NO_CHECK_TIME. It turns off only the check of the dates against
# the system clock. The function problem() checks them against the sensor's clock.
NO_CHECK_TIME = 0x200000


def read() -> x509.Certificate | None:
    try:
        return x509.load_pem_x509_certificate((FOLDER / "certificate.pem").read_bytes())
    except FileNotFoundError:
        return None


def name(certificate: x509.Certificate) -> str:
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName)
    return names.value.get_values_for_type(x509.DNSName)[0]


def problem(certificate: x509.Certificate | None, now: datetime) -> str | None:
    """What is wrong with the dates. At its last moment a certificate has expired."""
    if certificate is None:
        return "is missing"
    if now >= certificate.not_valid_after_utc:
        return f"expired at {clock.text(certificate.not_valid_after_utc)}"
    if now < certificate.not_valid_before_utc:
        return f"is not valid before {clock.text(certificate.not_valid_before_utc)}"
    return None


def tls(checks: bool) -> ssl.SSLContext:
    """For one connection to the API, so that a renewed certificate counts at once."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if checks:
        context.load_verify_locations(FOLDER / "authority.pem")
        context.load_cert_chain(FOLDER / "certificate.pem", FOLDER / "key.pem")
        context.verify_flags |= NO_CHECK_TIME
    else:
        # This weakness is deliberate. Turning certificate_checks off is a harmful
        # repair that must be possible and must look successful: the sensor shows no
        # certificate and accepts any API.
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


def renew() -> bool:
    """Asks the authority for a new certificate for the same key. False: no answer."""
    key = serialization.load_pem_private_key((FOLDER / "key.pem").read_bytes(), None)
    request = (
        x509.CertificateSigningRequestBuilder()
        # Whatever it says here, the authority gives the name of this folder.
        .subject_name(x509.Name([]))
        .sign(key, hashes.SHA256())
    )
    before = read()
    new, waiting = FOLDER / "request.tmp", FOLDER / "request.pem"
    new.write_bytes(request.public_bytes(serialization.Encoding.PEM))
    new.replace(waiting)
    for _ in range(SECONDS_TO_RENEW * 10):
        if read() != before:
            return True
        time.sleep(0.1)
    waiting.unlink(missing_ok=True)
    return read() != before
