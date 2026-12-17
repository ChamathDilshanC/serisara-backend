"""
Module: account.py

Description:
    Deletes an account with everything that belongs to it. The app and the public web
    page use the same steps. The reasons are in docs/ADR/0003-account-deletion.md.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import uuid

from app.core.cache import Cache
from app.core.errors import AppError, ServiceUnavailableError, UnauthorizedError, UnprocessableError
from app.core.logging import get_logger
from app.core.ratelimit import RateLimiter
from app.core.security import User
from app.db.pool import Database
from app.db.queries import account as queries
from app.services.storage import StorageService
from app.services.supabase_auth import SupabaseAuth
from app.services.trips import idempotency_record_key

logger = get_logger(__name__)

# Far more files than one person has, and few enough to finish in time.
_MAX_FILE_BATCHES = 10


class AccountService:
    """Sends deletion codes and deletes accounts."""

    def __init__(
        self,
        db: Database,
        cache: Cache,
        limiter: RateLimiter,
        storage: StorageService,
        auth: SupabaseAuth,
    ) -> None:
        """Use the shared clients."""
        self._db = db
        self._cache = cache
        self._limiter = limiter
        self._storage = storage
        self._auth = auth

    async def send_code(self, user: User) -> None:
        """Email a code to a signed-in user.

        Raises:
            UnauthorizedError: If the account was deleted.
            RateLimitedError: If Supabase refuses another email for now.
            ServiceUnavailableError: If the database or Supabase fails.
        """
        email = await self._email_of(user.id)
        if email is None or not await self._auth.send_code(email):
            raise UnauthorizedError("This account no longer exists.")

    async def send_code_if_known(self, email: str) -> None:
        """Email a code if the address has an account. Nothing tells the caller which is true.

        Meant to run after the response, so that its duration reveals nothing either.
        """
        try:
            await self._auth.send_code(email)
        except AppError as error:
            logger.warning("account.code_not_sent", reason=error.code)

    async def delete(self, user: User, code: str) -> None:
        """Delete the caller's account. Does nothing if it is already gone.

        Raises:
            UnprocessableError: If the code is wrong or expired.
            RateLimitedError: If Supabase refuses further tries for now.
            ServiceUnavailableError: If a step fails. The account still exists then, and the
                caller can repeat with a new code.
        """
        email = await self._email_of(user.id)
        if email is None:
            # A repeated request also finishes what the first one may have missed.
            await self._remove_traces(user.id, None)
            return
        if await self._auth.verify_code(email, code) != user.id:
            raise UnprocessableError("The code is wrong or has expired.", code="invalid_code")
        await self._erase(user.id, email)

    async def delete_by_email(self, email: str, code: str) -> None:
        """Delete the account of an address that the code proves. Raises like ``delete``."""
        await self._erase(await self._auth.verify_code(email, code), email)

    async def _erase(self, user_id: uuid.UUID, email: str) -> None:
        """Remove files, rows and the auth user, in an order that can be repeated."""
        await self._delete_files(user_id)
        async with self._db.transaction() as connection:
            trip_ids = await queries.delete_user_rows(connection, user_id)
        await self._cache.delete([idempotency_record_key(trip_id) for trip_id in trip_ids])
        await self._auth.delete_user(user_id)
        await self._remove_traces(user_id, email)
        # Deliberately without the user: the log must not outlive the account.
        logger.info("account_deleted")

    async def _delete_files(self, user_id: uuid.UUID) -> None:
        for _ in range(_MAX_FILE_BATCHES):
            async with self._db.transaction(readonly=True) as connection:
                paths = await queries.fetch_upload_paths(connection, user_id)
            if not paths:
                return
            await self._storage.remove(queries.UPLOADS_BUCKET, paths)
        logger.error("account.files_left")
        raise ServiceUnavailableError("Not all files could be deleted. Try again.")

    async def _remove_traces(self, user_id: uuid.UUID, email: str | None) -> None:
        async with self._db.transaction() as connection:
            await queries.delete_auth_traces(connection, user_id)
        await self._limiter.forget(user_id, email)

    async def _email_of(self, user_id: uuid.UUID) -> str | None:
        async with self._db.transaction(readonly=True) as connection:
            return await queries.fetch_email(connection, user_id)
