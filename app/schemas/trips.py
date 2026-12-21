"""
Module: trips.py

Description:
    Request and response models for saved trips.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import (
    DwellMinutes,
    Latitude,
    Longitude,
    PlausibleDatetime,
    RequestModel,
    Text,
)
from app.schemas.places import GooglePlaceId
from app.schemas.routes import MAX_STOPS, Avoid, TravelMode

Title = Annotated[Text, Field(max_length=120)]


class TripOptions(RequestModel):
    """Routing preferences stored with a trip."""

    avoid: Avoid = Field(default_factory=Avoid)


class CoordsSource(StrEnum):
    """Where the position of a stop came from. Google's may be kept for 30 days only."""

    USER = "user"
    SERISARA = "serisara"
    GOOGLE = "google"


class TripStopInput(RequestModel):
    """A stop to save. Its place in the list is its place in the trip."""

    label: Annotated[Text, Field(max_length=200)] | None = Field(
        default=None,
        description="Text typed by the user. Never send a name that came from Google.",
    )
    lat: Latitude | None = None
    lng: Longitude | None = None
    google_place_id: GooglePlaceId | None = None
    place_id: uuid.UUID | None = Field(
        default=None, description="ID of a curated place. Its own position is then used."
    )
    dwell_minutes: DwellMinutes = 0

    @property
    def coords_source(self) -> CoordsSource:
        """Derive the source, so that a client cannot declare Google content as its own."""
        if self.place_id:
            return CoordsSource.SERISARA
        return CoordsSource.GOOGLE if self.google_place_id else CoordsSource.USER

    @model_validator(mode="after")
    def _check_position(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("send lat and lng together")
        if self.coords_source is CoordsSource.USER and (self.lat is None or self.label is None):
            raise ValueError("send label, lat and lng, or the ID of a place")
        return self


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
    label: str | None = Field(description="Typed by the user.")
    place_name: str | None = Field(description="Name of the curated place.")
    lat: float | None = Field(
        description="Null for an old stop whose position has expired. Choose the place again."
    )
    lng: float | None
    coords_source: CoordsSource
    google_place_id: str | None
    place_id: uuid.UUID | None
    dwell_minutes: int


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
    """A trip with its stops."""

    stops: list[TripStop]
    # Routes are cached for a short time only. The field stays so that clients keep working.
    route: None = Field(
        default=None,
        deprecated=True,
        description="Always null. Compute the route with POST /v1/trips/{id}/route.",
    )


class TripPage(BaseModel):
    """One page of trips, the most recently changed first."""

    trips: list[TripSummary]
    next_cursor: str | None = Field(description="Null on the last page.")
