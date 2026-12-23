"""
Module: test_offline.py

Description:
    Guide packs from the real tables, with a mocked storage service.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-23
"""

import json

import httpx
import pytest
import respx

SIGN_URL = "https://project.supabase.test/storage/v1/object/sign/place-photos"


@pytest.fixture
async def region(sandbox):
    return await sandbox.add_region()


@pytest.fixture
def storage():
    def sign(request):
        paths = json.loads(request.content)["paths"]
        return httpx.Response(
            200,
            json=[
                {"path": p, "signedURL": None, "error": "not found"}
                if "missing" in p
                else {"path": p, "signedURL": f"/object/sign/place-photos/{p}?token=t"}
                for p in paths
            ],
        )

    with respx.mock(assert_all_called=False) as mock:
        yield mock.post(SIGN_URL).mock(side_effect=sign)


async def test_only_published_regions_are_listed(api, sandbox, region, owner):
    await sandbox.add_region("Draft", status="draft")
    response = await api.get("/v1/offline/regions", headers=owner.headers)
    assert response.headers["Cache-Control"] == "private, max-age=300"
    regions = response.json()["regions"]
    assert [(item["id"], item["version"]) for item in regions] == [(str(region), 3)]
    assert regions[0]["bbox"] == [80.4, 6.8, 80.6, 7.0]


async def test_bundle(api, sandbox, region, owner, storage):
    place = await sandbox.add_place("Inside")
    await sandbox.add_place("Draft", status="draft")
    await sandbox.add_place("Outside", lat=7.5)
    for number, name in enumerate(("a.jpg", "missing.jpg", "c.jpg", "d.jpg")):
        await sandbox.connection.execute(
            "insert into public.place_photos (place_id, storage_path, credit, created_at) "
            "values ($1, $2, 'Photographer', now() + make_interval(secs => $3))",
            place,
            name,
            number,
        )
    for upvotes in range(6):
        await sandbox.connection.execute(
            "insert into public.place_tips (place_id, user_id, body, upvotes) "
            "values ($1, $2, 'Tip', $3)",
            place,
            owner.user_id,
            upvotes,
        )
    response = await api.get(f"/v1/offline/regions/{region}/bundle", headers=owner.headers)
    assert response.status_code == 200
    assert response.headers["ETag"] == f'W/"{region}-v3"'
    assert response.headers["Cache-Control"] == "private, max-age=3600"
    body = response.json()
    assert body["region"]["id"] == str(region)
    assert [item["name"] for item in body["places"]] == ["Inside"]
    base = "https://project.supabase.test/storage/v1/object/sign/place-photos"
    # Only our own content: nothing else may end up in a file on a phone.
    assert set(body["places"][0]) == {
        "id",
        "name",
        "description",
        "category",
        "lat",
        "lng",
        "district",
        "google_place_id",
        "is_hidden_gem",
        "visit_minutes",
        "rating",
        "reviews_count",
        "photos",
        "tips",
    }
    assert body["places"][0]["photos"] == [
        {
            "url": f"{base}/{name}?token=t",
            "credit": "Photographer",
            "license_name": None,
            "license_url": None,
            "source_url": None,
        }
        for name in ("a.jpg", "c.jpg")
    ]
    tips = body["places"][0]["tips"]
    assert [tip["upvotes"] for tip in tips] == [5, 4, 3, 2, 1]
    assert set(tips[0]) == {"body", "lang", "upvotes"}
    assert json.loads(storage.calls.last.request.content)["expiresIn"] == 86_400


@pytest.mark.parametrize("prefix", ["", "W/"])
async def test_unchanged_version_is_not_sent_again(api, region, owner, storage, prefix):
    url = f"/v1/offline/regions/{region}/bundle"
    tag = f'{prefix}"{region}-v3"'
    current = await api.get(url, headers=owner.headers | {"If-None-Match": f'"old", {tag}'})
    assert (current.status_code, current.content) == (304, b"")
    assert current.headers["ETag"] == f'W/"{region}-v3"'
    outdated = await api.get(url, headers=owner.headers | {"If-None-Match": f'"{region}-v2"'})
    assert outdated.status_code == 200


async def test_region_without_photos_needs_no_storage_call(api, region, owner, storage):
    response = await api.get(f"/v1/offline/regions/{region}/bundle", headers=owner.headers)
    assert response.json()["places"] == []
    assert not storage.called


@pytest.mark.parametrize(
    "failure", [httpx.Response(500), httpx.Response(200, text="x"), httpx.ReadTimeout("x")]
)
async def test_storage_failure_is_503(api, sandbox, region, owner, storage, failure):
    place = await sandbox.add_place()
    await sandbox.connection.execute(
        "insert into public.place_photos (place_id, storage_path) values ($1, 'a.jpg')", place
    )
    storage.side_effect = [failure]
    response = await api.get(f"/v1/offline/regions/{region}/bundle", headers=owner.headers)
    assert (response.status_code, response.json()["type"]) == (503, "storage_unavailable")


async def test_draft_region_is_404_and_sign_in_is_required(api, sandbox, region, owner):
    await sandbox.connection.execute("update public.offline_regions set status = 'draft'")
    url = f"/v1/offline/regions/{region}/bundle"
    assert (await api.get(url, headers=owner.headers)).status_code == 404
    assert (await api.get(url)).status_code == 401
    assert (await api.get("/v1/offline/regions")).status_code == 401
