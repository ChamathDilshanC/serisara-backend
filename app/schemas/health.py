"""
Module: health.py

Description:
    Response models for the health endpoints.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from typing import Literal

from pydantic import BaseModel


class Health(BaseModel):
    """Liveness result."""

    status: Literal["ok"] = "ok"


class Checks(BaseModel):
    """State of each dependency."""

    database: Literal["ok", "error"]
    redis: Literal["ok", "error"]


class Readiness(BaseModel):
    """Readiness result."""

    status: Literal["ok", "error"]
    checks: Checks
