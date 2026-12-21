"""
Module: places.py

Description:
    Place search and details: our own curated places first, then those of Geoapify, whose
    answers are cached.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import re
import unicodedata

from pydantic import BaseModel, Field

from app.core.cache import Cache, cache_key
from app.core.config import Settings
from app.core.errors import NotFoundError
from app.db.pool import Database
from app.db.queries import places as queries
from app.schemas.places import AutocompleteResponse, OwnSuggestion, PlaceDetails, Suggestion
from app.services.geoapify import GeoapifyClient, GeoapifyRejectedError, parse
from app.services.usage import UsageRecorder

_MAX_SUGGESTIONS = 5
_SINHALA = re.compile(r"[\u0d80-\u0dff]")
# Zero width joiners only change how letters are drawn. Keyboards differ in adding them.
_JOINERS = re.compile(r"[\u200c\u200d]")


class _Rank(BaseModel):
    confidence: float | None = None


class _Result(BaseModel):
    place_id: str
    # Missing for addresses and for some streets.
    name: str | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    formatted: str
    lat: float
    lon: float
    result_type: str | None = None
    rank: _Rank = Field(default_factory=_Rank)


class _Results(BaseModel):
    results: list[_Result]


class _Properties(BaseModel):
    place_id: str
    name: str | None = None
    address_line1: str | None = None
    formatted: str
    lat: float
    lon: float
    categories: list[str] = Field(default_factory=list)


class _Feature(BaseModel):
    properties: _Properties


class _Features(BaseModel):
    features: list[_Feature]


class _RatedSuggestion(Suggestion):
    confidence: float


class _CachedSuggestions(BaseModel):
    """All suggestions with their confidence, so that a new threshold also fits old entries."""

    items: list[_RatedSuggestion]


class PlacesService:
    """Looks up places in Sri Lanka."""

    def __init__(
        self, client: GeoapifyClient, db: Database, cache: Cache, settings: Settings
    ) -> None:
        """Use the provider's client and the shared database and cache."""
        self._client = client
        self._db = db
        self._cache = cache
        self._settings = settings

    async def autocomplete(
        self,
        query: str,
        usage: UsageRecorder,
        *,
        near: tuple[float, float] | None,
        language: str,
    ) -> AutocompleteResponse:
        """Return our own places and the provider's suggestions for a typed query.

        Args:
            query: What the user typed, in any of the three languages.
            usage: Identifies the user who pays, and receives the billable call.
            near: Latitude and longitude to prefer results around.
            language: Language of the answer.

        Raises:
            RateLimitedError: If the user's credits of the day are used up.
            ProviderError: If the provider fails.
            ProviderQuotaError: If its quota is used up.
        """
        # The same letters can be stored in several ways; NFC is the common one.
        text = unicodedata.normalize("NFC", " ".join(query.split()))
        own = await self._own_places(text, near, language)
        found = await self._suggestions(text, near, language, usage)
        minimum = (
            self._settings.suggestion_min_confidence_sinhala
            if _SINHALA.search(text)
            else self._settings.suggestion_min_confidence
        )
        return AutocompleteResponse(
            own_places=own,
            suggestions=[
                Suggestion(**item.model_dump(exclude={"confidence"}))
                for item in found
                if item.confidence >= minimum
            ],
        )

    async def details(
        self, provider_place_id: str, usage: UsageRecorder, *, language: str
    ) -> PlaceDetails:
        """Return a place's name, address and position.

        Raises:
            NotFoundError: If the provider does not know the ID.
            RateLimitedError: If the user's credits of the day are used up.
            ProviderError: If the provider fails.
            ProviderQuotaError: If its quota is used up.
        """
        key = cache_key("place-details", place=provider_place_id, language=language)
        if cached := await self._cache.get(key, PlaceDetails):
            return cached
        params = {"id": provider_place_id, "lang": language}
        try:
            payload = await self._client.get("place_details", "/v2/place-details", params, usage)
        except GeoapifyRejectedError as error:
            if error.http_status in (400, 404):
                raise _unknown_place() from error
            raise
        features = parse("place_details", payload, _Features).features
        if not features:
            raise _unknown_place()
        place = features[0].properties
        details = PlaceDetails(
            provider_place_id=place.place_id,
            name=place.name or place.address_line1 or place.formatted,
            address=place.formatted,
            lat=place.lat,
            lng=place.lon,
            types=place.categories,
        )
        await self._cache.set(key, details, self._settings.cache_ttl_place_details_s)
        return details

    async def _own_places(
        self, text: str, near: tuple[float, float] | None, language: str
    ) -> list[OwnSuggestion]:
        term = _JOINERS.sub("", text).lower()
        async with self._db.transaction(readonly=True) as connection:
            rows = await queries.search_places(connection, term, near, language, _MAX_SUGGESTIONS)
        return [OwnSuggestion(**row) for row in rows]

    async def _suggestions(
        self, text: str, near: tuple[float, float] | None, language: str, usage: UsageRecorder
    ) -> list[_RatedSuggestion]:
        # One decimal, about 11 km: precise enough to prefer nearby results, coarse enough to
        # share cache entries, and the provider never learns where the user is.
        area = (round(near[0], 1), round(near[1], 1)) if near else None
        key = cache_key("suggestions", text=text.lower(), area=area, language=language)
        if cached := await self._cache.get(key, _CachedSuggestions):
            return cached.items
        params = {
            "text": text,
            "lang": language,
            "filter": "countrycode:lk",
            "limit": str(_MAX_SUGGESTIONS),
            "format": "json",
        }
        if area:
            # Longitude first here, unlike in the routing API.
            params["bias"] = f"proximity:{area[1]},{area[0]}"
        payload = await self._client.get("autocomplete", "/v1/geocode/autocomplete", params, usage)
        items = [
            _RatedSuggestion(
                provider_place_id=item.place_id,
                main_text=item.name or item.address_line1 or item.formatted,
                secondary_text=item.address_line2 or "",
                lat=item.lat,
                lng=item.lon,
                types=[item.result_type] if item.result_type else [],
                confidence=item.rank.confidence or 0,
            )
            for item in parse("autocomplete", payload, _Results).results
        ]
        await self._cache.set(
            key, _CachedSuggestions(items=items), self._settings.cache_ttl_suggestions_s
        )
        return items


def _unknown_place() -> NotFoundError:
    return NotFoundError("This place does not exist.", code="place_not_found")
