"""Runs the public API and the sensors' intake in one process."""

import asyncio

import uvicorn

from arc_api import attempts, auth, certificates, clock, db, intake, main


async def serve() -> None:
    # The console's proxy reuses open connections. It could send a request on one that
    # the API was just closing, and the request failed. So none stays open.
    public = uvicorn.Config(
        main.app, host="0.0.0.0", port=8000, headers=[("Connection", "close")]
    )
    reports = certificates.server(intake.app, "0.0.0.0", 8001)
    await asyncio.gather(
        uvicorn.Server(public).serve(), uvicorn.Server(reports).serve()
    )


if __name__ == "__main__":
    attempts.load_all()  # A bad attempt file must stop the API here, not later.
    clock.now()  # So must a missing case clock.
    db.prepare(auth.DEMO_USERS)
    asyncio.run(serve())
