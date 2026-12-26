"""Where sensors send their reports: a separate app, on a port of its own.

It is reachable only inside the Docker network, and it is not in the public API
description.
"""

from fastapi import FastAPI

from arc_api import clock, db, errors
from arc_api.models import Report

app = FastAPI(openapi_url=None)
errors.install(app)


@app.post("/reports", status_code=204)
def receive_report(report: Report) -> None:
    db.store_report(report, clock.now())
