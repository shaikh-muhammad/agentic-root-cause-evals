"""The public API, and API docs that work with the network off."""

import os
from pathlib import Path

from fastapi import Depends, FastAPI, Response
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from arc_api import auth, db, errors
from arc_api.models import (
    Credentials,
    File,
    Health,
    SensorDetail,
    SensorSummary,
    User,
)

# The image holds the Swagger UI files. Unit tests run without them.
SWAGGER_UI_DIR = Path(os.environ.get("SWAGGER_UI_DIR", "/opt/swagger-ui"))
SWAGGER_UI_URL = "/static/swagger-ui"

SIGNED_IN = [Depends(auth.require_user)]

# The built-in docs pages load files from a CDN, so they are turned off.
app = FastAPI(title="Agentic Root Cause API", docs_url=None, redoc_url=None)
errors.install(app)
app.mount(
    SWAGGER_UI_URL,
    StaticFiles(directory=SWAGGER_UI_DIR, check_dir=False),
    name="swagger-ui",
)


@app.get("/health")
def health() -> Health:
    return Health(status="ok")


@app.post("/login", responses=errors.responses(401, 422))
def login(credentials: Credentials, response: Response) -> User:
    user, token = auth.sign_in(credentials)
    # Not "secure" yet: the browser reaches the console over plain HTTP.
    response.set_cookie(
        auth.COOKIE,
        token,
        max_age=int(auth.SESSION_LENGTH.total_seconds()),
        httponly=True,
        samesite="strict",
    )
    return user


@app.get("/sensors", dependencies=SIGNED_IN, responses=errors.responses(401))
def list_sensors() -> list[SensorSummary]:
    return db.list_sensors()


@app.get(
    "/sensors/{sensor_id}",
    dependencies=SIGNED_IN,
    responses=errors.responses(401, 404, 422),
)
def get_sensor(sensor_id: str) -> SensorDetail:
    return _find_sensor(sensor_id)


@app.get(
    "/sensors/{sensor_id}/files",
    dependencies=SIGNED_IN,
    responses=errors.responses(401, 404, 422),
)
def list_files(sensor_id: str) -> list[File]:
    return _find_sensor(sensor_id)["files"]


def _find_sensor(sensor_id: str) -> dict:
    sensor = db.find_sensor(sensor_id)
    if sensor is None:
        raise errors.ApiError(404, "not_found", "There is no such sensor.")
    return sensor


@app.get("/docs", include_in_schema=False)
def docs() -> HTMLResponse:
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=app.title,
        swagger_js_url=f"{SWAGGER_UI_URL}/swagger-ui-bundle.js",
        swagger_css_url=f"{SWAGGER_UI_URL}/swagger-ui.css",
        swagger_favicon_url=f"{SWAGGER_UI_URL}/favicon-32x32.png",
        swagger_ui_parameters={"validatorUrl": None},
    )
