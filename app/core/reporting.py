"""
Module: reporting.py

Description:
    Reports unexpected errors to Sentry. Without SENTRY_DSN nothing is sent and the
    library is not even imported, which keeps cold starts short.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from app.core.config import Settings

if TYPE_CHECKING:
    from sentry_sdk.types import Event, Hint

type ErrorReporter = Callable[[Exception, str, str], Awaitable[None]]

_FLUSH_TIMEOUT_S = 2.0


def create_error_reporter(settings: Settings) -> ErrorReporter | None:
    """Configure Sentry and return a reporter, or None if no DSN is set.

    The automatic integrations stay off: they would attach URLs, headers and log records,
    which can contain coordinates and tokens.
    """
    dsn = settings.sentry_dsn.get_secret_value() if settings.sentry_dsn else ""
    if not dsn:
        return None

    import sentry_sdk

    sentry_sdk.init(
        dsn=dsn,
        environment=settings.env,
        default_integrations=False,
        auto_enabling_integrations=False,
        data_collection={"user_info": False, "http_bodies": [], "stack_frame_variables": False},
        max_breadcrumbs=0,
        before_send=_remove_messages,
    )

    async def report(error: Exception, request_id: str, route: str) -> None:
        with sentry_sdk.new_scope() as scope:
            scope.set_tag("request_id", request_id)
            scope.set_tag("route", route)
            scope.capture_exception(error)
        # A serverless instance can be frozen after the response, before the background
        # sender has run.
        await asyncio.to_thread(sentry_sdk.flush, _FLUSH_TIMEOUT_S)

    return report


def _remove_messages(event: "Event", _: "Hint") -> "Event":
    """Drop exception messages, which can quote user input. Type and stack trace remain."""
    for item in event.get("exception", {}).get("values", []):
        item.pop("value", None)
    return event
