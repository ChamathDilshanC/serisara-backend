"""
Module: supabase_auth.py

Description:
    The three calls to Supabase Auth that account deletion needs: send a code, check
    it, and remove the user.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
import random
import uuid
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.errors import RateLimitedError, ServiceUnavailableError, UnprocessableError
from app.core.logging import get_logger

logger = get_logger(__name__)

_TIMEOUT_S = 6.0
# Supabase waits one minute between two emails to the same address by default.
_RETRY_AFTER_S = 60


class _User(BaseModel):
    id: uuid.UUID


class _Session(BaseModel):
    user: _User


class SupabaseAuth:
    """Talks to Supabase Auth with the service role key, which never leaves the server."""

    def __init__(self, http: httpx.AsyncClient, settings: Settings) -> None:
        """Use a shared HTTP client."""
        self._http = http
        self._base = f"{settings.supabase_base_url}/auth/v1"
        self._key = settings.supabase_service_role_key

    async def send_code(self, email: str) -> bool:
        """Email a one-time code to an existing user.

        Returns:
            False if no user has this address. Never tell a caller who is not signed in.

        Raises:
            RateLimitedError: If Supabase refuses another email for now.
            ServiceUnavailableError: If Supabase fails.
        """
        response = await self._request(
            "send_code", "POST", "/otp", {"email": email, "create_user": False}
        )
        if response.is_success:
            return True
        if _reason(response) in {"otp_disabled", "user_not_found"}:
            return False
        raise self._failed("send_code", response)

    async def verify_code(self, email: str, code: str) -> uuid.UUID:
        """Use up a code and return the ID of its user.

        Supabase opens a session for it. Its tokens are dropped here, and the session ends
        with the user.

        Raises:
            UnprocessableError: If the code is wrong, used, expired, or the address unknown.
            RateLimitedError: If Supabase refuses further tries for now.
            ServiceUnavailableError: If Supabase fails.
        """
        body = {"type": "email", "email": email, "token": code}
        response = await self._request("verify_code", "POST", "/verify", body)
        if response.is_success:
            try:
                return _Session.model_validate_json(response.content).user.id
            except ValidationError as error:
                raise self._failed("verify_code", response) from error
        if _reason(response) in {"otp_expired", "user_not_found", "validation_failed"}:
            raise UnprocessableError("The code is wrong or has expired.", code="invalid_code")
        raise self._failed("verify_code", response)

    async def delete_user(self, user_id: uuid.UUID) -> None:
        """Remove a user with their sessions and sign-in methods. A missing user is fine.

        Raises:
            ServiceUnavailableError: If Supabase fails twice.
        """
        path = f"/admin/users/{user_id}"
        try:
            response = await self._request("delete_user", "DELETE", path)
        except ServiceUnavailableError:
            response = None
        if response is None or response.is_server_error:
            # Safe to repeat, and giving up here leaves an account without data.
            await asyncio.sleep(random.uniform(0.05, 0.25))  # noqa: S311  # jitter, not a secret
            response = await self._request("delete_user", "DELETE", path)
        if not response.is_success and response.status_code != httpx.codes.NOT_FOUND:
            raise self._failed("delete_user", response)

    async def _request(
        self, operation: str, method: str, path: str, body: dict[str, Any] | None = None
    ) -> httpx.Response:
        key = self._key.get_secret_value()
        try:
            return await self._http.request(
                method,
                self._base + path,
                headers={"Authorization": f"Bearer {key}", "apikey": key},
                json=body,
                timeout=_TIMEOUT_S,
            )
        except httpx.HTTPError as error:
            logger.error("auth.request_failed", operation=operation, error=type(error).__name__)
            raise _unavailable() from error

    def _failed(self, operation: str, response: httpx.Response) -> Exception:
        """Map an unexpected answer. Its text is not logged, as it can contain the address."""
        if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
            logger.warning("auth.rate_limited", operation=operation, reason=_reason(response))
            return RateLimitedError(
                f"Try again in {_RETRY_AFTER_S} seconds.",
                headers={"Retry-After": str(_RETRY_AFTER_S)},
            )
        logger.error(
            "auth.request_failed",
            operation=operation,
            status=response.status_code,
            reason=_reason(response),
        )
        return _unavailable()


def _unavailable() -> ServiceUnavailableError:
    return ServiceUnavailableError(
        "Accounts are unavailable right now. Try again shortly.", code="auth_unavailable"
    )


def _reason(response: httpx.Response) -> str | None:
    """Return the machine-readable error code of an answer."""
    try:
        code = response.json().get("error_code")
    except (ValueError, AttributeError):
        return None
    return str(code)[:50] if code else None
