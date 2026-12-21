"""
Module: smoke_geoapify.py

Description:
    Sends 32 real searches, two requests for place details and six real routes to Geoapify, to
    judge its results for Sri Lanka, to compare the confidence of right and wrong ones, to see
    how it returns an optimised stop order, and which options each vehicle accepts. Costs about
    53 of the 3,000 free credits a day, 34 without the routes, or 3 for the details alone. Run it
    by hand only; CI never does:
    uv run python -m scripts.smoke_geoapify [--searches-only | --details-only]

    The key is read from the environment, never from .env, and is removed from all output.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import io
import json
import math
import os
import re
import sys
import time
from collections import Counter
from collections.abc import Iterator
from typing import Any, NamedTuple

import httpx
import polyline

_AUTOCOMPLETE_URL = "https://api.geoapify.com/v1/geocode/autocomplete"
_DETAILS_URL = "https://api.geoapify.com/v2/place-details"
_ROUTING_URL = "https://api.geoapify.com/v1/routing"
_TIMEOUT_S = 15.0
# The free plan allows 5 requests per second.
_PAUSE_S = 0.3
_SHOWN_RESULTS = 3
_MAX_SHOWN_CHARS = 1_500
_EARTH_RADIUS_KM = 6371.0
# A result this near is probably the right one. Towns have a centre of their own in every source.
_NEAR_KM = 5.0
_ORDER_KEY = re.compile(r"waypoint|order|index|optimi[sz]", re.IGNORECASE)
# Long lists that say nothing about the order of the stops.
_SKIPPED_KEYS = frozenset({"geometry", "steps", "polyline5"})


class Search(NamedTuple):
    """One text to search for, and what should be found where, roughly."""

    kind: str
    text: str
    language: str
    meaning: str
    lat: float
    lng: float


class Rated(NamedTuple):
    """A result with its confidence and its distance from what was meant."""

    search: Search
    name: str
    confidence: float | None
    match_type: str | None
    distance_km: float


class Stop(NamedTuple):
    """A named point of a route."""

    name: str
    lat: float
    lng: float


SEARCHES = (
    Search("landmark", "Sigiriya", "en", "Rock fortress near Dambulla", 7.957, 80.76),
    Search("landmark", "Temple of the Tooth", "en", "Temple in Kandy", 7.2936, 80.6413),
    Search("landmark", "Nine Arch Bridge", "en", "Railway bridge near Ella", 6.8768, 81.0608),
    Search("small town", "Ella", "en", "Town in the hill country", 6.8667, 81.0466),
    Search("small town", "Haputale", "en", "Town in the hill country", 6.7656, 80.951),
    Search("small town", "Kalpitiya", "en", "Town on the west coast", 8.2333, 79.7667),
    Search("shop", "Keells Super Kandy", "en", "Supermarket in Kandy", 7.2906, 80.6337),
    Search(
        "shop",
        "Cargills Food City Nuwara Eliya",
        "en",
        "Supermarket in Nuwara Eliya",
        6.9497,
        80.7891,
    ),
    Search("address", "Galle Road, Colombo 03", "en", "Main road in Kollupitiya", 6.905, 79.852),
    Search(
        "address", "Dalada Veediya, Kandy", "en", "Street in the centre of Kandy", 7.293, 80.638
    ),
    Search("partial", "Sigi", "en", "Sigiriya", 7.957, 80.76),
    Search("partial", "Nuwara El", "en", "Nuwara Eliya", 6.9497, 80.7891),
    Search("partial", "Anuradh", "en", "Anuradhapura", 8.3114, 80.4037),
    Search("landmark", "සීගිරිය", "si", "Sigiriya", 7.957, 80.76),
    Search("landmark", "දළදා මාළිගාව", "si", "Temple of the Tooth", 7.2936, 80.6413),
    Search("town", "මහනුවර", "si", "Kandy", 7.2906, 80.6337),
    Search("partial", "නුවර එ", "si", "Nuwara Eliya", 6.9497, 80.7891),
    Search("town", "யாழ்ப்பாணம்", "ta", "Jaffna", 9.6615, 80.0255),
    Search(
        "landmark",
        "நல்லூர் கந்தசுவாமி கோவில்",
        "ta",
        "Nallur Kandaswamy temple in Jaffna",
        9.6745,
        80.0297,
    ),
    Search("partial", "மட்டக்", "ta", "Mattakkalappu, which is Batticaloa", 7.731, 81.6747),
    Search("town", "නුවරඑළිය", "si", "Nuwara Eliya", 6.9497, 80.7891),
    Search("town", "ඇල්ල", "si", "Ella", 6.8667, 81.0466),
    Search("town", "ගාල්ල", "si", "Galle", 6.0329, 80.2168),
    Search("town", "මාතර", "si", "Matara", 5.9549, 80.555),
    Search("town", "අනුරාධපුරය", "si", "Anuradhapura", 8.3114, 80.4037),
    Search("town", "පොළොන්නරුව", "si", "Polonnaruwa", 7.9403, 81.0188),
    Search("town", "ත්‍රිකුණාමලය", "si", "Trincomalee", 8.5874, 81.2152),
    Search("town", "යාපනය", "si", "Jaffna", 9.6615, 80.0255),
    Search("town", "கண்டி", "ta", "Kandy", 7.2906, 80.6337),
    Search("town", "கொழும்பு", "ta", "Colombo", 6.9271, 79.8612),
    Search("town", "திருகோணமலை", "ta", "Trincomalee", 8.5874, 81.2152),
    Search("town", "சிகிரியா", "ta", "Sigiriya", 7.957, 80.76),
)

COLOMBO_FORT = Stop("Colombo Fort", 6.9344, 79.8500)
KANDY = Stop("Kandy", 7.2906, 80.6337)
# Start and destination stay. The three stops in between are sent in a bad order on purpose:
# the sensible one is Pinnawala, Kandy, Nuwara Eliya.
BEST_ORDER_STOPS = (
    COLOMBO_FORT,
    Stop("Nuwara Eliya", 6.9497, 80.7891),
    Stop("Pinnawala", 7.3009, 80.3882),
    KANDY,
    Stop("Ella", 6.8667, 81.0466),
)


# About 1.5 km apart, so that walking makes sense.
TEMPLE = Stop("Temple of the Tooth", 7.2936, 80.6413)
KANDY_STATION = Stop("Kandy railway station", 7.2896, 80.6323)
# In the ocean south of Sri Lanka, to see how an impossible route is refused.
OCEAN = Stop("Ocean", 5.0, 80.5)


class Trial(NamedTuple):
    """A route to request."""

    title: str
    stops: tuple[Stop, ...]
    mode: str = "drive"
    options: dict[str, str] = {}  # noqa: RUF012  # never changed


ROUTES = (
    Trial("Colombo Fort -> Kandy, drive", (COLOMBO_FORT, KANDY)),
    Trial("5 stops with best order, drive", BEST_ORDER_STOPS, options={"optimize_stops": "true"}),
    Trial("Kandy, motorcycle", (TEMPLE, KANDY_STATION), "motorcycle"),
    Trial("Kandy, bicycle", (TEMPLE, KANDY_STATION), "bicycle"),
    Trial("Kandy, walk", (TEMPLE, KANDY_STATION), "walk"),
)
# Expected to be refused, so it does not count as a failure.
IMPOSSIBLE = Trial("Colombo Fort -> the ocean, drive. Should be refused", (COLOMBO_FORT, OCEAN))


class RequestFailedError(Exception):
    """A request gave no usable answer. The message is safe to print."""


class KeyRefusedError(RequestFailedError):
    """Geoapify does not accept the key, so further requests are pointless."""


class Smoke:
    """Sends the requests and prints what came back, without the key."""

    def __init__(self, http: httpx.Client, key: str) -> None:
        """Use an HTTP client and the key to test."""
        self._http = http
        self._key = key

    def run(self, *, with_searches: bool, with_routes: bool) -> int:
        """Request details, and searches and routes if wanted. Return the number of failures.

        Raises:
            KeyRefusedError: If Geoapify does not accept the key.
        """
        failures = self._details()
        if with_searches:
            failures += self._searches()
        if not with_routes:
            return failures
        for trial in ROUTES:
            self._show(f"\n=== ROUTE: {trial.title}")
            try:
                self._route(trial)
            except KeyRefusedError:
                raise
            except RequestFailedError as error:
                failures += 1
                self._show(f"FAILED: {error}")
        self._show(f"\n=== ROUTE: {IMPOSSIBLE.title}")
        try:
            self._route(IMPOSSIBLE)
        except KeyRefusedError:
            raise
        except RequestFailedError as error:
            self._show(f"Refused as expected: {error}")
        return failures

    def _details(self) -> int:
        """Look up the first result of the first search, and a place that does not exist."""
        self._show("=== PLACE DETAILS")
        try:
            results = self._search(SEARCHES[0])
            if not results:
                raise RequestFailedError(f"no results for {SEARCHES[0].text}")
            answer = self._get(_DETAILS_URL, {"id": str(results[0]["place_id"]), "lang": "en"})
            features = answer.get("features")
            if not isinstance(features, list) or not features:
                raise RequestFailedError(f"no features, only the fields {sorted(answer)}")
            properties = features[0].get("properties") or {}
            self._show(f"Features returned: {len(features)}. Fields: {sorted(properties)}")
            for name in ("name", "address_line1", "formatted", "lat", "lon", "categories"):
                self._show(f"   {name}: {_short(properties.get(name))}")
        except KeyRefusedError:
            raise
        except RequestFailedError as error:
            self._show(f"FAILED: {error}")
            return 1
        try:
            unknown = self._get(_DETAILS_URL, {"id": "51" + "0" * 60, "lang": "en"})
            self._show(f"Unknown ID, answered: {_short(unknown)}\n")
        except KeyRefusedError:
            raise
        except RequestFailedError as error:
            self._show(f"Unknown ID, refused: {error}\n")
        return 0

    def _searches(self) -> int:
        failures = 0
        without_results = []
        sources: Counter[str] = Counter()
        longest_id = 0
        rated: list[Rated] = []
        self._show(f"=== {len(SEARCHES)} SEARCHES, the first {_SHOWN_RESULTS} results of each")
        for number, search in enumerate(SEARCHES, 1):
            self._show(
                f"\n{number}. [{search.language}, {search.kind}] {search.text}"
                f"   (expected: {search.meaning})"
            )
            try:
                results = self._search(search)
            except KeyRefusedError:
                raise
            except RequestFailedError as error:
                failures += 1
                self._show(f"   FAILED: {error}")
                continue
            if not results:
                without_results.append(search.text)
                self._show("   No results")
            rated += [_rate(search, result) for result in results]
            for rank, result in enumerate(results[:_SHOWN_RESULTS], 1):
                name = result.get("name") or f"(no name) {result.get('address_line1')}"
                self._show(
                    f"   {rank}. {name} | {result.get('result_type')} | "
                    f"{result.get('lat')}, {result.get('lon')} | {result.get('formatted')} | "
                    f"rank {_short(result.get('rank'))}"
                )
                sources[str((result.get("datasource") or {}).get("sourcename"))] += 1
                longest_id = max(longest_id, len(str(result.get("place_id", ""))))
        self._show("\n--- Summary of the searches")
        self._show(f"Without results: {', '.join(without_results) or 'none'}")
        self._show(f"Data sources of the shown results: {dict(sources)}")
        self._show(f"Longest place_id: {longest_id} characters")
        self._show_confidence(rated)
        return failures

    def _show_confidence(self, rated: list[Rated]) -> None:
        """Print all results side by side, to see whether confidence separates right and wrong."""
        for language in ("en", "si", "ta"):
            for is_near in (True, False):
                group = [
                    result
                    for result in rated
                    if result.search.language == language
                    and (result.distance_km <= _NEAR_KM) is is_near
                ]
                self._show(
                    f"\n--- Confidence, {language}, {'within' if is_near else 'farther than'} "
                    f"{_NEAR_KM:.0f} km of the expected place: {len(group)} results"
                )
                for result in sorted(group, key=lambda item: item.confidence or 0, reverse=True):
                    self._show(
                        f"   {result.confidence} | {result.match_type} | {result.search.text} -> "
                        f"{result.name} | {result.distance_km:.0f} km"
                    )

    def _search(self, search: Search) -> list[dict[str, Any]]:
        answer = self._get(
            _AUTOCOMPLETE_URL,
            {
                "text": search.text,
                "lang": search.language,
                "filter": "countrycode:lk",
                "limit": "5",
                "format": "json",
            },
        )
        results = answer.get("results")
        if not isinstance(results, list):
            raise RequestFailedError(f"no list of results, only the fields {sorted(answer)}")
        return results

    def _route(self, trial: Trial) -> None:
        stops = trial.stops
        params = {
            "waypoints": "|".join(f"{stop.lat},{stop.lng}" for stop in stops),
            "mode": trial.mode,
            "traffic": "approximated",
            "details": "polyline5",
            "format": "json",
            **trial.options,
        }
        answer = self._get(_ROUTING_URL, params)
        routes = answer.get("results")
        if not isinstance(routes, list) or not routes:
            raise RequestFailedError(f"no route, only the fields {sorted(answer)}")
        route = routes[0]
        legs = route.get("legs") or []
        self._show(f"Sent: {' -> '.join(stop.name for stop in stops)}")
        self._show(
            f"Routes returned: {len(routes)}. Distance: {_km(route.get('distance'))}, "
            f"time: {_minutes(route.get('time'))}, legs: {len(legs)}, "
            f"polyline5: {'yes' if route.get('polyline5') else 'no'}"
        )
        for number, leg in enumerate(legs, 1):
            self._show(
                f"   Leg {number}: {_km(leg.get('distance'))}, {_minutes(leg.get('time'))}, "
                f"ends near {_nearest(_leg_end(leg), stops)}"
            )
        if legs:
            steps = legs[0].get("steps") or []
            self._show(f"   First step: {_short(steps[0]) if steps else 'none'}")
        if "optimize_stops" in trial.options:
            self._explain_order(answer, route, legs)
            self._compare_orders(route, legs, stops)

    def _explain_order(
        self, answer: dict[str, Any], route: dict[str, Any], legs: list[dict[str, Any]]
    ) -> None:
        """Print every place in the answer that could hold the order of the stops."""
        self._show("\n--- How the order is returned")
        self._show(f"Fields of the answer: {sorted(answer)}")
        self._show(f"Fields of the route: {sorted(route)}")
        self._show(f"Fields of a leg: {sorted(legs[0]) if legs else 'no legs'}")
        self._show(f"answer.properties: {_short(answer.get('properties'))}")
        self._show("Fields whose name mentions a waypoint, order, index or optimisation:")
        found = list(_order_fields(answer))
        for path, value in found:
            self._show(f"   {path} = {_short(value)}")
        if not found:
            self._show("   none, so the order can only be read from where the legs end")

    def _compare_orders(
        self, route: dict[str, Any], legs: list[dict[str, Any]], stops: tuple[Stop, ...]
    ) -> None:
        """Check that original_index lists the stops in travel order, and not the reverse."""
        listed = [item.get("original_index") for item in route.get("waypoints") or []]
        ends = [_leg_end(leg) for leg in legs]
        driven = [0] + [
            min(range(len(stops)), key=lambda index: _distance_km(end, stops[index]))
            for end in ends
            if end
        ]
        self._show(f"Order from original_index: {listed}")
        self._show(f"Order from where the legs end: {driven}")
        self._show("The two are the same" if listed == driven else "THE TWO DIFFER")

    def _get(self, url: str, params: dict[str, str]) -> dict[str, Any]:
        time.sleep(_PAUSE_S)
        try:
            response = self._http.get(url, params={**params, "apiKey": self._key})
        except httpx.HTTPError as error:
            # Only the type: the message can quote the address, which contains the key.
            raise RequestFailedError(type(error).__name__) from None
        if response.status_code in (401, 403):
            raise KeyRefusedError(f"HTTP {response.status_code}")
        try:
            answer = response.json()
        except ValueError:
            answer = None
        if not response.is_success:
            message = answer.get("message") if isinstance(answer, dict) else None
            raise RequestFailedError(f"HTTP {response.status_code}, {message}")
        if not isinstance(answer, dict):
            raise RequestFailedError("the answer is not a JSON object")
        return answer

    def _show(self, text: str) -> None:
        # Geoapify repeats request parameters in its answers.
        print(text.replace(self._key, "[key removed]"))


def _rate(search: Search, result: dict[str, Any]) -> Rated:
    rank = result.get("rank") or {}
    return Rated(
        search,
        str(result.get("name") or result.get("address_line1")),
        rank.get("confidence"),
        rank.get("match_type"),
        _distance_km(
            (float(result.get("lat") or 0), float(result.get("lon") or 0)),
            Stop(search.meaning, search.lat, search.lng),
        ),
    )


def _order_fields(value: object, path: str = "answer") -> Iterator[tuple[str, object]]:
    """Yield the path and value of each field that may describe the order of the stops."""
    if isinstance(value, dict):
        for name, item in value.items():
            if name in _SKIPPED_KEYS:
                continue
            if _ORDER_KEY.search(name):
                yield f"{path}.{name}", item
            else:
                yield from _order_fields(item, f"{path}.{name}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _order_fields(item, f"{path}[{index}]")


def _leg_end(leg: dict[str, Any]) -> tuple[float, float] | None:
    """Return the last point of a leg, or None without a line."""
    line = leg.get("polyline5")
    points = polyline.decode(line) if line else []
    return points[-1] if points else None


def _nearest(point: tuple[float, float] | None, stops: tuple[Stop, ...]) -> str:
    if point is None:
        return "an unknown point, because the leg has no polyline5"
    distances = [(_distance_km(point, stop), index) for index, stop in enumerate(stops)]
    distance, index = min(distances)
    return f"{stops[index].name} (sent as number {index}, {distance:.1f} km away)"


def _distance_km(point: tuple[float, float], stop: Stop) -> float:
    lat1, lat2 = math.radians(point[0]), math.radians(stop.lat)
    half_lng = math.radians(stop.lng - point[1]) / 2
    chord = (
        math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(half_lng) ** 2
    )
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(chord))


def _km(metres: float | None) -> str:
    return "unknown" if metres is None else f"{metres / 1000:.1f} km"


def _minutes(seconds: float | None) -> str:
    return "unknown" if seconds is None else f"{seconds / 60:.0f} min"


def _short(value: object) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= _MAX_SHOWN_CHARS else f"{text[:_MAX_SHOWN_CHARS]}... (shortened)"


def main() -> None:
    """Read the key, run all requests and end with an error if one of them failed."""
    # A Windows console may otherwise fail on Sinhala and Tamil letters.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    key = os.environ.get("GEOAPIFY_API_KEY", "").strip()
    if not key:
        sys.exit("Skipped: set GEOAPIFY_API_KEY in this shell to send real requests.")
    try:
        with httpx.Client(timeout=_TIMEOUT_S) as http:
            failures = Smoke(http, key).run(
                with_searches="--details-only" not in sys.argv[1:],
                with_routes=not {"--searches-only", "--details-only"} & set(sys.argv[1:]),
            )
    except KeyRefusedError as error:
        sys.exit(f"Stopped: Geoapify refused the key ({error}). Check GEOAPIFY_API_KEY.")
    if failures:
        sys.exit(f"\n{failures} requests failed.")
    print("\nAll requests were answered. Please judge the results yourself.")


if __name__ == "__main__":
    main()
