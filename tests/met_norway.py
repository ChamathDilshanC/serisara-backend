"""
Module: met_norway.py

Description:
    MET Norway answers in the shape seen in the smoke test of 2026-12-21.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

from datetime import datetime, timedelta
from typing import Any

import httpx

FORECAST_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
HOURLY_STEPS = 62


def _hour_of(time: datetime, symbol: str, rain_mm: float) -> dict[str, Any]:
    return {
        "time": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data": {
            "instant": {
                "details": {
                    "air_pressure_at_sea_level": 1010.2,
                    "air_temperature": 28.9,
                    "apparent_air_temperature": 32.9,
                    "cloud_area_fraction": 100.0,
                    "dew_point_temperature": 23.3,
                    "relative_humidity": 72.2,
                    "ultraviolet_index_clear_sky": 2.2,
                    "wind_from_direction": 19.6,
                    "wind_speed": 5.0,
                }
            },
            "next_12_hours": {"summary": {"symbol_code": "rainshowers_day"}, "details": {}},
            "next_1_hours": {
                "summary": {"symbol_code": symbol},
                "details": {"precipitation_amount": rain_mm},
            },
            "next_6_hours": {
                "summary": {"symbol_code": "partlycloudy_night"},
                "details": {
                    "air_temperature_max": 28.7,
                    "air_temperature_min": 26.2,
                    "precipitation_amount": 0.0,
                },
            },
        },
    }


def _six_hours_of(time: datetime) -> dict[str, Any]:
    step = _hour_of(time, "", 0)
    details = step["data"]["instant"]["details"]
    del details["ultraviolet_index_clear_sky"], step["data"]["next_1_hours"]
    # Cool at 05:30 in Sri Lanka, warm at 11:30.
    details["air_temperature"] = {0: 24.0, 6: 30.0}.get(time.hour, 26.0)
    step["data"]["next_6_hours"] = {
        "summary": {"symbol_code": "heavyrain"},
        "details": {
            "air_temperature_max": 31.5,
            "air_temperature_min": 23.5,
            "precipitation_amount": 6.0,
        },
    }
    return step


def forecast(
    start: datetime, *, symbol: str = "partlycloudy_day", rain_mm: float = 0.0, **headers: str
) -> httpx.Response:
    """Build an answer: hours first, then steps of six hours up to the ninth day.

    ``headers`` are named with underscores, such as ``last_modified``.
    """
    steps = [
        _hour_of(start + timedelta(hours=number), symbol, rain_mm) for number in range(HOURLY_STEPS)
    ]
    time = start + timedelta(hours=HOURLY_STEPS)
    while time.hour % 6:
        steps.append(_hour_of(time, symbol, rain_mm))
        time += timedelta(hours=1)
    while time < start + timedelta(days=9):
        steps.append(_six_hours_of(time))
        time += timedelta(hours=6)
    last = _hour_of(time, symbol, 0)
    last["data"] = {"instant": last["data"]["instant"]}
    return httpx.Response(
        200,
        headers={name.replace("_", "-"): value for name, value in headers.items()},
        json={
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [79.85, 6.95, 9]},
            "properties": {
                "meta": {"updated_at": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "units": {}},
                "timeseries": [*steps, last],
            },
        },
    )
