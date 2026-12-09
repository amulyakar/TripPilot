"""The access token gains an optional `sid` claim; nothing else about it changes."""

import jwt
import pytest

from agentflow.auth.tokens import (
    create_access_token,
    decode_access_token,
    new_refresh_token,
)
from agentflow.config import get_settings


def test_sid_round_trips():
    claims = decode_access_token(create_access_token("u1", "user", "sess-123"))
    assert claims.sub == "u1"
    assert claims.role == "user"
    assert claims.sid == "sess-123"


def test_a_token_without_a_session_still_decodes_with_sid_none():
    claims = decode_access_token(create_access_token("u1", "admin"))
    assert claims.sid is None
    assert claims.role == "admin"


def test_lifetime_is_still_fifteen_minutes():
    claims = decode_access_token(create_access_token("u1", "user", "s"))
    assert claims.exp - claims.iat == 15 * 60


def test_sid_is_a_plain_extra_claim():
    token = create_access_token("u1", "user", "abc")
    payload = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    assert set(payload) == {"sub", "role", "jti", "iat", "exp", "sid"}
    without = jwt.decode(
        create_access_token("u1", "user"), get_settings().jwt_secret, algorithms=["HS256"]
    )
    assert "sid" not in without


def test_tampering_with_the_sid_invalidates_the_token():
    token = create_access_token("u1", "user", "abc")
    header, payload, signature = token.split(".")
    forged = jwt.encode(
        {**jwt.decode(token, options={"verify_signature": False}), "sid": "other"},
        "z" * 40,
        algorithm="HS256",
    )
    from agentflow.errors import InvalidCredentialsError

    with pytest.raises(InvalidCredentialsError):
        decode_access_token(forged)
    assert header and payload and signature


def test_refresh_tokens_are_random_and_only_the_hash_is_derivable():
    raw1, hash1 = new_refresh_token()
    raw2, hash2 = new_refresh_token()
    assert raw1 != raw2
    assert hash1 != hash2
    assert len(hash1) == 64
    assert raw1 not in hash1
