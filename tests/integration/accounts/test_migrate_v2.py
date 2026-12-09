"""scripts/migrate_to_v2.py against a database built in the OLD layout."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from agentflow.auth.service import login_user
from agentflow.db.repositories.audit import count_events, recent_audit
from agentflow.db.schema import LEGACY_COLLECTIONS, SCHEMA_MODULES
from agentflow.errors import InvalidCredentialsError
from scripts import migrate_to_v2 as migrate
from tests.integration.accounts.legacy_fixture import (
    DEMO_PASSWORD,
    HASH_B,
    HASH_C,
    NOW,
    build_legacy_database,
)


@pytest.fixture
async def legacy(scratch_db):
    facts = await build_legacy_database(scratch_db)
    return scratch_db, facts


#: The single-database version 2 layout: every collection except the planner database's.
V2_COLLECTIONS = set(SCHEMA_MODULES) - {"runs", "run_steps"}


async def collections(db) -> set[str]:
    return set(await db.list_collection_names())


# --- the plan ----------------------------------------------------------------------------------


async def test_plan_describes_the_legacy_database_exactly(legacy):
    db, _ = legacy
    plan = await migrate.plan(db)
    assert plan["users"] == {"present": True, "total": 3, "to_convert": 3}
    assert plan["bookings"] == {
        "present": True, "docs": 2, "v2_docs": 0, "new_shape_docs": 0, "action": "drop",
    }
    assert {c["name"]: c["docs"] for c in plan["drop_collections"]} == {
        "refresh_tokens": 3, "workflows": 4, "workflow_tasks": 8, "agent_events": 5,
        "llm_calls": 6, "research_raw": 1, "search_cache": 1, "tool_invocations": 1,
    }
    assert set(c["name"] for c in plan["drop_collections"]) == set(LEGACY_COLLECTIONS)
    assert plan["stale_indexes"] == {
        "users": ["email_unique"],
        "login_attempts": ["attempt_key_unique", "attempt_ttl"],
        "audit_log": ["audit_by_event", "audit_by_user", "audit_recent"],
    }
    assert set(plan["create_collections"]) == {"sessions", "destinations", "trips", "itineraries", "bookings"}
    assert plan["nothing_to_do"] is False


async def test_a_dry_run_writes_nothing(legacy, scratch_name, capsys):
    db, _ = legacy
    before = await migrate.snapshot(db)
    users_before = await db.users.find({}).to_list(10)

    assert await migrate.run(scratch_name, apply=False) == 0

    assert await migrate.snapshot(db) == before
    assert await db.users.find({}).to_list(10) == users_before
    out = capsys.readouterr().out
    assert "DRY RUN" in out
    assert "Re-run with --apply" in out
    assert "users: 3 document(s), 3 to convert" in out
    assert "bookings: legacy collection, 2 document(s)" in out
    assert "refresh_tokens (3 document(s))" in out
    assert "users: email_unique" in out
    assert "Before:" in out and "After:" not in out


# --- applying ------------------------------------------------------------------------------------


async def test_apply_converts_users_in_place_without_losing_anything(legacy):
    db, facts = legacy
    before = {d["email"]: d for d in await db.users.find({}).to_list(10)}

    await migrate.apply_plan(db, await migrate.plan(db))

    after = {d["email"]: d for d in await db.users.find({}).to_list(10)}
    assert set(after) == set(before)
    for email, old in before.items():
        new = after[email]
        # untouched
        assert new["_id"] == old["_id"]
        assert new["name"] == old["name"]
        assert new["password_hash"] == old["password_hash"]
        assert new["role"] == old["role"]
        assert new["created_at"] == old["created_at"]
        # converted
        assert new["schema_version"] == 2
        assert new["status"] == ("active" if old["is_active"] else "suspended")
        assert new["last_login_at"] == old["last_login"]
        assert new["updated_at"] == old["created_at"]
        assert new["profile"] == {"home": None, "phone": None}
        assert new["preferences"] == {
            "currency": "INR", "interests": [], "default_travellers": 2, "default_budget": None,
        }
        assert new["stats"] == {"trips": 0, "bookings": 0, "last_trip_at": None}
        assert "is_active" not in new and "last_login" not in new
    assert after["gone@trippilot.app"]["status"] == "suspended"
    assert after["admin@trippilot.app"]["last_login_at"] is None
    assert after["demo@trippilot.app"]["password_hash"] == facts["demo_hash"]
    assert after["admin@trippilot.app"]["password_hash"] == HASH_B
    assert after["gone@trippilot.app"]["password_hash"] == HASH_C


async def test_every_converted_user_satisfies_the_new_validator(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    snap = await migrate.snapshot(db)
    assert snap["users"]["non_conforming"] == 0
    assert snap["users"]["docs"] == 3


async def test_apply_drops_the_legacy_bookings_and_recreates_them_in_the_new_shape(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    assert await db.bookings.count_documents({}) == 0
    info = await db.bookings.index_information()
    assert "bookings_trip_kind_unique" in info and info["bookings_trip_kind_unique"]["unique"]
    assert "booking_workflow_kind_unique" not in info and "bookings_by_user" not in info
    assert "$jsonSchema" in (await db.bookings.options())["validator"]


async def test_apply_drops_every_legacy_collection(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    assert not (set(LEGACY_COLLECTIONS) & await collections(db))


async def test_apply_creates_the_nine_collections_with_their_indexes(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    assert await collections(db) == V2_COLLECTIONS
    snap = await migrate.snapshot(db)
    assert all(info["in_schema"] for info in snap.values())
    assert sorted(snap["users"]["indexes"]) == ["users_created", "users_email_unique", "users_role"]
    assert sorted(snap["sessions"]["indexes"]) == [
        "sessions_expiry_ttl", "sessions_prev_hashes", "sessions_token_hash", "sessions_user_active",
    ]


async def test_apply_drops_the_old_named_indexes_that_would_block_the_new_ones(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    assert sorted(await db.users.index_information()) == [
        "_id_", "users_created", "users_email_unique", "users_role",
    ]
    assert "attempt_key_unique" not in await db.login_attempts.index_information()
    audit = await db.audit_log.index_information()
    assert not ({"audit_recent", "audit_by_user", "audit_by_event"} & set(audit))
    assert {"audit_event_time", "audit_user_time", "audit_ttl"} <= set(audit)


async def test_apply_keeps_audit_log_login_attempts_and_provider_cache_in_place(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    assert await db.audit_log.count_documents({}) == 3
    assert await db.login_attempts.count_documents({}) == 1
    assert await db.provider_cache.count_documents({}) == 1
    assert (await db.provider_cache.find_one({}))["payload"] == {"a": 1}


async def test_old_audit_names_are_still_found_after_the_migration(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    assert await count_events(db, "login_success") == 1  # stored as login_ok
    assert await count_events(db, "trip_blocked") == 1  # stored as injection_blocked
    assert await count_events(db, "login_locked") == 1  # stored as account_locked
    assert len(await recent_audit(db, event="injection_blocked")) == 1


async def test_a_legacy_login_attempt_still_counts_after_the_migration(legacy):
    from agentflow.auth.ratelimit import record_failed_attempt

    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    assert await record_failed_attempt(db, "demo@trippilot.app", "1.1.1.1") == 3


async def test_a_migrated_user_can_sign_in_and_a_suspended_one_cannot(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    result = await login_user(db, "demo@trippilot.app", DEMO_PASSWORD, "127.0.0.1")
    assert result.user["is_active"] is True and result.session_id
    with pytest.raises(InvalidCredentialsError):
        await login_user(db, "gone@trippilot.app", "whatever-it-is", "127.0.0.1")


async def test_after_applying_nothing_is_left_to_do(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    again = await migrate.plan(db)
    assert again["nothing_to_do"] is True
    assert again["users"]["to_convert"] == 0
    assert again["bookings"]["action"] == "keep" or again["bookings"]["docs"] == 0


async def test_applying_twice_is_a_no_op(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    users = await db.users.find({}).sort("email", 1).to_list(10)
    second = await migrate.apply_plan(db, await migrate.plan(db))
    assert second == []
    assert await db.users.find({}).sort("email", 1).to_list(10) == users


async def test_a_bookings_row_keyed_by_trip_is_never_dropped_even_without_schema_version(scratch_db):
    await scratch_db.bookings.insert_one({"trip_id": "t", "kind": "flight"})
    assert (await migrate.plan(scratch_db))["bookings"]["action"] == "keep"


async def test_a_bookings_collection_that_already_has_v2_documents_is_kept(scratch_db):
    await scratch_db.bookings.insert_one({"schema_version": 2, "trip_id": "t", "kind": "flight"})
    plan = await migrate.plan(scratch_db)
    assert plan["bookings"]["action"] == "keep"
    assert "bookings" not in plan["create_collections"]


async def test_an_empty_legacy_bookings_collection_is_replaced_too(scratch_db):
    await scratch_db.bookings.create_index([("workflow_id", 1), ("kind", 1)], unique=True, name="booking_workflow_kind_unique")
    plan = await migrate.plan(scratch_db)
    assert plan["bookings"]["action"] == "drop"
    await migrate.apply_plan(scratch_db, plan)
    assert "bookings_trip_kind_unique" in await scratch_db.bookings.index_information()


async def test_user_conversion_keeps_values_that_already_exist(scratch_db):
    """A document half-converted by hand keeps what it has."""
    await scratch_db.users.insert_one(
        {"name": "Half", "email": "half@x.com", "password_hash": "h", "role": "user", "is_active": True,
         "status": "suspended", "created_at": NOW, "last_login_at": NOW,
         "preferences": {"currency": "EUR", "interests": ["Food"], "default_travellers": 3, "default_budget": 9}}
    )
    await migrate.apply_plan(scratch_db, await migrate.plan(scratch_db))
    doc = await scratch_db.users.find_one({})
    assert doc["status"] == "suspended"  # an existing status wins over is_active
    assert doc["preferences"]["currency"] == "EUR"
    assert doc["last_login_at"] == NOW
    assert "is_active" not in doc


async def test_migration_on_an_empty_database_just_creates_the_schema(scratch_db):
    plan = await migrate.plan(scratch_db)
    assert plan["users"]["present"] is False and plan["bookings"]["action"] == "absent"
    actions = await migrate.apply_plan(scratch_db, plan)
    assert await collections(scratch_db) == V2_COLLECTIONS  # not runs / run_steps: those are planner-only
    assert any("users: created" in a for a in actions)


async def test_users_created_after_the_validator_arrives_are_validated(legacy):
    db, _ = legacy
    await migrate.apply_plan(db, await migrate.plan(db))
    from pymongo.errors import WriteError

    with pytest.raises(WriteError):
        await db.users.insert_one(
            {"name": "Old Style", "email": "old@style.com", "password_hash": "h", "role": "user",
             "is_active": True, "created_at": datetime.now(UTC)}
        )


# --- the CLI report -----------------------------------------------------------------------------------


async def test_run_apply_reports_exactly_what_changed(legacy, scratch_name, capsys):
    db, _ = legacy
    assert await migrate.run(scratch_name, apply=True) == 0
    out = capsys.readouterr().out
    assert "APPLYING" in out
    assert "Changed:" in out
    assert "users: converted 3 document(s) to the v2 shape" in out
    assert "bookings: dropped the legacy collection (2 document(s)" in out
    assert "refresh_tokens: dropped (3 document(s))" in out
    assert "workflows: dropped (4 document(s))" in out
    assert "users: dropped index email_unique" in out
    assert "sessions: created with 4 index(es)" in out
    assert "Before:" in out and "After:" in out
    assert await collections(db) == V2_COLLECTIONS


async def test_run_apply_twice_says_nothing_changed(legacy, scratch_name, capsys):
    await migrate.run(scratch_name, apply=True)
    capsys.readouterr()
    assert await migrate.run(scratch_name, apply=True) == 0
    assert "nothing (already at schema version 2)" in capsys.readouterr().out


async def test_run_on_a_missing_database_is_a_clean_no_op(scratch_name, capsys):
    assert await migrate.run(scratch_name, apply=False) == 0
    assert "does not exist" in capsys.readouterr().out


def test_parse_args_defaults_to_a_dry_run():
    assert migrate.parse_args([]).apply is False
    args = migrate.parse_args(["--apply", "--db", "x"])
    assert args.apply is True and args.db == "x"


async def test_a_migrated_database_is_left_alone_by_init_db(legacy, scratch_name, scratch_trio, capsys):
    """The migrated single database is the source of the split; init_db builds the trio beside it."""
    from scripts import init_db

    db, _ = legacy
    await migrate.run(scratch_name, apply=True)
    capsys.readouterr()
    before = {n: await db[n].count_documents({}) for n in await db.list_collection_names()}
    assert await init_db.run(init_db.parse_args(["--prefix", scratch_name, "--quiet"])) == 0
    assert {n: await db[n].count_documents({}) for n in await db.list_collection_names()} == before
    assert await scratch_trio.users.count_documents({}) == 3  # the demo, admin and student accounts
    assert await scratch_trio.destinations.count_documents({}) > 30
