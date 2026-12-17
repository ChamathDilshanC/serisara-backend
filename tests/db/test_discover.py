"""
Module: test_discover.py

Description:
    Discovery and review endpoints against the real tables.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

import polyline
import pytest

from app.services.discover import DiscoverService
from tests.tokens import SignedIn

NEAR = {"lat": 6.9, "lng": 80.5}
LINE = polyline.encode([(6.9, 80.4), (6.9, 80.5), (6.9, 80.6)])


async def test_nearby_works_without_sign_in(api, sandbox):
    place = await sandbox.add_place("Falls", category="waterfall")
    await sandbox.add_place("Draft", status="draft")
    await sandbox.add_place("Far", lat=6.1)
    await sandbox.connection.execute(
        "insert into public.place_photos (place_id, storage_path) values ($1, 'falls/a b.jpg')",
        place,
    )
    response = await api.get("/v1/discover/nearby", params=NEAR)
    assert response.status_code == 200
    assert response.json()["places"] == [
        {
            "id": str(place),
            "name": "Falls",
            "description": None,
            "category": "waterfall",
            "lat": 6.9,
            "lng": 80.5,
            "district": None,
            "google_place_id": None,
            "is_hidden_gem": True,
            "photo_url": "https://project.supabase.test/storage/v1/object/public/place-photos/"
            "falls/a%20b.jpg",
            "distance_m": 0,
        }
    ]


async def test_nearby_filters_by_category_and_radius(api, sandbox):
    await sandbox.add_place("Beach")
    await sandbox.add_place("Temple", lat=6.95, category="temple")

    async def names(**params):
        response = await api.get("/v1/discover/nearby", params=NEAR | params)
        return [place["name"] for place in response.json()["places"]]

    assert await names() == ["Beach", "Temple"]
    assert await names(category="temple") == ["Temple"]
    assert await names(category="unknown") == []
    assert await names(radius_m=1000) == ["Beach"]


async def test_nearby_is_cached_for_neighbouring_points(api, sandbox):
    await sandbox.add_place("First")
    first = await api.get("/v1/discover/nearby", params=NEAR)
    await sandbox.add_place("Second")
    again = await api.get("/v1/discover/nearby", params={"lat": 6.90001, "lng": 80.5})
    assert again.json() == first.json()


async def test_along_route_is_in_travel_order(api, sandbox):
    await sandbox.add_place("End", lng=80.59)
    await sandbox.add_place("Start", lng=80.41)
    await sandbox.add_place("Known", gem=False)
    await sandbox.add_place("Off", lat=6.95)
    response = await api.get("/v1/discover/along-route", params={"polyline": LINE})
    places = response.json()["places"]
    assert [place["name"] for place in places] == ["Start", "End"]
    assert 0 < places[0]["route_fraction"] < places[1]["route_fraction"] < 1
    wide = await api.get("/v1/discover/along-route", params={"polyline": LINE, "buffer_m": 10_000})
    assert "Off" in [place["name"] for place in wide.json()["places"]]


@pytest.mark.parametrize("line", ["_p~iF~ps|U", "_p~iF~ps|U_", "not a line!", "ÿÿÿÿÿÿ", "~" * 50])
async def test_invalid_line(api, line):
    response = await api.get("/v1/discover/along-route", params={"polyline": line})
    assert (response.status_code, response.json()["type"]) == (422, "invalid_polyline")


async def test_review_lifecycle(api, sandbox, owner, signer):
    place = await sandbox.add_place()
    url = f"/v1/places/{place}/reviews"
    created = await api.post(url, json={"rating": 5, "body": " Great "}, headers=owner.headers)
    assert created.status_code == 201
    assert (created.json()["rating"], created.json()["body"]) == (5, "Great")
    again = await api.post(url, json={"rating": 1}, headers=owner.headers)
    assert (again.status_code, again.json()["type"]) == (409, "already_reviewed")

    draft = await sandbox.add_place("Draft", status="draft")
    for hidden in (draft, uuid.uuid4()):
        response = await api.post(
            f"/v1/places/{hidden}/reviews", json={"rating": 5}, headers=owner.headers
        )
        assert (response.status_code, response.json()["type"]) == (404, "place_not_found")

    deleted = SignedIn(signer)
    assert (await api.post(url, json={"rating": 5}, headers=deleted.headers)).status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"rating": 0},
        {"rating": 6},
        {"rating": 5, "body": "  "},
        {"rating": 5, "body": "x" * 2001},
        {"rating": 5, "body": "a\x00b"},
        {"rating": 5, "user_id": str(uuid.uuid4())},
    ],
)
async def test_invalid_review(api, sandbox, owner, body):
    place = await sandbox.add_place()
    response = await api.post(f"/v1/places/{place}/reviews", json=body, headers=owner.headers)
    assert response.status_code == 422


def test_photo_base_has_no_double_slash(settings):
    service = DiscoverService(None, None, settings)
    assert "//storage" not in service._photo_base
