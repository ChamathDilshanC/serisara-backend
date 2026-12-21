"""
Module: sun.py

Description:
    Sunrise and sunset from the sun's position, without a network call.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import math
from datetime import UTC, date, datetime, timedelta

# The upper edge of the sun touches the horizon, including the bending of its light by the air.
_ZENITH = math.radians(90.833)


def sunrise_and_sunset(day: date, lat: float, lng: float) -> tuple[datetime, datetime]:
    """Return both times of a day, in UTC.

    Uses the general solar position equations of NOAA, which are right to about two minutes.
    Hills are ignored. Works in the tropics only: near the poles the sun can stay up all day.
    """
    angle = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1)
    equation_of_time_min = 229.18 * (
        0.000075
        + 0.001868 * math.cos(angle)
        - 0.032077 * math.sin(angle)
        - 0.014615 * math.cos(2 * angle)
        - 0.040849 * math.sin(2 * angle)
    )
    declination = (
        0.006918
        - 0.399912 * math.cos(angle)
        + 0.070257 * math.sin(angle)
        - 0.006758 * math.cos(2 * angle)
        + 0.000907 * math.sin(2 * angle)
        - 0.002697 * math.cos(3 * angle)
        + 0.00148 * math.sin(3 * angle)
    )
    latitude = math.radians(lat)
    half_day = math.degrees(
        math.acos(
            math.cos(_ZENITH) / (math.cos(latitude) * math.cos(declination))
            - math.tan(latitude) * math.tan(declination)
        )
    )
    midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
    # The earth turns one degree in four minutes.
    noon_min = 720 - 4 * lng - equation_of_time_min
    return (
        midnight + timedelta(minutes=round(noon_min - 4 * half_day)),
        midnight + timedelta(minutes=round(noon_min + 4 * half_day)),
    )
