"""
Module: met_norway.py

Description:
    HTTP client for the forecasts of MET Norway, within the rules of its terms of service:
    say who asks, stay below 20 requests per second, ask again only after the answer has
    expired, and stop when told to.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import asyncio
import time
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.core.cache import Cache, cache_key
from app.core.config import Settings
from app.core.errors import WeatherUnavailableError
from app.core.logging import get_logger
from app.core.metrics import count
from app.core.ratelimit import ProviderPace

logger = get_logger(__name__)

_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
_TIMEOUT_S = 3.0
# After a refusal. MET Norway blocks clients that carry on.
_PAUSE_S = 600
_PAUSE_KEY = cache_key("weather-pause")


class ForecastStep(BaseModel):
    """The forecast from ``time`` on, for ``hours`` hours."""

    time: datetime
    hours: int
    symbol: str
    # The symbol of the 12 hours from ``time`` on.
    outlook: str | None
    rain_mm: float
    temperature_c: float
    temperature_min_c: float | None
    temperature_max_c: float | None
    feels_like_c: float
    wind_ms: float
    humidity_percent: float
    uv_index: float | None


class Forecast(BaseModel):
    """A forecast, and what is needed to renew it."""

    updated_at: datetime
    fresh_until: datetime
    last_modified: str | None
    steps: list[ForecastStep] = Field(min_length=1)


class _Pause(BaseModel):
    status: int


class _Instant(BaseModel):
    air_temperature: float
    apparent_air_temperature: float | None = None
    wind_speed: float
    relative_humidity: float
    ultraviolet_index_clear_sky: float | None = None


class _InstantBlock(BaseModel):
    details: _Instant


class _Summary(BaseModel):
    symbol_code: str


class _Period(BaseModel):
    precipitation_amount: float = 0
    air_temperature_min: float | None = None
    air_temperature_max: float | None = None


class _PeriodBlock(BaseModel):
    summary: _Summary
    details: _Period = Field(default_factory=_Period)


class _Data(BaseModel):
    instant: _InstantBlock
    next_1_hours: _PeriodBlock | None = None
    next_6_hours: _PeriodBlock | None = None
    next_12_hours: _PeriodBlock | None = None


class _Step(BaseModel):
    time: datetime
    data: _Data


class _Meta(BaseModel):
    updated_at: datetime


class _Properties(BaseModel):
    meta: _Meta
    timeseries: list[_Step]


class _Answer(BaseModel):
    properties: _Properties


class MetNorwayClient:
    """Fetches forecasts. Every failure means that there is no weather, never an error page."""

    def __init__(
        self, http: httpx.AsyncClient, pace: ProviderPace, cache: Cache, settings: Settings
    ) -> None:
        """Use the shared HTTP client, the common pace of all instances and the cache."""
        self._http = http
        self._pace = pace
        self._cache = cache
        self._contact = settings.met_norway_contact
        self._min_age = timedelta(seconds=settings.cache_ttl_weather_s)

    async def fetch(self, lat: float, lng: float, stored: Forecast | None) -> Forecast:
        """Return the forecast for a point, or the stored one if it is still the latest.

        Args:
            lat: Latitude with at most 4 decimals, as the terms require.
            lng: Longitude, likewise.
            stored: An earlier forecast for the same point.

        Raises:
            WeatherUnavailableError: If there is no usable answer, no contact address is
                configured, or requests are paused.
        """
        if self._contact is None:
            logger.error("weather.contact_missing")
            raise WeatherUnavailableError
        if await self._cache.get(_PAUSE_KEY, _Pause) or not await self._pace.wait():
            raise WeatherUnavailableError
        headers = {"User-Agent": f"Serisara/1.0 {self._contact.get_secret_value()}"}
        if stored and stored.last_modified:
            headers["If-Modified-Since"] = stored.last_modified
        response = await self._send({"lat": str(lat), "lon": str(lng)}, headers)
        fresh_until = max(datetime.now(UTC) + self._min_age, _expires(response))
        if response.status_code == 304 and stored:
            return stored.model_copy(update={"fresh_until": fresh_until})
        if response.status_code == 203:
            logger.warning("provider.deprecated", provider="met_norway")
        elif response.status_code != 200:
            await self._refused(response.status_code)
            raise WeatherUnavailableError
        return _forecast(response, fresh_until)

    async def _send(self, params: dict[str, str], headers: dict[str, str]) -> httpx.Response:
        started = time.monotonic()
        outcome = "error"
        try:
            async with asyncio.timeout(_TIMEOUT_S):
                response = await self._http.get(_URL, params=params, headers=headers, timeout=None)
            outcome = str(response.status_code)
        except (TimeoutError, httpx.TransportError) as error:
            outcome = type(error).__name__
            raise WeatherUnavailableError from None
        finally:
            elapsed_ms = round((time.monotonic() - started) * 1000)
            count("provider_calls")
            count("provider_ms", elapsed_ms)
            logger.info(
                "provider.call",
                provider="met_norway",
                operation="forecast",
                outcome=outcome,
                attempt=1,
                duration_ms=elapsed_ms,
            )
        return response

    async def _refused(self, status: int) -> None:
        if status in (403, 429):
            logger.error("provider.rejected", provider="met_norway", status=status)
            await self._cache.set(_PAUSE_KEY, _Pause(status=status), _PAUSE_S)
        else:
            logger.warning("provider.rejected", provider="met_norway", status=status)


def _expires(response: httpx.Response) -> datetime:
    try:
        expires = parsedate_to_datetime(response.headers.get("Expires", ""))
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return expires if expires.tzinfo else expires.replace(tzinfo=UTC)


def _forecast(response: httpx.Response, fresh_until: datetime) -> Forecast:
    try:
        properties = _Answer.model_validate_json(response.content).properties
        return Forecast(
            updated_at=properties.meta.updated_at,
            fresh_until=fresh_until,
            last_modified=response.headers.get("Last-Modified"),
            steps=[step for item in properties.timeseries if (step := _step(item))],
        )
    except ValidationError as error:
        # Only the names of wrong fields are logged, never their values.
        fields = [".".join(map(str, item["loc"])) for item in error.errors()[:5]]
        logger.error("provider.unexpected_response", operation="forecast", fields=fields)
        raise WeatherUnavailableError from None


def _step(item: _Step) -> ForecastStep | None:
    """Return a step, or None for the last ones, which say nothing about the time after them."""
    data, instant = item.data, item.data.instant.details
    period = data.next_1_hours or data.next_6_hours
    if period is None:
        return None
    feels_like = instant.apparent_air_temperature
    return ForecastStep(
        time=item.time,
        hours=1 if data.next_1_hours else 6,
        symbol=period.summary.symbol_code,
        outlook=data.next_12_hours.summary.symbol_code if data.next_12_hours else None,
        rain_mm=period.details.precipitation_amount,
        temperature_c=instant.air_temperature,
        temperature_min_c=period.details.air_temperature_min,
        temperature_max_c=period.details.air_temperature_max,
        feels_like_c=instant.air_temperature if feels_like is None else feels_like,
        wind_ms=instant.wind_speed,
        humidity_percent=instant.relative_humidity,
        uv_index=instant.ultraviolet_index_clear_sky,
    )
