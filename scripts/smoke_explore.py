"""
Module: smoke_explore.py

Description:
    Shows what Geoapify Places returns for each category of the Explore tab around five towns,
    and which weather values MET Norway returns for Sri Lanka. Costs at most 132 of the 3,000 free
    credits a day; MET Norway is free. Run it by hand only; CI never does:
    uv run python -m scripts.smoke_explore [--places-only | --weather-only]

    The key and the contact for MET Norway are read from the environment, never from .env, and
    are removed from all output.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import io
import math
import os
import sys
import time
from collections import Counter
from typing import Any, NamedTuple

import httpx

_PLACES_URL = "https://api.geoapify.com/v2/places"
_WEATHER_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
_TIMEOUT_S = 15.0
# The free plan of Geoapify allows 5 requests per second.
_PAUSE_S = 0.3
_PER_CREDIT = 20
_SHOWN_RESULTS = 6
_EARTH_RADIUS_KM = 6371.0


class Town(NamedTuple):
    """A centre to search around."""

    name: str
    lat: float
    lng: float


TOWNS = (
    Town("Ella", 6.8667, 81.0466),
    Town("Kandy", 7.2906, 80.6337),
    Town("Galle", 6.0329, 80.2168),
    Town("Sigiriya", 7.9570, 80.7603),
    Town("Jaffna", 9.6615, 80.0255),
)
# High, low and on the coast, to compare the temperatures.
WEATHER_TOWNS = (
    Town("Nuwara Eliya", 6.9497, 80.7891),
    Town("Colombo", 6.9271, 79.8612),
    Town("Jaffna", 9.6615, 80.0255),
)

CATEGORIES = {
    "attraction": "tourism.attraction,tourism.sights.castle,tourism.sights.fort,"
    "tourism.sights.lighthouse,tourism.sights.bridge,tourism.sights.tower",
    "viewpoint": "tourism.attraction.viewpoint",
    "beach": "beach",
    "temple": "religion.place_of_worship",
    "nature": "national_park,leisure.park,natural.protected_area",
    # Geoapify has no category for hiking. Peaks are the nearest thing.
    "hike": "natural.mountain.peak",
    # Not documented as such, but this is where Geoapify puts waterfalls.
    "waterfall": "natural.water.whitewater",
    "heritage": "entertainment.museum,heritage,tourism.sights.archaeological_site,"
    "tourism.sights.ruines,tourism.sights.memorial.monument",
}
# There are thousands of them and few are marked as important, so only the nearest ones help.
_NEAREST_FIRST = frozenset({"temple"})


class RequestFailedError(Exception):
    """A request gave no usable answer. The message is safe to print."""


def credits_for(limit: int) -> int:
    """Return the higher of the two prices that Geoapify's pages give for a request."""
    return 1 if limit <= _PER_CREDIT else 1 + math.ceil(limit / _PER_CREDIT)


def distance_km(lat: float, lng: float, town: Town) -> float:
    """Return the distance between a point and a town along the surface."""
    lat1, lat2 = math.radians(lat), math.radians(town.lat)
    half_lng = math.radians(town.lng - lng) / 2
    chord = (
        math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(half_lng) ** 2
    )
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(chord))


def is_known(place: dict[str, Any]) -> bool:
    """Return whether the place has an entry in Wikipedia, Wikidata or a list of heritage."""
    raw = (place.get("datasource") or {}).get("raw") or {}
    return bool({"wikidata", "wikipedia", "heritage"} & raw.keys() or place.get("wiki_and_media"))


class Smoke:
    """Sends the requests and prints what came back, without the key and the contact."""

    def __init__(self, http: httpx.Client, key: str, contact: str) -> None:
        """Use an HTTP client, the key of Geoapify and the contact for MET Norway."""
        self._http = http
        self._key = key
        self._contact = contact
        self.failures = 0
        self.credits = 0

    def places(self) -> None:
        """Search all categories around all towns, then compare the two orders of a wide search.

        Without a bias, Geoapify returns places with a name first, spread over the whole area.
        """
        fields: Counter[str] = Counter()
        tags: Counter[str] = Counter()
        for town in TOWNS:
            self._show(f"\n=== {town.name}, 10 km")
            for category, keys in CATEGORIES.items():
                nearest = category in _NEAREST_FIRST
                for place in self._search(town, category, keys, 10_000, 40, with_bias=nearest):
                    fields.update(place.keys())
                    tags.update(((place.get("datasource") or {}).get("raw") or {}).keys())
        self._show(f"\nFields of the places: {dict(fields.most_common(45))}")
        self._show(f"OpenStreetMap tags: {dict(tags.most_common(60))}")
        for bias in (True, False):
            self._show(f"\n=== Ella, 50 km, attractions, bias: {bias}")
            keys = CATEGORIES["attraction"]
            self._search(TOWNS[0], "attraction", keys, 50_000, 100, with_bias=bias)
        self._show(f"\nCredits, at most: {self.credits}")

    def weather(self) -> None:
        """Show one value of each kind, the length of the forecast, and all symbols."""
        # MET Norway refuses requests that do not say who asks, and how to reach them.
        headers = {"User-Agent": f"Serisara/1.0 {self._contact}"}
        for town in WEATHER_TOWNS:
            self._show(f"\n=== Weather in {town.name}")
            answer = self._get(_WEATHER_URL, {"lat": str(town.lat), "lon": str(town.lng)}, headers)
            if answer is None:
                continue
            steps = answer["properties"]["timeseries"]
            hourly = [step for step in steps if "next_1_hours" in step["data"]]
            self._show(f"Units: {answer['properties']['meta']['units']}")
            self._show(f"Steps: {len(steps)}, hourly: {len(hourly)}")
            self._show(
                f"From {steps[0]['time']}, hourly to {hourly[-1]['time'] if hourly else '-'}"
            )
            self._show(f"Until {steps[-1]['time']}")
            self._show(f"First: {steps[0]}")
            self._show(f"Later: {steps[len(steps) * 3 // 4]}")
            present: Counter[str] = Counter()
            symbols: Counter[str] = Counter()
            for step in steps:
                for period, data in step["data"].items():
                    present.update(f"{period}.{name}" for name in data.get("details", {}))
                    if symbol := (data.get("summary") or {}).get("symbol_code"):
                        symbols[symbol] += 1
            self._show(f"Values: {dict(present)}")
            self._show(f"Symbols: {dict(symbols)}")

    def _search(
        self,
        town: Town,
        category: str,
        keys: str,
        radius_m: int,
        limit: int,
        *,
        with_bias: bool = False,
    ) -> list[dict[str, Any]]:
        params = {
            "categories": keys,
            "filter": f"circle:{town.lng},{town.lat},{radius_m}",
            "limit": str(limit),
            "lang": "en",
        }
        if with_bias:
            params["bias"] = f"proximity:{town.lng},{town.lat}"
        answer = self._get(_PLACES_URL, {**params, "apiKey": self._key}, {})
        self.credits += credits_for(limit)
        if answer is None:
            return []
        places: list[dict[str, Any]] = [item["properties"] for item in answer.get("features", [])]
        named = [place for place in places if place.get("name")]
        known = [place for place in named if is_known(place)]
        distances = [distance_km(place["lat"], place["lon"], town) for place in places]
        self._show(
            f"\n[{category}] {len(places)} places, {len(named)} with a name, {len(known)} known, "
            f"farthest {max(distances, default=0):.1f} km"
        )
        for place in (known + [place for place in named if place not in known])[:_SHOWN_RESULTS]:
            far = distance_km(place["lat"], place["lon"], town)
            mark = "*" if is_known(place) else " "
            english = (place.get("name_international") or {}).get("en")
            # A name can be a number, for example that of a protected area.
            self._show(
                f"  {mark} {place['name']} | English: {english} | {far:.1f} km | "
                f"{place.get('categories')}"
            )
        return places

    def _get(
        self, url: str, params: dict[str, str], headers: dict[str, str]
    ) -> dict[str, Any] | None:
        time.sleep(_PAUSE_S)
        try:
            response = self._http.get(url, params=params, headers=headers)
            if not response.is_success:
                raise RequestFailedError(f"HTTP {response.status_code}")
            answer = response.json()
            if not isinstance(answer, dict):
                raise RequestFailedError("the answer is not a JSON object")
        except (httpx.HTTPError, ValueError, RequestFailedError) as error:
            self.failures += 1
            # An error of the HTTP client can quote the address, which contains the key.
            reason = error if isinstance(error, RequestFailedError) else type(error).__name__
            self._show(f"FAILED: {reason}")
            return None
        return answer

    def _show(self, text: str) -> None:
        for secret in filter(None, (self._key, self._contact)):
            text = text.replace(secret, "[removed]")
        print(text)


def main() -> None:
    """Run the wanted parts and end with an error if a request failed."""
    # A Windows console may otherwise fail on Sinhala and Tamil letters.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    options = set(sys.argv[1:])
    key = os.environ.get("GEOAPIFY_API_KEY", "").strip()
    contact = os.environ.get("MET_NORWAY_CONTACT", "").strip()
    with_places = "--weather-only" not in options
    with_weather = "--places-only" not in options
    if with_places and not key:
        sys.exit("Skipped: set GEOAPIFY_API_KEY in this shell, or use --weather-only.")
    if with_weather and not contact:
        sys.exit("Skipped: set MET_NORWAY_CONTACT in this shell, or use --places-only.")
    with httpx.Client(timeout=_TIMEOUT_S) as http:
        smoke = Smoke(http, key, contact)
        if with_places:
            smoke.places()
        if with_weather:
            smoke.weather()
    if smoke.failures:
        sys.exit(f"\n{smoke.failures} requests failed.")
    print("\nAll requests were answered. Please judge the results yourself.")


if __name__ == "__main__":
    main()
