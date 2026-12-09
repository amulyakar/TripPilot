"""The two planner collections, `runs` and `run_steps`, against a real MongoDB.

Each validator must accept a realistic document and refuse a bad one, and each index must
exist with exactly the declared options. Two of them carry correctness: the unique
`(run_id, key)` on `run_steps` (a run has each step once) and the partial index on
`runs.state` that serves the startup sweep of runs still queued or running.
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime, timedelta

import pytest
from pymongo.errors import DuplicateKeyError, WriteError

from agentflow.db.schema import ensure_collection, load_specs
from agentflow.db.schema import run_steps as steps_schema
from agentflow.db.schema import runs as runs_schema
from agentflow.db.schema import trips as trips_schema

NOW = datetime(2026, 11, 16, 9, 0, tzinfo=UTC)
TRIP = "64b64c7e8f1d2a0012345678"
USER = "64b64c7e8f1d2a0012345679"
RUN = "64b64c7e8f1d2a001234567a"


def run_doc(**overrides) -> dict:
    doc = {
        "schema_version": 2,
        "trip_id": TRIP,
        "user_id": USER,
        "number": 1,
        "request": "Plan a 4 night trip from Delhi to Goa for 2 people, budget 60000 INR",
        "state": "completed_with_warnings",
        "started_at": NOW,
        "finished_at": NOW + timedelta(seconds=41),
        "duration_ms": 41_250,
        "steps_summary": {"total": 8, "pending": 0, "running": 0, "retrying": 0, "done": 7, "failed": 0, "skipped": 1},
        "warning_count": 2,
        "error": None,
        "created_at": NOW,
        "updated_at": NOW + timedelta(seconds=41),
    }
    for key, value in overrides.items():
        if value is ...:
            doc.pop(key, None)
        else:
            doc[key] = value
    return doc


def step_doc(**overrides) -> dict:
    doc = {
        "schema_version": 2,
        "run_id": RUN,
        "trip_id": TRIP,
        "user_id": USER,
        "key": "flights",
        "order": 2,
        "label": "Search flights DEL to GOI",
        "status": "done",
        "attempts": 2,
        "started_at": NOW,
        "finished_at": NOW + timedelta(seconds=6),
        "duration_ms": 6_100,
        "note": "5 options found",
        "warnings": ["One provider did not answer"],
        "error": None,
    }
    for key, value in overrides.items():
        if value is ...:
            doc.pop(key, None)
        else:
            doc[key] = value
    return doc


@pytest.fixture
async def planner(trio):
    """The scratch trio with only the two planner collections created."""
    for spec in (runs_schema.SPEC, steps_schema.SPEC):
        await ensure_collection(trio, spec)
    return trio


async def refused(collection, doc) -> bool:
    try:
        await collection.insert_one(doc)
    except WriteError as exc:
        return exc.code == 121  # DocumentValidationFailure
    return False


def keys_of(info: dict) -> list[tuple]:
    return [tuple(pair) for pair in info["key"]]


# --- the specs themselves ----------------------------------------------------------------------------


def test_both_specs_live_in_the_planner_database_and_are_registered():
    by_name = {spec.name: spec for spec in load_specs()}
    for name in ("runs", "run_steps"):
        assert by_name[name].database == "planner"
        assert by_name[name].description
        assert by_name[name].validator["bsonType"] == "object"
        assert by_name[name].indexes
        assert all(index.why for index in by_name[name].indexes)
        assert len({i.name for i in by_name[name].indexes}) == len(by_name[name].indexes)


def test_the_validators_require_what_a_run_and_a_step_cannot_do_without():
    assert set(runs_schema.VALIDATOR["required"]) == {
        "trip_id", "user_id", "number", "request", "state", "created_at",
    }
    assert set(steps_schema.VALIDATOR["required"]) == {
        "run_id", "trip_id", "user_id", "key", "order", "status",
    }


def test_the_enums_are_the_documented_ones():
    props = runs_schema.VALIDATOR["properties"]
    assert props["state"]["enum"] == [
        "queued", "running", "completed", "completed_with_warnings", "completed_with_errors",
        "failed", "cancelled", "interrupted",
    ]
    assert runs_schema.ACTIVE_STATES == ("queued", "running")
    assert set(runs_schema.TERMINAL_STATES) == set(runs_schema.RUN_STATES) - {"queued", "running"}
    step = steps_schema.VALIDATOR["properties"]
    assert step["key"]["enum"] == [
        "understand", "flights", "hotels", "places", "itinerary", "booking", "verification", "answer",
    ]
    assert step["status"]["enum"] == ["pending", "running", "retrying", "done", "failed", "skipped"]
    assert runs_schema.STEPS_SUMMARY_KEYS == (
        "total", "pending", "running", "retrying", "done", "failed", "skipped",
    )


def test_trips_no_longer_carry_the_planning_record_only_two_pointers_to_it():
    """The planning record moved here: the trip keeps `latest_run_id` and `planning_state`,
    in the same vocabulary the run uses, and nothing else about how it was planned."""
    props = trips_schema.VALIDATOR["properties"]
    assert "planning" not in props
    assert "latest_run_id" in props and "planning_state" in props
    assert props["planning_state"]["enum"] == list(runs_schema.RUN_STATES)
    assert trips_schema.PLANNING_STATES == runs_schema.RUN_STATES
    assert trips_schema.ACTIVE_STATES == runs_schema.ACTIVE_STATES
    assert trips_schema.TERMINAL_STATES == runs_schema.TERMINAL_STATES
    assert trips_schema.STEP_KEYS == steps_schema.STEP_KEYS
    assert trips_schema.STEP_STATUSES == steps_schema.STEP_STATUSES
    # every field the old `planning` block had has a home in the planner collections
    for field in ("state", "started_at", "finished_at", "duration_ms"):
        assert field in runs_schema.VALIDATOR["properties"], field
    for field in ("key", "label", "status", "attempts", "started_at", "finished_at", "duration_ms", "note", "warnings"):
        assert field in steps_schema.VALIDATOR["properties"], field


def test_no_model_agent_token_or_prompt_data_can_be_stored():
    """The docs/DATABASE.md rule, enforced on the field names themselves."""
    forbidden = ("model", "token", "prompt", "agent", "llm", "tool", "claim", "source")
    for schema in (runs_schema.VALIDATOR, steps_schema.VALIDATOR):
        names = [
            part.lower()
            for part in _all_keys(schema)
            if part not in {"properties", "items", "bsonType", "enum", "minimum", "required", "type"}
        ]
        for name in names:
            assert not any(word in name for word in forbidden), name
    assert "additionalProperties" not in json.dumps(runs_schema.VALIDATOR)  # open, like the others


def _all_keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _all_keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from _all_keys(item)


# --- runs: validator ----------------------------------------------------------------------------------


async def test_a_realistic_run_is_accepted(planner):
    await planner.runs.insert_one(run_doc())


async def test_a_run_that_has_only_just_been_queued_is_accepted(planner):
    await planner.runs.insert_one(
        {"trip_id": TRIP, "user_id": USER, "number": 1, "request": "Delhi to Goa", "state": "queued", "created_at": NOW}
    )


async def test_a_failed_run_with_an_error_is_accepted(planner):
    await planner.runs.insert_one(run_doc(state="failed", error="Every flight provider was unavailable"))


@pytest.mark.parametrize("field", ["trip_id", "user_id", "number", "request", "state", "created_at"])
async def test_a_run_missing_a_required_field_is_refused(planner, field):
    assert await refused(planner.runs, run_doc(**{field: ...}))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("state", "done"),  # a step status, not a run state
        ("state", "booked"),  # a trip status, not a run state
        ("number", 0),
        ("number", -1),
        ("number", "1"),
        ("trip_id", 12345),
        ("user_id", None),
        ("request", None),
        ("started_at", "2026-11-16"),
        ("duration_ms", -5),
        ("duration_ms", "fast"),
        ("warning_count", -1),
        ("warning_count", "none"),
        ("error", 500),
        ("steps_summary", {"total": 8}),  # every counter is required
        ("steps_summary", {**run_doc()["steps_summary"], "done": -1}),
        ("steps_summary", {**run_doc()["steps_summary"], "done": "7"}),
        ("created_at", "yesterday"),
    ],
    ids=lambda v: str(v)[:40],
)
async def test_a_bad_run_is_refused(planner, field, value):
    assert await refused(planner.runs, run_doc(**{field: value}))
    assert await planner.runs.count_documents({}) == 0


@pytest.mark.parametrize("state", runs_schema.RUN_STATES)
async def test_every_run_state_is_accepted(planner, state):
    await planner.runs.insert_one(run_doc(state=state, number=1))


# --- run_steps: validator ------------------------------------------------------------------------------


async def test_a_realistic_step_is_accepted(planner):
    await planner.run_steps.insert_one(step_doc())


async def test_a_step_that_has_not_started_is_accepted(planner):
    await planner.run_steps.insert_one(
        {"run_id": RUN, "trip_id": TRIP, "user_id": USER, "key": "understand", "order": 1, "status": "pending"}
    )


async def test_a_failed_step_with_an_error_is_accepted(planner):
    await planner.run_steps.insert_one(step_doc(status="failed", error="The provider timed out", note=None))


@pytest.mark.parametrize("field", ["run_id", "trip_id", "user_id", "key", "order", "status"])
async def test_a_step_missing_a_required_field_is_refused(planner, field):
    assert await refused(planner.run_steps, step_doc(**{field: ...}))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("key", "geocoding"),
        ("key", "Flights"),
        ("status", "success"),  # the old task vocabulary
        ("status", "completed"),  # a run state
        ("order", 0),
        ("order", "2"),
        ("attempts", -1),
        ("attempts", "twice"),
        ("duration_ms", -1),
        ("started_at", "now"),
        ("note", 5),
        ("warnings", "one"),
        ("warnings", [1, 2]),
        ("error", {"message": "x"}),
        ("run_id", None),
        ("label", 7),
    ],
    ids=lambda v: str(v)[:40],
)
async def test_a_bad_step_is_refused(planner, field, value):
    assert await refused(planner.run_steps, step_doc(**{field: value}))
    assert await planner.run_steps.count_documents({}) == 0


async def test_every_step_key_and_status_is_accepted(planner):
    for order, key in enumerate(steps_schema.STEP_KEYS, start=1):
        await planner.run_steps.insert_one(step_doc(key=key, order=order))
    for index, status in enumerate(steps_schema.STEP_STATUSES):
        await planner.run_steps.insert_one(step_doc(run_id=f"run-{index}", status=status))


async def test_validators_run_in_moderate_error_mode(planner):
    for collection in (planner.runs, planner.run_steps):
        info = await collection.options()
        assert "$jsonSchema" in info["validator"]
        assert info["validationLevel"] == "moderate"
        assert info["validationAction"] == "error"


# --- indexes ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("spec", [runs_schema.SPEC, steps_schema.SPEC], ids=lambda s: s.name)
async def test_every_declared_index_exists_with_its_options(planner, spec):
    actual = await planner[spec.name].index_information()
    assert set(actual) - {"_id_"} == {index.name for index in spec.indexes}
    for index in spec.indexes:
        info = actual[index.name]
        assert bool(info.get("unique", False)) is index.unique, index.name
        assert bool(info.get("sparse", False)) is index.sparse, index.name
        assert info.get("expireAfterSeconds") == index.ttl_seconds, index.name
        assert info.get("partialFilterExpression") == index.partial, index.name
        assert keys_of(info) == [tuple(k) for k in index.keys], index.name


async def test_runs_indexes(planner):
    info = await planner.runs.index_information()
    assert info["runs_trip_number"]["unique"] is True
    assert keys_of(info["runs_trip_number"]) == [("trip_id", 1), ("number", 1)]
    assert keys_of(info["runs_user_state"]) == [("user_id", 1), ("state", 1), ("created_at", -1)]
    assert not info["runs_user_state"].get("unique")
    assert keys_of(info["runs_active"]) == [("state", 1)]
    assert info["runs_active"]["partialFilterExpression"] == {"state": {"$in": ["queued", "running"]}}


async def test_run_steps_indexes(planner):
    info = await planner.run_steps.index_information()
    assert info["run_steps_run_key"]["unique"] is True
    assert keys_of(info["run_steps_run_key"]) == [("run_id", 1), ("key", 1)]
    assert keys_of(info["run_steps_run_order"]) == [("run_id", 1), ("order", 1)]
    assert not info["run_steps_run_order"].get("unique")
    assert keys_of(info["run_steps_trip"]) == [("trip_id", 1), ("run_id", 1), ("order", 1)]


async def test_a_trip_has_one_run_with_a_given_number(planner):
    await planner.runs.insert_one(run_doc())
    with pytest.raises(DuplicateKeyError):
        await planner.runs.insert_one(run_doc())
    await planner.runs.insert_one(run_doc(number=2))  # the re-plan is run 2
    await planner.runs.insert_one(run_doc(trip_id="64b64c7e8f1d2a00123456ff"))  # another trip, run 1


async def test_a_run_has_each_step_once(planner):
    await planner.run_steps.insert_one(step_doc())
    with pytest.raises(DuplicateKeyError):
        await planner.run_steps.insert_one(step_doc(order=3))  # same run and key
    await planner.run_steps.insert_one(step_doc(key="hotels", order=3))
    await planner.run_steps.insert_one(step_doc(run_id="64b64c7e8f1d2a00123456aa"))  # another run


async def test_a_runs_steps_come_back_in_order(planner):
    for order, key in reversed(list(enumerate(steps_schema.STEP_KEYS, start=1))):
        await planner.run_steps.insert_one(step_doc(key=key, order=order))
    found = await planner.run_steps.find({"run_id": RUN}).sort("order", 1).to_list(20)
    assert [d["key"] for d in found] == list(steps_schema.STEP_KEYS)
    plan = await planner.run_steps.find({"run_id": RUN}).sort("order", 1).explain()
    assert "run_steps_run_order" in json.dumps(plan["queryPlanner"]["winningPlan"], default=str)


async def test_the_active_runs_index_holds_only_runs_that_are_queued_or_running(planner):
    await planner.runs.insert_one(run_doc(number=1, state="queued"))
    await planner.runs.insert_one(run_doc(number=2, state="running"))
    await planner.runs.insert_one(run_doc(number=3, state="completed"))
    await planner.runs.insert_one(run_doc(number=4, state="failed"))
    await planner.runs.insert_one(run_doc(number=5, state="interrupted"))
    sweep = {"state": {"$in": list(runs_schema.ACTIVE_STATES)}}
    # Hinting a partial index returns only the documents it covers.
    hinted = await planner.runs.find(sweep).hint("runs_active").to_list(10)
    assert sorted(d["state"] for d in hinted) == ["queued", "running"]
    plan = await planner.runs.find(sweep).explain()
    assert "runs_active" in json.dumps(plan["queryPlanner"]["winningPlan"], default=str)


async def test_a_users_runs_are_found_by_state(planner):
    await planner.runs.insert_one(run_doc(number=1, state="failed"))
    await planner.runs.insert_one(run_doc(number=2, state="completed"))
    plan = await planner.runs.find({"user_id": USER, "state": "failed"}).sort("created_at", -1).explain()
    assert "runs_user_state" in json.dumps(plan["queryPlanner"]["winningPlan"], default=str)


async def test_applying_the_planner_specs_twice_changes_nothing(planner):
    for spec in (runs_schema.SPEC, steps_schema.SPEC):
        before = await planner[spec.name].index_information()
        again = await ensure_collection(planner, spec)
        assert again["created"] is False
        assert again["database"] == "planner"
        assert again["indexes"] == [i.name for i in spec.indexes]
        assert await planner[spec.name].index_information() == before


async def test_the_planner_specs_create_only_the_planner_collections(planner):
    assert sorted(await planner.databases["planner"].list_collection_names()) == ["run_steps", "runs"]
    assert await planner.databases["users"].list_collection_names() == []
    assert await planner.databases["travel"].list_collection_names() == []


async def test_a_run_survives_a_deep_copy_round_trip(planner):
    original = run_doc()
    await planner.runs.insert_one(copy.deepcopy(original))
    stored = await planner.runs.find_one({"trip_id": TRIP})
    stored.pop("_id")
    assert stored == original
