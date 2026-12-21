"""
Module: weather.py

Description:
    The weather now, in the next hours and days, and at a planned time. One forecast serves
    everybody in an area of about 5 km, so that MET Norway is asked rarely and learns only
    the area.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import asyncio
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from app.core.cache import Cache, cache_key
from app.core.config import Settings
from app.core.errors import WeatherUnavailableError
from app.schemas.weather import (
    Condition,
    CurrentWeather,
    RainLevel,
    Weather,
    WeatherDay,
    WeatherHour,
    WeatherPoint,
    WeatherSummary,
)
from app.services.met_norway import Forecast, ForecastStep, MetNorwayClient
from app.services.routing.schedule import COLOMBO
from app.services.sun import sunrise_and_sunset

_CELL_DEGREES = 0.05
_HOURS = 24
_DAYS = 7
# Below this, a gauge shows nothing.
_MEASURABLE_MM = 0.1
_DRY = {
    "clearsky": Condition.CLEAR,
    "fair": Condition.MOSTLY_CLEAR,
    "partlycloudy": Condition.PARTLY_CLOUDY,
    "cloudy": Condition.CLOUDY,
    "fog": Condition.FOG,
}
_RAIN = {
    RainLevel.LIGHT: Condition.LIGHT_RAIN,
    RainLevel.MODERATE: Condition.RAIN,
    RainLevel.HEAVY: Condition.HEAVY_RAIN,
}

type Cell = tuple[float, float]


class WeatherService:
    """Reads forecasts through the cache and turns them into answers."""

    def __init__(self, client: MetNorwayClient, cache: Cache, settings: Settings) -> None:
        """Use the provider's client and the shared cache."""
        self._client = client
        self._cache = cache
        self._max_age_s = settings.cache_max_age_weather_s

    async def weather(self, lat: float, lng: float) -> Weather:
        """Return the weather now, for 24 hours and for 7 days.

        Raises:
            WeatherUnavailableError: If there is no forecast, or only one that is too old.
        """
        cell = _cell(lat, lng)
        forecast = await self._forecast(cell)
        now = datetime.now(UTC)
        steps = [step for step in forecast.steps if _end(step) > now]
        if not steps:
            raise WeatherUnavailableError
        first = steps[0]
        return Weather(
            updated_at=forecast.updated_at,
            current=CurrentWeather(
                **_hour(first, first.time, cell).model_dump(),
                feels_like_c=first.feels_like_c,
                wind_kmh=round(first.wind_ms * 3.6),
                humidity_percent=round(first.humidity_percent),
                uv_index=first.uv_index,
            ),
            hours=[_hour(step, step.time, cell) for step in steps if step.hours == 1][:_HOURS],
            days=_days(steps, cell),
        )

    async def summaries(self, points: Sequence[WeatherPoint]) -> list[WeatherSummary | None]:
        """Return the weather at each point and time, or None where there is no forecast."""
        cells = [_cell(point.lat, point.lng) for point in points]
        wanted = list(dict.fromkeys(cells))
        found = dict(zip(wanted, await asyncio.gather(*map(self._try, wanted)), strict=True))
        now = datetime.now(UTC)
        return [
            _at(forecast, point.time or now, cell) if (forecast := found[cell]) else None
            for point, cell in zip(points, cells, strict=True)
        ]

    async def _try(self, cell: Cell) -> Forecast | None:
        try:
            return await self._forecast(cell)
        except WeatherUnavailableError:
            return None

    async def _forecast(self, cell: Cell) -> Forecast:
        key = cache_key("weather", cell=cell)
        stored = await self._cache.get(key, Forecast)
        if stored and datetime.now(UTC) < stored.fresh_until:
            return stored
        try:
            forecast = await self._client.fetch(*cell, stored)
        except WeatherUnavailableError:
            if stored:
                return stored
            raise
        # An entry lives longer than it is fresh: it is the reserve while MET Norway is down.
        await self._cache.set(key, forecast, self._max_age_s)
        return forecast


def _cell(lat: float, lng: float) -> Cell:
    """Return the middle of the area of about 5.5 km that a point lies in."""
    return (
        round(round(lat / _CELL_DEGREES) * _CELL_DEGREES, 2),
        round(round(lng / _CELL_DEGREES) * _CELL_DEGREES, 2),
    )


def _end(step: ForecastStep) -> datetime:
    return step.time + timedelta(hours=step.hours)


def _at(forecast: Forecast, moment: datetime, cell: Cell) -> WeatherSummary | None:
    following = [step for step in forecast.steps if _end(step) > moment]
    if not following or following[0].time > moment:
        return None
    step = following[0]
    temperature = step.temperature_c
    if step.hours > 1 and len(following) > 1:
        # Mornings warm up quickly, so the value at the start of six hours would be wrong.
        share = (moment - step.time) / timedelta(hours=step.hours)
        temperature += share * (following[1].temperature_c - temperature)
    hour = _hour(step, moment, cell).model_dump()
    return WeatherSummary(
        **{
            **hour,
            "time": step.time.astimezone(COLOMBO),
            "temperature_c": round(temperature, 1),
            "hours": step.hours,
        }
    )


def _hour(step: ForecastStep, moment: datetime, cell: Cell) -> WeatherHour:
    sunrise, sunset = sunrise_and_sunset(moment.astimezone(COLOMBO).date(), *cell)
    return WeatherHour(
        time=step.time.astimezone(COLOMBO),
        is_day=sunrise <= moment < sunset,
        temperature_c=step.temperature_c,
        rain_mm=step.rain_mm,
        condition=_condition(step.symbol),
        rain_level=_rain_level(step.symbol, step.rain_mm),
    )


def _days(steps: Sequence[ForecastStep], cell: Cell) -> list[WeatherDay]:
    by_date: dict[date, list[ForecastStep]] = {}
    for step in steps:
        # Six hours can begin at 23:30. They belong to the day that most of them are in.
        middle = step.time + timedelta(hours=step.hours) / 2
        by_date.setdefault(middle.astimezone(COLOMBO).date(), []).append(step)
    return [_day(day, items, cell) for day, items in list(by_date.items())[:_DAYS]]


def _day(day: date, steps: Sequence[ForecastStep], cell: Cell) -> WeatherDay:
    lows = [step.temperature_min_c for step in steps if step.temperature_min_c is not None]
    highs = [step.temperature_max_c for step in steps if step.temperature_max_c is not None]
    temperatures = [step.temperature_c for step in steps]
    uv_indexes = [step.uv_index for step in steps if step.uv_index is not None]
    rain_mm = round(sum(step.rain_mm for step in steps), 1)
    sunrise, sunset = sunrise_and_sunset(day, *cell)
    # The symbol for 12 hours describes the daytime if it is read near sunrise. A step always
    # begins at 05:30, which is midnight in UTC.
    dawn = datetime(day.year, day.month, day.day, tzinfo=UTC)
    daytime = next((step for step in steps if step.time >= dawn), steps[-1])
    symbol = daytime.outlook or daytime.symbol
    return WeatherDay(
        date=day,
        temperature_min_c=min(lows + temperatures),
        temperature_max_c=max(highs + temperatures),
        uv_index_max=max(uv_indexes, default=None),
        sunrise=sunrise.astimezone(COLOMBO),
        sunset=sunset.astimezone(COLOMBO),
        rain_mm=rain_mm,
        condition=_condition(symbol),
        rain_level=_rain_level(symbol, rain_mm),
    )


def _condition(symbol: str) -> Condition:
    """Translate a symbol code such as ``lightrainshowers_day``."""
    name = symbol.partition("_")[0]
    if "thunder" in name:
        return Condition.THUNDERSTORM
    level = _symbol_rain_level(name)
    # An unknown code is most likely a new kind of cloud.
    return _RAIN.get(level) or _DRY.get(name, Condition.CLOUDY)


def _rain_level(symbol: str, rain_mm: float) -> RainLevel:
    """Name the rain as MET Norway's symbol does, so that the word and the icon agree."""
    level = _symbol_rain_level(symbol)
    if level is RainLevel.NONE and rain_mm >= _MEASURABLE_MM:
        return RainLevel.LIGHT
    return level


def _symbol_rain_level(symbol: str) -> RainLevel:
    if not any(kind in symbol for kind in ("rain", "sleet", "snow")):
        return RainLevel.NONE
    if symbol.startswith("light"):
        return RainLevel.LIGHT
    return RainLevel.HEAVY if symbol.startswith("heavy") else RainLevel.MODERATE
