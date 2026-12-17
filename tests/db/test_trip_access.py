"""
Module: test_trip_access.py

Description:
    Trip ownership against the real table.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

import pytest

from app.core.errors import ForbiddenError, NotFoundError
from app.core.security import User
from app.services.trips import ensure_trip_owner


async def test_owner_passes_others_are_refused_and_missing_is_404(sandbox):
    owner = User(id=await sandbox.add_user(), role="authenticated")
    other = User(id=await sandbox.add_user(), role="authenticated")
    trip = await sandbox.add_trip(owner.id, public=True)
    await ensure_trip_owner(sandbox.connection, trip, owner)
    with pytest.raises(ForbiddenError):
        await ensure_trip_owner(sandbox.connection, trip, other)
    with pytest.raises(NotFoundError):
        await ensure_trip_owner(sandbox.connection, uuid.uuid4(), owner)
