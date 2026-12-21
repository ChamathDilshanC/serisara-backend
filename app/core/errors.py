"""
Module: errors.py

Description:
    Typed application errors and their RFC 9457 problem-details responses.
    Services raise these errors; only this module turns them into HTTP.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

from collections.abc import Mapping
from typing import Any, ClassVar

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException

PROBLEM_MEDIA_TYPE = "application/problem+json"


class FieldError(BaseModel):
    """One invalid input field."""

    location: str = Field(examples=["body.origin.lat"])
    message: str


class Problem(BaseModel):
    """RFC 9457 problem details, the only error shape this API returns."""

    type: str = Field(description="Stable machine-readable code.", examples=["rate_limited"])
    title: str = Field(examples=["Too many requests"])
    status: int = Field(examples=[429])
    detail: str
    request_id: str | None = None
    errors: list[FieldError] | None = Field(
        default=None, description="Present only for validation errors."
    )


class AppError(Exception):
    """Base class for expected failures that map to an HTTP response."""

    status: ClassVar[int] = 500
    type: ClassVar[str] = "internal_error"
    title: ClassVar[str] = "Internal server error"

    def __init__(
        self, detail: str, *, code: str | None = None, headers: Mapping[str, str] | None = None
    ) -> None:
        """Create the error.

        Args:
            detail: Explanation that is safe to show to API clients.
            code: More specific problem type than the class default.
            headers: Extra response headers.
        """
        super().__init__(detail)
        self.detail = detail
        self.code = code or self.type
        self.headers = dict(headers or {})


class BadRequestError(AppError):
    """The request cannot be interpreted, for example because of a bad cursor."""

    status = 400
    type = "bad_request"
    title = "Bad request"


class UnauthorizedError(AppError):
    """The bearer token is missing or not valid."""

    status = 401
    type = "unauthorized"
    title = "Authentication required"

    def __init__(self, detail: str) -> None:
        """Create the error with the challenge header that HTTP requires."""
        super().__init__(detail, headers={"WWW-Authenticate": "Bearer"})


class ForbiddenError(AppError):
    """The user is known but may not access the resource."""

    status = 403
    type = "forbidden"
    title = "Forbidden"


class NotFoundError(AppError):
    """The resource does not exist or is not visible."""

    status = 404
    type = "not_found"
    title = "Not found"


class ConflictError(AppError):
    """The request conflicts with the current state."""

    status = 409
    type = "conflict"
    title = "Conflict"


class PayloadTooLargeError(AppError):
    """The request body exceeds the configured limit."""

    status = 413
    type = "payload_too_large"
    title = "Request body too large"


class UnprocessableError(AppError):
    """The input passed schema validation but breaks a rule."""

    status = 422
    type = "validation_error"
    title = "Invalid input"


class RateLimitedError(AppError):
    """The caller used up a rate limit."""

    status = 429
    type = "rate_limited"
    title = "Too many requests"


class ProviderError(AppError):
    """A map provider failed, timed out or returned something unusable."""

    status = 502
    type = "provider_failed"
    title = "Map provider failed"


class ServiceUnavailableError(AppError):
    """A dependency of this service is unavailable."""

    status = 503
    type = "service_unavailable"
    title = "Service unavailable"


class ProviderQuotaError(ServiceUnavailableError):
    """The map provider's quota is exhausted."""

    type = "quota_exhausted"
    title = "Map provider quota exhausted"


class WeatherUnavailableError(ServiceUnavailableError):
    """There is no forecast. Weather is an extra, so everything else must go on without it."""

    type = "weather_unavailable"
    title = "Weather unavailable"

    def __init__(self) -> None:
        """Create the error."""
        super().__init__("There is no weather forecast at the moment. Try again later.")


def problem_response(
    *,
    status: int,
    code: str,
    title: str,
    detail: str,
    errors: list[FieldError] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build a problem-details response that carries the current request ID."""
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    problem = Problem(
        type=code, title=title, status=status, detail=detail, request_id=request_id, errors=errors
    )
    return JSONResponse(
        problem.model_dump(exclude_none=True),
        status_code=status,
        headers=dict(headers or {}),
        media_type=PROBLEM_MEDIA_TYPE,
    )


def app_error_response(error: AppError) -> JSONResponse:
    """Convert a typed application error to its HTTP response."""
    return problem_response(
        status=error.status,
        code=error.code,
        title=error.title,
        detail=error.detail,
        headers=error.headers,
    )


def problems(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """Return OpenAPI documentation for the error statuses an endpoint can produce."""
    titles = {cls.status: cls.title for cls in AppError.__subclasses__()}
    return {status: {"model": Problem, "description": titles[status]} for status in statuses}


async def _handle_app_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, AppError)  # noqa: S101  # narrows the handler signature
    return app_error_response(error)


async def _handle_validation_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)  # noqa: S101  # narrows the signature
    # The rejected value is left out: it may be a user's location.
    fields = [
        FieldError(location=".".join(str(part) for part in item["loc"]), message=item["msg"])
        for item in error.errors()
    ]
    return problem_response(
        status=422,
        code=UnprocessableError.type,
        title=UnprocessableError.title,
        detail="One or more fields are invalid.",
        errors=fields,
    )


async def _handle_http_exception(_: Request, error: Exception) -> JSONResponse:
    """Cover errors raised by the framework itself, such as unknown paths."""
    assert isinstance(error, HTTPException)  # noqa: S101  # narrows the handler signature
    codes = {404: "not_found", 405: "method_not_allowed"}
    return problem_response(
        status=error.status_code,
        code=codes.get(error.status_code, "http_error"),
        title=str(error.detail),
        detail=str(error.detail),
        headers=error.headers,
    )


def register_error_handlers(app: FastAPI) -> None:
    """Install handlers so every expected failure becomes problem details."""
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(HTTPException, _handle_http_exception)
