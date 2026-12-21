"""
Module: explore.py

Description:
    Places to visit around a point: our own first, then those of Geoapify without duplicates.
    A problem with Geoapify never hides our own places.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import math
from collections.abc import Sequence
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field

from app.core.cache import Cache, cache_key
from app.core.config import Settings
from app.core.errors import (
    ProviderError,
    ProviderQuotaError,
    RateLimitedError,
    ServiceUnavailableError,
)
from app.core.logging import get_logger
from app.schemas.explore import (
    ExploreCategory,
    ExplorePlace,
    ExploreRadius,
    ExploreResponse,
    ProviderStatus,
)
from app.services.discover import DiscoverService, OwnPlace
from app.services.geoapify import GeoapifyClient, parse
from app.services.same_place import SAME_NAME_M, Entry, distance_m, entry, is_same_place
from app.services.usage import UsageRecorder

logger = get_logger(__name__)

_KEYS = {
    ExploreCategory.ATTRACTION: (
        "tourism.attraction",
        "tourism.sights.castle",
        "tourism.sights.fort",
        "tourism.sights.lighthouse",
        "tourism.sights.bridge",
        "tourism.sights.tower",
    ),
    ExploreCategory.VIEWPOINT: ("tourism.attraction.viewpoint",),
    ExploreCategory.BEACH: ("beach",),
    ExploreCategory.TEMPLE: ("religion.place_of_worship",),
    ExploreCategory.NATURE: ("national_park", "natural.protected_area"),
    # Geoapify has no category for hiking. Peaks are the nearest thing.
    ExploreCategory.HIKE: ("natural.mountain.peak",),
    # Not documented as such, but this is where Geoapify puts waterfalls.
    ExploreCategory.WATERFALL: ("natural.water.whitewater",),
    ExploreCategory.HERITAGE: (
        "entertainment.museum",
        "heritage",
        "tourism.sights.archaeological_site",
        "tourism.sights.ruines",
        "tourism.sights.memorial.monument",
    ),
}
# Small town parks are welcome nearby, but would fill a wide search.
_TOWN_PARK = "leisure.park"
_TOWN_PARK_RADII = (ExploreRadius.KM_5, ExploreRadius.KM_10)
# In a search for everything, the first match names the place. Attraction is the most general.
_MOST_SPECIFIC_FIRST = (
    ExploreCategory.WATERFALL,
    ExploreCategory.BEACH,
    ExploreCategory.HIKE,
    ExploreCategory.VIEWPOINT,
    ExploreCategory.NATURE,
    ExploreCategory.HERITAGE,
    ExploreCategory.TEMPLE,
    ExploreCategory.ATTRACTION,
)
# There are thousands of temples, and few are marked as important. Without "nearest first",
# Geoapify leaves out the Temple of the Tooth. In a search for everything they would hide the rest.
_NEAREST_FIRST = ExploreCategory.TEMPLE
_ARTWORK = "tourism.attraction.artwork"
_LIMITS = {
    ExploreRadius.KM_5: 40,
    ExploreRadius.KM_10: 40,
    ExploreRadius.KM_25: 60,
    ExploreRadius.KM_50: 100,
}
_PLACES_PER_CREDIT = 20
# The two entries of a national park have their points some kilometres apart.
_SAME_PARK_M = 5_000
# Descriptions, not names.
_MEANINGLESS = frozenset(
    {
        "beach",
        "bridge",
        "buddhist temple",
        "car park",
        "church",
        "garden",
        "hindu temple",
        "kovil",
        "mosque",
        "park",
        "playground",
        "statue",
        "stupa",
        "temple",
        "tower",
        "view point",
        "viewpoint",
        "waterfall",
    }
)

# A place can be named "1959", which arrives as a number.
_Name = Annotated[str | None, BeforeValidator(lambda value: None if value is None else str(value))]


class _Datasource(BaseModel):
    raw: dict[str, Any] = Field(default_factory=dict)


class _Properties(BaseModel):
    place_id: str
    name: _Name = None
    name_international: dict[str, _Name] = Field(default_factory=dict)
    lat: float
    lon: float
    categories: list[str] = Field(default_factory=list)
    datasource: _Datasource = Field(default_factory=_Datasource)
    wiki_and_media: dict[str, Any] = Field(default_factory=dict)


class _Feature(BaseModel):
    properties: _Properties


class _Features(BaseModel):
    features: list[_Feature]


class _Found(BaseModel):
    """A place with its names in all languages, so that one search serves all of them."""

    id: str
    name: str
    names: dict[str, str]
    category: ExploreCategory
    lat: float
    lng: float
    is_known: bool

    def as_entry(self) -> Entry:
        return entry(self.lat, self.lng, [self.name, *self.names.values()])


class _Area(BaseModel):
    places: list[_Found]


class ExploreService:
    """Searches both sources."""

    def __init__(
        self, discover: DiscoverService, client: GeoapifyClient, cache: Cache, settings: Settings
    ) -> None:
        """Use our own places, the provider's client and the shared cache."""
        self._discover = discover
        self._client = client
        self._cache = cache
        self._ttl_s = settings.cache_ttl_explore_s

    async def explore(
        self,
        lat: float,
        lng: float,
        radius: ExploreRadius,
        category: ExploreCategory | None,
        *,
        language: str,
        usage: UsageRecorder | None,
    ) -> ExploreResponse:
        """Return the places around a point.

        Args:
            lat: Latitude of the point.
            lng: Longitude of the point.
            radius: Distance in kilometres.
            category: Kind of place, or None for all kinds.
            language: Language of the names.
            usage: The user who pays for the provider's places. None for guests, who get our
                own places only.
        """
        own = await self._discover.own_places(lat, lng, radius * 1000, category, language)
        found, status = await self._provider(lat, lng, radius, category, usage)
        places = [
            ExplorePlace(
                provider_place_id=item.id,
                name=item.names.get(language, item.name),
                category=item.category,
                lat=item.lat,
                lng=item.lng,
                distance_m=round(distance_m(lat, lng, item.lat, item.lng)),
                is_known=item.is_known,
            )
            for item in _without_duplicates(own, found)
        ]
        # The search was around a rounded centre, so its edge can be a little too far away.
        near = [place for place in places if place.distance_m <= radius * 1000]
        return ExploreResponse(
            own_places=[item.place for item in own],
            places=sorted(near, key=lambda place: place.distance_m),
            provider_status=status,
        )

    async def _provider(
        self,
        lat: float,
        lng: float,
        radius: ExploreRadius,
        category: ExploreCategory | None,
        usage: UsageRecorder | None,
    ) -> tuple[list[_Found], ProviderStatus]:
        if usage is None:
            return [], ProviderStatus.SIGN_IN_REQUIRED
        try:
            return await self._area(lat, lng, radius, category, usage), ProviderStatus.OK
        except (RateLimitedError, ProviderQuotaError):
            return [], ProviderStatus.LIMIT_REACHED
        except (ProviderError, ServiceUnavailableError):
            return [], ProviderStatus.UNAVAILABLE

    async def _area(
        self,
        lat: float,
        lng: float,
        radius: ExploreRadius,
        category: ExploreCategory | None,
        usage: UsageRecorder,
    ) -> list[_Found]:
        # Two decimals, about 1 km: neighbours share an answer, and the provider never learns
        # where exactly the user is.
        centre = (round(lat, 2), round(lng, 2))
        key = cache_key("explore", centre=centre, radius=radius, category=category)
        if cached := await self._cache.get(key, _Area):
            return cached.places
        limit = _LIMITS[radius]
        # Longitude first here.
        position = f"{centre[1]},{centre[0]}"
        params = {
            "categories": ",".join(_keys(category, radius)),
            "filter": f"circle:{position},{radius * 1000}",
            "limit": str(limit),
            "lang": "en",
        }
        if category is _NEAREST_FIRST:
            params["bias"] = f"proximity:{position}"
        payload = await self._client.get(
            "places", "/v2/places", params, usage, cost=1 + math.ceil(limit / _PLACES_PER_CREDIT)
        )
        features = parse("places", payload, _Features).features
        places = [found for feature in features if (found := _read(feature.properties, category))]
        await self._cache.set(key, _Area(places=places), self._ttl_s)
        return places


def _keys(category: ExploreCategory | None, radius: ExploreRadius) -> list[str]:
    wanted = [category] if category else [item for item in _KEYS if item is not _NEAREST_FIRST]
    keys = [key for item in wanted for key in _KEYS[item]]
    if category is ExploreCategory.NATURE and radius in _TOWN_PARK_RADII:
        keys.append(_TOWN_PARK)
    return keys


def _read(place: _Properties, category: ExploreCategory | None) -> _Found | None:
    """Return a place somebody may want to visit, or None."""
    if not place.name or place.name.casefold().strip() in _MEANINGLESS:
        return None
    if any(key.startswith(_ARTWORK) for key in place.categories):
        return None
    raw = place.datasource.raw
    names = {
        language: str(name)
        for language in ("en", "si", "ta")
        if (name := place.name_international.get(language) or raw.get(f"name:{language}"))
    }
    return _Found(
        id=place.place_id,
        name=place.name,
        names=names,
        category=category or _category(place.categories),
        lat=place.lat,
        lng=place.lon,
        is_known=bool({"wikidata", "wikipedia", "heritage"} & raw.keys() or place.wiki_and_media),
    )


def _category(keys: Sequence[str]) -> ExploreCategory:
    for category in _MOST_SPECIFIC_FIRST:
        if any(key == own or key.startswith(f"{own}.") for own in _KEYS[category] for key in keys):
            return category
    return ExploreCategory.ATTRACTION


def _without_duplicates(own: Sequence[OwnPlace], found: Sequence[_Found]) -> list[_Found]:
    """Leave out places that we have ourselves, and second entries. Known ones are kept first."""
    seen = [item.entry for item in own]
    kept = []
    for item in sorted(found, key=lambda place: not place.is_known):
        candidate = item.as_entry()
        reach = _SAME_PARK_M if item.category is ExploreCategory.NATURE else SAME_NAME_M
        if not any(is_same_place(candidate, other, same_name_m=reach) for other in seen):
            seen.append(candidate)
            kept.append(item)
    return kept
