"""
Module: google.py

Description:
    Google responses in the documented shape.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import json
from typing import Any

import httpx
import polyline
import respx

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
MATRIX_URL = "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"

COLOMBO = {"lat": 6.9271, "lng": 79.8612}
KANDY = {"lat": 7.2906, "lng": 80.6337}
ELLA = {"lat": 6.8667, "lng": 81.0466}
GALLE = {"lat": 6.0535, "lng": 80.2210}


def google_route(distance=1000, duration=100, static=90, legs=1, **extra: Any) -> dict[str, Any]:
    """Build one route. Durations are strings with a unit, as Google sends them."""
    return {
        "distanceMeters": distance,
        "duration": f"{duration}s",
        "staticDuration": f"{static}s",
        "polyline": {"encodedPolyline": polyline.encode([(6.9, 79.9), (6.95, 80.0)])},
        "legs": [
            {
                "distanceMeters": distance // legs,
                "duration": f"{duration // legs}s",
                "staticDuration": f"{static // legs}s",
            }
            for _ in range(legs)
        ],
        **extra,
    }


def answer(*routes: dict[str, Any]) -> httpx.Response:
    """Build a computeRoutes response. Google sends an empty object if there is no route."""
    return httpx.Response(200, json={"routes": list(routes)} if routes else {})


def sent(route: respx.Route) -> dict[str, Any]:
    """Return the body of the last request to a mocked endpoint."""
    body: dict[str, Any] = json.loads(route.calls.last.request.content)
    return body


AUTOCOMPLETE_URL = "https://places.googleapis.com/v1/places:autocomplete"
PLACE_ID = "ChIJA3B6D9FT4joRjYPTMk0uCzI"
PLACE_URL = f"https://places.googleapis.com/v1/places/{PLACE_ID}"

SUGGESTIONS = {
    "suggestions": [
        {
            "placePrediction": {
                "placeId": PLACE_ID,
                "structuredFormat": {
                    "mainText": {"text": "Ella Rock"},
                    "secondaryText": {"text": "Ella, Sri Lanka"},
                },
                "types": ["tourist_attraction"],
            }
        },
        {
            "placePrediction": {
                "placeId": "ChIJsecond0000",
                "structuredFormat": {"mainText": {"text": "Ella"}},
            }
        },
        {"queryPrediction": {"text": {"text": "ella hotels"}}},
    ]
}
PLACE = {
    "id": PLACE_ID,
    "displayName": {"text": "Ella Rock", "languageCode": "en"},
    "formattedAddress": "Ella, Sri Lanka",
    "location": {"latitude": 6.857, "longitude": 81.047},
    "types": ["tourist_attraction"],
    "googleMapsUri": "https://maps.google.com/?cid=1",
}


def rejected(status: int, reason: str, message: str = "secret detail") -> httpx.Response:
    """Build an error in Google's documented format."""
    details = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason}]
    error = {"code": status, "message": message, "status": "INVALID_ARGUMENT", "details": details}
    return httpx.Response(status, json={"error": error})
