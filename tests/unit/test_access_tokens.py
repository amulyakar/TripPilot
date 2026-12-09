import time

import pytest

from agentflow.auth.tokens import create_access_token, decode_access_token
from agentflow.errors import InvalidCredentialsError


def test_roundtrip_preserves_subject_and_role():
    claims = decode_access_token(create_access_token("u1", "admin"))
    assert claims.sub == "u1"
    assert claims.role == "admin"
    assert claims.jti


def test_each_token_has_a_unique_jti():
    a = decode_access_token(create_access_token("u1", "user"))
    b = decode_access_token(create_access_token("u1", "user"))
    assert a.jti != b.jti


def test_tampered_signature_rejected():
    token = create_access_token("u1", "user")
    with pytest.raises(InvalidCredentialsError):
        decode_access_token(token[:-3] + "aaa")


def test_expired_token_rejected(monkeypatch):
    monkeypatch.setattr(
        "agentflow.auth.tokens._now_ts", lambda: int(time.time()) - 3600
    )
    token = create_access_token("u1", "user")
    monkeypatch.undo()
    with pytest.raises(InvalidCredentialsError):
        decode_access_token(token)


@pytest.mark.parametrize("garbage", ["not.a.jwt", "", "aaaa", "a.b.c"])
def test_garbage_rejected(garbage):
    with pytest.raises(InvalidCredentialsError):
        decode_access_token(garbage)


def test_token_signed_with_other_secret_rejected(monkeypatch):
    token = create_access_token("u1", "user")
    import agentflow.auth.tokens as mod

    monkeypatch.setattr(mod, "_secret", lambda: "z" * 40)
    with pytest.raises(InvalidCredentialsError):
        decode_access_token(token)


def test_iat_and_exp_reflect_configured_lifetime():
    claims = decode_access_token(create_access_token("u1", "user"))
    assert claims.exp - claims.iat == 15 * 60
