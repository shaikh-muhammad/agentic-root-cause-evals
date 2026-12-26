"""Runs the public API and the sensors' intake in one process."""

import asyncio

import uvicorn

from arc_api import attempts, auth, clock, db, intake, main


async def serve() -> None:
    public = uvicorn.Config(main.app, host="0.0.0.0", port=8000)
    # Certificate checks for the sensors belong here, as ssl_* arguments.
    reports = uvicorn.Config(intake.app, host="0.0.0.0", port=8001, access_log=False)
    await asyncio.gather(
        uvicorn.Server(public).serve(), uvicorn.Server(reports).serve()
    )


if __name__ == "__main__":
    attempts.load_all()  # A bad attempt file must stop the API here, not later.
    clock.now()  # So must a missing case clock.
    db.prepare(auth.DEMO_USERS)
    asyncio.run(serve())
