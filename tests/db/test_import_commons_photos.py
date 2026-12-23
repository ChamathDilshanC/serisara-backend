"""
Module: test_import_commons_photos.py

Description:
    The SQL of the photo import against the real tables: which places it fills, and that photos
    keep their order and are never recorded twice.

Author: ChamathDilshanC
Created: 2026-12-23
Last Modified: 2026-12-23
"""

from scripts.import_commons_photos import Photo, places_without_photos, record_photo


def photo(title: str) -> Photo:
    return Photo(
        title=title,
        thumb_url="https://upload.wikimedia.org/thumb/x.jpg",
        credit="Dilu",
        license_name="CC BY-SA 4.0",
        license_url="https://creativecommons.org/licenses/by-sa/4.0",
        source_url=f"https://commons.wikimedia.org/wiki/{title}",
    )


async def test_only_published_places_without_photos_are_filled(sandbox):
    empty = await sandbox.add_place("Empty Falls", aliases=("Hidden Falls",))
    pictured = await sandbox.add_place("Pictured Falls")
    draft = await sandbox.add_place("Draft Falls", status="draft")
    await sandbox.connection.execute(
        "insert into public.place_photos (place_id, storage_path) values ($1, 'own.jpg')", pictured
    )
    places = {place.id: place for place in await places_without_photos(sandbox.connection, 500)}
    assert empty in places
    assert pictured not in places
    assert draft not in places
    assert places[empty].aliases == ("Hidden Falls",)
    assert (places[empty].lat, places[empty].lng) == (6.9, 80.5)


async def test_photos_keep_their_order_and_are_recorded_once(sandbox):
    place = await sandbox.add_place("Empty Falls")
    for title in ("File:First.jpg", "File:Second.jpg", "File:First.jpg"):
        item = photo(title)
        await record_photo(sandbox.connection, place, f"commons/{place}/{item.storage_path}", item)
    rows = await sandbox.connection.fetch(
        "select storage_path, credit, license_name, source_url from public.place_photos "
        "where place_id = $1 order by created_at",
        place,
    )
    assert [row["source_url"] for row in rows] == [
        "https://commons.wikimedia.org/wiki/File:First.jpg",
        "https://commons.wikimedia.org/wiki/File:Second.jpg",
    ]
    assert {(row["credit"], row["license_name"]) for row in rows} == {("Dilu", "CC BY-SA 4.0")}
