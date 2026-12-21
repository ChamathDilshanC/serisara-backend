"""
Module: geoapify.py

Description:
    Geoapify answers in the shape seen in the smoke test of 2026-12-21 and, for place details,
    in its documentation.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

from typing import Any

import httpx
import polyline
import respx

BASE_URL = "https://api.geoapify.com"
AUTOCOMPLETE_URL = f"{BASE_URL}/v1/geocode/autocomplete"
DETAILS_URL = f"{BASE_URL}/v2/place-details"
ROUTING_URL = f"{BASE_URL}/v1/routing"
PLACES_URL = f"{BASE_URL}/v2/places"

COLOMBO = {"lat": 6.9271, "lng": 79.8612}
KANDY = {"lat": 7.2906, "lng": 80.6337}
ELLA = {"lat": 6.8667, "lng": 81.0466}
GALLE = {"lat": 6.0535, "lng": 80.2210}

LINE = polyline.encode([(6.9, 79.9), (6.95, 80.0)])


def geoapify_route(distance=1000, duration=100, legs=1, **extra: Any) -> dict[str, Any]:
    """Build one route. Real distances and times can have decimals."""
    leg = {
        "distance": distance / legs,
        "time": duration / legs,
        "polyline5": LINE,
        "steps": [
            {
                "from_index": 0,
                "to_index": 1,
                "distance": 50,
                "time": 5.2,
                "instruction": {"text": "Turn left."},
            }
        ],
    }
    return {
        "mode": "drive",
        "units": "metric",
        "distance_units": "meters",
        "traffic": "approximated",
        "distance": distance,
        "time": duration,
        "toll": False,
        "polyline5": LINE,
        "legs": [leg] * legs,
        "geometry": [[{"lat": 6.9, "lon": 79.9}, {"lat": 6.95, "lon": 80.0}]],
        **extra,
    }


def travel_order(*indexes: int) -> list[dict[str, Any]]:
    """Build the waypoints of an optimised route, which are listed in travel order."""
    return [{"location": [80.0, 6.9], "original_index": index} for index in indexes]


def answer(*routes: dict[str, Any]) -> httpx.Response:
    """Build a routing response."""
    return httpx.Response(200, json={"properties": {}, "results": list(routes)})


def sent(route: respx.Route) -> dict[str, str]:
    """Return the query of the last request to a mocked endpoint."""
    return dict(route.calls.last.request.url.params)


def refused(status: int, message: str = "secret detail") -> httpx.Response:
    """Build an error as Geoapify sends it."""
    return httpx.Response(status, json={"statusCode": status, "error": "x", "message": message})


PLACE_ID = "51b81e85eb51425440594c378941601d1b40f00103f901"
ELLA_ROCK = {
    "name": "Ella Rock",
    "address_line1": "Ella Rock",
    "address_line2": "Ella, Badulla District, Sri Lanka",
    "formatted": "Ella Rock, Ella, Badulla District, Sri Lanka",
    "lat": 6.857,
    "lon": 81.047,
    "result_type": "amenity",
    "rank": {"importance": 0.2, "confidence": 1, "match_type": "full_match"},
    "place_id": PLACE_ID,
}
# Addresses have no name.
ELLA_ROAD = {
    "address_line1": "Ella Road",
    "address_line2": "Badulla, Sri Lanka",
    "formatted": "Ella Road, Badulla, Sri Lanka",
    "lat": 6.98,
    "lon": 81.05,
    "result_type": "street",
    "rank": {"confidence": 0.5, "match_type": "full_match"},
    "place_id": "51second0000",
}
SUGGESTIONS = {"results": [ELLA_ROCK, ELLA_ROAD], "query": {"text": "ella"}}
PLACE = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [81.047, 6.857]},
            "properties": {
                "feature_type": "details",
                "name": "Ella Rock",
                "categories": ["natural", "natural.mountain.peak"],
                "formatted": "Ella Rock, Ella, Badulla District, Sri Lanka",
                "lat": 6.857,
                "lon": 81.047,
                "place_id": PLACE_ID,
            },
        }
    ],
}


def found(name: Any, lat: float, lng: float, *categories: str, raw: Any = None) -> dict[str, Any]:
    """Build one place of the Places API. A name can be a number or missing."""
    properties = {
        "place_id": f"id-{name}",
        "country": "Sri Lanka",
        "lat": lat,
        "lon": lng,
        "formatted": f"{name}, Sri Lanka",
        "categories": ["tourism", *(categories or ("tourism.attraction",))],
        "datasource": {"sourcename": "openstreetmap", "raw": {"osm_id": 1, **(raw or {})}},
        **({} if name is None else {"name": name}),
    }
    return {"type": "Feature", "properties": properties, "geometry": {"type": "Point"}}


def places_answer(*places: dict[str, Any]) -> httpx.Response:
    """Build an answer of the Places API."""
    return httpx.Response(200, json={"type": "FeatureCollection", "features": list(places)})
