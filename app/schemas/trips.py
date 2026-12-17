"""
Module: trips.py

Description:
    Request and response models for saved trips.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from pydantic import Field

from app.schemas.common import RequestModel
from app.schemas.routes import Avoid


class TripOptions(RequestModel):
    """Routing preferences stored with a trip."""

    avoid: Avoid = Field(default_factory=Avoid)
