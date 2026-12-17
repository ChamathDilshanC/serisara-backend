"""
Module: places.py

Description:
    Models for place search, discovery and reviews.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import RequestModel, Text

# Place IDs have no documented format. This excludes anything that could alter a URL.
GooglePlaceId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{10,300}$")]


class Suggestion(BaseModel):
    """One completion of the typed text."""

    google_place_id: str
    main_text: str = Field(examples=["Ella Rock"])
    secondary_text: str = Field(examples=["Ella, Sri Lanka"])
    types: list[str]


class AutocompleteResponse(BaseModel):
    """At most five suggestions, the best first."""

    suggestions: list[Suggestion]


class PlaceDetails(BaseModel):
    """A place from the map provider."""

    google_place_id: str = Field(description="Can differ from the requested ID if it moved.")
    name: str
    address: str | None
    lat: float
    lng: float
    types: list[str]
    maps_url: str | None


class PlaceSort(StrEnum):
    """Order of nearby places. Popular means most reviews, then best rating."""

    DISTANCE = "distance"
    POPULAR = "popular"
    LATEST = "latest"


class CuratedPlace(BaseModel):
    """What every answer about a place from our own database contains."""

    id: uuid.UUID
    name: str
    description: str | None
    category: str = Field(examples=["waterfall"])
    lat: float
    lng: float
    district: str | None
    google_place_id: str | None
    is_hidden_gem: bool


class DiscoveredPlace(CuratedPlace):
    """A curated place in a list."""

    photo_url: str | None
    distance_m: int = Field(description="Straight-line distance.")


class NearbyPlace(DiscoveredPlace):
    """A curated place near a point."""

    visit_minutes: int | None = Field(description="Suggested time for a visit.")
    rating: float | None = Field(description="Average of our own reviews. Null without reviews.")
    reviews_count: int


class NearbyResponse(BaseModel):
    """At most 50 places in the requested order."""

    places: list[NearbyPlace]


class PlacePhoto(BaseModel):
    """A photo of a curated place."""

    url: str
    credit: str | None


class PlaceTip(BaseModel):
    """A tip from a traveller."""

    body: str
    lang: str
    upvotes: int


class CuratedPlaceDetails(CuratedPlace):
    """Everything about one curated place."""

    visit_minutes: int | None = Field(description="Suggested time for a visit.")
    rating: float | None = Field(description="Average of our own reviews. Null without reviews.")
    reviews_count: int
    photos: list[PlacePhoto] = Field(description="At most 10, the oldest first.")
    tips: list[PlaceTip] = Field(description="At most 20, the most upvoted first.")


class RoutePlace(DiscoveredPlace):
    """A curated place near a route."""

    route_fraction: float = Field(description="Position along the route, from 0 to 1.")


class AlongRouteResponse(BaseModel):
    """At most 50 hidden gems, in the order the route passes them."""

    places: list[RoutePlace]


class ReviewInput(RequestModel):
    """A new review."""

    rating: int = Field(ge=1, le=5)
    body: Annotated[Text, Field(max_length=2000)] | None = None


class Review(BaseModel):
    """A stored review."""

    id: uuid.UUID
    place_id: uuid.UUID
    rating: int
    body: str | None
    created_at: datetime
