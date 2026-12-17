"""
Module: google.py

Description:
    HTTP client for Google Maps Platform web services: timeouts, one retry,
    field masks and error mapping.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
import random
import time
from typing import Any

import httpx
from pydantic import SecretStr

from app.core.errors import ProviderError, ProviderQuotaError
from app.core.logging import get_logger

logger = get_logger(__name__)

_ATTEMPT_TIMEOUT_S = 6.0
# Leaves room for the rest of the request within the 10 s promised to clients.
_TOTAL_TIMEOUT_S = 9.0
_MAX_ATTEMPTS = 2


class GoogleRejectedError(ProviderError):
    """Google refused the request with a 4xx status, so a retry cannot help."""

    def __init__(self, http_status: int) -> None:
        """Keep the status for callers that can interpret it."""
        super().__init__("The map provider refused the request.")
        self.http_status = http_status


class GoogleClient:
    """Sends authenticated requests with a field mask."""

    def __init__(self, http: httpx.AsyncClient, api_key: SecretStr) -> None:
        """Use a shared HTTP client and the server key."""
        self._http = http
        self._api_key = api_key

    async def request(
        self,
        operation: str,
        method: str,
        url: str,
        *,
        field_mask: str,
        json: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> Any:
        """Call an endpoint and return its decoded JSON.

        Timeouts, connection errors and 5xx answers are retried once with jitter, within a
        total time budget. All operations used here are read-only, so a retry is safe.

        Args:
            operation: Name used in logs.
            method: HTTP method.
            url: Endpoint without query string.
            field_mask: Fields to return. It also decides the billing tier.
            json: Request body.
            params: Query parameters.

        Raises:
            ProviderQuotaError: On 429.
            GoogleRejectedError: On any other 4xx.
            ProviderError: If no usable answer arrives in time.
        """
        headers = {
            "X-Goog-Api-Key": self._api_key.get_secret_value(),
            "X-Goog-FieldMask": field_mask,
        }
        deadline = time.monotonic() + _TOTAL_TIMEOUT_S
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            started = time.monotonic()
            outcome = "error"
            try:
                async with asyncio.timeout(min(_ATTEMPT_TIMEOUT_S, deadline - started)):
                    response = await self._http.request(
                        method, url, headers=headers, json=json, params=params, timeout=None
                    )
                outcome = str(response.status_code)
                if response.status_code < 500:
                    return self._decode(operation, response)
            except (TimeoutError, httpx.TransportError) as error:
                outcome = type(error).__name__
            finally:
                logger.info(
                    "provider.call",
                    provider="google",
                    operation=operation,
                    outcome=outcome,
                    attempt=attempt,
                    duration_ms=round((time.monotonic() - started) * 1000, 1),
                )
            if attempt < _MAX_ATTEMPTS:
                await asyncio.sleep(random.uniform(0.05, 0.25))  # noqa: S311  # jitter, not security
        raise ProviderError("The map provider did not answer. Try again shortly.")

    @staticmethod
    def _decode(operation: str, response: httpx.Response) -> Any:
        if response.status_code == 429:
            logger.error("provider.quota_exhausted", provider="google", operation=operation)
            raise ProviderQuotaError("The map provider's quota is used up. Try again later.")
        if not response.is_success:
            raise GoogleRejectedError(response.status_code)
        try:
            return response.json()
        except ValueError as error:
            raise ProviderError("The map provider sent an unreadable answer.") from error
