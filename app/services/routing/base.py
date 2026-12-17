"""
Module: base.py

Description:
    Provider-neutral routing interface. Services depend on this module only, so a
    provider can be replaced without touching endpoints or ranking.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel

from app.schemas.common import Coordinate
from app.schemas.routes import Avoid, MatrixElement, Step, TrafficSegment, TravelMode


class TrafficLevel(StrEnum):
    """How much effort the provider puts into live traffic."""

    NONE = "none"
    AWARE = "aware"
    OPTIMAL = "optimal"


class UsageSink(Protocol):
    """Receives billable calls."""

    def record(self, sku: str, units: int = 1) -> None:
        """Note one billable call."""


@dataclass(frozen=True, slots=True)
class RouteQuery:
    """A fully resolved route request. ``departure`` is None for an immediate start."""

    origin: Coordinate
    destination: Coordinate
    stops: tuple[Coordinate, ...]
    travel_mode: TravelMode
    traffic: TrafficLevel
    departure: datetime | None
    alternatives: bool
    optimize_order: bool
    avoid: Avoid
    include_steps: bool
    language: str


@dataclass(frozen=True, slots=True)
class MatrixQuery:
    """A fully resolved matrix request."""

    origins: tuple[Coordinate, ...]
    destinations: tuple[Coordinate, ...]
    travel_mode: TravelMode
    traffic: TrafficLevel
    departure: datetime | None


class ProviderLeg(BaseModel):
    """A leg without arrival time, which depends on the request."""

    distance_m: int
    duration_s: int
    static_duration_s: int
    steps: list[Step] | None = None


class ProviderRoute(BaseModel):
    """A route as calculated by a provider, before ranking."""

    distance_m: int
    duration_s: int
    static_duration_s: int
    polyline: str
    traffic_segments: list[TrafficSegment]
    legs: list[ProviderLeg]
    stop_order: list[int]


class RoutingProvider(Protocol):
    """A source of routes.

    Implementations record billable calls on ``usage`` and raise ``ProviderError`` or
    ``ProviderQuotaError`` on failure.
    """

    @property
    def name(self) -> str:
        """Stable identifier stored with saved routes."""

    async def compute_routes(self, query: RouteQuery, usage: UsageSink) -> list[ProviderRoute]:
        """Return routes in the provider's order, or an empty list if there is none."""

    async def compute_matrix(self, query: MatrixQuery, usage: UsageSink) -> list[MatrixElement]:
        """Return one element per pair, in any order."""
