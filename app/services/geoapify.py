"""
Module: geoapify.py

Description:
    HTTP client for Geoapify: credit budget, timeouts, one retry and error mapping.

    Geoapify takes the key in the address only. Never log an address, or the message of an
    HTTP error, because it can quote one.

Author: ChamathDilshanC
Created: 2026-12-21
Last Modified: 2026-12-21
"""

import asyncio
import random
import time
from typing import Any

import httpx
from pydantic import BaseModel, SecretStr, ValidationError

from app.core.errors import ProviderError, ProviderQuotaError
from app.core.logging import get_logger
from app.core.metrics import count
from app.core.ratelimit import CreditBudget
from app.services.usage import UsageRecorder

logger = get_logger(__name__)

_BASE_URL = "https://api.geoapify.com"
_ATTEMPT_TIMEOUT_S = 6.0
# Leaves room for the rest of the request within the 10 s promised to clients.
_TOTAL_TIMEOUT_S = 9.0
_MAX_ATTEMPTS = 2


class GeoapifyRejectedError(ProviderError):
    """Geoapify refused the request, so a retry cannot help."""

    def __init__(self, http_status: int) -> None:
        """Keep the status for callers that can interpret it."""
        super().__init__("The map provider refused the request.")
        self.http_status = http_status


class GeoapifyClient:
    """Sends authenticated requests and keeps their cost within the budget."""

    def __init__(self, http: httpx.AsyncClient, api_key: SecretStr, budget: CreditBudget) -> None:
        """Use a shared HTTP client, the server key and the credit budget."""
        self._http = http
        self._api_key = api_key
        self._budget = budget

    async def get(
        self,
        operation: str,
        path: str,
        params: dict[str, str],
        usage: UsageRecorder,
        *,
        cost: int = 1,
    ) -> Any:
        """Call an endpoint and return its decoded JSON.

        Timeouts, connection errors and 5xx answers are retried once with jitter, within a
        total time budget. All operations used here are read-only, so a retry is safe.

        Args:
            operation: Name used in logs and in the usage record.
            path: Path of the endpoint.
            params: Query parameters without the key.
            usage: Identifies the user who pays, and receives the billable call.
            cost: Credits that Geoapify charges for the call.

        Raises:
            RateLimitedError: If the user's credits of the day are used up.
            ProviderQuotaError: If everyone's are, or on 429.
            ServiceUnavailableError: If the budget cannot be checked.
            GeoapifyRejectedError: On any other refusal.
            ProviderError: If no usable answer arrives in time.
        """
        await self._budget.spend(usage.user_id, cost)
        payload = await self._send(operation, path, params)
        usage.record(f"geoapify.{operation}", cost)
        return payload

    async def _send(self, operation: str, path: str, params: dict[str, str]) -> Any:
        query = {**params, "apiKey": self._api_key.get_secret_value()}
        deadline = time.monotonic() + _TOTAL_TIMEOUT_S
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            started = time.monotonic()
            outcome = "error"
            try:
                async with asyncio.timeout(min(_ATTEMPT_TIMEOUT_S, deadline - started)):
                    response = await self._http.get(
                        f"{_BASE_URL}{path}", params=query, timeout=None
                    )
                outcome = str(response.status_code)
                if response.status_code < 500:
                    return _decode(operation, response)
            except (TimeoutError, httpx.TransportError) as error:
                outcome = type(error).__name__
            finally:
                elapsed_ms = round((time.monotonic() - started) * 1000)
                count("provider_calls")
                count("provider_ms", elapsed_ms)
                logger.info(
                    "provider.call",
                    provider="geoapify",
                    operation=operation,
                    outcome=outcome,
                    attempt=attempt,
                    duration_ms=elapsed_ms,
                )
            if attempt < _MAX_ATTEMPTS:
                await asyncio.sleep(random.uniform(0.05, 0.25))  # noqa: S311  # jitter, not security
        raise ProviderError("The map provider did not answer. Try again shortly.")


def _decode(operation: str, response: httpx.Response) -> Any:
    status = response.status_code
    if status == 429:
        logger.error("provider.quota_exhausted", provider="geoapify", operation=operation)
        raise ProviderQuotaError("The map provider's quota is used up. Try again later.")
    if not response.is_success:
        # Refusing the key breaks everything. An unreachable point is refused as well, which
        # is normal. The provider's message is left out: it can repeat values of the request.
        log = logger.error if status in (401, 403) else logger.warning
        log("provider.rejected", provider="geoapify", operation=operation, status=status)
        raise GeoapifyRejectedError(status)
    try:
        return response.json()
    except ValueError:
        raise ProviderError("The map provider sent an unreadable answer.") from None


def parse[M: BaseModel](operation: str, payload: object, model: type[M]) -> M:
    """Validate an answer. Only the names of wrong fields are logged, never their values.

    Raises:
        ProviderError: If the answer does not have the expected shape.
    """
    try:
        return model.model_validate(payload)
    except ValidationError as error:
        fields = [".".join(map(str, item["loc"])) for item in error.errors()[:5]]
        logger.error("provider.unexpected_response", operation=operation, fields=fields)
        raise ProviderError("The map provider sent an unexpected answer.") from None
