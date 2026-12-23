"""
Module: places.py

Description:
    Models for place search, discovery and reviews.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-23
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import RequestModel, Text

# Place IDs have no documented format. This excludes anything that could alter a URL.
# Those of Geoapify grow with the name of the place. The longest one seen has 304 characters.
ProviderPlaceId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{10,1000}$")]


class OwnSuggestion(BaseModel):
    """A curated place whose name matches the typed text."""

    id: uuid.UUID
    name: str = Field(description="In the requested language if we have it, else in English.")
    category: str = Field(examples=["waterfall"])
    lat: float
    lng: float
    district: str | None


class Suggestion(BaseModel):
    """One completion of the typed text by the map provider."""

    provider_place_id: str
    main_text: str = Field(examples=["Ella Rock"])
    secondary_text: str = Field(examples=["Ella, Sri Lanka"])
    lat: float
    lng: float
    types: list[str] = Field(examples=[["city"]])


class AutocompleteResponse(BaseModel):
    """At most five of each kind, the best first. Show our own places above the others."""

    own_places: list[OwnSuggestion]
    suggestions: list[Suggestion]


class PlaceDetails(BaseModel):
    """A place from the map provider."""

    provider_place_id: str = Field(description="Can differ from the requested ID.")
    name: str
    address: str | None
    lat: float
    lng: float
    types: list[str]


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


# The columns of place_photos that travel with each photo URL.
PHOTO_CREDIT_FIELDS = ("credit", "license_name", "license_url", "source_url")


class PlacePhoto(BaseModel):
    """A photo of a curated place, with what its licence asks to be shown."""

    url: str
    credit: str | None = Field(description="The author. Show it wherever the photo is shown.")
    license_name: str | None = Field(
        description='For example "CC BY-SA 4.0". Null for our own photos.', examples=["CC BY 4.0"]
    )
    license_url: str | None = Field(description="Text of the licence. Null for our own photos.")
    source_url: str | None = Field(
        description="Page of the photo, for example on Wikimedia Commons. Null for our own photos."
    )


class DiscoveredPlace(CuratedPlace):
    """A curated place in a list."""

    photo_url: str | None = Field(description="The first photo. Same as photo.url.")
    photo: PlacePhoto | None = Field(description="The first photo with its credit and licence.")
    distance_m: int = Field(description="Straight-line distance.")


class NearbyPlace(DiscoveredPlace):
    """A curated place near a point."""

    visit_minutes: int | None = Field(description="Suggested time for a visit.")
    rating: float | None = Field(description="Average of our own reviews. Null without reviews.")
    reviews_count: int


class NearbyResponse(BaseModel):
    """At most 50 places in the requested order."""

    places: list[NearbyPlace]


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
