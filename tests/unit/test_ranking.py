"""
Module: test_ranking.py

Description:
    Labels, delays and arrival times.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from datetime import UTC, datetime

from app.services.routing.base import ProviderLeg, ProviderRoute
from app.services.routing.ranking import rank_routes, traffic_delay

DEPARTURE = datetime(2026, 12, 17, 2, 30, tzinfo=UTC)


def route(distance, duration, static=None, legs=None, order=()):
    static = duration if static is None else static
    legs = legs or [duration]
    return ProviderRoute(
        distance_m=distance,
        duration_s=duration,
        static_duration_s=static,
        polyline="p",
        traffic_segments=[],
        legs=[ProviderLeg(distance_m=1, duration_s=leg, static_duration_s=leg) for leg in legs],
        stop_order=list(order),
    )


def labels(*routes):
    ranked = rank_routes(routes, DEPARTURE, [])
    return [(item.label.value, item.distance_m) for item in ranked]


def test_no_route():
    assert rank_routes([], DEPARTURE, []) == []


def test_single_route_is_fastest_even_in_heavy_traffic():
    assert labels(route(10, 500, 100)) == [("fastest", 10)]


def test_three_routes_get_three_labels():
    assert labels(
        route(120_000, 12_000, 9_500),
        route(130_000, 10_000, 9_000),
        route(140_000, 11_000, 10_900),
    ) == [("fastest", 130_000), ("shortcut", 120_000), ("less_traffic", 140_000)]


def test_equal_durations_prefer_the_shorter_route():
    assert labels(route(110, 100), route(100, 100))[0] == ("fastest", 100)


def test_shortcut_needs_five_percent():
    assert labels(route(1000, 100), route(951, 200))[1] == ("alternative", 951)
    assert labels(route(1000, 100), route(950, 200))[1] == ("shortcut", 950)


def test_zero_traffic_gives_no_less_traffic_label():
    assert labels(route(100, 100), route(120, 200)) == [("fastest", 100), ("alternative", 120)]


def test_equal_delay_is_not_less_traffic():
    assert labels(route(100, 110, 100), route(120, 210, 200))[1][0] == "alternative"


def test_calmest_route_that_is_the_shortcut_keeps_one_label():
    ranked = labels(route(1000, 100, 50), route(900, 200, 200), route(1100, 300, 290))
    assert ranked == [("fastest", 1000), ("shortcut", 900), ("alternative", 1100)]


def test_at_most_three_routes():
    ranked = rank_routes([route(100 + i, 100 + i) for i in range(5)], DEPARTURE, [])
    assert [item.id for item in ranked] == ["r0", "r1", "r2"]


def test_delay_is_never_negative():
    assert traffic_delay(route(1, 90, 100)) == 0


def test_arrival_times_include_stays_and_use_colombo_time():
    ranked = rank_routes([route(1, 3600, legs=[600, 1200, 1800], order=[0, 1])], DEPARTURE, [30, 5])
    assert [leg.eta.isoformat() for leg in ranked[0].legs] == [
        "2026-12-17T08:10:00+05:30",
        "2026-12-17T09:00:00+05:30",
        "2026-12-17T09:35:00+05:30",
    ]


def test_stays_follow_the_optimised_order():
    ranked = rank_routes([route(1, 60, legs=[0, 0, 60], order=[1, 0])], DEPARTURE, [0, 45])
    assert [leg.eta.strftime("%H:%M") for leg in ranked[0].legs] == ["08:00", "08:45", "08:46"]
