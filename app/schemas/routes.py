"""
Module: routes.py

Description:
    Request and response models for route computation.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import (
    Coordinate,
    DwellMinutes,
    Language,
    PlausibleDatetime,
    RequestModel,
)

MAX_STOPS = 10
# Google's terms forbid caching. The field stays so that existing clients keep working.
_CACHED = Field(default=False, deprecated=True, description="Always false.")


class TravelMode(StrEnum):
    """How the user travels. Live traffic exists only for the two motorised modes."""

    DRIVE = "DRIVE"
    TWO_WHEELER = "TWO_WHEELER"
    BICYCLE = "BICYCLE"
    WALK = "WALK"


class Avoid(RequestModel):
    """Road features to avoid where possible. Applies to motorised modes."""

    tolls: bool = False
    highways: bool = False
    ferries: bool = False


class StopInput(Coordinate):
    """An intermediate stop."""

    dwell_minutes: DwellMinutes = 0


class ComputeRoutesRequest(RequestModel):
    """What to compute a route for."""

    origin: Coordinate
    destination: Coordinate
    stops: list[StopInput] = Field(default_factory=list, max_length=MAX_STOPS)
    travel_mode: TravelMode = TravelMode.DRIVE
    departure_time: Literal["now"] | PlausibleDatetime = Field(
        default="now", description='"now" or a future ISO 8601 time with an offset.'
    )
    traffic: bool = Field(
        default=True, description="Use live traffic if the departure is near enough."
    )
    alternatives: bool = Field(
        default=True, description="Ask for alternatives. Ignored if there are stops."
    )
    optimize_order: bool = Field(
        default=False, description="Find the fastest stop order. Costs more; needs 2 stops."
    )
    avoid: Avoid = Field(default_factory=Avoid)
    include_steps: bool = Field(default=False, description="Add written instructions to legs.")
    language: Language = Field(default="en", description="Language of the instructions.")


class RouteLabel(StrEnum):
    """Why a route is worth showing."""

    FASTEST = "fastest"
    SHORTCUT = "shortcut"
    LESS_TRAFFIC = "less_traffic"
    ALTERNATIVE = "alternative"


class TrafficSegment(BaseModel):
    """Traffic speed on a stretch of the decoded polyline."""

    start: int = Field(description="Index of the first point.")
    end: int = Field(description="Index after the last point.")
    speed: Literal["NORMAL", "SLOW", "TRAFFIC_JAM"]


class Step(BaseModel):
    """One written instruction."""

    instruction: str
    maneuver: str | None
    distance_m: int
    duration_s: int = Field(description="Without traffic.")


class Leg(BaseModel):
    """The way from one stop to the next, in travel order."""

    distance_m: int
    duration_s: int
    static_duration_s: int
    eta: datetime = Field(description="Arrival at the end of this leg, Asia/Colombo time.")
    steps: list[Step] | None = None


class Route(BaseModel):
    """One way to make the trip."""

    id: str = Field(examples=["r0"])
    label: RouteLabel
    distance_m: int
    duration_s: int = Field(description="With traffic if it was included.")
    static_duration_s: int = Field(description="Without traffic.")
    traffic_delay_s: int
    polyline: str = Field(description="Encoded polyline, precision 5.")
    traffic_segments: list[TrafficSegment]
    legs: list[Leg]
    stop_order: list[int] = Field(
        description="Travel order as indexes into the request's stops.", examples=[[1, 0]]
    )


class ComputeRoutesResponse(BaseModel):
    """Ranked routes, the fastest first."""

    routes: list[Route]
    provider: str = Field(examples=["google"])
    traffic_included: bool = Field(description="False if live traffic was not used.")
    departure_time: datetime
    cached: bool = _CACHED
    computed_at: datetime = Field(description="When the provider calculated the routes.")


class MatrixRequest(RequestModel):
    """Points to compare."""

    origins: list[Coordinate] = Field(min_length=1, max_length=MAX_STOPS)
    destinations: list[Coordinate] = Field(min_length=1, max_length=MAX_STOPS)
    travel_mode: TravelMode = TravelMode.DRIVE
    departure_time: Literal["now"] | PlausibleDatetime = "now"
    traffic: bool = Field(default=False, description="Use live traffic. Costs more.")


class MatrixElement(BaseModel):
    """Travel time for one origin and destination. Values are null if unreachable."""

    origin_index: int
    destination_index: int
    reachable: bool
    distance_m: int | None = None
    duration_s: int | None = None
    static_duration_s: int | None = None


class MatrixResponse(BaseModel):
    """One element per pair, ordered by origin and then destination."""

    elements: list[MatrixElement]
    provider: str
    traffic_included: bool
    cached: bool = _CACHED
    computed_at: datetime
