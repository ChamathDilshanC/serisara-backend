"""
Module: test_sun.py

Description:
    Sunrise and sunset against values that follow from geometry, not from the code.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

from datetime import date, timedelta

import pytest

from app.services.routing.schedule import COLOMBO
from app.services.sun import sunrise_and_sunset


@pytest.mark.parametrize(
    ("day", "sunrise", "sunset"),
    [
        # Colombo on the solstices, read from sunrise-sunset.org on 2026-12-21.
        (date(2026, 12, 21), (6, 17), (18, 0)),
        (date(2026, 6, 21), (5, 57), (18, 28)),
    ],
)
def test_known_times_in_colombo(day, sunrise, sunset):
    times = sunrise_and_sunset(day, 6.9271, 79.8612)
    for time, (hour, minute) in zip(times, (sunrise, sunset), strict=True):
        local = time.astimezone(COLOMBO)
        assert local.date() == day
        assert abs(local.hour * 60 + local.minute - hour * 60 - minute) <= 2


def test_the_day_is_as_long_as_the_night_at_the_equinox():
    sunrise, sunset = sunrise_and_sunset(date(2026, 3, 20), 7.0, 80.0)
    # The bending of light and the size of the sun add some minutes.
    assert timedelta(hours=12) < sunset - sunrise < timedelta(hours=12, minutes=10)


def test_the_east_sees_the_sun_first():
    day = date(2026, 12, 21)
    assert sunrise_and_sunset(day, 7.0, 81.8)[0] < sunrise_and_sunset(day, 7.0, 79.8)[0]
