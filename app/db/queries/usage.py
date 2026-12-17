"""
Module: usage.py

Description:
    SQL for the log of billable provider calls.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid
from collections.abc import Sequence

from app.db.pool import Connection


async def insert_usage(
    connection: Connection,
    user_id: uuid.UUID | None,
    endpoint: str,
    events: Sequence[tuple[str, int]],
) -> None:
    """Insert one row per (SKU, units) pair with a single statement."""
    await connection.execute(
        """
        insert into public.api_usage (user_id, endpoint, provider_sku, units)
        select $1, $2, sku, units from unnest($3::text[], $4::int[]) as event (sku, units)
        """,
        user_id,
        endpoint,
        [sku for sku, _ in events],
        [units for _, units in events],
    )
