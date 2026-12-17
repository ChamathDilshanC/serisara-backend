"""
Module: logging.py

Description:
    Structured JSON logging. Every line carries the request ID, and sensitive
    fields are removed before anything is written.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import logging
import sys

import structlog
from structlog.typing import EventDict, WrappedLogger

# Safety net only: callers must not pass these in the first place.
_FORBIDDEN_FIELDS = frozenset(
    {
        "api_key",
        "authorization",
        "body",
        "cookie",
        "email",
        "key",
        "lat",
        "lng",
        "password",
        "query",
        "query_string",
        "secret",
        "token",
    }
)


def drop_sensitive_fields(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    """Replace the value of any forbidden field, so a mistake cannot leak data."""
    for name in _FORBIDDEN_FIELDS & event_dict.keys():
        event_dict[name] = "[redacted]"
    return event_dict


def configure_logging(level: str) -> None:
    """Send structlog and standard library logs to stdout as JSON lines.

    Args:
        level: Minimum level for application logs.
    """
    shared: list[structlog.typing.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        drop_sensitive_fields,
        structlog.processors.format_exc_info,
    ]
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.JSONRenderer(),
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # These log full URLs, which contain place IDs and search text.
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structured logger for a module."""
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
