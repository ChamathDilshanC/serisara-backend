"""
Module: tokens.py

Description:
    Signs test tokens with locally generated keys and serves the matching key set.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import json
import time
import uuid
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import ec

ISSUER = "https://project.supabase.test/auth/v1"


class Signer:
    """One ES256 key pair, as Supabase would hold."""

    def __init__(self, kid: str = "key-1") -> None:
        self.kid = kid
        self.private_key = ec.generate_private_key(ec.SECP256R1())

    @property
    def jwk(self) -> dict[str, Any]:
        public = jwt.algorithms.ECAlgorithm.to_jwk(self.private_key.public_key())
        return {**json.loads(public), "kid": self.kid, "alg": "ES256", "use": "sig"}

    def token(self, *, drop: str | None = None, **claims: Any) -> str:
        """Return a token that is valid unless a claim is overridden or dropped."""
        payload = {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "iss": ISSUER,
            "role": "authenticated",
            "exp": int(time.time()) + 3600,
            **claims,
        }
        if drop:
            del payload[drop]
        return jwt.encode(payload, self.private_key, algorithm="ES256", headers={"kid": self.kid})


class SignedIn:
    """A signed-in caller."""

    def __init__(self, signer: Signer, user_id: uuid.UUID | None = None) -> None:
        self.user_id = user_id or uuid.uuid4()
        self.headers = {"Authorization": f"Bearer {signer.token(sub=str(self.user_id))}"}
