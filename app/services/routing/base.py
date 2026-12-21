"""
Module: base.py

Description:
    Provider-neutral routing interface. Services depend on this module only, so a
    provider can be replaced without touching endpoints.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

from typing import Protocol

from pydantic import BaseModel, ConfigDict

from app.schemas.common import Coordinate
from app.schemas.routes import Avoid, Step, TravelMode
from app.services.usage import UsageRecorder


class RouteQuery(BaseModel):
    """A fully resolved route request. All its fields change the answer."""

    model_config = ConfigDict(frozen=True)

    origin: Coordinate
    destination: Coordinate
    stops: tuple[Coordinate, ...]
    travel_mode: TravelMode
    optimize_order: bool
    avoid: Avoid


class ProviderLeg(BaseModel):
    """A leg without arrival time, which depends on the departure."""

    distance_m: int
    duration_s: int
    steps: list[Step]


class ProviderRoute(BaseModel):
    """A route as calculated by a provider."""

    distance_m: int
    duration_s: int
    polyline: str
    legs: list[ProviderLeg]
    stop_order: list[int]


class RoutingProvider(Protocol):
    """A source of routes.

    Implementations pay for and record billable calls through ``usage`` and raise
    ``ProviderError`` or ``ProviderQuotaError`` on failure.
    """

    @property
    def name(self) -> str:
        """Stable identifier reported in responses."""

    async def compute_route(self, query: RouteQuery, usage: UsageRecorder) -> ProviderRoute | None:
        """Return the route, or None if nothing connects the points."""
