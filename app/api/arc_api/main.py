"""API skeleton: a health check, and API docs that work with the network off."""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# The image holds the Swagger UI files. Unit tests run without them.
SWAGGER_UI_DIR = Path(os.environ.get("SWAGGER_UI_DIR", "/opt/swagger-ui"))
SWAGGER_UI_URL = "/static/swagger-ui"


class Health(BaseModel):
    status: str


# The built-in docs pages load files from a CDN, so they are turned off.
app = FastAPI(title="Agentic Root Cause API", docs_url=None, redoc_url=None)
app.mount(
    SWAGGER_UI_URL,
    StaticFiles(directory=SWAGGER_UI_DIR, check_dir=False),
    name="swagger-ui",
)


@app.get("/health")
def health() -> Health:
    return Health(status="ok")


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
