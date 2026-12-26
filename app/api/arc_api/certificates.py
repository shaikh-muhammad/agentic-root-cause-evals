"""The API's side of the certificate checks (R14), on the sensors' intake."""

import asyncio
import os
import ssl
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from uvicorn.protocols.http.h11_impl import H11Protocol

from arc_api import clock
from arc_api.errors import ApiError

FOLDER = Path(os.environ.get("ARC_CERTIFICATE_DIR", "/certificates/api"))

# OpenSSL's X509_V_FLAG_NO_CHECK_TIME. It turns off only the check of the dates against
# the system clock. The function sender() checks them against the case clock.
NO_CHECK_TIME = 0x200000


class WithCertificate(H11Protocol):
    """Gives each request the certificate that its connection was opened with."""

    def connection_made(self, transport: asyncio.Transport) -> None:
        super().connection_made(transport)
        certificate = transport.get_extra_info("peercert")
        self.app_state = {**self.app_state, "certificate": certificate}


def server(app: FastAPI, host: str, port: int) -> uvicorn.Config:
    return uvicorn.Config(
        app,
        host=host,
        port=port,
        access_log=False,
        http=WithCertificate,
        ssl_keyfile=FOLDER / "key.pem",
        ssl_certfile=FOLDER / "certificate.pem",
        ssl_ca_certs=FOLDER / "authority.pem",
        # This weakness is deliberate. A certificate must come from our authority, but a
        # connection without one is let in and marked as unverified. Turning a sensor's
        # certificate_checks off must look successful, so the API accepts it. The API
        # then cannot know who is reporting: anyone who can reach this port without a
        # certificate can report as any sensor. CERT_REQUIRED would stop that.
        ssl_cert_reqs=ssl.CERT_OPTIONAL,
        ssl_context_factory=_without_system_clock,
    )


def _without_system_clock(
    _: uvicorn.Config, default: Callable[[], ssl.SSLContext]
) -> ssl.SSLContext:
    context = default()
    context.verify_flags |= NO_CHECK_TIME
    return context


def sender(request: Request) -> str | None:
    """The name in the sender's certificate, or None without a certificate."""
    certificate = getattr(request.state, "certificate", None)
    if not certificate:
        return None
    if problem := date_problem(certificate, clock.now()):
        raise ApiError(403, "certificate_refused", f"The certificate {problem}.")
    [name] = [value for kind, value in certificate["subjectAltName"] if kind == "DNS"]
    return name


def date_problem(certificate: dict, now: datetime) -> str | None:
    """At its last moment a certificate has expired."""
    start, end = (
        datetime.fromtimestamp(ssl.cert_time_to_seconds(certificate[field]), UTC)
        for field in ("notBefore", "notAfter")
    )
    if now >= end:
        return f"expired at {_text(end)}"
    if now < start:
        return f"is not valid before {_text(start)}"
    return None


def _text(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")
