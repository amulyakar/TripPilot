import pytest

from agentflow.auth.passwords import (
    hash_password,
    validate_password_strength,
    verify_password,
)


def test_hash_verifies_and_is_salted():
    h1 = hash_password("correct horse battery")
    h2 = hash_password("correct horse battery")
    assert h1 != h2, "identical passwords must not produce identical hashes"
    assert verify_password("correct horse battery", h1)


def test_wrong_password_rejected():
    assert not verify_password("wrong", hash_password("right-enough-password"))


def test_malformed_stored_hash_is_false_not_raise():
    assert verify_password("x", "not-a-hash") is False


def test_empty_stored_hash_is_false_not_raise():
    assert verify_password("x", "") is False


def test_hash_is_argon2id():
    assert hash_password("a-good-password").startswith("$argon2id$")


@pytest.mark.parametrize("bad", ["short", "password", "12345678", "", "qwerty123"])
def test_weak_passwords_rejected(bad):
    with pytest.raises(ValueError):
        validate_password_strength(bad)


@pytest.mark.parametrize("good", ["a-good-password", "correct horse battery", "Tr0ub4dour&3x"])
def test_strong_passwords_accepted(good):
    validate_password_strength(good)


def test_unicode_password_round_trips():
    stored = hash_password("пароль-स्वचालित-🔐")
    assert verify_password("пароль-स्वचालित-🔐", stored)
