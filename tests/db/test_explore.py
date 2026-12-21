"""
Module: test_explore.py

Description:
    Our own places in the search of the Explore tab, against the real tables.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

HERE = {"lat": 6.9, "lng": 80.5}


async def test_own_places_for_guests_in_their_language(api, sandbox):
    await sandbox.add_place("Far", lat=6.95)
    near = await sandbox.add_place(
        "Diyaluma Falls",
        lat=6.901,
        category="waterfall",
        name_si="දියලුම ඇල්ල",
        aliases=("Diyaluma",),
    )
    await sandbox.add_place("Draft", status="draft")
    await sandbox.add_place("Too far", lat=7.1)
    response = await api.get("/v1/explore", params={**HERE, "language": "si"})
    assert response.status_code == 200
    body = response.json()
    assert body["provider_status"] == "sign_in_required"
    assert [place["name"] for place in body["own_places"]] == ["දියලුම ඇල්ල", "Far"]
    first = body["own_places"][0]
    assert (first["id"], first["category"]) == (str(near), "waterfall")
    assert 100 < first["distance_m"] < 120
    assert (first["rating"], first["reviews_count"]) == (None, 0)


async def test_own_places_of_a_new_kind(api, sandbox):
    await sandbox.add_place("Fort", category="heritage")
    await sandbox.add_place("Beach")
    response = await api.get("/v1/explore", params={**HERE, "category": "heritage"})
    assert [place["name"] for place in response.json()["own_places"]] == ["Fort"]


async def test_the_migration_adds_the_new_kinds(sandbox):
    rows = await sandbox.connection.fetch(
        "select slug, name_si from public.categories "
        "where slug in ('attraction', 'nature', 'heritage') order by slug"
    )
    assert [(row["slug"], row["name_si"]) for row in rows] == [
        ("attraction", "ආකර්ෂණීය ස්ථාන"),
        ("heritage", "කෞතුකාගාර සහ උරුමය"),
        ("nature", "උද්‍යාන සහ ස්වභාවය"),
    ]
