"""
Module: ratelimit.py

Description:
    Rate limits shared by all instances through Redis. Endpoints declare a group;
    this module decides which windows apply and what happens when Redis is down.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-21
"""

import asyncio
import hashlib
import ipaddress
import math
import random
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import partial

from fastapi import Request
from upstash_ratelimit import FixedWindow, SlidingWindow
from upstash_ratelimit.asyncio import Ratelimit
from upstash_ratelimit.limiter import Response as LimitResult

from app.core.config import Settings
from app.core.errors import ProviderQuotaError, RateLimitedError, ServiceUnavailableError
from app.core.logging import get_logger
from app.core.metrics import count
from app.core.redis import RedisGuard, RedisUnavailableError
from app.core.security import CurrentUser, OptionalUser, User

logger = get_logger(__name__)

_MINUTE_S = 60
_HOUR_S = 3_600
_DAY_S = 86_400
_SCAN_COUNT = 1_000
_PACE_TRIES = 3


class Group(StrEnum):
    """Endpoint groups with their own limits. ``DEFAULT`` has only the global limit."""

    ROUTES = "routes"
    AUTOCOMPLETE = "autocomplete"
    PLACE_DETAILS = "place-details"
    DISCOVER = "discover"
    EXPLORE = "explore"
    WEATHER = "weather"
    WEATHER_SUMMARIES = "weather-summaries"
    WRITES = "writes"
    DELETION_CODE = "deletion-code"
    DELETION = "deletion"
    DEFAULT = "default"


# Every other group requires sign-in.
_OPEN_TO_GUESTS = frozenset({Group.DISCOVER, Group.EXPLORE, Group.WEATHER, Group.WEATHER_SUMMARIES})


@dataclass(frozen=True, slots=True)
class Policy:
    """Limits of one group."""

    signed_in: tuple[Ratelimit, ...]
    anonymous: tuple[Ratelimit, ...] = ()
    # For the web page, where the email address is known but not proven.
    per_email: tuple[Ratelimit, ...] = ()
    # Paid calls and guesses of a code must not run without a working limit; everything else
    # should stay up.
    fail_closed: bool = False


class RateLimiter:
    """Applies the limits of a group, then the global limit that protects the budget."""

    def __init__(self, guard: RedisGuard, settings: Settings) -> None:
        """Build the limiters from settings."""
        self._guard = guard

        def per_minute(name: str, limit: int) -> Ratelimit:
            return Ratelimit(guard.client, SlidingWindow(limit, _MINUTE_S), prefix=f"rl:{name}")

        def per_hour(name: str, limit: int) -> Ratelimit:
            return Ratelimit(guard.client, SlidingWindow(limit, _HOUR_S), prefix=f"rl:{name}")

        def for_everyone(name: str, limit: int) -> Policy:
            own = (per_minute(name, limit),)
            return Policy(signed_in=own, anonymous=own)

        def deletion(name: str, limit: int) -> Policy:
            own = (per_hour(name, limit),)
            web = (per_hour(f"{name}-web", settings.rate_limit_deletion_web_per_hour),)
            return Policy(signed_in=own, anonymous=web, per_email=own, fail_closed=True)

        self._policies = {
            Group.ROUTES: Policy(
                signed_in=(per_minute("routes", settings.rate_limit_routes_per_minute),),
                fail_closed=True,
            ),
            Group.AUTOCOMPLETE: Policy(
                (per_minute("autocomplete", settings.rate_limit_autocomplete_per_minute),)
            ),
            Group.PLACE_DETAILS: Policy(
                (per_minute("place-details", settings.rate_limit_place_details_per_minute),)
            ),
            Group.DISCOVER: Policy(
                (per_minute("discover", settings.rate_limit_discover_per_minute),),
                (per_minute("discover", settings.rate_limit_discover_anonymous_per_minute),),
            ),
            Group.EXPLORE: for_everyone("explore", settings.rate_limit_explore_per_minute),
            Group.WEATHER: for_everyone("weather", settings.rate_limit_weather_per_minute),
            Group.WEATHER_SUMMARIES: for_everyone(
                "weather-summaries", settings.rate_limit_weather_summaries_per_minute
            ),
            Group.WRITES: Policy((per_minute("writes", settings.rate_limit_writes_per_minute),)),
            Group.DELETION_CODE: deletion(
                "deletion-code", settings.rate_limit_deletion_codes_per_hour
            ),
            Group.DELETION: deletion("deletion", settings.rate_limit_deletions_per_hour),
            Group.DEFAULT: Policy(()),
        }
        self._global = Ratelimit(
            guard.client, FixedWindow(settings.rate_limit_global_per_minute, _MINUTE_S), "rl:global"
        )

    async def check(
        self, group: Group, user: User | None, ip: str, *, email: str | None = None
    ) -> dict[str, str]:
        """Count one request and return the ``RateLimit-*`` headers for the response.

        ``email`` adds the limits per address of a person who is not signed in.

        The caller's own limits are checked before the global one, so a blocked caller
        cannot use up the shared budget.

        Raises:
            RateLimitedError: If a limit is reached.
            ServiceUnavailableError: If Redis is down and the group fails closed.
        """
        policy = self._policies[group]
        if user:
            limits = [(limit, str(user.id)) for limit in policy.signed_in]
        else:
            limits = [(limit, ip) for limit in policy.anonymous]
            if email is not None:
                limits += [(limit, _email_identity(email)) for limit in policy.per_email]
        tightest: LimitResult | None = None
        try:
            for limit, identity in limits:
                result = await self._count(limit, identity)
                if not result.allowed:
                    raise _rejected(group, "caller", result)
                if tightest is None or result.remaining < tightest.remaining:
                    tightest = result
            shared = await self._count(self._global, "all")
            if not shared.allowed:
                raise _rejected(group, "global", shared)
        except RedisUnavailableError:
            logger.warning("rate_limit.unavailable", group=group, fail_closed=policy.fail_closed)
            if policy.fail_closed:
                raise _unavailable() from None
        return _headers(tightest) if tightest else {}

    async def forget(self, user_id: uuid.UUID, email: str | None) -> None:
        """Delete the counters of a deleted account.

        An outage is ignored, because every counter expires within a day anyway.
        """
        client = self._guard.client
        identities = [str(user_id)] + ([_email_identity(email)] if email else [])
        try:
            for identity in identities:
                cursor = None
                while cursor != 0:
                    pattern = f"rl:*:{identity}:*"
                    scan = partial(client.scan, cursor or 0, match=pattern, count=_SCAN_COUNT)
                    cursor, keys = await self._guard.run(scan)
                    if keys:
                        await self._guard.run(partial(client.delete, *keys))
        except RedisUnavailableError:
            logger.warning("rate_limit.counters_kept")

    async def _count(self, limit: Ratelimit, identity: str) -> LimitResult:
        return await self._guard.run(lambda: limit.limit(identity))


class CreditBudget:
    """Limits what the map provider's calls may cost, per user and in total, per UTC day.

    A refused call still counts, so an expensive one can end the day a little early.
    """

    def __init__(self, guard: RedisGuard, settings: Settings) -> None:
        """Build the two counters from settings."""
        self._guard = guard
        # The name keeps the pattern of the other counters, so RateLimiter.forget clears it.
        self._per_user = Ratelimit(
            guard.client,
            FixedWindow(settings.geoapify_credits_per_user_per_day, _DAY_S),
            prefix="rl:credits",
        )
        self._shared = Ratelimit(
            guard.client, FixedWindow(settings.geoapify_credits_per_day, _DAY_S), "rl:credits-total"
        )

    async def spend(self, user_id: uuid.UUID, credits: int) -> None:
        """Reserve the credits of one call before it is made.

        Raises:
            RateLimitedError: If the user's credits of the day are used up.
            ProviderQuotaError: If the credits of the day are used up for everyone.
            ServiceUnavailableError: If Redis is down, because calls must not run unlimited.
        """
        try:
            own = await self._guard.run(lambda: self._per_user.limit(str(user_id), credits))
            if not own.allowed:
                raise _rejected("credits", "caller", own)
            shared = await self._guard.run(lambda: self._shared.limit("all", credits))
        except RedisUnavailableError:
            logger.warning("rate_limit.unavailable", group="credits", fail_closed=True)
            raise _unavailable() from None
        if not shared.allowed:
            logger.error("provider.budget_exhausted")
            raise ProviderQuotaError(
                "Map searches and routes are used up for today. Try again tomorrow.",
                headers={"Retry-After": str(_seconds_until(shared.reset))},
            )


class ProviderPace:
    """Keeps all instances together below the requests per second that a provider allows."""

    def __init__(self, guard: RedisGuard, name: str, per_second: int) -> None:
        """Count under a name of its own.

        At the border of two seconds, up to twice ``per_second`` requests can come together.
        """
        self._guard = guard
        self._limit = Ratelimit(guard.client, FixedWindow(per_second, 1), prefix=f"rl:{name}")

    async def wait(self) -> bool:
        """Wait for a free place. False if there is none soon, or if Redis is down."""
        try:
            for _ in range(_PACE_TRIES):
                result = await self._guard.run(lambda: self._limit.limit("all"))
                if result.allowed:
                    return True
                jitter = random.uniform(0, 0.2)  # noqa: S311  # jitter, not security
                await asyncio.sleep(max(0.0, result.reset - time.time()) + jitter)
        except RedisUnavailableError:
            logger.warning("rate_limit.unavailable", group="provider-pace", fail_closed=True)
        return False


def _unavailable() -> ServiceUnavailableError:
    return ServiceUnavailableError(
        "This is paused because usage limits cannot be checked. Try again shortly.",
        code="rate_limiter_unavailable",
        headers={"Retry-After": "10"},
    )


def _email_identity(email: str) -> str:
    """Hash an address, so that Redis never holds it in a readable form."""
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


def _seconds_until(reset: float) -> int:
    return max(1, math.ceil(reset - time.time()))


def _headers(result: LimitResult) -> dict[str, str]:
    return {
        "RateLimit-Limit": str(result.limit),
        "RateLimit-Remaining": str(result.remaining),
        "RateLimit-Reset": str(_seconds_until(result.reset)),
    }


def _rejected(group: str, scope: str, result: LimitResult) -> RateLimitedError:
    logger.info("rate_limit.rejected", group=group, scope=scope)
    count("rate_limited")
    seconds = _seconds_until(result.reset)
    return RateLimitedError(
        f"Try again in {seconds} seconds.",
        headers={**_headers(result), "Retry-After": str(seconds)},
    )


def client_ip(request: Request, *, behind_vercel: bool) -> str:
    """Return the caller's address for anonymous limits.

    Forwarded headers can be forged by anyone who reaches the server directly, so they are
    read only on Vercel, whose proxy overwrites them. IPv6 callers are grouped by /64,
    because one customer usually controls that whole range.
    """
    peer = request.client.host if request.client else ""
    if behind_vercel:
        forwarded = request.headers.get("x-vercel-forwarded-for", "")
        peer = forwarded.split(",")[0].strip() or peer
    try:
        address = ipaddress.ip_address(peer)
    except ValueError:
        return "unknown"
    if address.version == 6:
        return str(ipaddress.ip_network(f"{address}/64", strict=False).network_address)
    return str(address)


def rate_limit(group: Group) -> Callable[..., Awaitable[None]]:
    """Create the dependency that limits an endpoint.

    Only discovery, explore and weather are open to anonymous callers. Every other group requires
    sign-in first, so a missing token is answered with 401 and not with a limit.
    """

    async def check(request: Request, user: User | None) -> None:
        state = request.app.state
        ip = client_ip(request, behind_vercel=state.settings.vercel)
        # The middleware adds these to the response, including error responses.
        request.state.response_headers = await state.rate_limiter.check(group, user, ip)

    async def for_anyone(request: Request, user: OptionalUser) -> None:
        await check(request, user)

    async def for_users(request: Request, user: CurrentUser) -> None:
        await check(request, user)

    return for_anyone if group in _OPEN_TO_GUESTS else for_users
