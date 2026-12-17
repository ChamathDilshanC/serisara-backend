"""
Module: security.py

Description:
    Verifies Supabase access tokens against the project's public keys and exposes
    the caller to endpoints. The service never holds a signing secret.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import asyncio
import uuid
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.errors import ForbiddenError, ServiceUnavailableError, UnauthorizedError
from app.core.logging import get_logger

logger = get_logger(__name__)

# Only asymmetric algorithms. Accepting HS256 would let a public key be used as a secret.
_ALGORITHMS = ["ES256", "RS256"]
_AUDIENCE = "authenticated"
_CLOCK_SKEW_S = 10
# Supabase asks consumers not to cache keys for longer than 10 minutes.
_JWKS_LIFETIME_S = 600
_JWKS_TIMEOUT_S = 3

_bearer = HTTPBearer(auto_error=False, description="Supabase access token")


@dataclass(frozen=True, slots=True)
class User:
    """The authenticated caller."""

    id: uuid.UUID
    role: str


class TokenVerifier:
    """Checks tokens of one Supabase project.

    ``PyJWKClient`` caches the key set in memory. An unknown key ID triggers a refetch,
    at most once per 30 seconds, so forged key IDs cannot flood Supabase.
    """

    def __init__(self, supabase_base_url: str) -> None:
        """Prepare the verifier. Keys are fetched on first use."""
        self._issuer = f"{supabase_base_url}/auth/v1"
        self._jwks = jwt.PyJWKClient(
            f"{self._issuer}/.well-known/jwks.json",
            lifespan=_JWKS_LIFETIME_S,
            timeout=_JWKS_TIMEOUT_S,
        )

    async def verify(self, token: str) -> User:
        """Validate signature, expiry, audience and issuer, and return the caller.

        Raises:
            UnauthorizedError: If the token is not valid.
            ServiceUnavailableError: If the public keys cannot be fetched.
        """
        try:
            # A cache miss performs blocking I/O, so it must not run on the event loop.
            return await asyncio.to_thread(self._verify, token)
        except jwt.PyJWKClientConnectionError as error:
            logger.error("auth.keys_unavailable")
            raise ServiceUnavailableError(
                "Sign-in cannot be verified right now. Try again shortly.", code="auth_unavailable"
            ) from error
        except jwt.ExpiredSignatureError as error:
            raise UnauthorizedError("The access token has expired.") from error
        except (jwt.PyJWTError, ValueError) as error:
            # The reason helps operators; telling the client would help an attacker.
            logger.info("auth.token_rejected", reason=type(error).__name__)
            raise UnauthorizedError("The access token is not valid.") from error

    def _verify(self, token: str) -> User:
        claims = jwt.decode(
            token,
            self._jwks.get_signing_key_from_jwt(token),
            algorithms=_ALGORITHMS,
            audience=_AUDIENCE,
            issuer=self._issuer,
            leeway=_CLOCK_SKEW_S,
            options={"require": ["exp", "sub", "aud", "iss"]},
        )
        return User(id=uuid.UUID(claims["sub"]), role=str(claims.get("role", "")))


Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


async def current_user(request: Request, credentials: Credentials) -> User:
    """Require a signed-in caller.

    Raises:
        UnauthorizedError: If the token is missing or not valid.
        ServiceUnavailableError: If the public keys cannot be fetched.
    """
    if credentials is None:
        raise UnauthorizedError("Send a Supabase access token as a bearer token.")
    verifier: TokenVerifier = request.app.state.token_verifier
    return await verifier.verify(credentials.credentials)


async def current_user_optional(request: Request, credentials: Credentials) -> User | None:
    """Return the caller if a valid token was sent, otherwise None.

    Public endpoints keep working with an expired token or during a sign-in outage; the
    caller is then treated as anonymous.
    """
    if credentials is None:
        return None
    try:
        return await current_user(request, credentials)
    except (UnauthorizedError, ServiceUnavailableError):
        return None


CurrentUser = Annotated[User, Depends(current_user)]
OptionalUser = Annotated[User | None, Depends(current_user_optional)]


def require_owner(owner_id: uuid.UUID, user: User) -> None:
    """Stop a user from acting on someone else's resource.

    Raises:
        ForbiddenError: If the user is not the owner.
    """
    if owner_id != user.id:
        raise ForbiddenError("This resource belongs to another user.")
