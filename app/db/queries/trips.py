"""
Module: trips.py

Description:
    SQL for trips. The backend role bypasses row level security, so callers must
    check the owner these queries return.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

from app.db.pool import Connection


async def fetch_trip_owner(connection: Connection, trip_id: uuid.UUID) -> uuid.UUID | None:
    """Return the owner of a trip, or None if the trip does not exist."""
    owner: uuid.UUID | None = await connection.fetchval(
        "select user_id from public.trips where id = $1", trip_id
    )
    return owner
