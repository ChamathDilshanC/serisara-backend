"""
Module: trips.py

Description:
    Request and response models for saved trips.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import Coordinate, DwellMinutes, PlausibleDatetime, RequestModel, Text
from app.schemas.places import GooglePlaceId
from app.schemas.routes import MAX_STOPS, Avoid, Leg, TravelMode

Title = Annotated[Text, Field(max_length=120)]


class TripOptions(RequestModel):
    """Routing preferences stored with a trip."""

    avoid: Avoid = Field(default_factory=Avoid)


class TripStopInput(Coordinate):
    """A stop to save. Its position is its place in the list."""

    label: Annotated[Text, Field(max_length=200)]
    google_place_id: GooglePlaceId | None = None
    place_id: uuid.UUID | None = Field(default=None, description="ID of a curated place.")
    dwell_minutes: DwellMinutes = 0


Stops = Annotated[list[TripStopInput], Field(max_length=MAX_STOPS)]


class TripCreate(RequestModel):
    """A new trip. The first stop is the origin, the last the destination."""

    title: Title
    travel_mode: TravelMode = TravelMode.DRIVE
    depart_at: PlausibleDatetime | None = None
    options: TripOptions = Field(default_factory=TripOptions)
    is_public: bool = False
    stops: Stops = Field(default_factory=list)


class TripUpdate(RequestModel):
    """Fields to change. Absent fields keep their value; only ``depart_at`` can be null."""

    title: Title | None = None
    travel_mode: TravelMode | None = None
    depart_at: PlausibleDatetime | None = None
    options: TripOptions | None = None
    is_public: bool | None = None

    @model_validator(mode="after")
    def _check_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("send at least one field")
        for name in self.model_fields_set - {"depart_at"}:
            if getattr(self, name) is None:
                raise ValueError(f"{name} must not be null")
        return self


class StopsReplace(RequestModel):
    """The complete new list of stops, in travel order."""

    stops: Stops


class TripStop(BaseModel):
    """A saved stop."""

    id: uuid.UUID = Field(description="Changes whenever the stops are replaced.")
    position: int
    label: str
    lat: float
    lng: float
    google_place_id: str | None
    place_id: uuid.UUID | None
    dwell_minutes: int


class SavedRoute(BaseModel):
    """The route last computed for a trip."""

    provider: str
    polyline: str
    distance_m: int
    duration_s: int
    static_duration_s: int
    legs: list[Leg]
    computed_at: datetime


class TripSummary(BaseModel):
    """A trip without its stops."""

    id: uuid.UUID
    title: str
    travel_mode: TravelMode
    depart_at: datetime | None
    options: TripOptions
    is_public: bool
    stop_count: int
    created_at: datetime
    updated_at: datetime


class Trip(TripSummary):
    """A trip with its stops and last route."""

    stops: list[TripStop]
    route: SavedRoute | None = Field(
        description="Null until computed, and again after a change that affects the route."
    )


class TripPage(BaseModel):
    """One page of trips, the most recently changed first."""

    trips: list[TripSummary]
    next_cursor: str | None = Field(description="Null on the last page.")
