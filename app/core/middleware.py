"""
Module: middleware.py

Description:
    Outermost ASGI middleware: request ID, access log, last-resort error
    response and request body limit. Written as plain ASGI because it must see
    every response, including those produced by exception handlers.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import re
import time
import uuid

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import PayloadTooLargeError, app_error_response, problem_response
from app.core.logging import get_logger
from app.core.metrics import start_request_counters
from app.core.reporting import ErrorReporter

REQUEST_ID_HEADER = "X-Request-ID"
# A caller-supplied ID ends up in logs, so its characters and length are restricted.
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")

logger = get_logger(__name__)


def _route_template(scope: Scope) -> str:
    """Return the matched path with parameter values replaced by their names.

    The raw URL is never logged: it can contain identifiers and coordinates. FastAPI
    does not expose the full template of included routers, so it is rebuilt here.
    """
    if "route" not in scope:
        return "unmatched"
    names = {str(value): f"{{{name}}}" for name, value in scope.get("path_params", {}).items()}
    return "/".join(names.get(segment, segment) for segment in scope["path"].split("/"))


class RequestContextMiddleware:
    """Assign a request ID, log each request once and hide unexpected errors."""

    def __init__(self, app: ASGIApp, report: ErrorReporter | None = None) -> None:
        """Wrap the next ASGI application. ``report`` receives unexpected errors."""
        self._app = app
        self._report = report

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Process one connection."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        # Dependencies put headers here that must also appear on error responses.
        scope.setdefault("state", {})
        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER, "")
        request_id = incoming if _VALID_REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        counters = start_request_counters()
        started = time.perf_counter()
        status = 0

        async def send_with_request_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
                for name, value in scope["state"].get("response_headers", {}).items():
                    # An error about another limit already carries the values of that one.
                    headers.setdefault(name, value)
            await send(message)

        try:
            await self._app(scope, receive, send_with_request_id)
        except Exception as error:
            logger.exception("request.failed")
            is_started = bool(status)
            if not is_started:
                response = problem_response(
                    status=500,
                    code="internal_error",
                    title="Internal server error",
                    detail="An unexpected error occurred. Quote the request ID when reporting it.",
                )
                await response(scope, receive, send_with_request_id)
            if self._report:
                await self._report(error, request_id, _route_template(scope))
            if is_started:
                # Headers were already sent, so the client must see a broken response.
                raise
        finally:
            logger.info(
                "request.completed",
                method=scope["method"],
                route=_route_template(scope),
                status=status,
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
                **counters,
            )


class BodySizeLimitMiddleware:
    """Reject request bodies above a limit before they reach any parser."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        """Wrap the next ASGI application with a limit in bytes."""
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Buffer at most the allowed size, then replay it to the application.

        Buffering is cheap at this limit and also covers chunked requests, which
        have no Content-Length to check.
        """
        if scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            await self._app(scope, receive, send)
            return

        declared = Headers(scope=scope).get("content-length", "0")
        too_large = declared.isdigit() and int(declared) > self._max_bytes
        body = bytearray()
        more = not too_large
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            too_large = len(body) > self._max_bytes
            more = message.get("more_body", False) and not too_large

        if too_large:
            error = PayloadTooLargeError(f"The body may be at most {self._max_bytes} bytes.")
            await app_error_response(error)(scope, receive, send)
            return

        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self._app(scope, replay, send)
