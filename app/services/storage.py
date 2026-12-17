"""
Module: storage.py

Description:
    Creates signed download links and deletes files through the Supabase Storage API.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

from collections.abc import Sequence
from typing import Any

import httpx
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.core.config import Settings
from app.core.errors import ServiceUnavailableError
from app.core.logging import get_logger

logger = get_logger(__name__)

_TIMEOUT_S = 6.0


class _SignedItem(BaseModel):
    path: str | None = None
    # Null if the file does not exist.
    signed_url: str | None = Field(default=None, alias="signedURL")


_ITEMS = TypeAdapter(list[_SignedItem])


class StorageService:
    """Signs files with the service role key, which never leaves the server."""

    def __init__(self, http: httpx.AsyncClient, settings: Settings) -> None:
        """Use a shared HTTP client."""
        self._http = http
        self._base = f"{settings.supabase_base_url}/storage/v1"
        self._key = settings.supabase_service_role_key

    async def sign(self, bucket: str, paths: Sequence[str], expires_in_s: int) -> dict[str, str]:
        """Return a signed URL per path. Files that do not exist are left out.

        Raises:
            ServiceUnavailableError: If the storage service fails.
        """
        if not paths:
            return {}
        body = {"expiresIn": expires_in_s, "paths": list(paths)}
        content = await self._request("sign", "POST", f"/object/sign/{bucket}", body)
        try:
            items = _ITEMS.validate_json(content)
        except ValidationError as error:
            raise _failed("sign", error) from error
        signed = {
            item.path: self._base + item.signed_url
            for item in items
            if item.path and item.signed_url
        }
        if missing := len(set(paths)) - len(signed):
            logger.warning("storage.files_missing", bucket=bucket, count=missing)
        return signed

    async def remove(self, bucket: str, paths: Sequence[str]) -> None:
        """Delete files. Those that do not exist are ignored.

        Raises:
            ServiceUnavailableError: If the storage service fails.
        """
        # Deleting the rows in Postgres instead would leave the files behind.
        await self._request("remove", "DELETE", f"/object/{bucket}", {"prefixes": list(paths)})

    async def _request(self, operation: str, method: str, path: str, body: dict[str, Any]) -> bytes:
        key = self._key.get_secret_value()
        try:
            response = await self._http.request(
                method,
                self._base + path,
                headers={"Authorization": f"Bearer {key}", "apikey": key},
                json=body,
                timeout=_TIMEOUT_S,
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise _failed(operation, error) from error
        return response.content


def _failed(operation: str, error: Exception) -> ServiceUnavailableError:
    status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
    logger.error(f"storage.{operation}_failed", error=type(error).__name__, status=status)
    return ServiceUnavailableError(
        "Files are unavailable. Try again shortly.", code="storage_unavailable"
    )
