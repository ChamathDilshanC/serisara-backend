"""
Module: import_commons_photos.py

Description:
    Adds up to three freely licensed photos from Wikimedia Commons to each published place that
    has none. The lead photo of the place's English Wikipedia article comes first, checked by its
    coordinates; more come from Commons files taken within a few hundred metres whose names
    contain the name of the place. Each photo is downloaded once, stored in the public bucket
    place-photos with a long cache lifetime, and recorded in place_photos with its author,
    licence and source page, so neither the app nor the API ever asks Wikimedia again.

    Run it by hand only; CI never does. It writes to the database in DATABASE_URL and to the
    storage of SUPABASE_URL. Any target other than a local one needs --yes:
    uv run python -m scripts.import_commons_photos [--dry-run] [--limit N] [--yes]

    Places that already have a photo are skipped, so a second run only fills the gaps. Nothing
    secret is printed: no key, no database address.

Author: ChamathDilshanC
Created: 2026-12-23
Last Modified: 2026-12-23
"""

import argparse
import asyncio
import hashlib
import html
import io
import math
import random
import re
import sys
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import asyncpg
import httpx

from app.core.config import Settings

_WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
_COMMONS_API = "https://commons.wikimedia.org/w/api.php"
_BUCKET = "place-photos"
# Wikimedia asks every automated client for a name and a way to reach its operator.
_USER_AGENT = (
    "SerisaraPhotoImport/1.0 (https://serisara-backend.vercel.app; "
    "one-off import of freely licensed photos)"
)
_TIMEOUT_S = 20.0
# Wikimedia asks for serial requests; a short pause keeps the import well below any limit.
_PAUSE_S = 0.5
_RETRY_WAIT_S = 2.0
_MAX_LAG_S = 5
_MAX_LAG_TRIES = 5
_BUSY_CODES = frozenset({"maxlag", "cirrussearch-too-busy-error"})
_BUSY_WAIT_S = "10"
_PHOTOS_PER_PLACE = 3
_THUMB_WIDTH_PX = 1280
_MIN_WIDTH_PX = 1000
_MAX_BYTES = 5 * 1024 * 1024
# An article may describe a range or a park, whose point lies some way from ours.
_ARTICLE_MAX_KM = 8.0
_NEARBY_RADIUS_M = 400
_EARTH_RADIUS_KM = 6371.0
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
# A year, as the files never change: a new photo gets a new path.
_CACHE_CONTROL = "max-age=31536000"

# Words that many places share; a match on them alone says nothing.
_COMMON_WORDS = frozenset(
    """
    the of and at in on to sri lanka lankan falls fall waterfall ella temple kovil viharaya
    vihara raja maha devalaya church mosque beach bay point lake tank wewa rock mountain mount
    peak hill range park national forest reserve fort museum garden gardens view viewpoint
    trail road bridge river cave caves island old new north south east west
    """.split()  # noqa: SIM905  # easier to read and extend than a list of 60 strings
)
_FREE_LICENCE = re.compile(r"^(CC0( 1\.0)?|CC BY(-SA)? [1-4]\.0( [A-Za-z-]+)?|Public domain)$")
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
# Drawings, and photos of businesses or people rather than of the place.
_UNWANTED_FILE = re.compile(
    r"(map|logo|flag|locator|icon|diagram|plan|seal|coat of arms|hotel|resort|restaurant|"
    r"cafe|menu|ticket|selfie)",
    re.I,
)


class WikimediaError(Exception):
    """Wikimedia answered with an error other than a short wait."""


@dataclass(frozen=True)
class Place:
    """A published place without photos."""

    id: uuid.UUID
    name: str
    aliases: tuple[str, ...]
    lat: float
    lng: float

    @property
    def tokens(self) -> set[str]:
        """Distinctive words of the name and its aliases."""
        return set().union(*(name_tokens(name) for name in (self.name, *self.aliases)))


@dataclass(frozen=True)
class Photo:
    """A Commons file that may be published, with what its licence asks to be shown."""

    title: str
    thumb_url: str
    credit: str
    license_name: str
    license_url: str
    source_url: str

    @property
    def storage_path(self) -> str:
        """Path in the bucket; the same file always gets the same path."""
        return hashlib.sha1(self.title.encode(), usedforsecurity=False).hexdigest()[:16] + ".jpg"


def name_tokens(name: str) -> set[str]:
    """Return the distinctive words of a name, in lower case."""
    words = re.findall(r"[a-z]+", name.lower())
    return {word for word in words if len(word) >= 4 and word not in _COMMON_WORDS}


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two points."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def clean_credit(artist_html: str | None) -> str | None:
    """Turn the author field of Commons, which is HTML, into a short line of text."""
    if not artist_html:
        return None
    text = _SPACE.sub(" ", html.unescape(_TAG.sub(" ", artist_html))).strip()
    return text if 0 < len(text) <= 200 else None


def https_url(url: str | None) -> str | None:
    """Return the URL with https, or None if it is not a web address."""
    if not url:
        return None
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    return parts._replace(scheme="https").geturl()


def photo_from_info(page: dict[str, Any]) -> Photo | None:
    """Return the file as a photo, or None if it may not or should not be published."""
    infos = page.get("imageinfo")
    if page.get("missing") or not infos:
        return None
    info = infos[0]
    meta = {key: value.get("value") for key, value in (info.get("extmetadata") or {}).items()}
    licence = str(meta.get("LicenseShortName") or "").strip()
    credit = clean_credit(meta.get("Artist"))
    licence_url = https_url(meta.get("LicenseUrl"))
    source_url = https_url(info.get("descriptionurl"))
    thumb_url = https_url(info.get("thumburl"))
    acceptable = (
        info.get("mime") == "image/jpeg"
        and int(info.get("width") or 0) >= _MIN_WIDTH_PX
        and not meta.get("NonFree")
        and _FREE_LICENCE.match(licence) is not None
        and len(licence) <= 60
        and not _UNWANTED_FILE.search(page.get("title", ""))
    )
    if not (acceptable and credit and licence_url and source_url and thumb_url):
        return None
    return Photo(page["title"], thumb_url, credit, licence, licence_url, source_url)


class Wikimedia:
    """Finds photos of a place on Wikipedia and Commons."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        """Use a client that sends the user agent."""
        self._http = http

    async def find(self, place: Place) -> list[Photo]:
        """Return up to three publishable photos of a place, the best first."""
        titles: list[str] = []
        if lead := await self._article_image(place):
            titles.append(lead)
        titles += [title for title in await self._nearby_files(place) if title not in titles]
        if not titles:
            return []
        photos = await self._photos(titles[:20])
        by_title = {photo.title: photo for photo in photos}
        return [by_title[title] for title in titles if title in by_title][:_PHOTOS_PER_PLACE]

    async def download(self, photo: Photo) -> bytes | None:
        """Return the JPEG of a photo, or None if it is not one or too large."""
        response = await self._get(photo.thumb_url, {})
        is_jpeg = response.headers.get("content-type", "").startswith("image/jpeg")
        if not is_jpeg or len(response.content) > _MAX_BYTES:
            return None
        return response.content

    async def _article_image(self, place: Place) -> str | None:
        """Return the lead file of the article about this place, if the article is near it."""
        data = await self._api(
            _WIKIPEDIA_API,
            {
                "generator": "search",
                "gsrsearch": f"{place.name} Sri Lanka",
                "gsrlimit": "5",
                "prop": "coordinates|pageimages",
                "piprop": "name",
                "colimit": "max",
            },
        )
        pages = sorted(data.get("query", {}).get("pages", []), key=lambda page: page["index"])
        for page in pages:
            coordinates = page.get("coordinates") or []
            image = page.get("pageimage")
            if not (coordinates and image and name_tokens(page["title"]) & place.tokens):
                continue
            here = coordinates[0]
            if distance_km(place.lat, place.lng, here["lat"], here["lon"]) <= _ARTICLE_MAX_KM:
                return f"File:{image}"
        return None

    async def _nearby_files(self, place: Place) -> list[str]:
        """Return files taken close to the place whose names contain its name."""
        data = await self._api(
            _COMMONS_API,
            {
                "list": "geosearch",
                "gscoord": f"{place.lat}|{place.lng}",
                "gsradius": str(_NEARBY_RADIUS_M),
                "gsnamespace": "6",
                "gslimit": "50",
            },
        )
        found = data.get("query", {}).get("geosearch", [])
        return [item["title"] for item in found if name_tokens(item["title"]) & place.tokens]

    async def _photos(self, titles: Sequence[str]) -> list[Photo]:
        data = await self._api(
            _COMMONS_API,
            {
                "titles": "|".join(titles),
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": str(_THUMB_WIDTH_PX),
                "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|NonFree",
            },
        )
        pages = data.get("query", {}).get("pages", [])
        return [photo for page in pages if (photo := photo_from_info(page))]

    async def _api(self, url: str, params: dict[str, str]) -> dict[str, Any]:
        query = {"action": "query", "format": "json", "formatversion": "2"}
        for _ in range(_MAX_LAG_TRIES):
            response = await self._get(url, query | {"maxlag": str(_MAX_LAG_S)} | params)
            data: dict[str, Any] = response.json()
            error = data.get("error")
            if not error:
                return data
            if error.get("code") not in _BUSY_CODES:
                raise WikimediaError(str(error.get("code")))
            # Wikimedia's servers are busy; it asks clients to wait before trying again.
            wait_s = float(response.headers.get("retry-after", _BUSY_WAIT_S))
            await asyncio.sleep(wait_s + random.random())  # noqa: S311  # jitter, not a secret
        raise WikimediaError("busy")

    async def _get(self, url: str, params: dict[str, str]) -> httpx.Response:
        await asyncio.sleep(_PAUSE_S)
        try:
            response = await self._http.get(url, params=params, timeout=_TIMEOUT_S)
            response.raise_for_status()
        except (httpx.TimeoutException, httpx.HTTPStatusError) as error:
            # One retry, for a timeout or a server error only.
            failed = error.response if isinstance(error, httpx.HTTPStatusError) else None
            if failed is not None and not failed.is_server_error:
                raise
            await asyncio.sleep(_RETRY_WAIT_S + random.random())  # noqa: S311  # jitter
            response = await self._http.get(url, params=params, timeout=_TIMEOUT_S)
            response.raise_for_status()
        return response


class PhotoStore:
    """Stores photos in Supabase Storage and records them in place_photos."""

    def __init__(self, http: httpx.AsyncClient, settings: Settings) -> None:
        """Use the service role key, which stays on this machine."""
        self._http = http
        self._base = f"{settings.supabase_base_url}/storage/v1/object/{_BUCKET}"
        self._key = settings.supabase_service_role_key.get_secret_value()

    async def upload(self, path: str, content: bytes) -> None:
        """Upload a JPEG, replacing a file left by an interrupted run."""
        response = await self._http.post(
            f"{self._base}/{path}",
            content=content,
            headers={
                "Authorization": f"Bearer {self._key}",
                "apikey": self._key,
                "Content-Type": "image/jpeg",
                "Cache-Control": _CACHE_CONTROL,
                "x-upsert": "true",
            },
            timeout=_TIMEOUT_S,
        )
        response.raise_for_status()


async def places_without_photos(connection: asyncpg.Connection, limit: int) -> list[Place]:
    """Return published places that have no photo yet, by name."""
    rows = await connection.fetch(
        """
        select p.id, p.name, p.aliases,
          extensions.st_y(p.location::extensions.geometry) as lat,
          extensions.st_x(p.location::extensions.geometry) as lng
        from public.places p
        where p.status = 'published'
          and not exists (select 1 from public.place_photos ph where ph.place_id = p.id)
        order by p.name, p.id
        limit $1
        """,
        limit,
    )
    return [
        Place(row["id"], row["name"], tuple(row["aliases"] or ()), row["lat"], row["lng"])
        for row in rows
    ]


async def record_photo(
    connection: asyncpg.Connection, place_id: uuid.UUID, path: str, photo: Photo
) -> None:
    """Record a stored photo. clock_timestamp keeps the order of the photos of one place."""
    await connection.execute(
        """
        insert into public.place_photos
          (place_id, storage_path, credit, license_name, license_url, source_url, created_at)
        values ($1, $2, $3, $4, $5, $6, clock_timestamp())
        on conflict (storage_path) do nothing
        """,
        place_id,
        path,
        photo.credit,
        photo.license_name,
        photo.license_url,
        photo.source_url,
    )


def is_local(database_url: str) -> bool:
    """Whether the database runs on this machine."""
    return (urlsplit(database_url).hostname or "") in _LOCAL_HOSTS


async def run(settings: Settings, *, limit: int, dry_run: bool) -> tuple[int, int, list[str]]:
    """Import photos. Return the places with new photos, the photos and the places without."""
    # The hosted database is reached through the transaction pooler, which does not keep named
    # prepared statements between transactions; the app's pool turns them off for the same reason.
    connection = await asyncpg.connect(
        settings.database_url.get_secret_value(), statement_cache_size=0
    )
    places_done = photos_added = 0
    missing: list[str] = []
    try:
        async with httpx.AsyncClient(headers={"User-Agent": _USER_AGENT}) as http:
            wikimedia, store = Wikimedia(http), PhotoStore(http, settings)
            for place in await places_without_photos(connection, limit):
                photos = await wikimedia.find(place)
                added = 0
                for photo in photos:
                    if dry_run:
                        print(f"  {photo.title} ({photo.license_name}, {photo.credit})")
                        added += 1
                        continue
                    content = await wikimedia.download(photo)
                    if content is None:
                        continue
                    path = f"commons/{place.id}/{photo.storage_path}"
                    await store.upload(path, content)
                    await record_photo(connection, place.id, path, photo)
                    added += 1
                print(f"{place.name}: {added} photo(s)")
                if added:
                    places_done += 1
                    photos_added += added
                else:
                    missing.append(place.name)
    finally:
        await connection.close()
    return places_done, photos_added, missing


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments and run the import."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1] if __doc__ else None)
    parser.add_argument("--dry-run", action="store_true", help="find photos, store nothing")
    parser.add_argument("--limit", type=int, default=500, help="places to look at")
    parser.add_argument("--yes", action="store_true", help="allow a database that is not local")
    args = parser.parse_args(argv)
    # Names of places and authors are Unicode; the Windows console is not by default.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    settings = Settings()
    local = is_local(settings.database_url.get_secret_value())
    print(f"Target: {'local' if local else 'remote'} database. Dry run: {args.dry_run}.")
    if not (local or args.yes or args.dry_run):
        print("A remote database needs --yes.", file=sys.stderr)
        return 2
    places, photos, missing = asyncio.run(run(settings, limit=args.limit, dry_run=args.dry_run))
    print(f"Done: {photos} photo(s) for {places} place(s). Without a photo: {len(missing)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
