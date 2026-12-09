"""Sessions: sign-in, atomic rotation, reuse detection, logout, expiry, revocation."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from bson import ObjectId

from agentflow.auth import sessions as svc
from agentflow.auth.service import change_password, login_user, logout, register_user
from agentflow.auth.tokens import decode_access_token
from agentflow.db.repositories import sessions as store
from agentflow.errors import InvalidCredentialsError, TokenReuseError

GOOD = "a-good-password"
CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)


async def audit_events(db, event):
    return await db.audit_log.find({"event": event}).to_list(50)


async def session_doc(db, session_id):
    return await db.sessions.find_one({"_id": ObjectId(session_id)})


# --- creation ---------------------------------------------------------------------------


async def test_start_session_stores_the_hash_never_the_raw_token(adb):
    issued = await svc.start_session(adb, "u1", ip="10.0.0.1", user_agent=CHROME)
    doc = await session_doc(adb, issued.session_id)
    assert doc["token_hash"] == store.hash_token(issued.refresh_token)
    assert issued.refresh_token not in str(doc)
    assert doc["user_id"] == "u1"
    assert doc["previous_token_hashes"] == []
    assert doc["revoked_at"] is None and doc["revoked_reason"] is None
    assert doc["rotated_at"] is None
    assert doc["schema_version"] == 2
    assert doc["created_at"] == doc["last_seen_at"]


async def test_start_session_records_the_device(adb):
    issued = await svc.start_session(adb, "u1", ip="10.0.0.1", user_agent=CHROME)
    device = (await session_doc(adb, issued.session_id))["device"]
    assert device == {
        "user_agent": CHROME, "browser": "Chrome 140", "os": "Windows 10/11", "ip": "10.0.0.1",
    }


async def test_the_session_expires_at_the_configured_absolute_lifetime(adb):
    issued = await svc.start_session(adb, "u1")
    left = issued.expires_at - datetime.now(UTC)
    assert timedelta(days=6, hours=23) < left <= timedelta(days=7)


async def test_every_sign_in_is_its_own_session(adb):
    a = await svc.start_session(adb, "u1")
    b = await svc.start_session(adb, "u1")
    assert a.session_id != b.session_id
    assert a.refresh_token != b.refresh_token
    assert await adb.sessions.count_documents({"user_id": "u1"}) == 2


# --- rotation ---------------------------------------------------------------------------


async def test_rotation_issues_a_new_token_and_keeps_the_same_session(adb):
    first = await svc.start_session(adb, "u1", ip="1.1.1.1")
    second = await svc.rotate_session(adb, first.refresh_token, ip="2.2.2.2")
    assert second.session_id == first.session_id
    assert second.user_id == "u1"
    assert second.refresh_token != first.refresh_token

    doc = await session_doc(adb, first.session_id)
    assert doc["token_hash"] == store.hash_token(second.refresh_token)
    assert doc["previous_token_hashes"] == [store.hash_token(first.refresh_token)]
    assert doc["rotated_at"] is not None
    assert doc["last_seen_at"] >= doc["created_at"]
    assert doc["device"]["ip"] == "2.2.2.2"


async def test_rotation_never_extends_the_absolute_expiry(adb):
    first = await svc.start_session(adb, "u1")
    second = await svc.rotate_session(adb, first.refresh_token)
    third = await svc.rotate_session(adb, second.refresh_token)
    assert first.expires_at == second.expires_at == third.expires_at


async def test_the_new_token_can_be_rotated_again(adb):
    t = await svc.start_session(adb, "u1")
    for _ in range(3):
        t = await svc.rotate_session(adb, t.refresh_token)
    assert await adb.sessions.count_documents({}) == 1


async def test_the_session_keeps_only_the_last_five_previous_hashes_newest_last(adb):
    issued = await svc.start_session(adb, "u1")
    raws = [issued.refresh_token]
    for _ in range(8):
        issued = await svc.rotate_session(adb, raws[-1])
        raws.append(issued.refresh_token)
    doc = await session_doc(adb, issued.session_id)
    assert len(doc["previous_token_hashes"]) == 5
    # the five tokens immediately before the current one, oldest first
    assert doc["previous_token_hashes"] == [store.hash_token(r) for r in raws[-6:-1]]
    assert doc["token_hash"] == store.hash_token(raws[-1])


async def test_a_token_older_than_the_last_five_is_simply_unknown(adb):
    """Reuse detection has a memory of five rotations; beyond that it is an ordinary 401."""
    issued = await svc.start_session(adb, "u1")
    oldest = issued.refresh_token
    current = issued
    for _ in range(6):
        current = await svc.rotate_session(adb, current.refresh_token)
    with pytest.raises(InvalidCredentialsError) as caught:
        await svc.rotate_session(adb, oldest)
    assert not isinstance(caught.value, TokenReuseError)


async def test_unknown_token_is_rejected_without_an_audit_entry(adb):
    with pytest.raises(InvalidCredentialsError):
        await svc.rotate_session(adb, "never-issued")
    assert await adb.audit_log.count_documents({}) == 0


# --- reuse detection ---------------------------------------------------------------------


async def test_presenting_a_previous_token_revokes_the_session_and_audits_it(adb):
    first = await svc.start_session(adb, "u1", ip="1.1.1.1")
    second = await svc.rotate_session(adb, first.refresh_token)

    with pytest.raises(TokenReuseError):
        await svc.rotate_session(adb, first.refresh_token, ip="6.6.6.6", user_agent="Thief/1.0")

    doc = await session_doc(adb, first.session_id)
    assert doc["revoked_at"] is not None
    assert doc["revoked_reason"] == "reuse_detected"

    (entry,) = await audit_events(adb, "token_reuse_detected")
    assert entry["user_id"] == "u1"
    assert entry["session_id"] == first.session_id
    assert entry["ip"] == "6.6.6.6"
    assert entry["user_agent"] == "Thief/1.0"

    # The honest successor dies with the session.
    with pytest.raises(InvalidCredentialsError):
        await svc.rotate_session(adb, second.refresh_token)


async def test_a_second_replay_is_refused_but_not_reported_as_a_new_incident(adb):
    first = await svc.start_session(adb, "u1")
    await svc.rotate_session(adb, first.refresh_token)
    with pytest.raises(TokenReuseError):
        await svc.rotate_session(adb, first.refresh_token)
    with pytest.raises(InvalidCredentialsError) as caught:
        await svc.rotate_session(adb, first.refresh_token)
    assert not isinstance(caught.value, TokenReuseError)
    assert await adb.audit_log.count_documents({"event": "token_reuse_detected"}) == 1


async def test_reuse_only_revokes_the_session_it_belongs_to(adb):
    mine = await svc.start_session(adb, "u1")
    other_device = await svc.start_session(adb, "u1")
    await svc.rotate_session(adb, mine.refresh_token)
    with pytest.raises(TokenReuseError):
        await svc.rotate_session(adb, mine.refresh_token)
    assert (await session_doc(adb, other_device.session_id))["revoked_at"] is None
    assert await svc.rotate_session(adb, other_device.refresh_token)


async def test_concurrent_refresh_with_the_same_token_lets_exactly_one_win(adb):
    """Two (or six) simultaneous refreshes with one cookie must not both succeed."""
    issued = await svc.start_session(adb, "u1")
    results = await asyncio.gather(
        *[svc.rotate_session(adb, issued.refresh_token) for _ in range(6)],
        return_exceptions=True,
    )
    winners = [r for r in results if isinstance(r, svc.IssuedSession)]
    losers = [r for r in results if not isinstance(r, svc.IssuedSession)]
    assert len(winners) == 1
    assert len(losers) == 5
    assert all(isinstance(r, InvalidCredentialsError | TokenReuseError) for r in losers)
    assert sum(isinstance(r, TokenReuseError) for r in losers) == 1  # one incident, reported once
    assert await adb.audit_log.count_documents({"event": "token_reuse_detected"}) == 1
    # Nothing was double-written: one session, five or fewer previous hashes, one current hash.
    assert await adb.sessions.count_documents({}) == 1
    doc = await adb.sessions.find_one({})
    assert doc["previous_token_hashes"] == [store.hash_token(issued.refresh_token)]


async def test_two_simultaneous_refreshes_one_wins_one_is_reuse(adb):
    issued = await svc.start_session(adb, "u1")
    a, b = await asyncio.gather(
        svc.rotate_session(adb, issued.refresh_token),
        svc.rotate_session(adb, issued.refresh_token),
        return_exceptions=True,
    )
    assert sorted(type(x).__name__ for x in (a, b)) == ["IssuedSession", "TokenReuseError"]


async def test_the_store_level_rotation_is_atomic_on_its_own(adb):
    """`rotate` alone (below the service) returns a document to one caller only."""
    issued = await svc.start_session(adb, "u1")
    presented = store.hash_token(issued.refresh_token)
    results = await asyncio.gather(
        *[store.rotate(adb, presented_hash=presented, new_hash=f"new-{i}") for i in range(8)]
    )
    assert sum(r is not None for r in results) == 1


# --- expiry and revocation ----------------------------------------------------------------


async def test_an_expired_session_cannot_refresh(adb):
    issued = await svc.start_session(adb, "u1")
    await adb.sessions.update_one({}, {"$set": {"expires_at": datetime.now(UTC) - timedelta(minutes=1)}})
    with pytest.raises(InvalidCredentialsError, match="expired"):
        await svc.rotate_session(adb, issued.refresh_token)
    # An expired session is not an attack.
    assert await adb.audit_log.count_documents({}) == 0


async def test_an_expired_session_is_not_live_and_not_listed(adb):
    issued = await svc.start_session(adb, "u1")
    await adb.sessions.update_one({}, {"$set": {"expires_at": datetime.now(UTC) - timedelta(seconds=1)}})
    assert await store.session_is_live(adb, issued.session_id) is False
    assert await store.list_for_user(adb, "u1") == []


async def test_logout_revokes_the_session_and_audits(adb):
    issued = await svc.start_session(adb, "u1")
    session_id = await svc.end_session(adb, issued.refresh_token, ip="1.2.3.4", user_agent="UA")
    assert session_id == issued.session_id
    doc = await session_doc(adb, session_id)
    assert doc["revoked_reason"] == "logout" and doc["revoked_at"] is not None
    (entry,) = await audit_events(adb, "logout")
    assert entry["user_id"] == "u1" and entry["session_id"] == session_id and entry["ip"] == "1.2.3.4"
    with pytest.raises(InvalidCredentialsError, match="revoked"):
        await svc.rotate_session(adb, issued.refresh_token)


async def test_logging_out_twice_or_with_nothing_is_silent(adb):
    issued = await svc.start_session(adb, "u1")
    assert await svc.end_session(adb, issued.refresh_token) is not None
    assert await svc.end_session(adb, issued.refresh_token) is None
    assert await svc.end_session(adb, "never-issued") is None
    assert await svc.end_session(adb, None) is None
    assert await svc.end_session(adb, "") is None
    assert await adb.audit_log.count_documents({"event": "logout"}) == 1


async def test_logout_with_a_stale_cookie_still_signs_the_device_out(adb):
    first = await svc.start_session(adb, "u1")
    second = await svc.rotate_session(adb, first.refresh_token)
    assert await svc.end_session(adb, first.refresh_token) == first.session_id
    with pytest.raises(InvalidCredentialsError):
        await svc.rotate_session(adb, second.refresh_token)


async def test_logout_leaves_other_devices_alone(adb):
    a = await svc.start_session(adb, "u1")
    b = await svc.start_session(adb, "u1")
    await svc.end_session(adb, a.refresh_token)
    assert await svc.rotate_session(adb, b.refresh_token)


# --- the user's own device list -----------------------------------------------------------


async def test_revoke_user_session_is_scoped_to_the_owner(adb):
    mine = await svc.start_session(adb, "u1")
    theirs = await svc.start_session(adb, "u2")
    assert await svc.revoke_user_session(adb, "u1", theirs.session_id) is False
    assert (await session_doc(adb, theirs.session_id))["revoked_at"] is None
    assert await svc.revoke_user_session(adb, "u1", mine.session_id) is True
    doc = await session_doc(adb, mine.session_id)
    assert doc["revoked_reason"] == "user_revoked"
    (entry,) = await audit_events(adb, "session_revoked")
    assert entry["user_id"] == "u1" and entry["session_id"] == mine.session_id


@pytest.mark.parametrize("bad", ["", "nope", "123", str(ObjectId())])
async def test_revoking_an_unknown_or_malformed_session_id_is_false(adb, bad):
    await svc.start_session(adb, "u1")
    assert await svc.revoke_user_session(adb, "u1", bad) is False
    assert await adb.audit_log.count_documents({}) == 0


async def test_revoking_an_already_revoked_session_is_false(adb):
    issued = await svc.start_session(adb, "u1")
    assert await svc.revoke_user_session(adb, "u1", issued.session_id) is True
    assert await svc.revoke_user_session(adb, "u1", issued.session_id) is False


async def test_revoke_others_keeps_the_current_session_only(adb):
    current = await svc.start_session(adb, "u1")
    others = [await svc.start_session(adb, "u1") for _ in range(3)]
    bystander = await svc.start_session(adb, "u2")

    assert await svc.revoke_other_sessions(adb, "u1", current.session_id) == 3

    assert (await session_doc(adb, current.session_id))["revoked_at"] is None
    for other in others:
        doc = await session_doc(adb, other.session_id)
        assert doc["revoked_at"] is not None and doc["revoked_reason"] == "user_revoked"
    assert (await session_doc(adb, bystander.session_id))["revoked_at"] is None
    assert len(await audit_events(adb, "session_revoked")) == 1


async def test_revoke_others_with_nothing_to_revoke_is_zero_and_unaudited(adb):
    current = await svc.start_session(adb, "u1")
    assert await svc.revoke_other_sessions(adb, "u1", current.session_id) == 0
    assert await adb.audit_log.count_documents({}) == 0


async def test_revoke_others_does_not_recount_sessions_that_already_ended(adb):
    current = await svc.start_session(adb, "u1")
    ended = await svc.start_session(adb, "u1")
    await svc.end_session(adb, ended.refresh_token)
    assert await svc.revoke_other_sessions(adb, "u1", current.session_id) == 0


# --- listing never leaks secrets ------------------------------------------------------------


async def test_list_for_user_returns_only_live_sessions_most_recent_first(adb):
    old = await svc.start_session(adb, "u1")
    await asyncio.sleep(0.01)
    new = await svc.start_session(adb, "u1")
    revoked = await svc.start_session(adb, "u1")
    await svc.end_session(adb, revoked.refresh_token)
    await svc.start_session(adb, "u2")

    docs = await store.list_for_user(adb, "u1")
    assert [str(d["_id"]) for d in docs] == [new.session_id, old.session_id]


async def test_listing_never_contains_a_token_or_a_hash(adb):
    issued = await svc.start_session(adb, "u1", user_agent=CHROME, ip="1.1.1.1")
    rotated = await svc.rotate_session(adb, issued.refresh_token)
    docs = await store.list_for_user(adb, "u1")
    views = [store.public_session(d, current_id=issued.session_id) for d in docs]

    secrets = [
        issued.refresh_token, rotated.refresh_token,
        store.hash_token(issued.refresh_token), store.hash_token(rotated.refresh_token),
    ]
    for doc in docs:
        assert "token_hash" not in doc and "previous_token_hashes" not in doc
    blob = str(views)
    assert all(secret not in blob for secret in secrets)
    assert set(views[0]) == {"session_id", "current", "device", "created_at", "last_seen_at", "expires_at"}
    assert set(views[0]["device"]) == {"user_agent", "browser", "os", "ip"}
    assert views[0]["current"] is True


async def test_public_session_marks_only_the_current_one(adb):
    a = await svc.start_session(adb, "u1")
    b = await svc.start_session(adb, "u1")
    docs = await store.list_for_user(adb, "u1")
    flags = {str(d["_id"]): store.public_session(d, current_id=a.session_id)["current"] for d in docs}
    assert flags == {a.session_id: True, b.session_id: False}
    assert store.public_session(docs[0])["current"] is False


async def test_session_is_live_checks_owner_and_revocation(adb):
    issued = await svc.start_session(adb, "u1")
    assert await store.session_is_live(adb, issued.session_id) is True
    assert await store.session_is_live(adb, issued.session_id, user_id="u1") is True
    assert await store.session_is_live(adb, issued.session_id, user_id="u2") is False
    assert await store.session_is_live(adb, "garbage") is False
    await svc.end_session(adb, issued.refresh_token)
    assert await store.session_is_live(adb, issued.session_id) is False


# --- through the login service ------------------------------------------------------------


async def test_login_opens_a_session_and_the_access_token_carries_its_id(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    result = await login_user(adb, "a@test.com", GOOD, "127.0.0.1", CHROME)
    assert result.session_id
    assert decode_access_token(result.access_token).sid == result.session_id
    doc = await session_doc(adb, result.session_id)
    assert doc["device"]["browser"] == "Chrome 140"
    assert doc["device"]["ip"] == "127.0.0.1"
    assert doc["token_hash"] == store.hash_token(result.refresh_token)
    (entry,) = await audit_events(adb, "login_success")
    assert entry["session_id"] == result.session_id and entry["user_agent"] == CHROME


async def test_two_logins_are_two_sessions(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    one = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    two = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    assert one.session_id != two.session_id
    assert await store.count_live(adb) == 2


async def test_a_failed_login_opens_no_session(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    with pytest.raises(InvalidCredentialsError):
        await login_user(adb, "a@test.com", "wrong", "127.0.0.1")
    assert await adb.sessions.count_documents({}) == 0


async def test_a_suspended_account_cannot_open_a_session(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    await adb.users.update_one({"email": "a@test.com"}, {"$set": {"status": "suspended"}})
    with pytest.raises(InvalidCredentialsError):
        await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    assert await adb.sessions.count_documents({}) == 0


async def test_logout_service_ends_the_session(adb):
    await register_user(adb, "A", "a@test.com", GOOD)
    result = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    await logout(adb, result.refresh_token)
    with pytest.raises(InvalidCredentialsError):
        await svc.rotate_session(adb, result.refresh_token)


async def test_logout_service_ignores_an_unknown_token(adb):
    await logout(adb, "never-issued")
    await logout(adb, None)


# --- password change ------------------------------------------------------------------------


async def test_password_change_revokes_other_sessions_and_keeps_the_current_one(adb):
    user = await register_user(adb, "A", "a@test.com", GOOD)
    current = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    other1 = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    other2 = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")

    revoked = await change_password(
        adb, user["user_id"], GOOD, "a-brand-new-password", keep_session_id=current.session_id
    )

    assert revoked == 2
    assert (await session_doc(adb, current.session_id))["revoked_at"] is None
    for other in (other1, other2):
        doc = await session_doc(adb, other.session_id)
        assert doc["revoked_reason"] == "password_changed"
        with pytest.raises(InvalidCredentialsError):
            await svc.rotate_session(adb, other.refresh_token)
    assert await svc.rotate_session(adb, current.refresh_token)  # the changer stays signed in
    (entry,) = await audit_events(adb, "password_changed")
    assert entry["user_id"] == user["user_id"]


async def test_password_change_without_a_current_session_revokes_everything(adb):
    user = await register_user(adb, "A", "a@test.com", GOOD)
    await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    assert await change_password(adb, user["user_id"], GOOD, "a-brand-new-password") == 2
    assert await store.count_live(adb) == 0


async def test_password_change_leaves_other_users_sessions_alone(adb):
    user = await register_user(adb, "A", "a@test.com", GOOD)
    await register_user(adb, "B", "b@test.com", GOOD)
    await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    bystander = await login_user(adb, "b@test.com", GOOD, "127.0.0.1")
    await change_password(adb, user["user_id"], GOOD, "a-brand-new-password")
    assert (await session_doc(adb, bystander.session_id))["revoked_at"] is None


async def test_password_change_with_the_wrong_current_password_changes_nothing(adb):
    user = await register_user(adb, "A", "a@test.com", GOOD)
    login = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    with pytest.raises(InvalidCredentialsError):
        await change_password(adb, user["user_id"], "wrong", "a-brand-new-password")
    assert (await session_doc(adb, login.session_id))["revoked_at"] is None
    assert await adb.audit_log.count_documents({"event": "password_change_failed"}) == 1
    assert await adb.audit_log.count_documents({"event": "password_changed"}) == 0


async def test_password_change_with_a_weak_new_password_changes_nothing(adb):
    user = await register_user(adb, "A", "a@test.com", GOOD)
    login = await login_user(adb, "a@test.com", GOOD, "127.0.0.1")
    with pytest.raises(ValueError):
        await change_password(adb, user["user_id"], GOOD, "short")
    assert (await session_doc(adb, login.session_id))["revoked_at"] is None
    assert await login_user(adb, "a@test.com", GOOD, "127.0.0.1")  # old password still works
