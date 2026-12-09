"""scripts/migrate_to_v3.py: the old single database into the three databases.

The "old database" is built here from the same trip documents the API tests use, with their
embedded `planning` block, in a scratch database. The migration must keep every document,
split each `planning` block into one run and its steps, leave the source untouched, be safe to
repeat, and produce trips that read back through the API's views exactly as before.
"""

from __future__ import annotations

import copy

import pytest
from bson import ObjectId

from agentflow.api import views
from agentflow.db.repositories import trips as trips_repo
from scripts import migrate_to_v3 as migrate
from tests.conftest import insert_user
from tests.support import trip_docs as docs

QUIET = lambda *_a, **_k: None  # noqa: E731


@pytest.fixture
async def old(mongo_client, prefix):
    """A database in the previous single-database layout, named like the bare prefix."""
    database = mongo_client[prefix]
    user_id = await insert_user(database, "Demo User", "demo@trippilot.app")
    originals = [
        docs.finished_trip(user_id),
        docs.queued_trip(user_id),
        docs.failed_trip(user_id),
        docs.planned_trip(user_id, over_budget=True),
    ]
    for each in originals:
        await database.trips.insert_one(copy.deepcopy(each.trip))
        if each.itinerary is not None:
            await database.itineraries.insert_one(copy.deepcopy(each.itinerary))
        for booking in each.bookings:
            await database.bookings.insert_one(copy.deepcopy(booking))
    await database.audit_log.insert_one({"event": "login_success", "user_id": user_id, "created_at": docs.T0})
    await database.provider_cache.insert_one(
        {"key": "k1", "provider": "serpapi", "payload": {}, "created_at": docs.T0,
         "expires_at": docs.T0.replace(year=2099)}
    )
    return database, originals, user_id


async def ids_of(trio) -> dict[str, list[str]]:
    return {
        name: sorted([str(d["_id"]) async for d in trio[name].find({}, {"_id": 1})])
        for name in ("trips", "runs", "run_steps")
    }


async def snapshot(database) -> dict[str, int]:
    return {name: await database[name].count_documents({}) for name in await database.list_collection_names()}


# --- the migration --------------------------------------------------------------------------------


async def test_a_dry_run_reads_everything_and_writes_nothing(old, trio, mongo_client):
    database, _originals, _user = old
    report = await migrate.migrate(database, trio, dry_run=True, out=QUIET)
    assert report["dry_run"] is True and report["rows"] == []
    assert await trio.list_collection_names() == []
    assert set(trio.names.values()).isdisjoint(await mongo_client.list_database_names())


async def test_every_collection_arrives_with_the_same_count(old, trio):
    database, originals, _user = old
    before = await snapshot(database)
    report = await migrate.migrate(database, trio, out=QUIET)
    assert report["ok"] is True, report["rows"]
    after = {row["collection"]: row for row in report["rows"]}
    for name in ("users", "audit_log", "provider_cache", "itineraries", "bookings", "trips"):
        assert after[name]["source"] == after[name]["target"] == before[name], name
    assert await trio.users.count_documents({}) == 1
    assert await trio.trips.count_documents({}) == len(originals)
    assert await snapshot(database) == before  # the source is untouched


async def test_collections_land_in_the_database_that_owns_them(old, trio):
    database, _o, _u = old
    await migrate.migrate(database, trio, out=QUIET)
    assert sorted(await trio.databases["users"].list_collection_names()) == ["audit_log", "login_attempts", "sessions", "users"]
    assert "trips" in await trio.databases["travel"].list_collection_names()
    assert sorted(await trio.databases["planner"].list_collection_names()) == ["run_steps", "runs"]


async def test_each_planning_block_becomes_one_run_and_its_steps(old, trio):
    database, originals, _user = old
    await migrate.migrate(database, trio, out=QUIET)
    for each in originals:
        planning = each.trip["planning"]
        trip = await trio.trips.find_one({"_id": each.trip["_id"]})
        assert "planning" not in trip
        runs = await trio.runs.find({"trip_id": each.trip_id}).to_list(5)
        assert len(runs) == 1 and str(runs[0]["_id"]) == trip["latest_run_id"]
        run = runs[0]
        assert run["state"] == planning["state"] == trip["planning_state"]
        assert run["duration_ms"] == planning["duration_ms"]
        for field in ("started_at", "finished_at"):  # MongoDB keeps milliseconds
            assert (run[field] is None) == (planning[field] is None), field
            if planning[field] is not None:
                assert abs((run[field] - planning[field]).total_seconds()) < 0.001, field
        assert run["number"] == 1 and run["user_id"] == each.trip["user_id"]
        assert run["request"] == each.trip["request"]["source_text"]
        steps = await trio.run_steps.find({"run_id": str(run["_id"])}).sort("order", 1).to_list(20)
        assert [s["key"] for s in steps] == [s["key"] for s in planning["steps"]]
        assert [s["order"] for s in steps] == list(range(1, 9))
        for new, was in zip(steps, planning["steps"]):
            for field in ("status", "attempts", "note", "warnings", "label", "duration_ms"):
                assert new[field] == was[field], (each.trip_id, was["key"], field)
        assert run["steps_summary"]["total"] == 8
        assert sum(run["steps_summary"][s] for s in ("pending", "running", "retrying", "done", "failed", "skipped")) == 8


async def test_the_migrated_trips_read_back_through_the_views_exactly_as_before(old, trio):
    database, originals, user_id = old
    await migrate.migrate(database, trio, out=QUIET)
    for each in originals:
        before = views.workflow_view(each.trip, each.itinerary, each.bookings, detail=True)
        before_tasks = views.tasks_view(each.trip, each.itinerary, each.bookings)
        composed = await trips_repo.get(trio, each.trip_id)
        assert views.workflow_view(composed, each.itinerary, each.bookings, detail=True) == before
        assert views.tasks_view(composed, each.itinerary, each.bookings) == before_tasks
        assert views.events_view(composed, each.itinerary, each.bookings) == views.events_view(
            each.trip, each.itinerary, each.bookings
        )


async def test_running_it_twice_changes_nothing(old, trio):
    database, _o, _u = old
    first = await migrate.migrate(database, trio, out=QUIET)
    ids = await ids_of(trio)
    second = await migrate.migrate(database, trio, out=QUIET)
    assert second["ok"] is True
    assert [(r["collection"], r["target"]) for r in second["rows"]] == [(r["collection"], r["target"]) for r in first["rows"]]
    assert await ids_of(trio) == ids


async def test_other_data_in_the_targets_needs_replace(old, trio):
    database, _o, user_id = old
    from agentflow.db.schema import ensure_schema

    await ensure_schema(trio)
    await insert_user(trio, "Seeded Demo", "demo@trippilot.app")  # same email, a different id (what init_db seeds)
    with pytest.raises(Exception, match="E11000|duplicate key"):
        await migrate.migrate(database, trio, out=QUIET)

    report = await migrate.migrate(database, trio, replace=True, out=QUIET)
    assert report["ok"] is True
    assert [u["_id"] async for u in trio.users.find({})] == [ObjectId(user_id)]  # the old account, not the seeded one


async def test_replace_empties_the_targets_first(old, trio):
    database, _o, _u = old
    await migrate.migrate(database, trio, out=QUIET)
    await trio.runs.insert_one(
        {"trip_id": "x" * 24, "user_id": "u", "number": 1, "request": "stray", "state": "queued",
         "created_at": docs.T0}
    )
    await migrate.migrate(database, trio, replace=True, out=QUIET)
    assert await trio.runs.count_documents({"request": "stray"}) == 0
    assert await trio.runs.count_documents({}) == 4


async def test_stale_indexes_of_the_previous_schema_are_dropped(old, trio):
    database, _o, _u = old
    from agentflow.db.schema import ensure_schema

    await ensure_schema(trio)
    await trio.trips.create_index([("planning.state", 1)], name="trips_planning_state")
    report = await migrate.migrate(database, trio, out=QUIET)
    assert "trips.trips_planning_state" in report["stale_indexes_dropped"]
    assert "trips_planning_state" not in await trio.trips.index_information()


# --- what it refuses ------------------------------------------------------------------------------------


async def test_it_refuses_a_source_that_is_one_of_the_targets(trio):
    with pytest.raises(ValueError, match="one of the target databases"):
        await migrate.migrate(trio.databases["travel"], trio, out=QUIET)


async def test_it_refuses_a_database_that_is_not_a_trippilot_database(mongo_client, prefix, trio):
    other = mongo_client[prefix]
    await other.something.insert_one({"x": 1})
    with pytest.raises(ValueError, match="no trips collection"):
        await migrate.migrate(other, trio, out=QUIET)


async def test_it_refuses_a_database_older_than_schema_version_2(mongo_client, prefix, trio):
    other = mongo_client[prefix]
    await other.trips.insert_one({"user_id": "u"})
    await other.users.insert_one({"email": "old@x.com", "is_active": True})  # no schema_version
    with pytest.raises(ValueError, match="migrate_to_v2"):
        await migrate.migrate(other, trio, out=QUIET)


# --- the pure split ------------------------------------------------------------------------------------------


def test_split_trip_derives_stable_ids():
    trip = copy.deepcopy(docs.finished_trip("64b000000000000000000001").trip)
    first = migrate.split_trip(trip)
    second = migrate.split_trip(copy.deepcopy(trip))
    assert first[1]["_id"] == second[1]["_id"]
    assert [s["_id"] for s in first[2]] == [s["_id"] for s in second[2]]
    assert len({s["_id"] for s in first[2]}) == 8


def test_split_trip_leaves_a_trip_without_planning_alone():
    trip = {"_id": ObjectId(), "user_id": "u", "status": "planning"}
    new, run, steps = migrate.split_trip(trip)
    assert run is None and steps == [] and new["planning_state"] == "queued" and new["latest_run_id"] is None


def test_split_trip_repairs_an_unknown_state_from_the_trip_status():
    trip = copy.deepcopy(docs.finished_trip("64b000000000000000000001").trip)
    trip["planning"]["state"] = "weird"
    new, run, _steps = migrate.split_trip(trip)
    assert run["state"] == "completed" and new["planning_state"] == "completed"  # the trip is booked


def test_a_failed_runs_error_is_its_first_warning():
    trip = copy.deepcopy(docs.failed_trip("64b000000000000000000001").trip)
    _new, run, _steps = migrate.split_trip(trip)
    assert run["state"] == "failed" and "Missing: destination" in run["error"]
    assert run["warning_count"] == 1
