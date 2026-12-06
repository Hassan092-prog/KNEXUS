"""Canonical safe HTTP errors for the API."""
from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas import ErrorResponse

_PHASE2_ERROR_CODES = frozenset(
    {
        "CSRF_REQUIRED",
        "INVALID_CREDENTIALS",
        "TOO_MANY_ATTEMPTS",
        "UNAUTHENTICATED",
    }
)


class _AuthErrorEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detail: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    code: Literal[
        "CSRF_REQUIRED",
        "INVALID_CREDENTIALS",
        "TOO_MANY_ATTEMPTS",
        "UNAUTHENTICATED",
    ]
    request_id: UUID


class APIProblem(Exception):
    def __init__(self, status_code: int, code: str, detail: str) -> None:
        self.status_code = status_code
        self.code = code
        self.detail = detail


def _request_id(request: Request) -> UUID:
    value = getattr(request.state, "request_id", None)
    if isinstance(value, UUID):
        return value
    value = uuid4()
    request.state.request_id = value
    return value


def error_response(request: Request, status: int, code: str, detail: str) -> JSONResponse:
    request_id = _request_id(request)
    if code in _PHASE2_ERROR_CODES:
        body: ErrorResponse | _AuthErrorEnvelope = _AuthErrorEnvelope(
            detail=detail, code=code, request_id=request_id
        )
    else:
        body = ErrorResponse(detail=detail, code=code, request_id=request_id)
    return JSONResponse(
        status_code=status,
        content=body.model_dump(mode="json"),
        headers={"X-Request-ID": str(request_id)},
    )


async def handle_api_problem(request: Request, exc: APIProblem) -> JSONResponse:
    return error_response(request, exc.status_code, exc.code, exc.detail)


async def handle_validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return error_response(
        request, 422, "VALIDATION_ERROR", "The request does not match the API contract."
    )


async def handle_http_error(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    if exc.status_code == 404:
        return error_response(request, 404, "NOT_FOUND", "The requested resource was not found.")
    if exc.status_code == 403:
        return error_response(request, 403, "FORBIDDEN", "This action is not permitted.")
    if exc.status_code == 401:
        return error_response(request, 401, "UNAUTHORIZED", "Authentication is required.")
    return error_response(request, exc.status_code, "INTERNAL_ERROR", "The request could not be completed.")


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    return error_response(request, 500, "INTERNAL_ERROR", "The request could not be completed.")
