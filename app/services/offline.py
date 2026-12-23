"""
Module: offline.py

Description:
    Builds guide packs that the app stores for use without a connection.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-23
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.pool import Database
from app.db.queries import offline as queries
from app.schemas.offline import OfflineBundle, OfflineRegion, OfflineRegions
from app.schemas.places import PHOTO_CREDIT_FIELDS
from app.services.storage import StorageService

logger = get_logger(__name__)

_MAX_PLACES = 500
_BUCKET = "place-photos"
_URL_LIFETIME = timedelta(hours=24)


class OfflineService:
    """Lists and assembles guide packs."""

    def __init__(self, db: Database, storage: StorageService) -> None:
        """Use the shared database and the storage service."""
        self._db = db
        self._storage = storage

    async def regions(self) -> OfflineRegions:
        """Return all published guide packs."""
        async with self._db.transaction(readonly=True) as connection:
            rows = await queries.fetch_regions(connection)
        return OfflineRegions(regions=[OfflineRegion(**row) for row in rows])

    async def region(self, region_id: uuid.UUID) -> OfflineRegion:
        """Return one guide pack's description.

        Raises:
            NotFoundError: If it does not exist or is not published.
        """
        async with self._db.transaction(readonly=True) as connection:
            row = await queries.fetch_region(connection, region_id)
        if row is None:
            raise NotFoundError("This region does not exist.")
        return OfflineRegion(**row)

    async def bundle(self, region: OfflineRegion) -> OfflineBundle:
        """Return the places of a region with tips and signed photo links.

        Raises:
            ServiceUnavailableError: If the links cannot be created.
        """
        async with self._db.transaction(readonly=True) as connection:
            rows = await queries.fetch_region_places(connection, region.id, _MAX_PLACES + 1)
        if len(rows) > _MAX_PLACES:
            logger.warning("offline.region_truncated", region=str(region.id))
        places = [
            {**row, "photos": json.loads(row["photos"]), "tips": json.loads(row["tips"])}
            for row in rows[:_MAX_PLACES]
        ]
        paths = [photo["storage_path"] for place in places for photo in place["photos"]]
        expires_at = datetime.now(UTC).replace(microsecond=0) + _URL_LIFETIME
        urls = await self._storage.sign(_BUCKET, paths, int(_URL_LIFETIME.total_seconds()))
        for place in places:
            place["photos"] = [
                {"url": urls[photo["storage_path"]]}
                | {field: photo[field] for field in PHOTO_CREDIT_FIELDS}
                for photo in place["photos"]
                if photo["storage_path"] in urls
            ]
        return OfflineBundle.model_validate(
            {"region": region, "places": places, "urls_expire_at": expires_at}
        )
