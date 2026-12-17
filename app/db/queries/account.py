"""
Module: account.py

Description:
    SQL that finds and removes everything a user has stored.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

from app.db.pool import Connection

# Files of users live here, under a folder named after the user ID. The photos of curated
# places are in another bucket and belong to Serisara, not to the admin who uploaded them.
UPLOADS_BUCKET = "user-uploads"
_FILES_PER_BATCH = 500


async def fetch_email(connection: Connection, user_id: uuid.UUID) -> str | None:
    """Return the sign-in address of a user, or None if the user is gone."""
    email: str | None = await connection.fetchval(
        "select email from auth.users where id = $1", user_id
    )
    return email


async def fetch_upload_paths(connection: Connection, user_id: uuid.UUID) -> list[str]:
    """Return some of the files a user has uploaded, at most 500."""
    rows = await connection.fetch(
        """
        select name from storage.objects
        where bucket_id = $2 and (owner_id = $1 or starts_with(name, $1 || '/'))
        order by name limit $3
        """,
        str(user_id),
        UPLOADS_BUCKET,
        _FILES_PER_BATCH,
    )
    return [row["name"] for row in rows]


async def delete_user_rows(connection: Connection, user_id: uuid.UUID) -> list[uuid.UUID]:
    """Delete all rows of a user and return the IDs of the trips among them.

    Most would also go with the auth user. They are listed here so that nothing depends on
    that, and because ``api_usage`` would keep its rows without the user. Stops go with
    their trips.
    """
    for statement in (
        "delete from public.api_usage where user_id = $1",
        "delete from public.favorites where user_id = $1",
        "delete from public.reviews where user_id = $1",
        "delete from public.place_tips where user_id = $1",
        "delete from public.profiles where id = $1",
    ):
        await connection.execute(statement, user_id)
    rows = await connection.fetch(
        "delete from public.trips where user_id = $1 returning id", user_id
    )
    return [row["id"] for row in rows]


async def delete_auth_traces(connection: Connection, user_id: uuid.UUID) -> None:
    """Delete what Supabase Auth's audit log holds about a user.

    It keeps the email address for every sign-in, and once more for the deletion itself.
    """
    await connection.execute(
        """
        delete from auth.audit_log_entries
        where payload ->> 'actor_id' = $1 or payload -> 'traits' ->> 'user_id' = $1
        """,
        str(user_id),
    )
