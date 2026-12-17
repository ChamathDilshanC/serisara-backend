"""
Module: ranking.py

Description:
    Orders and labels routes, and calculates traffic delays and arrival times.
    Pure functions: they run after the cache, so a cached route still gets correct
    arrival times.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from app.schemas.routes import Leg, Route, RouteLabel
from app.services.routing.base import ProviderRoute

# Sri Lanka has used UTC+05:30 without daylight saving since 2006. A fixed offset avoids
# depending on a time zone database in the runtime image.
COLOMBO = timezone(timedelta(hours=5, minutes=30))

MAX_ROUTES = 3
# A shortcut must be at least this much shorter than the fastest route to be worth showing.
_SHORTCUT_MIN_SAVING = 0.05


def traffic_delay(route: ProviderRoute) -> int:
    """Return the seconds lost to traffic. Never negative, even on an unusually free road."""
    return max(0, route.duration_s - route.static_duration_s)


def rank_routes(
    routes: Sequence[ProviderRoute], departure: datetime, dwell_minutes: Sequence[int]
) -> list[Route]:
    """Return at most three labelled routes, the fastest first.

    - ``fastest``: lowest duration; ties go to the shorter route.
    - ``shortcut``: the shortest of the rest, if at least 5 percent shorter than the fastest.
    - ``less_traffic``: the smallest delay, if smaller than the fastest route's. If that is
      the shortcut, the label is not given to a worse route instead.
    - ``alternative``: anything else.

    Args:
        routes: Routes in any order.
        departure: Start of the trip.
        dwell_minutes: Planned stay per stop, in the order of the request.
    """
    if not routes:
        return []
    by_speed = sorted(routes, key=lambda route: (route.duration_s, route.distance_m))
    fastest, others = by_speed[0], by_speed[1:]
    labelled = [(RouteLabel.FASTEST, fastest)]

    if others:
        shortest = min(others, key=lambda route: route.distance_m)
        if shortest.distance_m <= fastest.distance_m * (1 - _SHORTCUT_MIN_SAVING):
            labelled.append((RouteLabel.SHORTCUT, shortest))
        calmest = min(others, key=traffic_delay)
        is_shortcut = labelled[-1][1] is calmest
        if traffic_delay(calmest) < traffic_delay(fastest) and not is_shortcut:
            labelled.append((RouteLabel.LESS_TRAFFIC, calmest))
        chosen = {id(route) for _, route in labelled}
        labelled += [(RouteLabel.ALTERNATIVE, route) for route in others if id(route) not in chosen]

    return [
        _finish(f"r{index}", label, route, departure, dwell_minutes)
        for index, (label, route) in enumerate(labelled[:MAX_ROUTES])
    ]


def _finish(
    route_id: str,
    label: RouteLabel,
    route: ProviderRoute,
    departure: datetime,
    dwell_minutes: Sequence[int],
) -> Route:
    """Add arrival times: departure, plus all legs so far, plus the stay at earlier stops."""
    clock = departure.astimezone(COLOMBO).replace(microsecond=0)
    legs = []
    for index, leg in enumerate(route.legs):
        clock += timedelta(seconds=leg.duration_s)
        legs.append(Leg(**leg.model_dump(), eta=clock))
        if index < len(route.stop_order):
            clock += timedelta(minutes=dwell_minutes[route.stop_order[index]])
    return Route(
        id=route_id,
        label=label,
        distance_m=route.distance_m,
        duration_s=route.duration_s,
        static_duration_s=route.static_duration_s,
        traffic_delay_s=traffic_delay(route),
        polyline=route.polyline,
        traffic_segments=route.traffic_segments,
        legs=legs,
        stop_order=route.stop_order,
    )
