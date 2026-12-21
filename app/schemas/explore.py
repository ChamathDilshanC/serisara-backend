"""
Module: explore.py

Description:
    Models for the search of places to visit around a point.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

from enum import IntEnum, StrEnum

from pydantic import BaseModel, Field

from app.schemas.places import NearbyPlace


class ExploreCategory(StrEnum):
    """Kinds of places to explore. The same slugs as in our own categories."""

    ATTRACTION = "attraction"
    NATURE = "nature"
    WATERFALL = "waterfall"
    BEACH = "beach"
    TEMPLE = "temple"
    HERITAGE = "heritage"
    VIEWPOINT = "viewpoint"
    HIKE = "hike"


class ExploreRadius(IntEnum):
    """Distances to choose from, in kilometres. Few values, so that answers can be shared."""

    KM_5 = 5
    KM_10 = 10
    KM_25 = 25
    KM_50 = 50


class ProviderStatus(StrEnum):
    """Why there are places of the map provider, or none."""

    OK = "ok"
    SIGN_IN_REQUIRED = "sign_in_required"
    LIMIT_REACHED = "limit_reached"
    UNAVAILABLE = "unavailable"


class ExplorePlace(BaseModel):
    """A place from the map provider."""

    provider_place_id: str
    name: str = Field(description="In the requested language if known.")
    category: ExploreCategory
    lat: float
    lng: float
    distance_m: int = Field(description="Straight-line distance.")
    is_known: bool = Field(description="Has an entry in Wikipedia, Wikidata or a heritage list.")


class ExploreResponse(BaseModel):
    """Places around a point, each list sorted by distance. Show our own places first."""

    own_places: list[NearbyPlace] = Field(description="At most 50.")
    places: list[ExplorePlace] = Field(description="At most 100, without those we have ourselves.")
    provider_status: ProviderStatus
