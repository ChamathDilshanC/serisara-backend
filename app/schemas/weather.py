"""
Module: weather.py

Description:
    Models for the weather at a point.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.schemas.common import Coordinate, PlausibleDatetime, RequestModel


class Condition(StrEnum):
    """What the sky looks like. Apps choose the icon and the text."""

    CLEAR = "clear"
    MOSTLY_CLEAR = "mostly_clear"
    PARTLY_CLOUDY = "partly_cloudy"
    CLOUDY = "cloudy"
    FOG = "fog"
    LIGHT_RAIN = "light_rain"
    RAIN = "rain"
    HEAVY_RAIN = "heavy_rain"
    THUNDERSTORM = "thunderstorm"


class RainLevel(StrEnum):
    """Plain words for the amount of rain."""

    NONE = "none"
    LIGHT = "light"
    MODERATE = "moderate"
    HEAVY = "heavy"


class _Forecast(BaseModel):
    condition: Condition
    rain_mm: float = Field(description="Rain in the whole period.")
    rain_level: RainLevel


class WeatherHour(_Forecast):
    """One hour, or the hour that begins now."""

    time: datetime = Field(description="Start, Asia/Colombo time.")
    is_day: bool
    temperature_c: float


class CurrentWeather(WeatherHour):
    """The forecast for the current hour. It is not a measurement."""

    feels_like_c: float
    wind_kmh: int
    humidity_percent: int
    uv_index: float | None = Field(description="For a clear sky.")


class WeatherDay(_Forecast):
    """One day in Asia/Colombo time. The first one covers only the rest of today."""

    date: date
    temperature_min_c: float
    temperature_max_c: float
    uv_index_max: float | None = Field(description="For a clear sky. Null after about 3 days.")
    sunrise: datetime
    sunset: datetime


class Weather(BaseModel):
    """The weather of an area of about 5 km."""

    updated_at: datetime = Field(description="When MET Norway calculated the forecast.")
    current: CurrentWeather
    hours: list[WeatherHour] = Field(description="The next 24 hours, the current one first.")
    days: list[WeatherDay] = Field(description="Up to 7 days, today first.")


class WeatherPoint(Coordinate):
    """A point, and the time somebody will be there."""

    time: PlausibleDatetime | None = Field(default=None, description="Null means now.")


class WeatherSummariesRequest(RequestModel):
    """The points to show a small weather badge for."""

    points: list[WeatherPoint] = Field(min_length=1, max_length=20)


class WeatherSummary(WeatherHour):
    """The weather at one point and time."""

    hours: int = Field(description="Length of the period: 1, or 6 from about the third day on.")


class WeatherSummariesResponse(BaseModel):
    """One entry per point, in the order of the request."""

    summaries: list[WeatherSummary | None] = Field(
        description="Null if there is no forecast for that point and time."
    )
