"""
Module: places.py

Description:
    Place search and details through the Google Places API (New), with caching.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic.alias_generators import to_camel

from app.core.cache import Cache, cache_key
from app.core.config import Settings
from app.core.errors import NotFoundError, ProviderError
from app.core.logging import get_logger
from app.schemas.places import AutocompleteResponse, PlaceDetails, Suggestion
from app.services.google import GoogleClient, GoogleRejectedError
from app.services.usage import UsageRecorder

logger = get_logger(__name__)

_BASE_URL = "https://places.googleapis.com/v1"
_BIAS_RADIUS_M = 50_000.0
_SUGGESTION_FIELDS = ",".join(
    f"suggestions.placePrediction.{field}"
    for field in (
        "placeId",
        "structuredFormat.mainText.text",
        "structuredFormat.secondaryText.text",
        "types",
    )
)
# displayName and googleMapsUri are billed as Pro. Ratings, opening hours and phone numbers
# would raise every call to Enterprise.
_DETAIL_FIELDS = "id,displayName.text,formattedAddress,location,types,googleMapsUri"


class _GoogleModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel)


class _Text(_GoogleModel):
    text: str = ""


class _Format(_GoogleModel):
    main_text: _Text
    secondary_text: _Text = Field(default_factory=_Text)


class _Prediction(_GoogleModel):
    place_id: str
    structured_format: _Format
    types: list[str] = Field(default_factory=list)


class _Suggestion(_GoogleModel):
    # Absent for query predictions, which are not requested.
    place_prediction: _Prediction | None = None


class _Suggestions(_GoogleModel):
    suggestions: list[_Suggestion] = Field(default_factory=list)


class _Location(_GoogleModel):
    latitude: float
    longitude: float


class _Place(_GoogleModel):
    id: str
    display_name: _Text
    formatted_address: str | None = None
    location: _Location
    types: list[str] = Field(default_factory=list)
    google_maps_uri: str | None = None


class PlacesService:
    """Looks up places in Sri Lanka."""

    def __init__(self, client: GoogleClient, cache: Cache, settings: Settings) -> None:
        """Use a configured Google client and the shared cache."""
        self._client = client
        self._cache = cache
        self._settings = settings

    async def autocomplete(
        self,
        query: str,
        usage: UsageRecorder,
        *,
        near: tuple[float, float] | None,
        session_token: str | None,
        language: str,
    ) -> AutocompleteResponse:
        """Return suggestions for a typed query.

        Args:
            query: What the user typed.
            usage: Receives the billable call.
            near: Latitude and longitude to prefer results around.
            session_token: Groups the calls of one search for billing.
            language: Language of the suggestions.

        Raises:
            ProviderError: If the provider fails.
            ProviderQuotaError: If its quota is used up.
        """
        text = " ".join(query.split()).casefold()
        # Two decimals, about 1 km: precise enough to prefer nearby results, coarse enough
        # for useful cache hits, and Google never learns the exact position.
        area = (round(near[0], 2), round(near[1], 2)) if near else None
        key = cache_key("autocomplete", query=text, area=area, language=language)
        if cached := await self._cache.get(key, AutocompleteResponse):
            return cached

        body: dict[str, Any] = {
            "input": text,
            "includedRegionCodes": ["lk"],
            "languageCode": language,
        }
        if area:
            center = {"latitude": area[0], "longitude": area[1]}
            body["locationBias"] = {"circle": {"center": center, "radius": _BIAS_RADIUS_M}}
        if session_token:
            body["sessionToken"] = session_token
        payload = await self._client.request(
            "places_autocomplete",
            "POST",
            f"{_BASE_URL}/places:autocomplete",
            field_mask=_SUGGESTION_FIELDS,
            json=body,
        )
        usage.record("places.autocomplete")
        parsed = _parse("places_autocomplete", payload, _Suggestions)
        result = AutocompleteResponse(
            suggestions=[
                Suggestion(
                    google_place_id=item.place_id,
                    main_text=item.structured_format.main_text.text,
                    secondary_text=item.structured_format.secondary_text.text,
                    types=item.types,
                )
                for entry in parsed.suggestions
                if (item := entry.place_prediction)
            ]
        )
        await self._cache.set(key, result, self._settings.cache_ttl_autocomplete_s)
        return result

    async def details(
        self,
        google_place_id: str,
        usage: UsageRecorder,
        *,
        session_token: str | None,
        language: str,
    ) -> PlaceDetails:
        """Return a place's name, address and position.

        Raises:
            NotFoundError: If Google does not know the ID.
            ProviderError: If the provider fails.
            ProviderQuotaError: If its quota is used up.
        """
        key = cache_key("place", id=google_place_id, fields=_DETAIL_FIELDS, language=language)
        if cached := await self._cache.get(key, PlaceDetails):
            return cached

        params = {"languageCode": language, "regionCode": "lk"}
        if session_token:
            params["sessionToken"] = session_token
        try:
            payload = await self._client.request(
                "place_details",
                "GET",
                f"{_BASE_URL}/places/{google_place_id}",
                field_mask=_DETAIL_FIELDS,
                params=params,
            )
        except GoogleRejectedError as error:
            # A malformed or outdated ID gives 400 or 404. An invalid key is also a 400.
            if error.http_status in (400, 404) and error.reason != "API_KEY_INVALID":
                raise NotFoundError("This place does not exist.", code="place_not_found") from error
            raise
        usage.record("places.details.pro")
        place = _parse("place_details", payload, _Place)
        result = PlaceDetails(
            google_place_id=place.id,
            name=place.display_name.text,
            address=place.formatted_address,
            lat=place.location.latitude,
            lng=place.location.longitude,
            types=place.types,
            maps_url=place.google_maps_uri,
        )
        await self._cache.set(key, result, self._settings.cache_ttl_place_details_s)
        return result


def _parse[M: BaseModel](operation: str, payload: object, model: type[M]) -> M:
    """Validate an answer. Only the names of wrong fields are logged."""
    try:
        return model.model_validate(payload)
    except ValidationError as error:
        fields = [".".join(map(str, item["loc"])) for item in error.errors()[:5]]
        logger.error("provider.unexpected_response", operation=operation, fields=fields)
        raise ProviderError("The map provider sent an unexpected answer.") from error
