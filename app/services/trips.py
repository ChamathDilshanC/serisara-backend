"""
Module: trips.py

Description:
    Business rules for trips: ownership, pagination, idempotent creation, and how long
    positions from Google are kept.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import base64
import hashlib
import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

import asyncpg
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.core.cache import Cache, cache_key
from app.core.errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    UnauthorizedError,
    UnprocessableError,
)
from app.core.logging import get_logger
from app.core.security import User, require_owner
from app.db.pool import Connection, Database
from app.db.queries import trips as queries
from app.schemas.common import PlausibleDatetime
from app.schemas.trips import (
    CoordsSource,
    Trip,
    TripCreate,
    TripOptions,
    TripPage,
    TripStop,
    TripStopInput,
    TripSummary,
    TripUpdate,
)

logger = get_logger(__name__)

_IDEMPOTENCY_TTL_S = 86_400
_IDEMPOTENCY_NAMESPACE = uuid.UUID("3b0c1f4e-6f0d-4c55-9d0e-5a3f2c7b9e11")
_CURSOR: TypeAdapter[tuple[datetime, uuid.UUID]] = TypeAdapter(tuple[PlausibleDatetime, uuid.UUID])


class IdempotencyRecord(BaseModel):
    """Remembers what a key was used for."""

    body_hash: str


def idempotency_record_key(trip_id: uuid.UUID) -> str:
    """Return the Redis key of the record about how a trip was created."""
    return cache_key("idempotency", trip=str(trip_id))


async def ensure_trip_owner(
    connection: Connection, trip_id: uuid.UUID, user: User, *, lock: bool = False
) -> None:
    """Allow access to a trip only for its owner.

    Public trips are no exception: they are shared through Supabase, not through this API.

    Raises:
        NotFoundError: If the trip does not exist.
        ForbiddenError: If it belongs to someone else.
    """
    owner_id = await queries.fetch_trip_owner(connection, trip_id, lock=lock)
    if owner_id is None:
        raise NotFoundError("This trip does not exist.")
    require_owner(owner_id, user)


class TripService:
    """Stores trips for their owners."""

    def __init__(self, db: Database, cache: Cache) -> None:
        """Use the shared database and cache."""
        self._db = db
        self._cache = cache

    async def page(self, user: User, *, limit: int, cursor: str | None) -> TripPage:
        """Return one page of the caller's trips.

        Raises:
            BadRequestError: If the cursor was not issued by this service.
        """
        after = _decode_cursor(cursor) if cursor else None
        async with self._db.transaction(readonly=True) as connection:
            # One row more than requested shows whether another page exists.
            rows = await queries.fetch_trips(connection, user.id, after, limit + 1)
        trips = [TripSummary(**_summary_fields(row)) for row in rows[:limit]]
        has_more = len(rows) > limit
        return TripPage(trips=trips, next_cursor=_encode_cursor(trips[-1]) if has_more else None)

    async def get(self, trip_id: uuid.UUID, user: User) -> Trip:
        """Return a trip with its stops."""
        async with self._db.transaction(readonly=True) as connection:
            return await _load_trip(connection, trip_id, user)

    async def create(
        self, user: User, trip: TripCreate, idempotency_key: str | None
    ) -> tuple[Trip, bool]:
        """Store a trip. Return it, and whether an earlier request had created it.

        With a key, the ID is derived from the caller and the key. The primary key then
        prevents duplicates even for simultaneous retries or while Redis is down. Redis
        only adds the check that a key is not reused for something else.

        Raises:
            UnprocessableError: If the key was used with another body, or a place is unknown.
            ConflictError: If the trip created with this key has been deleted.
            UnauthorizedError: If the caller's account was deleted.
        """
        if idempotency_key is None:
            created, _ = await self._insert(uuid.uuid4(), user, trip)
            return created, False

        trip_id = uuid.uuid5(_IDEMPOTENCY_NAMESPACE, f"{user.id}:{idempotency_key}")
        record_key = idempotency_record_key(trip_id)
        body_hash = hashlib.sha256(trip.model_dump_json().encode()).hexdigest()
        record = await self._cache.get(record_key, IdempotencyRecord)
        if record:
            if record.body_hash != body_hash:
                raise UnprocessableError(
                    "This Idempotency-Key was already used with a different body.",
                    code="idempotency_key_reused",
                )
            try:
                return await self.get(trip_id, user), True
            except NotFoundError as error:
                # A late retry must not bring back a trip the user has deleted.
                raise ConflictError("This trip was created and then deleted.") from error

        stored, replayed = await self._insert(trip_id, user, trip)
        await self._cache.set(
            record_key, IdempotencyRecord(body_hash=body_hash), _IDEMPOTENCY_TTL_S
        )
        return stored, replayed

    async def update(self, trip_id: uuid.UUID, user: User, changes: TripUpdate) -> Trip:
        """Change the given fields of a trip."""
        async with self._db.transaction() as connection:
            await ensure_trip_owner(connection, trip_id, user, lock=True)
            await queries.update_trip(
                connection,
                trip_id,
                title=changes.title,
                travel_mode=changes.travel_mode,
                set_depart_at="depart_at" in changes.model_fields_set,
                depart_at=changes.depart_at,
                options_json=changes.options.model_dump_json() if changes.options else None,
                is_public=changes.is_public,
            )
            return await _load_trip(connection, trip_id, user)

    async def replace_stops(
        self, trip_id: uuid.UUID, user: User, stops: Sequence[TripStopInput]
    ) -> Trip:
        """Replace all stops of a trip.

        Raises:
            UnprocessableError: If a stop refers to an unknown curated place.
        """
        async with self._db.transaction() as connection:
            await ensure_trip_owner(connection, trip_id, user, lock=True)
            current = await queries.fetch_stops(connection, trip_id)
            await queries.delete_stops(connection, trip_id)
            await _insert_stops(connection, trip_id, stops, current)
            # Without changes this only renews updated_at, which orders the trip list.
            await queries.update_trip(connection, trip_id)
            return await _load_trip(connection, trip_id, user)

    async def delete(self, trip_id: uuid.UUID, user: User) -> None:
        """Delete a trip with its stops."""
        async with self._db.transaction() as connection:
            await ensure_trip_owner(connection, trip_id, user, lock=True)
            await queries.delete_trip(connection, trip_id)

    async def _insert(self, trip_id: uuid.UUID, user: User, trip: TripCreate) -> tuple[Trip, bool]:
        """Store trip and stops together, or load the trip if the ID is taken."""
        async with self._db.transaction() as connection:
            try:
                is_new = await queries.insert_trip(
                    connection,
                    trip_id,
                    user.id,
                    title=trip.title,
                    travel_mode=trip.travel_mode,
                    depart_at=trip.depart_at,
                    options_json=trip.options.model_dump_json(),
                    is_public=trip.is_public,
                )
            except asyncpg.ForeignKeyViolationError as error:
                raise UnauthorizedError("This account no longer exists.") from error
            if is_new:
                await _insert_stops(connection, trip_id, trip.stops)
            return await _load_trip(connection, trip_id, user), not is_new


async def _insert_stops(
    connection: Connection,
    trip_id: uuid.UUID,
    stops: Sequence[TripStopInput],
    current: Iterable[asyncpg.Record] = (),
) -> None:
    known = {
        row["google_place_id"]: row
        for row in current
        if row["coords_source"] == CoordsSource.GOOGLE
    }
    rows = [_to_row(stop, known.get(stop.google_place_id)) for stop in stops]
    try:
        await queries.insert_stops(connection, trip_id, rows)
    # An unknown place also has no position, which a check constraint may refuse first.
    except (asyncpg.ForeignKeyViolationError, asyncpg.CheckViolationError) as error:
        raise UnprocessableError(
            "A stop refers to a curated place that does not exist.", code="unknown_place"
        ) from error


def _to_row(stop: TripStopInput, known: asyncpg.Record | None) -> queries.StopRow:
    """Build the row of a stop. ``known`` is the trip's current stop at the same Google place.

    Sending a Google position back unchanged must not extend its 30 days, so it keeps the
    date on which it was fetched.
    """
    lat, lng, fetched_at = stop.lat, stop.lng, None
    if stop.coords_source is CoordsSource.GOOGLE:
        if known and (lat is None or (lat, lng) == (known["lat"], known["lng"])):
            lat, lng, fetched_at = known["lat"], known["lng"], known["coords_fetched_at"]
        elif lat is not None:
            fetched_at = datetime.now(UTC)
    return queries.StopRow(
        label=stop.label,
        lat=lat,
        lng=lng,
        google_place_id=stop.google_place_id,
        place_id=stop.place_id,
        dwell_minutes=stop.dwell_minutes,
        coords_source=stop.coords_source,
        coords_fetched_at=fetched_at,
    )


async def _load_trip(connection: Connection, trip_id: uuid.UUID, user: User) -> Trip:
    row = await queries.fetch_trip(connection, trip_id)
    if row is None:
        raise NotFoundError("This trip does not exist.")
    require_owner(row["user_id"], user)
    stops = await queries.fetch_stops(connection, trip_id)
    return Trip(**_summary_fields(row), stops=[TripStop(**stop) for stop in stops])


def _summary_fields(row: asyncpg.Record) -> dict[str, Any]:
    fields = dict(row)
    del fields["user_id"]
    # The app may also write this JSON column through Supabase, where only its outer type is
    # checked. Unexpected content must not make the trip unreadable.
    try:
        fields["options"] = TripOptions.model_validate_json(fields["options"])
    except ValidationError:
        logger.warning("trip.options_invalid")
        fields["options"] = TripOptions()
    return fields


def _encode_cursor(trip: TripSummary) -> str:
    return base64.urlsafe_b64encode(_CURSOR.dump_json((trip.updated_at, trip.id))).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        return _CURSOR.validate_json(base64.urlsafe_b64decode(cursor.encode("ascii")))
    # binascii.Error, UnicodeError and ValidationError are all ValueErrors.
    except ValueError as error:
        raise BadRequestError("The cursor is not valid.", code="invalid_cursor") from error
