"""
Module: trips.py

Description:
    Business rules for trips.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

from app.core.errors import NotFoundError
from app.core.security import User, require_owner
from app.db.pool import Connection
from app.db.queries import trips as queries


async def ensure_trip_owner(connection: Connection, trip_id: uuid.UUID, user: User) -> None:
    """Allow access to a trip only for its owner.

    Public trips are no exception: they are shared through Supabase, not through this API.

    Raises:
        NotFoundError: If the trip does not exist.
        ForbiddenError: If it belongs to someone else.
    """
    owner_id = await queries.fetch_trip_owner(connection, trip_id)
    if owner_id is None:
        raise NotFoundError("This trip does not exist.")
    require_owner(owner_id, user)
