"""
Module: test_schedule.py

Description:
    Arrival times.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

from datetime import UTC, datetime

from app.schemas.routes import Step
from app.services.routing.base import ProviderLeg, ProviderRoute
from app.services.routing.schedule import schedule

DEPARTURE = datetime(2026, 12, 17, 2, 30, tzinfo=UTC)
STEP = Step(instruction="Turn left.", distance_m=1, duration_s=1)


def scheduled(legs, dwell_minutes=(), order=(), *, with_steps=False):
    route = ProviderRoute(
        distance_m=len(legs),
        duration_s=sum(legs),
        polyline="p",
        legs=[ProviderLeg(distance_m=1, duration_s=leg, steps=[STEP]) for leg in legs],
        stop_order=list(order),
    )
    return schedule(route, DEPARTURE, dwell_minutes, with_steps=with_steps)


def test_arrival_times_include_stays_and_use_colombo_time():
    route = scheduled([600, 1200, 1800], [30, 5], [0, 1])
    assert [leg.eta.isoformat() for leg in route.legs] == [
        "2026-12-17T08:10:00+05:30",
        "2026-12-17T09:00:00+05:30",
        "2026-12-17T09:35:00+05:30",
    ]


def test_stays_follow_the_optimised_order():
    route = scheduled([0, 0, 60], [0, 45], [1, 0])
    assert [leg.eta.strftime("%H:%M") for leg in route.legs] == ["08:00", "08:45", "08:46"]


def test_steps_are_kept_only_on_request():
    assert scheduled([1]).legs[0].steps is None
    assert scheduled([1], with_steps=True).legs[0].steps == [STEP]
