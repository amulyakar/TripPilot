"""The six account-side collection specs, against a real MongoDB.

For each: it creates cleanly in a fresh database and is idempotent; its validator accepts
a realistic document and refuses a bad one (wrong enum, missing required field, wrong
type); and every index it declares exists with exactly the declared options.
"""

from __future__ import annotations

import copy
import importlib
from datetime import UTC, datetime, timedelta

import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError, WriteError

from agentflow.db.schema import ensure_collection
from agentflow.db.schema.audit_log import AUDIT_RETENTION_SECONDS
from tests.integration.accounts.conftest import OWN_SPECS

NOW = datetime(2026, 11, 15, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(days=7)


def spec_of(name: str):
    return importlib.import_module(f"agentflow.db.schema.{name}").SPEC


# --- realistic sample documents (shapes from docs/DATABASE.md section 4) -------------------

SAMPLES: dict[str, dict] = {
    "users": {
        "schema_version": 2,
        "email": "demo@trippilot.app",
        "name": "Demo User",
        "password_hash": "$argon2id$v=19$m=65536,t=3,p=4$abc$def",
        "role": "user",
        "status": "active",
        "profile": {"home": {"city": "Delhi", "iata": "DEL", "country_code": "IN"}, "phone": None},
        "preferences": {
            "currency": "INR",
            "interests": ["Beaches", "Food"],
            "default_travellers": 2,
            "default_budget": None,
        },
        "stats": {"trips": 3, "bookings": 2, "last_trip_at": NOW},
        "last_login_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    },
    "sessions": {
        "schema_version": 2,
        "user_id": "64b64c7e8f1d2a0012345678",
        "token_hash": "a" * 64,
        "previous_token_hashes": ["b" * 64, "c" * 64],
        "device": {
            "user_agent": "Mozilla/5.0 ...",
            "browser": "Chrome 140",
            "os": "Windows 10/11",
            "ip": "127.0.0.1",
        },
        "created_at": NOW,
        "last_seen_at": NOW,
        "rotated_at": NOW,
        "expires_at": LATER,
        "revoked_at": None,
        "revoked_reason": None,
    },
    "login_attempts": {
        "schema_version": 2,
        "key": "a@test.com|127.0.0.1",
        "count": 3,
        "first_at": NOW,
        "expires_at": LATER,
    },
    "audit_log": {
        "schema_version": 2,
        "event": "booking_confirmed",
        "user_id": "64b64c7e8f1d2a0012345678",
        "session_id": None,
        "trip_id": "64b64c7e8f1d2a0012345679",
        "ip": "127.0.0.1",
        "user_agent": None,
        "detail": "flight YK2QYW",
        "created_at": NOW,
    },
    "destinations": {
        "schema_version": 2,
        "slug": "goa",
        "name": "Goa",
        "aliases": ["Panaji", "Panjim"],
        "country": {"name": "India", "code": "IN"},
        "region": "Goa",
        "airports": [{"iata": "GOI", "name": "Goa Airport", "distance_km": 13}],
        "location": {"type": "Point", "coordinates": [73.8262, 15.4957]},
        "timezone": "Asia/Kolkata",
        "tags": ["beach", "food"],
        "popular_rank": 1,
        "source": "curated",
        "created_at": NOW,
        "updated_at": NOW,
    },
    "provider_cache": {
        "schema_version": 2,
        "key": "serpapi:DEL-GOI:2026-12-20",
        "provider": "serpapi",
        "payload": {"best_flights": [{"price": 4200}]},
        "created_at": NOW,
        "expires_at": LATER,
    },
}


def broken(name: str, **overrides) -> dict:
    """The sample with fields replaced; a value of `...` removes the field."""
    doc = copy.deepcopy(SAMPLES[name])
    for key, value in overrides.items():
        if value is ...:
            doc.pop(key, None)
        else:
            doc[key] = value
    return doc


# (collection, description, bad document): each must be refused by the validator.
BAD_DOCS = [
    ("users", "wrong role enum", broken("users", role="superuser")),
    ("users", "wrong status enum", broken("users", status="banned")),
    ("users", "the old is_active flag is not a status", broken("users", status=...)),
    ("users", "missing email", broken("users", email=...)),
    ("users", "missing password_hash", broken("users", password_hash=...)),
    ("users", "missing created_at", broken("users", created_at=...)),
    ("users", "email must be a string", broken("users", email=12)),
    ("users", "default_travellers must be a number", broken(
        "users", preferences={"currency": "INR", "default_travellers": "two"})),
    ("sessions", "missing token_hash", broken("sessions", token_hash=...)),
    ("sessions", "missing expires_at", broken("sessions", expires_at=...)),
    ("sessions", "unknown revoked_reason", broken("sessions", revoked_reason="because")),
    ("sessions", "more than five previous hashes", broken(
        "sessions", previous_token_hashes=[str(i) for i in range(6)])),
    ("sessions", "expires_at must be a date", broken("sessions", expires_at="tomorrow")),
    ("login_attempts", "missing key", broken("login_attempts", key=...)),
    ("login_attempts", "count must be a number", broken("login_attempts", count="many")),
    ("login_attempts", "missing expires_at", broken("login_attempts", expires_at=...)),
    ("audit_log", "missing event", broken("audit_log", event=...)),
    ("audit_log", "missing created_at", broken("audit_log", created_at=...)),
    ("audit_log", "created_at must be a date", broken("audit_log", created_at="2026-11-15")),
    ("destinations", "missing slug", broken("destinations", slug=...)),
    ("destinations", "slug must be lowercase", broken("destinations", slug="Goa Beach")),
    ("destinations", "country code is two capital letters", broken(
        "destinations", country={"name": "India", "code": "india"})),
    ("destinations", "location must be a Point", broken(
        "destinations", location={"type": "Polygon", "coordinates": [1, 2]})),
    ("destinations", "a point has exactly two coordinates", broken(
        "destinations", location={"type": "Point", "coordinates": [1, 2, 3]})),
    ("destinations", "airport code is three capital letters", broken(
        "destinations", airports=[{"iata": "goa"}])),
    ("destinations", "missing country", broken("destinations", country=...)),
    ("provider_cache", "unknown provider", broken("provider_cache", provider="bing")),
    ("provider_cache", "missing expires_at", broken("provider_cache", expires_at=...)),
    ("provider_cache", "missing key", broken("provider_cache", key=...)),
]


# --- creation ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", OWN_SPECS)
async def test_spec_creates_cleanly_in_a_fresh_database(bare_db, name):
    spec = spec_of(name)
    result = await ensure_collection(bare_db, spec)
    assert result["created"] is True
    assert result["collection"] == name
    assert result["indexes"] == [i.name for i in spec.indexes]
    assert name in await bare_db.list_collection_names()


@pytest.mark.parametrize("name", OWN_SPECS)
async def test_spec_is_idempotent(bare_db, name):
    spec = spec_of(name)
    await ensure_collection(bare_db, spec)
    before = await bare_db[name].index_information()
    again = await ensure_collection(bare_db, spec)
    assert again["created"] is False
    assert await bare_db[name].index_information() == before


@pytest.mark.parametrize("name", OWN_SPECS)
async def test_every_spec_has_a_description_a_validator_and_why_lines(name):
    spec = spec_of(name)
    assert spec.name == name
    assert spec.description
    assert spec.validator and spec.validator["bsonType"] == "object"
    assert spec.indexes
    assert all(index.why for index in spec.indexes), "every index says why it exists"
    assert len({i.name for i in spec.indexes}) == len(spec.indexes)


@pytest.mark.parametrize("name", OWN_SPECS)
async def test_validator_is_installed_in_moderate_error_mode(adb, name):
    info = await adb[name].options()
    assert "$jsonSchema" in info["validator"]
    assert info["validationLevel"] == "moderate"
    assert info["validationAction"] == "error"


# --- validators ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", OWN_SPECS)
async def test_validator_accepts_a_realistic_document(adb, name):
    result = await adb[name].insert_one(copy.deepcopy(SAMPLES[name]))
    assert result.inserted_id is not None


@pytest.mark.parametrize(("name", "why", "doc"), BAD_DOCS, ids=[f"{n}: {w}" for n, w, _ in BAD_DOCS])
async def test_validator_refuses_a_bad_document(adb, name, why, doc):
    with pytest.raises(WriteError) as caught:
        await adb[name].insert_one(copy.deepcopy(doc))
    assert caught.value.code == 121  # DocumentValidationFailure
    assert await adb[name].count_documents({}) == 0


async def test_every_collection_has_at_least_one_refused_case():
    assert {name for name, _, _ in BAD_DOCS} == set(OWN_SPECS)


async def test_audit_event_is_free_text_so_an_unknown_event_is_still_storable(adb):
    # `record_audit` must be able to write an event it does not recognise.
    await adb.audit_log.insert_one(broken("audit_log", event="brand_new_event"))
    assert await adb.audit_log.count_documents({"event": "brand_new_event"}) == 1


async def test_users_accept_null_home_and_null_budget(adb):
    doc = broken("users")
    doc["profile"] = {"home": None, "phone": None}
    doc["preferences"]["default_budget"] = None
    await adb.users.insert_one(doc)


async def test_validator_leaves_pre_existing_invalid_documents_updatable(adb):
    """Moderate level: a legacy document (no `status`) is not blocked from being updated."""
    legacy = {"email": "old@x.com", "name": "Old", "password_hash": "h", "role": "user",
              "is_active": True, "created_at": NOW}
    # Written before the validator existed:
    await adb.command("collMod", "users", validator={}, validationLevel="off")
    try:
        await adb.users.insert_one(legacy)
    finally:
        await ensure_collection(adb, spec_of("users"))  # also restores it for the next test
    await adb.users.update_one({"email": "old@x.com"}, {"$set": {"name": "Older"}})
    assert (await adb.users.find_one({"email": "old@x.com"}))["name"] == "Older"


# --- indexes ----------------------------------------------------------------------------


def _key_of(info: dict) -> list[tuple]:
    return [tuple(pair) for pair in info["key"]]


@pytest.mark.parametrize("name", OWN_SPECS)
async def test_every_declared_index_exists_with_its_options(adb, name):
    actual = await adb[name].index_information()
    for index in spec_of(name).indexes:
        assert index.name in actual, f"{name}.{index.name} is missing"
        info = actual[index.name]
        assert bool(info.get("unique", False)) is index.unique, index.name
        assert bool(info.get("sparse", False)) is index.sparse, index.name
        assert info.get("expireAfterSeconds") == index.ttl_seconds, index.name
        assert info.get("partialFilterExpression") == index.partial, index.name
        if all(direction != "text" for _, direction in index.keys):
            assert _key_of(info) == [tuple(k) for k in index.keys], index.name


async def test_users_indexes(adb):
    info = await adb.users.index_information()
    assert info["users_email_unique"]["unique"] is True
    assert _key_of(info["users_email_unique"]) == [("email", 1)]
    assert _key_of(info["users_role"]) == [("role", 1)]
    assert _key_of(info["users_created"]) == [("created_at", -1)]


async def test_users_email_unique_is_enforced_by_the_database(adb):
    await adb.users.insert_one(broken("users"))
    with pytest.raises(DuplicateKeyError):
        await adb.users.insert_one(broken("users"))


async def test_sessions_indexes(adb):
    info = await adb.sessions.index_information()
    assert info["sessions_token_hash"]["unique"] is True
    assert _key_of(info["sessions_token_hash"]) == [("token_hash", 1)]
    assert _key_of(info["sessions_prev_hashes"]) == [("previous_token_hashes", 1)]
    assert not info["sessions_prev_hashes"].get("unique")
    assert _key_of(info["sessions_user_active"]) == [
        ("user_id", 1), ("revoked_at", 1), ("last_seen_at", -1),
    ]
    assert info["sessions_expiry_ttl"]["expireAfterSeconds"] == 0
    assert _key_of(info["sessions_expiry_ttl"]) == [("expires_at", 1)]


async def test_two_sessions_cannot_share_a_token_hash(adb):
    await adb.sessions.insert_one(broken("sessions"))
    with pytest.raises(DuplicateKeyError):
        await adb.sessions.insert_one(broken("sessions"))


async def test_sessions_prev_hashes_is_a_multikey_index(adb):
    await adb.sessions.insert_one(broken("sessions"))
    plan = await adb.sessions.find({"previous_token_hashes": "b" * 64}).explain()
    assert "sessions_prev_hashes" in str(plan["queryPlanner"]["winningPlan"])


async def test_login_attempts_indexes(adb):
    info = await adb.login_attempts.index_information()
    assert info["login_attempts_key"]["unique"] is True
    assert info["login_attempts_ttl"]["expireAfterSeconds"] == 0
    assert _key_of(info["login_attempts_ttl"]) == [("expires_at", 1)]


async def test_audit_indexes(adb):
    info = await adb.audit_log.index_information()
    assert _key_of(info["audit_event_time"]) == [("event", 1), ("created_at", -1)]
    assert _key_of(info["audit_user_time"]) == [("user_id", 1), ("created_at", -1)]
    assert info["audit_ttl"]["expireAfterSeconds"] == 400 * 24 * 60 * 60
    assert AUDIT_RETENTION_SECONDS == 34_560_000
    assert _key_of(info["audit_ttl"]) == [("created_at", 1)]


async def test_destinations_indexes(adb):
    info = await adb.destinations.index_information()
    assert info["destinations_slug"]["unique"] is True
    assert _key_of(info["destinations_aliases"]) == [("aliases", 1)]
    assert _key_of(info["destinations_geo"]) == [("location", "2dsphere")]
    assert info["destinations_popular"]["sparse"] is True
    assert _key_of(info["destinations_popular"]) == [("popular_rank", 1)]
    assert set(info["destinations_text"]["weights"]) == {"name", "aliases"}


async def test_destinations_slug_is_unique(adb):
    await adb.destinations.insert_one(broken("destinations"))
    with pytest.raises(DuplicateKeyError):
        await adb.destinations.insert_one(broken("destinations"))


async def test_destinations_popular_index_is_sparse_so_unranked_cities_are_not_in_it(adb):
    await adb.destinations.insert_one(broken("destinations", slug="nowhere", popular_rank=...))
    await adb.destinations.insert_one(broken("destinations"))
    # Hinting a sparse index returns only the documents that have the field.
    hinted = await adb.destinations.find({}).hint("destinations_popular").to_list(10)
    assert [d["slug"] for d in hinted] == ["goa"]


async def test_the_geo_index_answers_a_near_query(adb):
    await adb.destinations.insert_one(broken("destinations"))
    near = await adb.destinations.find(
        {"location": {"$near": {"$geometry": {"type": "Point", "coordinates": [73.83, 15.49]},
                                "$maxDistance": 5000}}}
    ).to_list(5)
    assert [d["slug"] for d in near] == ["goa"]


async def test_provider_cache_indexes(adb):
    info = await adb.provider_cache.index_information()
    assert info["provider_cache_key_unique"]["unique"] is True
    assert _key_of(info["provider_cache_key_unique"]) == [("key", 1)]
    assert info["provider_cache_ttl"]["expireAfterSeconds"] == 0
    assert _key_of(info["provider_cache_ttl"]) == [("expires_at", 1)]


async def test_provider_cache_accepts_an_entry_without_a_provider(adb):
    # Older writers do not set `provider`; it is optional.
    await adb.provider_cache.insert_one(broken("provider_cache", provider=...))


async def test_provider_cache_key_is_unique(adb):
    await adb.provider_cache.insert_one(broken("provider_cache"))
    with pytest.raises(DuplicateKeyError):
        await adb.provider_cache.insert_one(broken("provider_cache"))


async def test_a_changed_index_option_is_rebuilt_to_match_the_spec(bare_db):
    """`ensure_collection` repairs an index that exists with different options."""
    spec = spec_of("sessions")
    await ensure_collection(bare_db, spec)
    await bare_db.sessions.drop_index("sessions_expiry_ttl")
    await bare_db.sessions.create_index(
        [("expires_at", 1)], name="sessions_expiry_ttl", expireAfterSeconds=999
    )
    await ensure_collection(bare_db, spec)
    info = await bare_db.sessions.index_information()
    assert info["sessions_expiry_ttl"]["expireAfterSeconds"] == 0


async def test_object_id_session_id_is_the_document_id(adb):
    result = await adb.sessions.insert_one(broken("sessions"))
    assert isinstance(result.inserted_id, ObjectId)
