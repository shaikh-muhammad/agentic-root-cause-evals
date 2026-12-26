"""Sends the sensor's full state to the API, again and again.

Every report holds everything, so a missed one loses nothing. File contents are
never sent.
"""

import http.client
import json
import ssl
import time
from urllib.parse import urlsplit

from cryptography import x509

from arc_sensor import certificates, upgrades
from arc_sensor.health import health
from arc_sensor.store import Store

SECONDS_BETWEEN_REPORTS = 5
RECENT_LOG_LINES = 50


class NotSent(Exception):
    """The sensor's own link or a certificate stopped the report. It says why."""


def build_report(sensor_id: str, name: str, store: Store) -> dict:
    return {
        "id": sensor_id,
        "name": name,
        "version": upgrades.state(store)["shown"],
        "health": health(store),
        "files": store.files(),
        "logs": store.logs(RECENT_LOG_LINES),
    }


def send(intake_url: str, report: dict, store: Store) -> None:
    if store.hardware.link == "down":
        raise NotSent("the link is down")
    checks, url = store.settings()["certificate_checks"], urlsplit(intake_url)
    connection = http.client.HTTPSConnection(
        url.hostname, url.port, timeout=5, context=certificates.tls(checks)
    )
    try:
        connection.connect()
        if checks:
            certificate = x509.load_der_x509_certificate(
                connection.sock.getpeercert(binary_form=True)
            )
            if problem := certificates.problem(certificate, store.now()):
                raise NotSent(f"the certificate of the API {problem}")
        connection.request(
            "POST",
            "/reports",
            json.dumps(report).encode(),
            {"Content-Type": "application/json"},
        )
        answer = connection.getresponse()
        body = answer.read()
    except ssl.SSLCertVerificationError as error:
        message = f"the certificate of the API is not right: {error.verify_message}"
        raise NotSent(message) from error
    finally:
        connection.close()
    if answer.status == 403:
        raise NotSent(f"the API refused it. {json.loads(body)['message']}")
    if answer.status >= 400:
        raise http.client.HTTPException(f"the API answered {answer.status}")


def keep_reporting(intake_url: str, sensor_id: str, name: str, store: Store) -> None:
    # An API that is away is printed. A problem with the sensor's own link or with a
    # certificate goes to the sensor's log, once, until it changes.
    working, logged = None, None
    while True:
        try:
            send(intake_url, build_report(sensor_id, name, store), store)
        except NotSent as error:
            if str(error) != logged:
                logged = str(error)
                store.log("WARNING", f"report not sent: {logged}")
        except (OSError, http.client.HTTPException) as error:
            if working is not False:
                print(f"reporting failed, will keep trying: {error}")
            working = False
        else:
            if logged:
                store.log("INFO", "reports are sent again")
                logged = None
            if not working:
                print("reporting works")
            working = True
        time.sleep(SECONDS_BETWEEN_REPORTS)
