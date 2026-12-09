"""`TripPilotDB`: routing a collection name to the right one of the three databases.

These run without MongoDB: the three databases are small stand-ins that remember which
database a collection was asked from. What needs a real server (creating, dropping,
`status`, `drop_all`) is in tests/integration/dbsplit.
"""

from __future__ import annotations

import dataclasses

import pytest

from agentflow.db.client import TripPilotDB, UnknownCollectionError, collection_roles
from agentflow.db.layout import (
    DATABASE_ROLES,
    MAX_PREFIX_LENGTH,
    check_prefix,
    database_names,
)
from agentflow.db.schema import (
    LEGACY_COLLECTIONS,
    SCHEMA_MODULES,
    CollectionSpec,
    collections_by_database,
    load_specs,
)
from scripts.e2e_cleanup import e2e_databases

USERS = ("users", "sessions", "login_attempts", "audit_log")
TRAVEL = ("destinations", "provider_cache", "trips", "itineraries", "bookings")
PLANNER = ("runs", "run_steps")


class FakeDatabase:
    """Stands in for a pymongo database: names itself and hands out marked collections."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.client = object()

    def __getitem__(self, collection: str) -> tuple[str, str]:
        return (self.name, collection)

    def get_collection(self, collection: str, *args, **kwargs) -> tuple[str, str]:
        return (self.name, collection)


@pytest.fixture
def db() -> TripPilotDB:
    return TripPilotDB({role: FakeDatabase(f"x_{role}") for role in DATABASE_ROLES})


# --- the layout -----------------------------------------------------------------------------


def test_the_three_databases_are_named_from_one_prefix():
    assert DATABASE_ROLES == ("users", "travel", "planner")
    assert database_names("tp") == {"users": "tp_users", "travel": "tp_travel", "planner": "tp_planner"}


@pytest.mark.parametrize("bad", ["", "a b", "a.b", "a/b", "a$b", "a*b", "_lead", "-lead", "x" * (MAX_PREFIX_LENGTH + 1)])
def test_a_prefix_that_cannot_name_a_database_is_refused(bad):
    with pytest.raises(ValueError):
        check_prefix(bad)
    with pytest.raises(ValueError):
        database_names(bad)


@pytest.mark.parametrize("good", ["tp", "tp_backend", "trippilot_gated_e2e", "A1", "x" * MAX_PREFIX_LENGTH])
def test_a_reasonable_prefix_is_accepted(good):
    assert check_prefix(good) == good
    assert all(len(name) < 64 for name in database_names(good).values())


# --- every spec says where it lives ------------------------------------------------------------


def test_every_spec_declares_its_database():
    specs = load_specs()
    assert len(specs) == len(SCHEMA_MODULES) == 11
    assert all(spec.database in DATABASE_ROLES for spec in specs)


def test_the_collections_are_split_as_decided():
    assert collections_by_database() == {
        "users": list(USERS),
        "travel": list(TRAVEL),
        "planner": list(PLANNER),
    }


def test_a_spec_cannot_name_a_database_that_does_not_exist():
    with pytest.raises(ValueError, match="must be one of users, travel, planner"):
        CollectionSpec(name="x", description="x", database="elsewhere")


def test_a_spec_without_a_database_is_refused_when_the_schema_loads(monkeypatch):
    from agentflow.db.schema import users

    monkeypatch.setattr(users, "SPEC", dataclasses.replace(users.SPEC, database=None))
    with pytest.raises(ValueError, match="users.py: SPEC must declare `database`"):
        load_specs()


def test_no_collection_name_collides_with_a_facade_attribute():
    """`db.<name>` must reach the collection, not a method of the facade."""
    assert [name for name in collection_roles() if hasattr(TripPilotDB, name)] == []


def test_legacy_collections_are_never_current_ones():
    """`drop_legacy` may only ever drop names that are not part of the schema."""
    assert not set(LEGACY_COLLECTIONS) & set(SCHEMA_MODULES)
    assert not set(LEGACY_COLLECTIONS) & set(collection_roles())


# --- routing --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("names", "role"), [(USERS, "users"), (TRAVEL, "travel"), (PLANNER, "planner")])
def test_attribute_access_reaches_the_right_database(db, names, role):
    for name in names:
        assert getattr(db, name) == (f"x_{role}", name)
        assert db.role_of(name) == role
        assert db.database_for(name).name == f"x_{role}"


@pytest.mark.parametrize(("names", "role"), [(USERS, "users"), (TRAVEL, "travel"), (PLANNER, "planner")])
def test_item_access_reaches_the_right_database(db, names, role):
    for name in names:
        assert db[name] == (f"x_{role}", name)
        assert db.get_collection(name) == (f"x_{role}", name)


def test_the_examples_in_the_task():
    db = TripPilotDB({role: FakeDatabase(f"tp_{role}") for role in DATABASE_ROLES})
    assert db.users == ("tp_users", "users")
    assert db["sessions"] == ("tp_users", "sessions")
    assert db.trips == ("tp_travel", "trips")
    assert db.runs == ("tp_planner", "runs")


def test_names_and_databases_expose_the_split(db):
    assert db.names == {"users": "x_users", "travel": "x_travel", "planner": "x_planner"}
    assert set(db.databases) == set(DATABASE_ROLES)
    assert db.databases["travel"].name == "x_travel"
    assert db.collection_names() == sorted(USERS + TRAVEL + PLANNER)


def test_an_unknown_collection_is_a_clear_error_not_a_stray_collection(db):
    with pytest.raises(AttributeError, match="unknown collection 'workflows'.*declared in agentflow/db/schema"):
        db.workflows
    with pytest.raises(UnknownCollectionError, match="unknown collection 'leftover'"):
        db["leftover"]
    with pytest.raises(UnknownCollectionError):
        db.database_for("tasks")
    with pytest.raises(UnknownCollectionError):
        db.role_of("")


def test_the_error_lists_the_collections_that_do_exist(db):
    with pytest.raises(UnknownCollectionError) as caught:
        db["nope"]
    for name in USERS + TRAVEL + PLANNER:
        assert name in str(caught.value)


def test_hasattr_is_honest_and_underscore_names_are_never_collections(db):
    assert hasattr(db, "trips") and not hasattr(db, "trpis")
    assert not hasattr(db, "_private")
    assert not hasattr(db, "__wrapped__")


def test_a_facade_needs_exactly_one_database_per_role():
    with pytest.raises(ValueError, match="exactly one database per role"):
        TripPilotDB({"users": FakeDatabase("a"), "travel": FakeDatabase("b")})
    with pytest.raises(ValueError):
        TripPilotDB({**{r: FakeDatabase(r) for r in DATABASE_ROLES}, "extra": FakeDatabase("c")})


def test_for_prefix_builds_the_three_names_from_a_client():
    class Client:
        def __getitem__(self, name):
            return FakeDatabase(name)

    db = TripPilotDB.for_prefix(Client(), "tp_unit")
    assert db.names == {"users": "tp_unit_users", "travel": "tp_unit_travel", "planner": "tp_unit_planner"}
    assert db.prefix == "tp_unit"
    with pytest.raises(ValueError):
        TripPilotDB.for_prefix(Client(), "no good")


def test_single_puts_every_role_in_one_database():
    one = FakeDatabase("legacy")
    db = TripPilotDB.single(one)
    assert db.users == ("legacy", "users") and db.runs == ("legacy", "runs")
    assert set(db.names.values()) == {"legacy"}
    assert db.prefix is None


def test_routing_can_be_overridden_for_a_double():
    db = TripPilotDB({r: FakeDatabase(r) for r in DATABASE_ROLES}, roles={"things": "planner"})
    assert db.things == ("planner", "things")
    with pytest.raises(AttributeError):
        db.users  # not in this routing table


def test_repr_names_the_databases(db):
    assert "users=x_users" in repr(db) and "planner=x_planner" in repr(db)


async def test_command_refuses_what_it_cannot_route(db):
    for command in ("dropDatabase", "listCollections", "aggregate"):
        with pytest.raises(ValueError, match="does not route"):
            await db.command(command)
    with pytest.raises(ValueError, match="does not route"):
        await db.command("collMod")  # a collection command without a collection name


async def test_a_collection_command_for_an_unknown_collection_is_refused(db):
    class Recording(FakeDatabase):
        async def command(self, *args, **kwargs):
            raise AssertionError("nothing may be run for an unknown collection")

    recording = TripPilotDB({r: Recording(r) for r in DATABASE_ROLES})
    with pytest.raises(UnknownCollectionError):
        await recording.command("collMod", "workflows", validator={})


async def test_collection_commands_run_on_the_database_that_holds_the_collection():
    ran = []

    class Recording(FakeDatabase):
        async def command(self, *args, **kwargs):
            ran.append((self.name, args))
            return {"ok": 1}

    db = TripPilotDB({r: Recording(r) for r in DATABASE_ROLES})
    await db.command("collMod", "runs", validatorLevel="off")
    await db.command("collMod", "users", validationLevel="off")
    await db.command("drop", "bookings")
    assert ran == [
        ("planner", ("collMod", "runs")),
        ("users", ("collMod", "users")),
        ("travel", ("drop", "bookings")),
    ]


# --- the end-to-end cleanup only matches e2e databases ------------------------------------------------


def test_e2e_cleanup_matches_only_the_three_databases_of_an_e2e_prefix():
    names = [
        "admin", "local", "tp_users", "tp_travel", "tp_planner",
        "travel_planner", "travel_planner_e2e",  # the old single e2e database is not matched
        "tp_test_users", "tp_style_be_test",
        "travel_planner_e2e_users", "travel_planner_e2e_travel", "travel_planner_e2e_planner",
        "trippilot_gated_e2e_users", "trippilot_gated_e2e_planner",
        "e2e_users",  # no prefix in front
        "x_e2e_users_backup", "x_e2e_cache",
    ]
    assert e2e_databases(names) == [
        "travel_planner_e2e_planner", "travel_planner_e2e_travel", "travel_planner_e2e_users",
        "trippilot_gated_e2e_planner", "trippilot_gated_e2e_users",
    ]
