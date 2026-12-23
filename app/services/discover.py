"""
Module: discover.py

Description:
    Finds curated places near a point or along a route, and stores reviews.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-23
"""

import json
import uuid
from collections.abc import Mapping
from typing import Any, NamedTuple
from urllib.parse import quote

import asyncpg
import polyline

from app.core.cache import Cache, cache_key, round_coordinate
from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, UnauthorizedError, UnprocessableError
from app.db.pool import Connection, Database
from app.db.queries import places as queries
from app.schemas.places import (
    PHOTO_CREDIT_FIELDS,
    AlongRouteResponse,
    CuratedPlaceDetails,
    NearbyPlace,
    NearbyResponse,
    PlaceSort,
    Review,
    ReviewInput,
    RoutePlace,
)
from app.services.same_place import Entry, entry

_PHOTO_PATH = "/storage/v1/object/public/place-photos/"


class OwnPlace(NamedTuple):
    """A curated place, and what is needed to recognise it in another source."""

    place: NearbyPlace
    entry: Entry


class DiscoverService:
    """Reads and reviews curated places."""

    def __init__(self, db: Database, cache: Cache, settings: Settings) -> None:
        """Use the shared database and cache."""
        self._db = db
        self._cache = cache
        self._ttl_s = settings.cache_ttl_nearby_s
        self._photo_base = settings.supabase_base_url + _PHOTO_PATH

    async def nearby(
        self,
        lat: float,
        lng: float,
        radius_m: int,
        category: str | None,
        *,
        sort: PlaceSort,
        hidden_gems_only: bool,
    ) -> NearbyResponse:
        """Return published places around a point."""
        lat, lng = round_coordinate(lat), round_coordinate(lng)
        key = cache_key(
            "nearby",
            lat=lat,
            lng=lng,
            radius=radius_m,
            category=category,
            sort=sort,
            gems=hidden_gems_only,
        )
        if cached := await self._cache.get(key, NearbyResponse):
            return cached
        async with self._db.transaction(readonly=True) as connection:
            rows = await queries.fetch_nearby(
                connection, lat, lng, radius_m, category, sort, hidden_gems_only
            )
            fields = await self._with_photos(connection, rows)
        result = NearbyResponse(places=[NearbyPlace(**item) for item in fields])
        await self._cache.set(key, result, self._ttl_s)
        return result

    async def own_places(
        self, lat: float, lng: float, radius_m: int, category: str | None, language: str
    ) -> list[OwnPlace]:
        """Return published places around a point, the nearest first, named in a language."""
        async with self._db.transaction(readonly=True) as connection:
            rows = await queries.fetch_own_places(
                connection, lat, lng, radius_m, category, language
            )
            all_fields = await self._with_photos(connection, rows)
        places = []
        for fields in all_fields:
            names = fields.pop("all_names")
            place = NearbyPlace.model_validate(fields)
            places.append(OwnPlace(place, entry(place.lat, place.lng, names)))
        return places

    async def place(self, place_id: uuid.UUID) -> CuratedPlaceDetails:
        """Return one published place with photos, tips and rating.

        Raises:
            NotFoundError: If the place does not exist or is not published.
        """
        async with self._db.transaction(readonly=True) as connection:
            row = await queries.fetch_place(connection, place_id)
        if row is None:
            raise NotFoundError("This place does not exist.", code="place_not_found")
        photos = [self._photo(photo) for photo in json.loads(row["photos"])]
        return CuratedPlaceDetails.model_validate(
            {**row, "photos": photos, "tips": json.loads(row["tips"])}
        )

    async def along_route(self, encoded_polyline: str, buffer_m: int) -> AlongRouteResponse:
        """Return published hidden gems close to a route line.

        Raises:
            UnprocessableError: If the line is not a valid encoded polyline.
        """
        _check_polyline(encoded_polyline)
        async with self._db.transaction(readonly=True) as connection:
            rows = await queries.fetch_along_route(connection, encoded_polyline, buffer_m)
            fields = await self._with_photos(connection, rows)
        return AlongRouteResponse(places=[RoutePlace(**item) for item in fields])

    async def add_review(
        self, place_id: uuid.UUID, user_id: uuid.UUID, review: ReviewInput
    ) -> Review:
        """Store the caller's only review of a place.

        Raises:
            NotFoundError: If the place does not exist or is not published.
            ConflictError: If the caller has already reviewed it.
            UnauthorizedError: If the caller's account was deleted.
        """
        try:
            async with self._db.transaction() as connection:
                row = await queries.insert_review(
                    connection, place_id, user_id, review.rating, review.body
                )
        except asyncpg.UniqueViolationError as error:
            raise ConflictError(
                "You have already reviewed this place.", code="already_reviewed"
            ) from error
        except asyncpg.ForeignKeyViolationError as error:
            raise UnauthorizedError("This account no longer exists.") from error
        if row is None:
            raise NotFoundError("This place does not exist.", code="place_not_found")
        return Review(**row)

    async def _with_photos(
        self, connection: Connection, rows: list[asyncpg.Record]
    ) -> list[dict[str, Any]]:
        """Turn rows into fields, with the first photo of each place and what its licence asks.

        One more query for the whole list instead of one per place.
        """
        paths = [row["photo_path"] for row in rows if row["photo_path"]]
        found = await queries.fetch_photos(connection, paths) if paths else []
        credits = {photo["storage_path"]: dict(photo) for photo in found}
        all_fields = []
        for row in rows:
            fields = dict(row)
            path = fields.pop("photo_path")
            photo = self._photo(credits[path]) if path in credits else None
            fields["photo"] = photo
            fields["photo_url"] = photo["url"] if photo else None
            all_fields.append(fields)
        return all_fields

    def _photo(self, photo: Mapping[str, Any]) -> dict[str, Any]:
        return {"url": self._photo_base + quote(photo["storage_path"])} | {
            field: photo[field] for field in PHOTO_CREDIT_FIELDS
        }


def _check_polyline(encoded: str) -> None:
    """Refuse text PostGIS would misread as a line somewhere else on the globe."""
    try:
        points = polyline.decode(encoded)
    except (IndexError, ValueError):
        points = []
    if len(points) < 2 or any(abs(lat) > 90 or abs(lng) > 180 for lat, lng in points):
        raise UnprocessableError(
            "polyline must be an encoded polyline (precision 5) with at least two points.",
            code="invalid_polyline",
        )
