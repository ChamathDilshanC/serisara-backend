"""
Module: routes.py

Description:
    Request and response models for route computation.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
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

# Origin and destination included.
MAX_STOPS = 10


class TravelMode(StrEnum):
    """How the user travels."""

    DRIVE = "DRIVE"
    TWO_WHEELER = "TWO_WHEELER"
    BICYCLE = "BICYCLE"
    WALK = "WALK"


class Avoid(RequestModel):
    """Road features to avoid where possible.

    All apply to ``DRIVE``, only ferries to ``TWO_WHEELER``, none to the other modes.
    """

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
    stops: list[StopInput] = Field(default_factory=list, max_length=MAX_STOPS - 2)
    travel_mode: TravelMode = TravelMode.DRIVE
    departure_time: Literal["now"] | PlausibleDatetime = Field(
        default="now", description='"now" or a future ISO 8601 time with an offset.'
    )
    optimize_order: bool = Field(
        default=False, description="Find the fastest stop order. Costs more; needs 2 stops."
    )
    avoid: Avoid = Field(default_factory=Avoid)
    include_steps: bool = Field(default=False, description="Add written instructions to legs.")
    language: Language = Field(
        default="en",
        deprecated=True,
        description="Has no effect: the provider writes its instructions in English only.",
    )


class Step(BaseModel):
    """One written instruction, in English."""

    instruction: str
    distance_m: int
    duration_s: int


class Leg(BaseModel):
    """The way from one stop to the next, in travel order."""

    distance_m: int
    duration_s: int
    eta: datetime = Field(description="Arrival at the end of this leg, Asia/Colombo time.")
    steps: list[Step] | None = None


class Route(BaseModel):
    """The way through all stops."""

    distance_m: int
    duration_s: int = Field(
        description="Estimate from typical speeds, without live traffic. Tell the user so."
    )
    polyline: str = Field(description="Encoded polyline, precision 5.")
    legs: list[Leg]
    stop_order: list[int] = Field(
        description="Travel order as indexes into the request's stops.", examples=[[1, 0]]
    )


class ComputeRoutesResponse(BaseModel):
    """The computed route."""

    routes: list[Route] = Field(description="Always exactly one.")
    provider: str = Field(examples=["geoapify"])
    departure_time: datetime
    cached: bool = Field(description="True if the route was computed for an earlier request.")
    computed_at: datetime = Field(description="When the provider calculated the route.")
