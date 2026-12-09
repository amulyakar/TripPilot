"""Registration, login, lockout and audit through the service layer (ported from the
previous test-suite to the new shapes: `status`, sessions, the new event names)."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from agentflow.auth.ratelimit import MAX_ATTEMPTS, WINDOW_MINUTES, attempt_key
from agentflow.auth.service import login_user, register_user
from agentflow.db.repositories import login_attempts
from agentflow.errors import AccountLockedError, EmailTakenError, InvalidCredentialsError

GOOD = "a-good-password"


# --- registration ------------------------------------------------------------


async def test_register_then_login(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    result = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    assert result.access_token
    assert result.refresh_token
    assert result.user["email"] == "a@test.com"


async def test_registered_user_has_the_user_role_and_is_active(adb):
    user = await register_user(adb, "A", "a@test.com", GOOD)
    assert user["role"] == "user"
    assert user["is_active"] is True
    assert set(user) == {"user_id", "name", "email", "role", "is_active", "created_at"}


async def test_password_hash_never_leaves_the_service(adb):
    user = await register_user(adb, "A", "a@test.com", GOOD)
    assert "password_hash" not in user
    result = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    assert "password_hash" not in result.user


async def test_the_stored_hash_is_argon2id(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    assert (await adb.users.find_one({}))["password_hash"].startswith("$argon2id$")


async def test_email_is_normalised(adb):
    await register_user(adb, "A", "  MiXeD@Test.COM ", GOOD)
    assert await login_user(adb, "mixed@test.com", GOOD, "127.0.0.1")


async def test_duplicate_email_raises_email_taken(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    with pytest.raises(EmailTakenError):
        await register_user(adb, "B", "a@test.com", "another-password")


async def test_concurrent_duplicate_signup_is_clean_not_500(adb):
    results = await asyncio.gather(
        *[register_user(adb, "A", "race@test.com", GOOD) for _ in range(5)],
        return_exceptions=True,
    )
    assert sum(isinstance(r, dict) for r in results) == 1
    assert all(isinstance(r, EmailTakenError) for r in results if not isinstance(r, dict))


async def test_weak_password_rejected(adb):
    with pytest.raises(ValueError):
        await register_user(adb, "A", "a@test.com", "short")
    assert await adb.users.count_documents({}) == 0


# --- login -------------------------------------------------------------------


async def test_unknown_email_rejected_without_enumeration(adb):
    with pytest.raises(InvalidCredentialsError) as unknown:
        await login_user(adb, "nobody@test.com", GOOD, "127.0.0.1")
    await register_user(adb, "A", "a@test.com", GOOD)
    with pytest.raises(InvalidCredentialsError) as wrong:
        await login_user(adb, "a@test.com", "wrong-password", "127.0.0.1")
    assert str(unknown.value) == str(wrong.value)


async def test_suspended_account_cannot_log_in_and_looks_like_a_bad_password(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    await adb.users.update_one({"email": "a@test.com"}, {"$set": {"status": "suspended"}})
    with pytest.raises(InvalidCredentialsError, match="Invalid email or password"):
        await login_user(adb, "a@test.com", GOOD, "127.0.0.1")


async def test_login_records_last_login_at(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    assert (await adb.users.find_one({}))["last_login_at"] is None
    await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    assert (await adb.users.find_one({}))["last_login_at"] is not None


# --- lockout -----------------------------------------------------------------


async def test_lockout_after_five_failures(adb):
    assert MAX_ATTEMPTS == 5 and WINDOW_MINUTES == 15
    await register_user(adb, "A", "a@test.com", GOOD)
    for _ in range(5):
        with pytest.raises(InvalidCredentialsError):
            await login_user(adb, "a@test.com", "wrong", "127.0.0.1")
    with pytest.raises(AccountLockedError):
        await login_user(adb, "a@test.com", GOOD, "127.0.0.1")  # correct password, still locked


async def test_four_failures_do_not_lock(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    for _ in range(4):
        with pytest.raises(InvalidCredentialsError):
            await login_user(adb, "a@test.com", "wrong", "127.0.0.1")
    assert await login_user(adb, "a@test.com", GOOD, "127.0.0.1")


async def test_successful_login_clears_the_failure_counter(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    for _ in range(4):
        with pytest.raises(InvalidCredentialsError):
            await login_user(adb, "a@test.com", "wrong", "127.0.0.1")
    await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    for _ in range(4):
        with pytest.raises(InvalidCredentialsError):
            await login_user(adb, "a@test.com", "wrong", "127.0.0.1")


async def test_lockout_is_scoped_to_the_source_ip(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    for _ in range(5):
        with pytest.raises(InvalidCredentialsError):
            await login_user(adb, "a@test.com", "wrong", "10.0.0.1")
    assert await login_user(adb, "a@test.com", GOOD, "10.0.0.2")


async def test_a_locked_pair_ends_when_its_window_passes_even_before_the_ttl_sweeps(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    for _ in range(5):
        with pytest.raises(InvalidCredentialsError):
            await login_user(adb, "a@test.com", "wrong", "127.0.0.1")
    # The TTL monitor only runs about once a minute: age the counter by hand.
    await adb.login_attempts.update_one(
        {}, {"$set": {"expires_at": datetime.now(UTC) - timedelta(seconds=1)}}
    )
    assert await login_user(adb, "a@test.com", GOOD, "127.0.0.1")


async def test_a_failure_after_the_window_starts_a_fresh_count(adb):
    key = attempt_key("a@test.com", "1.1.1.1")
    now = datetime.now(UTC)
    for _ in range(4):
        await login_attempts.increment(adb, key, now=now, expires_at=now + timedelta(minutes=15))
    await adb.login_attempts.update_one({}, {"$set": {"expires_at": now - timedelta(seconds=1)}})
    assert await login_attempts.increment(adb, key, now=now, expires_at=now + timedelta(minutes=15)) == 1


async def test_the_counter_document_has_the_documented_shape(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    with pytest.raises(InvalidCredentialsError):
        await login_user(adb, "a@test.com", "wrong", "127.0.0.1")
    doc = await adb.login_attempts.find_one({})
    assert doc["key"] == "a@test.com|127.0.0.1"
    assert doc["count"] == 1
    assert doc["schema_version"] == 2
    assert doc["first_at"] <= doc["expires_at"]
    assert doc["expires_at"] - doc["first_at"] <= timedelta(minutes=15, seconds=5)


async def test_concurrent_first_failures_are_all_counted(adb):
    key = attempt_key("a@test.com", "1.1.1.1")
    now = datetime.now(UTC)
    results = await asyncio.gather(
        *[login_attempts.increment(adb, key, now=now, expires_at=now + timedelta(minutes=15))
          for _ in range(8)]
    )
    assert sorted(results) == list(range(1, 9))
    assert await adb.login_attempts.count_documents({}) == 1


# --- audit -------------------------------------------------------------------


async def test_failed_login_is_audited_with_the_ip_and_agent(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    with pytest.raises(InvalidCredentialsError):
        await login_user(adb, "a@test.com", "wrong", "9.9.9.9", "TestAgent/1")
    entry = await adb.audit_log.find_one({"event": "login_failed"})
    assert entry["ip"] == "9.9.9.9" and entry["user_agent"] == "TestAgent/1"
    assert entry["detail"] == "a@test.com"


async def test_registration_and_success_are_audited_under_the_new_names(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    assert await adb.audit_log.count_documents({"event": "register"}) == 1
    assert await adb.audit_log.count_documents({"event": "login_success"}) == 1
    assert await adb.audit_log.count_documents({"event": "login_ok"}) == 0


async def test_lockout_is_audited_as_login_locked(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    for _ in range(5):
        with pytest.raises(InvalidCredentialsError):
            await login_user(adb, "a@test.com", "wrong", "127.0.0.1")
    with pytest.raises(AccountLockedError):
        await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    assert await adb.audit_log.count_documents({"event": "login_locked"}) >= 1
    assert await adb.audit_log.count_documents({"event": "account_locked"}) == 0


async def test_audit_never_stores_the_password_or_a_token(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    with pytest.raises(InvalidCredentialsError):
        await login_user(adb, "a@test.com", "my-secret-password", "127.0.0.1")
    result = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    for doc in await adb.audit_log.find({}).to_list(100):
        assert "my-secret-password" not in str(doc)
        assert GOOD not in str(doc)
        assert result.refresh_token not in str(doc)
        assert result.access_token not in str(doc)
