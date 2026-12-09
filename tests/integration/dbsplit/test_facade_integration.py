"""`TripPilotDB` and `ensure_schema` against a real MongoDB: each collection in its own database."""

from __future__ import annotations

import pytest
from pymongo.errors import OperationFailure

from agentflow.db.client import TripPilotDB, UnknownCollectionError
from agentflow.db.schema import (
    LEGACY_COLLECTIONS,
    SCHEMA_MODULES,
    collections_by_database,
    drop_legacy,
    ensure_schema,
)

EXPECTED = collections_by_database()


async def raw_names(trio: TripPilotDB) -> dict[str, list[str]]:
    """`{role: [collections]}`, read straight from the three pymongo databases."""
    return {role: sorted(await database.list_collection_names()) for role, database in trio.databases.items()}


# --- ensure_schema ----------------------------------------------------------------------------------


async def test_ensure_schema_creates_each_collection_in_its_own_database(trio):
    rows = await ensure_schema(trio)
    assert [r["collection"] for r in rows] == list(SCHEMA_MODULES)
    assert all(r["created"] is True for r in rows)
    assert await raw_names(trio) == {role: sorted(names) for role, names in EXPECTED.items()}
    for row in rows:
        assert row["database_name"] == trio.names[row["database"]]


async def test_the_three_databases_exist_on_the_server_afterwards(trio, mongo_client):
    assert not set(trio.names.values()) & set(await mongo_client.list_database_names())
    await ensure_schema(trio)
    assert set(trio.names.values()) <= set(await mongo_client.list_database_names())


async def test_ensure_schema_is_idempotent(built):
    again = await ensure_schema(built)
    assert all(r["created"] is False for r in again)
    assert await raw_names(built) == {role: sorted(names) for role, names in EXPECTED.items()}


async def test_every_collection_has_its_validator_and_indexes_in_its_database(built):
    for role, names in EXPECTED.items():
        database = built.databases[role]
        for name in names:
            options = await database[name].options()
            assert "$jsonSchema" in options["validator"], name
            assert len(await database[name].index_information()) > 1, name  # more than `_id_`


async def test_ensure_schema_wants_the_facade_not_a_plain_database(mongo_client, prefix):
    with pytest.raises(TypeError, match="TripPilotDB"):
        await ensure_schema(mongo_client[f"{prefix}_users"])


async def test_single_mode_puts_everything_in_one_database(mongo_client, prefix):
    """The previous layout, for the migration: every collection in the one database."""
    one = mongo_client[prefix]
    single = TripPilotDB.single(one)
    await ensure_schema(single)
    assert sorted(await one.list_collection_names()) == sorted(SCHEMA_MODULES)
    assert await single.list_collection_names() == sorted(SCHEMA_MODULES)


# --- routing, for real --------------------------------------------------------------------------------


async def test_a_write_lands_only_in_the_database_that_owns_the_collection(built):
    await built.databases["users"].audit_log.insert_one({"event": "x", "created_at": _now()})
    assert await built.audit_log.count_documents({}) == 1
    assert await built.databases["travel"].list_collection_names() != []
    # The same collection name does not exist in the other two databases.
    for role in ("travel", "planner"):
        assert "audit_log" not in await built.databases[role].list_collection_names()


async def test_planner_collections_are_reached_through_the_facade(built):
    await built.runs.insert_one(_run())
    await built.run_steps.insert_one(_step())
    assert await built.databases["planner"].runs.count_documents({}) == 1
    assert await built.databases["planner"].run_steps.count_documents({}) == 1
    assert sorted(await built.databases["travel"].list_collection_names()) == sorted(EXPECTED["travel"])


async def test_list_collection_names_spans_all_three_databases(built):
    assert await built.list_collection_names() == sorted(SCHEMA_MODULES)
    by_database = await built.collections_by_database()
    assert by_database == {built.names[role]: sorted(names) for role, names in EXPECTED.items()}


async def test_create_and_drop_a_collection_by_name(trio):
    await trio.create_collection("runs")
    assert await trio.databases["planner"].list_collection_names() == ["runs"]
    assert await trio.databases["users"].list_collection_names() == []
    await trio.drop_collection("runs")
    assert await trio.list_collection_names() == []


async def test_an_unknown_name_is_refused_before_anything_is_created(trio):
    with pytest.raises(UnknownCollectionError):
        await trio.create_collection("stray")
    with pytest.raises(UnknownCollectionError):
        await trio.drop_collection("workflows")
    assert await trio.list_collection_names() == []


async def test_command_ping_and_collection_commands(built):
    assert (await built.command("ping"))["ok"] == 1
    await built.command("collMod", "runs", validationLevel="off")
    assert (await built.runs.options())["validationLevel"] == "off"
    assert (await built.users.options())["validationLevel"] == "moderate"
    with pytest.raises(OperationFailure):
        await built.command("collMod", "runs", nonsense=True)


# --- status (what the health pages read) ----------------------------------------------------------------


async def test_status_before_and_after_the_schema_exists(trio):
    before = await trio.status()
    assert set(before) == {"users", "travel", "planner"}
    for role, row in before.items():
        assert row["name"] == trio.names[role]
        assert row["ready"] is False and row["collections"] == []
        assert row["missing"] == sorted(EXPECTED[role])

    await ensure_schema(trio)
    after = await trio.status()
    for role, row in after.items():
        assert row["ready"] is True and row["missing"] == []
        assert row["collections"] == sorted(EXPECTED[role])
        assert "documents" not in row


async def test_status_reports_the_one_missing_collection(built):
    await built.drop_collection("run_steps")
    status = await built.status()
    assert status["planner"]["ready"] is False and status["planner"]["missing"] == ["run_steps"]
    assert status["users"]["ready"] is True


async def test_status_can_count_documents_and_writes_nothing(built):
    await built.runs.insert_one(_run())
    status = await built.status(counts=True)
    assert status["planner"]["documents"] == {"run_steps": 0, "runs": 1}
    assert status["users"]["documents"]["users"] == 0
    assert await built.collections_by_database() == {
        built.names[role]: sorted(names) for role, names in EXPECTED.items()
    }


# --- drop_all -------------------------------------------------------------------------------------------------


async def test_drop_all_drops_exactly_the_three_databases(built, mongo_client, prefix):
    bystander = mongo_client[f"{prefix}_bystander"]
    await bystander.keep.insert_one({"x": 1})
    dropped = await built.drop_all()
    assert sorted(dropped) == sorted(built.names.values())
    remaining = set(await mongo_client.list_database_names())
    assert not set(built.names.values()) & remaining
    assert f"{prefix}_bystander" in remaining
    assert await built.drop_all() == []  # nothing left to drop


async def test_drop_all_refuses_the_applications_own_databases(mongo_client):
    from agentflow.config import get_settings

    live = TripPilotDB.for_prefix(mongo_client, get_settings().mongodb_prefix)
    with pytest.raises(RuntimeError, match="refusing to drop the application's own databases"):
        await live.drop_all()


async def test_drop_all_of_a_test_trio_needs_no_force(mongo_client):
    from agentflow.config import get_settings

    scratch = TripPilotDB.for_prefix(mongo_client, get_settings().test_prefix + "_neverexists")
    assert await scratch.drop_all() == []


# --- drop_legacy ------------------------------------------------------------------------------------------------


async def test_drop_legacy_removes_only_old_collections_of_a_plain_database(mongo_client, prefix):
    old = mongo_client[prefix]
    for name in (*LEGACY_COLLECTIONS, "users", "trips", "bookings", "runs"):
        await old[name].insert_one({"x": 1})
    dropped = await drop_legacy(old)
    assert dropped == list(LEGACY_COLLECTIONS)
    assert sorted(await old.list_collection_names()) == ["bookings", "runs", "trips", "users"]


async def test_drop_legacy_never_touches_the_three_databases(built):
    await built.runs.insert_one(_run())
    before = await raw_names(built)
    with pytest.raises(TypeError, match="never on the three"):
        await drop_legacy(built)
    assert await raw_names(built) == before


async def test_drop_legacy_on_a_plain_database_next_to_the_trio_leaves_the_trio_alone(built, mongo_client, prefix):
    old = mongo_client[prefix]
    await old.workflows.insert_one({"x": 1})
    before = await raw_names(built)
    assert await drop_legacy(old) == ["workflows"]
    assert await raw_names(built) == before


def _now():
    from datetime import UTC, datetime

    return datetime.now(UTC)


def _run() -> dict:
    now = _now()
    return {
        "trip_id": "64b64c7e8f1d2a0012345678",
        "user_id": "64b64c7e8f1d2a0012345679",
        "number": 1,
        "request": "Plan a trip from Delhi to Goa",
        "state": "queued",
        "created_at": now,
    }


def _step() -> dict:
    return {
        "run_id": "64b64c7e8f1d2a001234567a",
        "trip_id": "64b64c7e8f1d2a0012345678",
        "user_id": "64b64c7e8f1d2a0012345679",
        "key": "understand",
        "order": 1,
        "status": "pending",
    }
