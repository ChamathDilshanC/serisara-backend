"""
Module: metrics.py

Description:
    Counters for one request. The access log prints them, so totals and ratios can be
    calculated from the logs of all instances without shared state.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from collections import Counter
from contextvars import ContextVar

_counters: ContextVar[Counter[str] | None] = ContextVar("request_counters", default=None)


def start_request_counters() -> Counter[str]:
    """Begin counting for the current request and return its counters."""
    counters: Counter[str] = Counter()
    _counters.set(counters)
    return counters


def count(name: str, amount: int = 1) -> None:
    """Add to a counter of the current request. Does nothing outside a request."""
    counters = _counters.get()
    if counters is not None:
        counters[name] += amount
