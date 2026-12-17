"""
Module: test_auth.py

Description:
    Token verification through the real dependency and a mocked key endpoint.

Author: ChamathDilshanC
Created: 2026-12-17
Last Modified: 2026-12-17
"""

import base64
import json
import time
import uuid

import jwt
import pytest

from app.core.errors import ForbiddenError
from app.core.security import CurrentUser, OptionalUser, User, require_owner
from tests.tokens import Signer


@pytest.fixture
def whoami(app):
    @app.get("/whoami")
    async def required(user: CurrentUser) -> str:
        return str(user.id)

    @app.get("/maybe")
    async def optional(user: OptionalUser) -> str:
        return str(user.id) if user else "anonymous"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_valid_token_identifies_the_user(client, whoami, signer):
    user_id = str(uuid.uuid4())
    response = await client.get("/whoami", headers=_bearer(signer.token(sub=user_id)))
    assert (response.status_code, response.json()) == (200, user_id)


async def test_missing_token_gets_401_with_challenge(client, whoami):
    response = await client.get("/whoami")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["type"] == "unauthorized"


@pytest.mark.parametrize(
    "claims",
    [
        {"exp": int(time.time()) - 60},
        {"aud": "anon"},
        {"iss": "https://other.supabase.test/auth/v1"},
        {"sub": "not-a-uuid"},
        {"drop": "exp"},
        {"drop": "sub"},
    ],
    ids=["expired", "audience", "issuer", "subject", "no-expiry", "no-subject"],
)
async def test_bad_claims_get_401(client, whoami, signer, claims):
    response = await client.get("/whoami", headers=_bearer(signer.token(**claims)))
    assert response.status_code == 401


async def test_token_signed_by_another_key_gets_401(client, whoami, signer):
    forged = Signer(kid=signer.kid).token()
    assert (await client.get("/whoami", headers=_bearer(forged))).status_code == 401


async def test_unsigned_token_gets_401(client, whoami, signer):
    def encode(part: dict[str, object]) -> str:
        return base64.urlsafe_b64encode(json.dumps(part).encode()).rstrip(b"=").decode()

    payload = jwt.decode(signer.token(), options={"verify_signature": False})
    token = f"{encode({'alg': 'none', 'kid': signer.kid})}.{encode(payload)}."
    assert (await client.get("/whoami", headers=_bearer(token))).status_code == 401


async def test_symmetric_algorithm_gets_401(client, whoami, signer):
    payload = jwt.decode(signer.token(), options={"verify_signature": False})
    token = jwt.encode(payload, "k" * 32, algorithm="HS256", headers={"kid": signer.kid})
    assert (await client.get("/whoami", headers=_bearer(token))).status_code == 401


async def test_garbage_token_gets_401(client, whoami, jwks):
    assert (await client.get("/whoami", headers=_bearer("abc"))).status_code == 401


async def test_keys_are_fetched_once(client, whoami, signer, jwks):
    for _ in range(3):
        await client.get("/whoami", headers=_bearer(signer.token()))
    assert jwks.fetches == 1


async def test_rotated_key_is_picked_up_after_the_cooldown(
    app, client, whoami, signer, jwks, monkeypatch
):
    await client.get("/whoami", headers=_bearer(signer.token()))
    new = Signer(kid="key-2")
    jwks.signers.append(new)
    assert (await client.get("/whoami", headers=_bearer(new.token()))).status_code == 401
    assert jwks.fetches == 1
    monkeypatch.setattr(app.state.token_verifier._jwks, "cooldown_duration", 0)
    assert (await client.get("/whoami", headers=_bearer(new.token()))).status_code == 200
    assert jwks.fetches == 2


async def test_unreachable_key_endpoint_gets_503(client, whoami, signer, jwks):
    jwks.down = True
    response = await client.get("/whoami", headers=_bearer(signer.token()))
    assert (response.status_code, response.json()["type"]) == (503, "auth_unavailable")


async def test_optional_user_falls_back_to_anonymous(client, whoami, signer, jwks):
    user_id = str(uuid.uuid4())
    valid, expired = signer.token(sub=user_id), signer.token(exp=1)
    assert (await client.get("/maybe")).json() == "anonymous"
    assert (await client.get("/maybe", headers=_bearer(valid))).json() == user_id
    assert (await client.get("/maybe", headers=_bearer(expired))).json() == "anonymous"


async def test_token_never_reaches_the_logs(client, whoami, signer, caplog):
    token = signer.token(aud="anon")
    await client.get("/whoami", headers=_bearer(token))
    assert token not in caplog.text


def test_only_the_owner_passes():
    user = User(id=uuid.uuid4(), role="authenticated")
    require_owner(user.id, user)
    with pytest.raises(ForbiddenError):
        require_owner(uuid.uuid4(), user)
