"""Where sensors send their reports: a separate app, on a port of its own.

It is reachable only inside the Docker network, and it is not in the public API
description.
"""

from typing import Annotated

from fastapi import Depends, FastAPI

from arc_api import certificates, clock, db, errors
from arc_api.models import Report

app = FastAPI(openapi_url=None)
errors.install(app)


@app.post("/reports", status_code=204)
def receive_report(
    report: Report, sender: Annotated[str | None, Depends(certificates.sender)]
) -> None:
    if sender is not None and sender != report.id:
        raise errors.ApiError(
            403,
            "certificate_refused",
            f"The certificate belongs to {sender}, not to {report.id}.",
        )
    db.store_report(report, clock.now(), verified=sender is not None)
