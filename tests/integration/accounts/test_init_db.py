"""scripts/init_db.py against scratch databases (the three databases of a scratch prefix)."""

from __future__ import annotations

import importlib

import pytest

from agentflow.auth.service import login_user
from agentflow.db.repositories.destinations import load_curated
from agentflow.db.schema import SCHEMA_MODULES
from scripts import init_db
from scripts.init_db import ACCOUNTS, ADMIN_PASSWORD, DEMO_PASSWORD, bootstrap, parse_args, seed_users
from tests.integration.accounts.legacy_fixture import build_legacy_database

CURATED = load_curated()


def declared_indexes(module: str) -> list[str]:
    return [i.name for i in importlib.import_module(f"agentflow.db.schema.{module}").SPEC.indexes]


async def run_cli(*argv: str) -> int:
    return await init_db.run(parse_args(list(argv)))


# --- the accounts --------------------------------------------------------------------------


def test_the_seeded_accounts_are_exactly_todays():
    assert {(a["email"], a["password"], a["role"]) for a in ACCOUNTS} == {
        ("demo@trippilot.app", "AgentFlowDemo2026", "user"),
        ("admin@trippilot.app", "AgentFlowAdmin2026", "admin"),
        ("student@trippilot.app", "AgentFlowDemo2026", "user"),
    }
    assert DEMO_PASSWORD == "AgentFlowDemo2026" and ADMIN_PASSWORD == "AgentFlowAdmin2026"


async def test_seed_users_creates_the_three_accounts_in_the_v2_shape(adb):
    ids = await seed_users(adb)
    assert set(ids) == {"demo@trippilot.app", "admin@trippilot.app", "student@trippilot.app"}
    assert await adb.users.count_documents({}) == 3
    for doc in await adb.users.find({}).to_list(10):
        assert doc["schema_version"] == 2 and doc["status"] == "active"
        assert doc["password_hash"].startswith("$argon2id$")
        assert doc["profile"] == {"home": None, "phone": None}
        assert "is_active" not in doc
    assert (await adb.users.find_one({"email": "admin@trippilot.app"}))["role"] == "admin"
    assert await adb.users.count_documents({"role": "user"}) == 2


async def test_seed_users_is_idempotent_and_never_rewrites_a_password(adb):
    first = await seed_users(adb)
    hashes = {d["email"]: d["password_hash"] for d in await adb.users.find({}).to_list(10)}
    again = await seed_users(adb)
    assert again == first
    assert await adb.users.count_documents({}) == 3
    assert {d["email"]: d["password_hash"] for d in await adb.users.find({}).to_list(10)} == hashes


@pytest.mark.parametrize("account", ACCOUNTS, ids=lambda a: a["email"])
async def test_every_seeded_account_signs_in_with_its_documented_password(adb, account):
    await seed_users(adb)
    result = await login_user(adb, account["email"], account["password"], "127.0.0.1")
    assert result.user["email"] == account["email"]
    assert result.user["role"] == account["role"]


async def test_seed_users_prints_what_it_did_unless_quiet(adb, capsys):
    await seed_users(adb, quiet=False)
    out = capsys.readouterr().out
    assert out.count("created") == 3
    await seed_users(adb, quiet=False)
    assert capsys.readouterr().out.count("already exists") == 3
    await seed_users(adb, quiet=True)
    assert capsys.readouterr().out == ""


# --- bootstrap ---------------------------------------------------------------------------------


def role_names(prefix: str) -> dict[str, str]:
    return {"users": f"{prefix}_users", "travel": f"{prefix}_travel", "planner": f"{prefix}_planner"}


async def test_bootstrap_builds_all_eleven_collections_in_the_three_databases(scratch_trio, scratch_name):
    result = await bootstrap(scratch_trio)
    assert result["problems"] == []
    assert result["missing"] == []
    assert result["databases"] == role_names(scratch_name)
    assert [r["name"] for r in result["collections"]] == list(SCHEMA_MODULES)
    assert len(result["collections"]) == 11
    for row in result["collections"]:
        assert row["created"] is True
        assert row["indexes"] == declared_indexes(row["name"])
        assert row["stale_indexes"] == [] and row["missing_indexes"] == []
        actual = set(await scratch_trio[row["name"]].index_information()) - {"_id_"}
        assert actual == set(row["indexes"])
        assert row["database_name"] == f"{scratch_name}_{row['database']}"
    assert await scratch_trio.collections_by_database() == {
        f"{scratch_name}_users": ["audit_log", "login_attempts", "sessions", "users"],
        f"{scratch_name}_travel": ["bookings", "destinations", "itineraries", "provider_cache", "trips"],
        f"{scratch_name}_planner": ["run_steps", "runs"],
    }


async def test_bootstrap_seeds_accounts_and_destinations(scratch_trio):
    result = await bootstrap(scratch_trio)
    assert result["users"] == 3 and result["users_created"] == 3
    assert result["destinations"] == {
        "total": len(CURATED), "inserted": len(CURATED), "updated": 0,
    }
    rows = {r["name"]: r for r in result["collections"]}
    assert rows["users"]["docs"] == 3
    assert rows["destinations"]["docs"] == len(CURATED)
    assert rows["sessions"]["docs"] == 0
    assert rows["runs"]["docs"] == 0 and rows["run_steps"]["docs"] == 0


async def test_bootstrap_is_idempotent(scratch_trio):
    await bootstrap(scratch_trio)
    before = {n: await scratch_trio[n].index_information() for n in SCHEMA_MODULES}
    again = await bootstrap(scratch_trio)
    assert again["problems"] == []
    assert again["users_created"] == 0
    assert again["destinations"]["inserted"] == 0
    assert all(r["created"] is False for r in again["collections"])
    assert {n: await scratch_trio[n].index_information() for n in SCHEMA_MODULES} == before
    assert await scratch_trio.users.count_documents({}) == 3


async def test_bootstrap_without_seeding_creates_only_the_structure(scratch_trio):
    result = await bootstrap(scratch_trio, seed_accounts=False, seed_reference=False)
    assert result["users"] == 0 and result["destinations"] is None
    assert len(result["collections"]) == 11
    assert await scratch_trio.destinations.count_documents({}) == 0


async def test_every_collection_has_its_validator_after_bootstrap(scratch_trio):
    await bootstrap(scratch_trio, seed_accounts=False, seed_reference=False)
    for name in SCHEMA_MODULES:
        options = await scratch_trio[name].options()
        assert "$jsonSchema" in options["validator"], name


async def test_bootstrap_reports_legacy_collections_and_stale_indexes(scratch_trio):
    await scratch_trio.databases["travel"].workflows.insert_one({"x": 1})
    await scratch_trio.databases["users"].refresh_tokens.insert_one({"x": 1})
    result = await bootstrap(scratch_trio, seed_accounts=False, seed_reference=False)
    assert result["legacy"] == ["workflows", "refresh_tokens"]
    await scratch_trio.sessions.create_index([("device.ip", 1)], name="extra_index")
    again = await bootstrap(scratch_trio, seed_accounts=False, seed_reference=False)
    sessions = next(r for r in again["collections"] if r["name"] == "sessions")
    assert sessions["stale_indexes"] == ["extra_index"]


async def test_strict_fails_on_a_missing_schema_module_and_writes_nothing(scratch_trio, monkeypatch):
    monkeypatch.setattr("agentflow.db.schema.SCHEMA_MODULES", (*SCHEMA_MODULES, "not_written_yet"))
    result = await bootstrap(scratch_trio, strict=True)
    assert result["missing"] == ["not_written_yet"]
    assert result["problems"] and "not_written_yet" in result["problems"][0]
    assert await scratch_trio.list_collection_names() == []


async def test_non_strict_tolerates_a_missing_schema_module_but_says_so(scratch_trio, monkeypatch):
    monkeypatch.setattr("agentflow.db.schema.SCHEMA_MODULES", (*SCHEMA_MODULES, "not_written_yet"))
    result = await bootstrap(scratch_trio)
    assert result["missing"] == ["not_written_yet"]
    assert result["problems"] == []
    assert len(result["collections"]) == 11
    summary = init_db.format_summary(
        role_names("db"), "mongodb://localhost:27017", "9.0.4", result
    )
    assert "not_written_yet" in summary and "WARNING" in summary


async def test_old_shaped_users_in_the_new_databases_are_refused(scratch_trio):
    """The previous layout's documents must not share a collection with the new validators."""
    await scratch_trio.databases["users"].users.insert_one(
        {"email": "old@x.com", "name": "Old", "is_active": True}  # no schema_version
    )
    result = await bootstrap(scratch_trio)
    assert result["collections"] == []
    assert result["problems"] and "previous layout" in result["problems"][0]
    # Nothing was created next to the old documents.
    assert await scratch_trio.list_collection_names() == ["users"]


async def test_old_shaped_bookings_in_the_new_databases_are_refused(scratch_trio):
    await scratch_trio.databases["travel"].bookings.insert_one({"workflow_id": "w1", "kind": "flight"})
    result = await bootstrap(scratch_trio)
    assert result["problems"] and "previous layout" in result["problems"][0]


async def test_the_previous_single_database_is_found_but_never_touched(mongo_client, scratch_name, monkeypatch):
    monkeypatch.setattr("agentflow.db.layout.LEGACY_DB_NAME", scratch_name)
    assert await init_db.previous_database(mongo_client) is None  # nothing there yet
    await build_legacy_database(mongo_client[scratch_name])
    before = await mongo_client[scratch_name].list_collection_names()
    found = await init_db.previous_database(mongo_client)
    assert found["name"] == scratch_name
    assert set(found["collections"]) >= {"users", "workflows", "bookings", "refresh_tokens"}
    assert await mongo_client[scratch_name].list_collection_names() == before


def test_the_summary_warns_about_the_previous_database():
    result = {
        "collections": [], "missing": [], "legacy": [], "destinations": None, "problems": [],
        "users": 0, "users_created": 0,
        "previous_database": {"name": "travel_planner", "collections": ["users", "workflows"]},
    }
    summary = init_db.format_summary(role_names("tp"), "mongodb://x", "9", result)
    assert "WARNING - the database 'travel_planner' of the previous single-database layout" in summary


# --- the CLI ----------------------------------------------------------------------------------


async def test_run_creates_and_summarises_the_three_databases(scratch_name, scratch_trio, capsys):
    assert await run_cli("--prefix", scratch_name) == 0
    out = capsys.readouterr().out
    for role, name in role_names(scratch_name).items():
        assert f"Database : {name}" in out
    for name in SCHEMA_MODULES:
        assert name in out
    for index in declared_indexes("sessions") + declared_indexes("audit_log") + declared_indexes("runs"):
        assert index in out
    assert "Databases: 3   Collections: 11" in out
    assert "Users: 3 (3 created this run)" in out
    assert f"Destinations: {len(CURATED)}" in out
    assert "collection" in out and "indexes" in out
    assert "mongodb://localhost:27017" in out  # the url is shown, credentials would be redacted
    assert await scratch_trio.users.count_documents({}) == 3


async def test_explain_prints_why_every_index_exists(scratch_name, capsys):
    assert await run_cli("--prefix", scratch_name, "--explain", "--no-seed") == 0
    out = capsys.readouterr().out
    assert "Why each index exists:" in out
    assert "sessions.sessions_expiry_ttl: The record disappears at its absolute expiry" in out
    assert "users.users_email_unique:" in out
    assert "runs.runs_active:" in out
    plain = init_db.format_summary(
        role_names("db"), "mongodb://x", "9", await _fake_result(scratch_name)
    )
    assert "Why each index exists" not in plain


async def _fake_result(prefix):
    from pymongo import AsyncMongoClient

    from agentflow.config import get_settings
    from agentflow.db.client import TripPilotDB

    client = AsyncMongoClient(get_settings().mongodb_url, tz_aware=True)
    try:
        return await bootstrap(
            TripPilotDB.for_prefix(client, prefix), seed_accounts=False, seed_reference=False
        )
    finally:
        await client.close()


async def test_run_quiet_prints_one_line(scratch_name, capsys):
    assert await run_cli("--prefix", scratch_name, "--quiet") == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1
    assert out[0].startswith(f"init_db: '{scratch_name}' ready - 3 databases")
    assert f"{scratch_name}_users, {scratch_name}_travel, {scratch_name}_planner" in out[0]
    assert "11 collections" in out[0]
    assert "3 users" in out[0]


async def test_run_no_seed_skips_accounts_and_destinations(scratch_name, scratch_trio, capsys):
    assert await run_cli("--prefix", scratch_name, "--no-seed", "--quiet") == 0
    assert await scratch_trio.users.count_documents({}) == 0
    assert await scratch_trio.destinations.count_documents({}) == 0
    assert len(await scratch_trio.list_collection_names()) == 11


async def test_run_test_db_creates_the_test_trio_without_seeding(adb, capsys):
    assert await run_cli("--test-db", "--quiet") == 0
    assert adb.prefix.endswith("_test")
    assert all(name.startswith(adb.prefix + "_") for name in adb.names.values())
    assert await adb.users.count_documents({}) == 0  # nothing was seeded
    assert await adb.destinations.count_documents({}) == 0
    assert len(await adb.list_collection_names()) == 11


async def test_run_twice_changes_nothing(scratch_name, scratch_trio, capsys):
    assert await run_cli("--prefix", scratch_name, "--quiet") == 0
    assert await run_cli("--prefix", scratch_name, "--quiet") == 0
    assert await scratch_trio.users.count_documents({}) == 3
    assert await scratch_trio.destinations.count_documents({}) == len(CURATED)


async def test_drop_with_yes_rebuilds_exactly_the_three_databases(scratch_name, scratch_trio, mongo_client, capsys):
    bystander = mongo_client[f"{scratch_name}_bystander"]  # next to the trio, not part of it
    legacy = mongo_client[scratch_name]  # the bare name: the old single-database layout
    try:
        await bystander.keep.insert_one({"x": 1})
        await legacy.keep.insert_one({"x": 1})
        await scratch_trio.databases["travel"].leftover.insert_one({"x": 1})
        await scratch_trio.databases["users"].users.insert_one({"email": "stale@x.com"})
        assert await run_cli("--prefix", scratch_name, "--drop", "--yes") == 0
        assert "leftover" not in await scratch_trio.databases["travel"].list_collection_names()
        assert await scratch_trio.users.count_documents({"email": "stale@x.com"}) == 0
        assert await scratch_trio.users.count_documents({}) == 3
        assert await bystander.keep.count_documents({}) == 1
        assert await legacy.keep.count_documents({}) == 1
    finally:
        await mongo_client.drop_database(f"{scratch_name}_bystander")


async def test_drop_asks_for_the_prefix(scratch_name, scratch_trio, monkeypatch, capsys):
    leftover = scratch_trio.databases["travel"].leftover
    await leftover.insert_one({"x": 1})

    monkeypatch.setattr("builtins.input", lambda _prompt="": "wrong-name")
    assert await run_cli("--prefix", scratch_name, "--drop") == 2
    assert await leftover.count_documents({}) == 1  # nothing was dropped

    monkeypatch.setattr("builtins.input", lambda _prompt="": scratch_name)
    assert await run_cli("--prefix", scratch_name, "--drop", "--quiet") == 0
    assert "leftover" not in await scratch_trio.databases["travel"].list_collection_names()


async def test_drop_without_a_terminal_and_without_yes_is_refused(scratch_name, scratch_trio, monkeypatch, capsys):
    leftover = scratch_trio.databases["travel"].leftover
    await leftover.insert_one({"x": 1})

    def no_terminal(_prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", no_terminal)
    assert await run_cli("--prefix", scratch_name, "--drop") == 2
    assert "--yes" in capsys.readouterr().err
    assert await leftover.count_documents({}) == 1


async def test_strict_exits_non_zero_when_a_module_is_missing(scratch_name, scratch_trio, monkeypatch, capsys):
    monkeypatch.setattr("agentflow.db.schema.SCHEMA_MODULES", (*SCHEMA_MODULES, "not_written_yet"))
    assert await run_cli("--prefix", scratch_name, "--strict", "--quiet") == 1
    assert "not_written_yet" in capsys.readouterr().err
    assert await scratch_trio.list_collection_names() == []


async def test_run_exits_non_zero_when_mongodb_is_unreachable(monkeypatch, capsys):
    from agentflow.config import get_settings

    monkeypatch.setenv("MONGODB_URL", "mongodb://127.0.0.1:1")
    get_settings.cache_clear()
    try:
        assert await run_cli("--prefix", "tp_accounts_unreachable", "--quiet") == 1
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    err = capsys.readouterr().err
    assert "cannot reach MongoDB" in err


async def test_the_old_db_option_points_at_prefix(capsys):
    assert await run_cli("--db", "anything") == 2
    err = capsys.readouterr().err
    assert "--prefix" in err and "three databases" in err


async def test_an_invalid_prefix_is_refused_before_anything_is_touched(capsys):
    assert await run_cli("--prefix", "bad.name") == 2
    assert "invalid database prefix" in capsys.readouterr().err


async def test_a_database_of_the_previous_layout_is_left_alone_by_a_prefix_run(
    scratch_name, scratch_trio, mongo_client, capsys
):
    """The old single database sits at the bare name; the trio is created next to it."""
    legacy = mongo_client[scratch_name]
    await build_legacy_database(legacy)
    before = {n: await legacy[n].count_documents({}) for n in await legacy.list_collection_names()}
    assert await run_cli("--prefix", scratch_name, "--quiet") == 0
    after = {n: await legacy[n].count_documents({}) for n in await legacy.list_collection_names()}
    assert after == before
    assert len(await scratch_trio.list_collection_names()) == 11


def test_redact_url_hides_credentials():
    assert "secret" not in init_db.redact_url("mongodb://user:secret@host:27017/db")
    assert init_db.redact_url("mongodb://localhost:27017") == "mongodb://localhost:27017"


def test_parse_args_flags():
    args = parse_args(
        ["--drop", "--yes", "--test-db", "--prefix", "x", "--no-seed", "--strict", "--quiet", "--explain"]
    )
    assert (args.drop, args.yes, args.test_db, args.prefix, args.no_seed, args.strict, args.quiet,
            args.explain) == (True, True, True, "x", True, True, True, True)
