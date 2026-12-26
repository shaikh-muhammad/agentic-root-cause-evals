"""The one format that every error answer uses (R8)."""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException


class ErrorDetail(BaseModel):
    field: str
    message: str


class Error(BaseModel):
    error: str
    message: str
    details: list[ErrorDetail] = []


class ApiError(Exception):
    def __init__(self, status: int, error: str, message: str) -> None:
        self.status = status
        self.body = Error(error=error, message=message)


def responses(*statuses: int) -> dict[int | str, dict]:
    """Describes these error answers in the OpenAPI file."""
    return {
        status: {"model": Error, "description": HTTPStatus(status).phrase}
        for status in statuses
    }


def install(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _invalid_input)


def _api_error(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(exc.body.model_dump(), exc.status)


def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
    """The framework's own errors, such as an unknown path."""
    phrase = HTTPStatus(exc.status_code).phrase
    body = Error(error=phrase.lower().replace(" ", "_"), message=phrase)
    return JSONResponse(body.model_dump(), exc.status_code, exc.headers)


def _invalid_input(_: Request, exc: RequestValidationError) -> JSONResponse:
    # Only the field and the reason. The default answer also repeats the input,
    # which would send a password back.
    details = []
    for problem in exc.errors():
        path = problem["loc"][1:] if problem["type"] != "json_invalid" else ()
        details.append(
            ErrorDetail(
                field=".".join(map(str, path)) or "body", message=problem["msg"]
            )
        )
    body = Error(
        error="invalid_input", message="The input is not valid.", details=details
    )
    return JSONResponse(body.model_dump(), 422)
