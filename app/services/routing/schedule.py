"""
Module: schedule.py

Description:
    Adds arrival times to a route. Pure functions.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from app.schemas.routes import Leg, Route
from app.services.routing.base import ProviderRoute

# Sri Lanka has used UTC+05:30 without daylight saving since 2006. A fixed offset avoids
# depending on a time zone database in the runtime image.
COLOMBO = timezone(timedelta(hours=5, minutes=30))


def schedule(
    route: ProviderRoute, departure: datetime, dwell_minutes: Sequence[int], *, with_steps: bool
) -> Route:
    """Return the route with an arrival time per leg.

    An arrival is the departure, plus all legs so far, plus the stay at earlier stops.

    Args:
        route: The provider's route.
        departure: Start of the trip.
        dwell_minutes: Planned stay per stop, in the order of the request.
        with_steps: Whether to keep the written instructions.
    """
    clock = departure.astimezone(COLOMBO).replace(microsecond=0)
    legs = []
    for index, leg in enumerate(route.legs):
        clock += timedelta(seconds=leg.duration_s)
        legs.append(
            Leg(
                distance_m=leg.distance_m,
                duration_s=leg.duration_s,
                eta=clock,
                steps=leg.steps if with_steps else None,
            )
        )
        if index < len(route.stop_order):
            clock += timedelta(minutes=dwell_minutes[route.stop_order[index]])
    return Route(
        distance_m=route.distance_m,
        duration_s=route.duration_s,
        polyline=route.polyline,
        legs=legs,
        stop_order=route.stop_order,
    )
