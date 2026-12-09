"""The `trips`, `itineraries` and `bookings` collection specs, against a real MongoDB.

Each validator must accept a realistic document (built from the sample fixtures, not from
the repositories) and refuse a bad one; each index must exist with the options DATABASE.md
gives it, because two of them carry correctness: the unique `(trip_id, kind)` on bookings is
the double-booking guard, and the partial index on `planning.state` serves the startup sweep.
"""

from __future__ import annotations

import copy

import pytest
from pymongo.errors import DuplicateKeyError, WriteError

from agentflow.db.schema import ensure_collection
from agentflow.db.schema import bookings as bookings_schema
from agentflow.db.schema import itineraries as itineraries_schema
from agentflow.db.schema import trips as trips_schema
from tests.integration.pipeline.documents import (
    TRIP_ID,
    flight_booking_doc,
    hotel_booking_doc,
    itinerary_doc,
    trip_doc,
)

SPECS = (trips_schema.SPEC, itineraries_schema.SPEC, bookings_schema.SPEC)


@pytest.fixture
async def pipeline_db(db):
    for spec in SPECS:
        await ensure_collection(db, spec)
    return db


def drop(doc: dict, dotted: str) -> dict:
    """A copy of `doc` without the field at `dotted`."""
    clone = copy.deepcopy(doc)
    node = clone
    *path, last = dotted.split(".")
    for part in path:
        node = node[part]
    del node[last]
    return clone


def put(doc: dict, dotted: str, value) -> dict:
    clone = copy.deepcopy(doc)
    node = clone
    *path, last = dotted.split(".")
    for part in path:
        node = node[int(part)] if isinstance(node, list) else node[part]
    if isinstance(node, list):
        node[int(last)] = value
    else:
        node[last] = value
    return clone


async def refused(collection, doc) -> bool:
    try:
        await collection.insert_one(doc)
    except WriteError as exc:
        return exc.code == 121  # DocumentValidationFailure
    return False


# --- the specs themselves --------------------------------------------------------------


def test_each_spec_names_its_collection_and_explains_every_index():
    assert [s.name for s in SPECS] == ["trips", "itineraries", "bookings"]
    for spec in SPECS:
        assert spec.description
        assert spec.validator and spec.validator["required"]
        assert spec.indexes
        assert all(index.why for index in spec.indexes), spec.name


def test_the_validators_require_what_the_contract_requires():
    assert set(trips_schema.VALIDATOR["required"]) == {
        "user_id", "title", "status", "planning_state", "created_at",
    }
    assert "planning" not in trips_schema.VALIDATOR["properties"]  # how it went lives in the planner database
    assert set(itineraries_schema.VALIDATOR["required"]) == {"trip_id", "user_id", "version", "created_at"}
    assert set(bookings_schema.VALIDATOR["required"]) == {
        "trip_id", "user_id", "kind", "provider", "status", "sandbox", "created_at",
    }


def test_the_enums_are_the_documented_ones():
    props = trips_schema.VALIDATOR["properties"]
    assert props["status"]["enum"] == [
        "planning", "planned", "booked", "partially_booked", "failed", "cancelled", "interrupted",
    ]
    # The trip's copy of the run's state: the same vocabulary the planner collections use.
    assert props["planning_state"]["enum"] == [
        "queued", "running", "completed", "completed_with_warnings", "completed_with_errors",
        "failed", "cancelled", "interrupted",
    ]
    assert props["latest_run_id"]["bsonType"] == ["string", "null"]
    assert bookings_schema.VALIDATOR["properties"]["kind"]["enum"] == ["flight", "hotel"]
    assert bookings_schema.VALIDATOR["properties"]["status"]["enum"] == [
        "pending", "confirmed", "failed", "cancelled",
    ]


# --- trips ------------------------------------------------------------------------------


async def test_a_realistic_trip_is_accepted(pipeline_db):
    await pipeline_db.trips.insert_one(trip_doc())


async def test_a_trip_that_has_only_just_been_requested_is_accepted(pipeline_db):
    from agentflow.db.repositories.trips import create_trip

    trip_id = await create_trip(pipeline_db, "64b000000000000000000001", "Plan a trip from Delhi to Goa")
    stored = await pipeline_db.trips.find_one({"user_id": "64b000000000000000000001"})
    assert str(stored["_id"]) == trip_id
    assert stored["request"] == {"source_text": "Plan a trip from Delhi to Goa"}


@pytest.mark.parametrize("field", ["user_id", "title", "status", "planning_state", "created_at"])
async def test_a_trip_missing_a_required_field_is_refused(pipeline_db, field):
    assert await refused(pipeline_db.trips, drop(trip_doc(), field))


@pytest.mark.parametrize(
    "dotted,value",
    [
        ("status", "booked_ish"),
        ("status", "running"),  # a build-run state is not a trip status
        ("planning_state", "booked"),  # and the reverse
        ("planning_state", "success"),  # the old task vocabulary
        ("latest_run_id", 12345),
        ("user_id", 12345),
        ("title", None),
        ("warnings", "one string"),
        ("request.travellers", "two"),
        ("headline.within_budget", "yes"),
        ("booking.status", "confirmed"),
        ("travellers.0.role", "boss"),
        ("created_at", "yesterday"),
    ],
)
async def test_a_trip_with_a_bad_value_is_refused(pipeline_db, dotted, value):
    assert await refused(pipeline_db.trips, put(trip_doc(), dotted, value))


async def test_a_trip_may_have_no_headline_booking_or_verification_yet(pipeline_db):
    doc = trip_doc(
        headline=None, booking=None, verification=None, travellers=[], status="planning",
        planning_state="running",
    )
    await pipeline_db.trips.insert_one(doc)


async def test_a_trip_may_have_no_run_yet(pipeline_db):
    doc = trip_doc(latest_run_id=None, status="planning", planning_state="queued")
    await pipeline_db.trips.insert_one(doc)


async def test_the_trip_indexes_exist_with_the_documented_options(pipeline_db):
    info = await pipeline_db.trips.index_information()
    assert info["trips_user_recent"]["key"] == [("user_id", 1), ("created_at", -1)]
    assert info["trips_user_status"]["key"] == [("user_id", 1), ("status", 1), ("created_at", -1)]
    assert info["trips_rerun_of"]["key"] == [("rerun_of", 1)]
    assert info["trips_rerun_of"].get("sparse") is True
    assert info["trips_user_planning_state"]["key"] == [
        ("user_id", 1), ("planning_state", 1), ("created_at", -1),
    ]
    sweep = info["trips_active"]
    assert sweep["key"] == [("planning_state", 1)]
    assert sweep["partialFilterExpression"] == {"planning_state": {"$in": ["queued", "running"]}}
    assert not sweep.get("unique")
    assert "trips_planning_state" not in info  # the old index on `planning.state` is gone


async def test_the_startup_sweep_query_uses_the_partial_index(pipeline_db):
    for state in ("completed", "queued", "running", "failed"):
        await pipeline_db.trips.insert_one(trip_doc(planning_state=state))
    plan = await pipeline_db.trips.find({"planning_state": {"$in": ["queued", "running"]}}).explain()
    assert "trips_active" in str(plan["queryPlanner"]["winningPlan"])


# --- itineraries -------------------------------------------------------------------------


async def test_a_realistic_itinerary_is_accepted(pipeline_db):
    await pipeline_db.itineraries.insert_one(itinerary_doc())


async def test_an_itinerary_with_nothing_but_its_identity_is_accepted(pipeline_db):
    base = itinerary_doc()
    await pipeline_db.itineraries.insert_one(
        {k: base[k] for k in ("schema_version", "trip_id", "user_id", "version", "created_at")}
    )


@pytest.mark.parametrize("field", ["trip_id", "user_id", "version", "created_at"])
async def test_an_itinerary_missing_a_required_field_is_refused(pipeline_db, field):
    assert await refused(pipeline_db.itineraries, drop(itinerary_doc(), field))


@pytest.mark.parametrize(
    "dotted,value",
    [
        ("trip_id", 7),
        ("version", "one"),
        ("days", {"day": 1}),
        ("weather", "sunny"),
        ("notes", [1, 2]),
        ("sources", "https://x.test"),
        ("summary_markdown", ["# Title"]),
        ("selection", "the cheap one"),
        ("options.flights.bookable", "maybe"),
    ],
)
async def test_an_itinerary_with_a_bad_value_is_refused(pipeline_db, dotted, value):
    assert await refused(pipeline_db.itineraries, put(itinerary_doc(), dotted, value))


async def test_an_itinerary_source_needs_a_number_and_a_url(pipeline_db):
    assert await refused(pipeline_db.itineraries, put(itinerary_doc(), "sources", [{"n": "201", "url": "https://x.test"}]))
    assert await refused(pipeline_db.itineraries, put(itinerary_doc(), "sources", [{"n": 201, "title": "no url"}]))


async def test_the_itinerary_indexes_exist_and_a_trip_has_one_plan(pipeline_db):
    info = await pipeline_db.itineraries.index_information()
    assert info["itineraries_trip_unique"]["key"] == [("trip_id", 1)]
    assert info["itineraries_trip_unique"]["unique"] is True
    assert info["itineraries_user"]["key"] == [("user_id", 1), ("created_at", -1)]

    await pipeline_db.itineraries.insert_one(itinerary_doc())
    with pytest.raises(DuplicateKeyError):
        await pipeline_db.itineraries.insert_one(itinerary_doc())


# --- bookings ----------------------------------------------------------------------------


async def test_realistic_flight_and_hotel_bookings_are_accepted(pipeline_db):
    await pipeline_db.bookings.insert_one(flight_booking_doc())
    await pipeline_db.bookings.insert_one(hotel_booking_doc())


async def test_a_claim_that_has_not_been_answered_yet_is_accepted(pipeline_db):
    from agentflow.db.repositories.bookings import claim

    won, record = await claim(
        pipeline_db, trip_id=TRIP_ID, user_id="64b000000000000000000001", kind="flight", provider="duffel", sandbox=True
    )
    assert won and record["status"] == "pending" and record["reference"] is None


@pytest.mark.parametrize("field", ["trip_id", "user_id", "kind", "provider", "status", "sandbox", "created_at"])
async def test_a_booking_missing_a_required_field_is_refused(pipeline_db, field):
    assert await refused(pipeline_db.bookings, drop(flight_booking_doc(), field))


@pytest.mark.parametrize(
    "dotted,value",
    [
        ("kind", "car"),
        ("status", "booked"),  # the old vocabulary; a stored booking is `confirmed`
        ("status", "skipped"),
        ("sandbox", "true"),
        ("provider", None),
        ("price.amount", "261.70"),
        ("travellers", {"given_name": "Demo"}),
        ("attempts.0.outcome", "executed"),
        ("attempts.0.at", "just now"),
        ("flight.slices", "DEL-GOI"),
        ("booked_at", "today"),
    ],
)
async def test_a_booking_with_a_bad_value_is_refused(pipeline_db, dotted, value):
    assert await refused(pipeline_db.bookings, put(flight_booking_doc(), dotted, value))


async def test_the_booking_indexes_exist_with_the_documented_options(pipeline_db):
    info = await pipeline_db.bookings.index_information()
    guard = info["bookings_trip_kind_unique"]
    assert guard["key"] == [("trip_id", 1), ("kind", 1)]
    assert guard["unique"] is True
    assert info["bookings_user_recent"]["key"] == [("user_id", 1), ("created_at", -1)]
    assert info["bookings_reference"]["key"] == [("reference.code", 1)]
    assert info["bookings_reference"].get("sparse") is True


async def test_the_database_refuses_a_second_booking_of_the_same_kind_for_a_trip(pipeline_db):
    await pipeline_db.bookings.insert_one(flight_booking_doc())
    with pytest.raises(DuplicateKeyError):
        await pipeline_db.bookings.insert_one(flight_booking_doc())
    # The other kind, and the same kind for another trip, are fine.
    await pipeline_db.bookings.insert_one(hotel_booking_doc())
    await pipeline_db.bookings.insert_one(flight_booking_doc(trip_id="64b000000000000000000099"))


async def test_a_claim_without_a_reference_is_not_in_the_sparse_reference_index(pipeline_db):
    await pipeline_db.bookings.insert_one(flight_booking_doc(reference=None, status="pending"))
    await pipeline_db.bookings.insert_one(hotel_booking_doc(reference=None, status="pending"))
    # Two documents share "no reference", which a non-sparse index on a unique key would refuse;
    # here the index is not unique, and a reference lookup finds only the real one.
    await pipeline_db.bookings.insert_one(
        flight_booking_doc(trip_id="64b000000000000000000098")
    )
    found = await pipeline_db.bookings.find({"reference.code": "SBX7QK"}).to_list(5)
    assert len(found) == 1


# --- applying the specs -------------------------------------------------------------------


async def test_applying_the_specs_twice_changes_nothing(pipeline_db):
    for spec in SPECS:
        again = await ensure_collection(pipeline_db, spec)
        assert again["created"] is False
        assert again["indexes"] == [i.name for i in spec.indexes]


async def test_the_specs_create_only_their_own_collections(empty_db):
    for spec in SPECS:
        await ensure_collection(empty_db, spec)
    assert set(await empty_db.list_collection_names()) == {"trips", "itineraries", "bookings"}
