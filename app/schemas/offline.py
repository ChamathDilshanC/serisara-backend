"""
Module: offline.py

Description:
    Response models for downloadable guide packs.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-23
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class OfflineRegion(BaseModel):
    """A published guide pack."""

    id: uuid.UUID
    name: str
    bbox: tuple[float, float, float, float] = Field(
        description="West, south, east, north in degrees.", examples=[[80.95, 6.7, 81.15, 6.95]]
    )
    places_count: int
    version: int = Field(description="Rises when the pack has new content.")
    updated_at: datetime


class OfflineRegions(BaseModel):
    """All published guide packs by name."""

    regions: list[OfflineRegion]


class OfflinePhoto(BaseModel):
    """A photo to download."""

    url: str = Field(description="Signed URL. See urls_expire_at.")
    credit: str | None = Field(description="The author. Show it wherever the photo is shown.")
    license_name: str | None = Field(description="Null for our own photos.")
    license_url: str | None = Field(description="Text of the licence. Null for our own photos.")
    source_url: str | None = Field(description="Page of the photo. Null for our own photos.")


class OfflineTip(BaseModel):
    """A tip from a traveller."""

    body: str
    lang: str
    upvotes: int


class OfflinePlace(BaseModel):
    """A curated place with everything the app shows offline."""

    id: uuid.UUID
    name: str
    description: str | None
    category: str
    lat: float
    lng: float
    district: str | None
    google_place_id: str | None
    is_hidden_gem: bool
    visit_minutes: int | None = Field(description="Suggested time for a visit.")
    rating: float | None = Field(description="Average of our own reviews when the pack was made.")
    reviews_count: int
    photos: list[OfflinePhoto] = Field(description="At most 3.")
    tips: list[OfflineTip] = Field(description="At most 5, the most upvoted first.")


class OfflineBundle(BaseModel):
    """The content of one guide pack."""

    region: OfflineRegion
    places: list[OfflinePlace] = Field(description="At most 500.")
    urls_expire_at: datetime = Field(description="Download the photos before this time.")
