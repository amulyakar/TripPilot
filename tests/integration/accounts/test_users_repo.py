import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from bson import ObjectId

from agentflow.db.repositories import sessions as session_store
from agentflow.db.repositories import users as repo
from agentflow.errors import EmailTakenError

HASH = "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA"


async def make(db, email="a@test.com", **kw):
    return await repo.create_user(db, name="A", email=email, password_hash=HASH, **kw)


# --- creation ---------------------------------------------------------------------------


async def test_create_user_writes_the_v2_shape(adb):
    doc = await make(adb, email="  Demo@Trippilot.APP ")
    stored = await adb.users.find_one({"_id": doc["_id"]})
    assert stored["email"] == "demo@trippilot.app"
    assert stored["schema_version"] == 2
    assert stored["role"] == "user"
    assert stored["status"] == "active"
    assert stored["profile"] == {"home": None, "phone": None}
    assert stored["preferences"] == {
        "currency": "INR", "interests": [], "default_travellers": 2, "default_budget": None,
    }
    assert stored["stats"] == {"trips": 0, "bookings": 0, "last_trip_at": None}
    assert stored["last_login_at"] is None
    assert stored["created_at"] == stored["updated_at"]
    assert "is_active" not in stored and "last_login" not in stored


async def test_the_password_hash_is_stored_and_never_in_the_public_view(adb):
    doc = await make(adb)
    assert doc["password_hash"] == HASH
    assert "password_hash" not in repo.public_user(doc)


async def test_duplicate_email_is_refused_by_the_database(adb):
    await make(adb)
    with pytest.raises(EmailTakenError):
        await make(adb, email="A@TEST.com")


async def test_concurrent_duplicate_signup_has_one_winner(adb):
    results = await asyncio.gather(
        *[make(adb, email="race@test.com") for _ in range(6)], return_exceptions=True
    )
    assert sum(isinstance(r, dict) for r in results) == 1
    assert all(isinstance(r, EmailTakenError) for r in results if not isinstance(r, dict))
    assert await adb.users.count_documents({}) == 1


async def test_create_user_with_a_profile_and_role(adb):
    doc = await make(
        adb, role="admin",
        profile={"home": {"city": "Delhi", "iata": "DEL", "country_code": "IN"}},
        preferences={"currency": "USD", "interests": ["Food"]},
    )
    view = repo.profile_view(doc)
    assert doc["role"] == "admin"
    assert view["profile"]["home"]["iata"] == "DEL"
    assert view["profile"]["phone"] is None
    assert view["preferences"]["currency"] == "USD"
    assert view["preferences"]["default_travellers"] == 2


# --- lookup ---------------------------------------------------------------------------------


async def test_lookup_by_email_and_by_id(adb):
    doc = await make(adb)
    assert (await repo.get_by_email(adb, " A@Test.com "))["_id"] == doc["_id"]
    assert (await repo.get_by_id(adb, str(doc["_id"])))["email"] == "a@test.com"
    assert (await repo.get_by_id(adb, doc["_id"]))["email"] == "a@test.com"
    assert await repo.get_by_email(adb, "nobody@test.com") is None


@pytest.mark.parametrize("bad", ["", "not-an-id", "123", None])
async def test_get_by_id_with_a_malformed_id_is_none_not_an_error(adb, bad):
    assert await repo.get_by_id(adb, bad) is None


async def test_list_users_is_newest_first_and_public(adb):
    first = await make(adb, email="first@test.com")
    await asyncio.sleep(0.01)
    second = await make(adb, email="second@test.com")
    items = await repo.list_users(adb)
    assert [i["user_id"] for i in items] == [str(second["_id"]), str(first["_id"])]
    assert all(set(i) == {"user_id", "name", "email", "role", "is_active", "created_at"} for i in items)


# --- login bookkeeping --------------------------------------------------------------------


async def test_touch_login_sets_last_login_at(adb):
    doc = await make(adb)
    await repo.touch_login(adb, doc["_id"])
    stored = await adb.users.find_one({"_id": doc["_id"]})
    assert stored["last_login_at"] is not None
    assert datetime.now(UTC) - stored["last_login_at"] < timedelta(seconds=30)


# --- admin update ---------------------------------------------------------------------------


async def test_update_user_changes_role_and_name(adb):
    doc = await make(adb)
    updated = await repo.update_user(adb, str(doc["_id"]), {"role": "admin", "name": "  New Name "})
    assert updated["role"] == "admin"
    assert updated["name"] == "New Name"
    # MongoDB keeps milliseconds; the document returned by `make` still has microseconds.
    assert updated["updated_at"] >= doc["updated_at"] - timedelta(milliseconds=1)


async def test_update_user_accepts_the_apis_is_active_and_maps_it_to_status(adb):
    doc = await make(adb)
    suspended = await repo.update_user(adb, str(doc["_id"]), {"is_active": False})
    assert suspended["status"] == "suspended"
    assert repo.public_user(suspended)["is_active"] is False
    restored = await repo.update_user(adb, str(doc["_id"]), {"is_active": True})
    assert restored["status"] == "active"


async def test_update_user_accepts_status_directly(adb):
    doc = await make(adb)
    assert (await repo.update_user(adb, str(doc["_id"]), {"status": "suspended"}))["status"] == "suspended"


async def test_update_user_ignores_fields_it_does_not_own(adb):
    doc = await make(adb)
    updated = await repo.update_user(
        adb, str(doc["_id"]),
        {"email": "evil@x.com", "password_hash": "x", "role": "root", "status": "weird"},
    )
    assert updated["email"] == "a@test.com"
    assert updated["password_hash"] == HASH
    assert updated["role"] == "user"
    assert updated["status"] == "active"


async def test_update_user_unknown_or_malformed_id_returns_none(adb):
    assert await repo.update_user(adb, str(ObjectId()), {"role": "admin"}) is None
    assert await repo.update_user(adb, "nope", {"role": "admin"}) is None


async def test_suspending_a_user_revokes_every_session_they_have(adb):
    doc = await make(adb)
    other = await make(adb, email="other@test.com")
    uid = str(doc["_id"])
    for i in range(3):
        await session_store.create_session(
            adb, user_id=uid, token_hash=f"h{i}", expires_at=datetime.now(UTC) + timedelta(days=1)
        )
    survivor = await session_store.create_session(
        adb, user_id=str(other["_id"]), token_hash="theirs",
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )

    await repo.update_user(adb, uid, {"is_active": False})

    revoked = await adb.sessions.find({"user_id": uid}).to_list(10)
    assert len(revoked) == 3
    assert all(s["revoked_at"] is not None and s["revoked_reason"] == "admin" for s in revoked)
    assert (await adb.sessions.find_one({"_id": survivor["_id"]}))["revoked_at"] is None


async def test_a_role_change_does_not_touch_sessions(adb):
    doc = await make(adb)
    await session_store.create_session(
        adb, user_id=str(doc["_id"]), token_hash="h", expires_at=datetime.now(UTC) + timedelta(days=1)
    )
    await repo.update_user(adb, str(doc["_id"]), {"role": "admin"})
    assert (await adb.sessions.find_one({}))["revoked_at"] is None


# --- profile and preferences --------------------------------------------------------------


async def test_update_profile_is_partial(adb):
    doc = await make(adb, preferences={"currency": "USD", "interests": ["Food"]})
    updated = await repo.update_profile(
        adb, doc["_id"],
        name=" Renamed ",
        profile={"home": {"city": "Delhi", "iata": "DEL", "country_code": "IN"}},
        preferences={"default_travellers": 4},
    )
    assert updated["name"] == "Renamed"
    assert updated["profile"]["home"]["iata"] == "DEL"
    assert updated["profile"]["phone"] is None
    assert updated["preferences"]["default_travellers"] == 4
    assert updated["preferences"]["currency"] == "USD"  # untouched
    assert updated["preferences"]["interests"] == ["Food"]  # untouched


async def test_update_profile_can_clear_the_home_city(adb):
    doc = await make(adb, profile={"home": {"city": "Delhi", "iata": "DEL", "country_code": "IN"}})
    updated = await repo.update_profile(adb, doc["_id"], profile={"home": None})
    assert updated["profile"]["home"] is None


async def test_update_profile_unknown_user(adb):
    assert await repo.update_profile(adb, str(ObjectId()), name="x") is None


async def test_update_profile_result_still_passes_the_validator(adb):
    doc = await make(adb)
    await repo.update_profile(
        adb, doc["_id"], preferences={"currency": "EUR", "interests": ["Beaches"], "default_budget": 55000.5}
    )
    assert (await adb.users.find_one({"_id": doc["_id"]}))["preferences"]["default_budget"] == 55000.5


async def test_set_password_hash(adb):
    doc = await make(adb)
    await repo.set_password_hash(adb, doc["_id"], "$argon2id$new")
    assert (await adb.users.find_one({"_id": doc["_id"]}))["password_hash"] == "$argon2id$new"


# --- stats ----------------------------------------------------------------------------------


async def test_bump_stats_increments_atomically(adb):
    doc = await make(adb)
    await asyncio.gather(*[repo.bump_stats(adb, doc["_id"], trips=1) for _ in range(20)])
    await repo.bump_stats(adb, doc["_id"], bookings=2)
    stored = await adb.users.find_one({"_id": doc["_id"]})
    assert stored["stats"]["trips"] == 20
    assert stored["stats"]["bookings"] == 2


async def test_bump_stats_sets_last_trip_at_and_can_decrement(adb):
    doc = await make(adb)
    when = datetime(2026, 11, 1, tzinfo=UTC)
    await repo.bump_stats(adb, doc["_id"], trips=2, last_trip_at=when)
    await repo.bump_stats(adb, doc["_id"], trips=-1)
    stored = await adb.users.find_one({"_id": doc["_id"]})
    assert stored["stats"]["trips"] == 1
    assert stored["stats"]["last_trip_at"] == when


async def test_bump_stats_with_nothing_to_do_is_a_no_op(adb):
    doc = await make(adb)
    await repo.bump_stats(adb, doc["_id"])
    await repo.bump_stats(adb, "not-an-id", trips=1)
    assert (await adb.users.find_one({"_id": doc["_id"]}))["stats"]["trips"] == 0


# --- seeding helper ---------------------------------------------------------------------------


async def test_ensure_user_is_idempotent_and_never_overwrites_a_password(adb):
    doc, created = await repo.ensure_user(adb, name="Demo", email="demo@trippilot.app", password="AgentFlowDemo2026")
    assert created is True
    again, created_again = await repo.ensure_user(
        adb, name="Demo", email="demo@trippilot.app", password="a-different-one"
    )
    assert created_again is False
    assert again["_id"] == doc["_id"]
    assert again["password_hash"] == doc["password_hash"]
    assert await adb.users.count_documents({}) == 1


async def test_ensure_user_hashes_with_argon2id(adb):
    doc, _ = await repo.ensure_user(adb, name="Demo", email="demo@trippilot.app", password="AgentFlowDemo2026")
    assert doc["password_hash"].startswith("$argon2id$")


async def test_a_legacy_user_document_is_read_correctly(adb):
    """A document in the previous layout (is_active, last_login) still works until migrated."""
    from agentflow.db.schema import ensure_collection
    from agentflow.db.schema.users import SPEC

    await adb.command("collMod", "users", validator={}, validationLevel="off")
    try:
        legacy = {"name": "Old", "email": "old@x.com", "password_hash": HASH, "role": "user",
                  "is_active": False, "created_at": datetime.now(UTC), "last_login": None}
        result = await adb.users.insert_one(legacy)
        doc = await repo.get_by_id(adb, result.inserted_id)
        assert repo.public_user(doc)["is_active"] is False
        assert repo.is_active(doc) is False
        assert repo.profile_view(doc)["preferences"]["currency"] == "INR"
    finally:
        await ensure_collection(adb, SPEC)  # the validator is shared by every later test
