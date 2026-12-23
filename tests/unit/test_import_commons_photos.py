"""
Module: test_import_commons_photos.py

Description:
    The photo import may only take freely licensed photos of the right place, with their author,
    licence and source, and must cope with a busy Wikimedia. All requests are answered here, none
    leaves the machine.

Author: ChamathDilshanC
Created: 2026-12-23
Last Modified: 2026-12-23
"""

import uuid

import httpx
import pytest

from scripts import import_commons_photos as script
from scripts.import_commons_photos import (
    Photo,
    Place,
    Wikimedia,
    WikimediaError,
    clean_credit,
    https_url,
    is_local,
    name_tokens,
    photo_from_info,
)

PLACE = Place(uuid.uuid4(), "Diyaluma Falls", ("Diyaluma",), 6.733, 81.031)
LICENCE_URL = "https://creativecommons.org/licenses/by-sa/4.0"


@pytest.fixture(autouse=True)
def without_pauses(monkeypatch):
    monkeypatch.setattr(script, "_PAUSE_S", 0)
    monkeypatch.setattr(script, "_BUSY_WAIT_S", "0")
    monkeypatch.setattr(script, "_RETRY_WAIT_S", 0)
    monkeypatch.setattr(script.random, "random", lambda: 0)


def file_page(title="File:Diyaluma Falls 1.jpg", **changes):
    """A page of the Commons API for one file, in the shape of formatversion 2."""
    info = {
        "mime": "image/jpeg",
        "width": 4000,
        "thumburl": "https://upload.wikimedia.org/thumb/diyaluma.jpg",
        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Diyaluma_Falls_1.jpg",
        "extmetadata": {
            "LicenseShortName": {"value": "CC BY-SA 4.0"},
            "LicenseUrl": {"value": LICENCE_URL},
            "Artist": {"value": '<a href="//commons.wikimedia.org/wiki/User:Dilu">Dilu&amp;Co</a>'},
        },
    }
    meta = changes.pop("meta", {})
    info["extmetadata"] |= {key: {"value": value} for key, value in meta.items()}
    info |= changes
    return {"title": title, "imageinfo": [info]}


def test_name_tokens_ignore_words_many_places_share():
    assert name_tokens("Diyaluma Falls") == {"diyaluma"}
    assert name_tokens("Temple of the Tooth") == {"tooth"}
    assert name_tokens("Ella Rock") == set()


def test_credit_is_plain_text_of_a_sensible_length():
    assert clean_credit('<a href="x">Dilu&amp;Co</a>\n  <i>Photo</i>') == "Dilu&Co Photo"
    assert clean_credit(None) is None
    assert clean_credit("<span> </span>") is None
    assert clean_credit("x" * 201) is None


def test_https_url():
    assert https_url("http://creativecommons.org/licenses/by/2.0") == (
        "https://creativecommons.org/licenses/by/2.0"
    )
    assert https_url("//commons.wikimedia.org/x") is None
    assert https_url("javascript:alert(1)") is None
    assert https_url(None) is None


def test_free_photo_keeps_author_licence_and_source():
    assert photo_from_info(file_page()) == Photo(
        title="File:Diyaluma Falls 1.jpg",
        thumb_url="https://upload.wikimedia.org/thumb/diyaluma.jpg",
        credit="Dilu&Co",
        license_name="CC BY-SA 4.0",
        license_url=LICENCE_URL,
        source_url="https://commons.wikimedia.org/wiki/File:Diyaluma_Falls_1.jpg",
    )


@pytest.mark.parametrize(
    "page",
    [
        file_page(meta={"LicenseShortName": "Fair use"}),
        file_page(meta={"LicenseShortName": "GFDL"}),
        file_page(meta={"NonFree": "true"}),
        file_page(meta={"Artist": ""}),
        file_page(meta={"LicenseUrl": ""}),
        file_page(mime="image/png"),
        file_page(width=640),
        file_page(title="File:Diyaluma locator map.jpg"),
        file_page(title="File:Diyaluma hotel room.jpg"),
        {"title": "File:Not on Commons.jpg", "missing": True},
    ],
)
def test_photos_that_may_not_or_should_not_be_published_are_refused(page):
    assert photo_from_info(page) is None


@pytest.mark.parametrize("licence", ["CC0", "CC BY 2.0", "CC BY-SA 3.0", "Public domain"])
def test_free_licences_are_accepted(licence):
    assert photo_from_info(file_page(meta={"LicenseShortName": licence})) is not None


def wikimedia_with(handler) -> Wikimedia:
    return Wikimedia(httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def answer(requests, *, article_lat=6.734, busy_first=False):
    """Answer the three kinds of request the import makes, and record them."""

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        requests.append(params)
        assert request.url.host in {"en.wikipedia.org", "commons.wikimedia.org"}
        if busy_first and len(requests) == 1:
            return httpx.Response(
                200, json={"error": {"code": "maxlag"}}, headers={"Retry-After": "0"}
            )
        if params.get("generator") == "search":
            pages = [
                # The town comes first in this answer but is not the place.
                {"index": 1, "title": "Haputale", "pageimage": "Town.jpg",
                 "coordinates": [{"lat": 6.77, "lon": 80.95}]},
                {"index": 2, "title": "Diyaluma Falls", "pageimage": "Diyaluma Sri Lanka.jpg",
                 "coordinates": [{"lat": article_lat, "lon": 81.03}]},
            ]  # fmt: skip
            return httpx.Response(200, json={"query": {"pages": pages}})
        if params.get("list") == "geosearch":
            found = [
                {"title": "File:Diyaluma Falls 1.jpg"},
                {"title": "File:Bus at a junction.jpg"},
                {"title": "File:Diyaluma Sri Lanka.jpg"},
            ]
            return httpx.Response(200, json={"query": {"geosearch": found}})
        titles = params["titles"].split("|")
        pages = [file_page(title) for title in titles]
        return httpx.Response(200, json={"query": {"pages": pages}})

    return handler


async def test_find_puts_the_article_photo_first_and_skips_unrelated_files():
    requests = []
    photos = await wikimedia_with(answer(requests)).find(PLACE)
    assert [photo.title for photo in photos] == [
        "File:Diyaluma Sri Lanka.jpg",
        "File:Diyaluma Falls 1.jpg",
    ]
    assert requests[-1]["titles"] == "File:Diyaluma Sri Lanka.jpg|File:Diyaluma Falls 1.jpg"
    assert requests[0]["maxlag"] == "5"


async def test_article_far_from_the_place_is_ignored():
    requests = []
    photos = await wikimedia_with(answer(requests, article_lat=7.5)).find(PLACE)
    # Without the article, the nearby files keep the order of their distance.
    assert [photo.title for photo in photos] == [
        "File:Diyaluma Falls 1.jpg",
        "File:Diyaluma Sri Lanka.jpg",
    ]


async def test_busy_wikimedia_is_asked_again():
    requests = []
    photos = await wikimedia_with(answer(requests, busy_first=True)).find(PLACE)
    assert len(photos) == 2
    assert len(requests) == 4


async def test_other_errors_stop_the_import():
    def handler(request):
        return httpx.Response(200, json={"error": {"code": "badvalue"}})

    with pytest.raises(WikimediaError, match="badvalue"):
        await wikimedia_with(handler).find(PLACE)


async def test_server_error_is_retried_once():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    with pytest.raises(httpx.HTTPStatusError):
        await wikimedia_with(handler).find(PLACE)
    assert len(calls) == 2


async def test_client_error_is_not_retried(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(403)

    with pytest.raises(httpx.HTTPStatusError):
        await wikimedia_with(handler).find(PLACE)
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("content_type", "size", "kept"),
    [
        ("image/jpeg", 10, True),
        ("text/html", 10, False),
        ("image/jpeg", 5 * 1024 * 1024 + 1, False),
    ],
)
async def test_download_keeps_jpegs_of_a_sensible_size(content_type, size, kept):
    def handler(request):
        return httpx.Response(200, content=b"x" * size, headers={"Content-Type": content_type})

    photo = photo_from_info(file_page())
    assert photo is not None
    content = await wikimedia_with(handler).download(photo)
    assert (content is not None) is kept


def test_storage_path_is_stable_per_file():
    first, second = photo_from_info(file_page()), photo_from_info(file_page("File:Other.jpg"))
    assert first is not None
    assert second is not None
    assert first.storage_path == photo_from_info(file_page()).storage_path
    assert first.storage_path != second.storage_path
    assert first.storage_path.endswith(".jpg")


@pytest.mark.parametrize(
    ("url", "local"),
    [
        ("postgresql://postgres:postgres@127.0.0.1:55322/postgres", True),
        ("postgresql://postgres@localhost/postgres", True),
        ("postgresql://user:secret@db.example.supabase.co:5432/postgres", False),
    ],
)
def test_only_a_database_on_this_machine_is_local(url, local):
    assert is_local(url) is local


def test_remote_database_needs_yes(monkeypatch, capsys):
    class FakeSettings:
        database_url = type(
            "S", (), {"get_secret_value": lambda self: "postgresql://x@db.remote/p"}
        )()

    monkeypatch.setattr(script, "Settings", FakeSettings)
    monkeypatch.setattr(script, "run", pytest.fail)
    assert script.main([]) == 2
    out = capsys.readouterr()
    assert "Target: remote database" in out.out
    assert "db.remote" not in out.out + out.err


async def test_the_connection_works_through_the_transaction_pooler(monkeypatch):
    """Regression: the hosted pooler refused the second prepared statement of the import."""
    seen = {}

    class StopError(Exception):
        pass

    async def connect(dsn, **options):
        seen.update(options)
        raise StopError

    class FakeSettings:
        database_url = type("S", (), {"get_secret_value": lambda self: "postgresql://x@h/p"})()

    monkeypatch.setattr(script.asyncpg, "connect", connect)
    with pytest.raises(StopError):
        await script.run(FakeSettings(), limit=1, dry_run=True)
    assert seen == {"statement_cache_size": 0}
