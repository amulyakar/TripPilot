"""The trips repository (write side), against a real MongoDB with the schema applied."""

from __future__ import annotations

import asyncio

import pytest
from bson import ObjectId

from agentflow.db.repositories import trips as trips_repo
from agentflow.db.repositories.trips import (
    STEP_KEYS,
    begin_planning,
    create_trip,
    finalise,
    mark_interrupted_on_startup,
    provisional_title,
    set_booking,
    set_headline,
    set_request,
    set_travellers,
    set_verification,
    step_finished,
    step_retrying,
    step_started,
    trip_status_for,
)
from tests.conftest import insert_user

SENTENCE = (
    "Plan a trip from Delhi to Goa, departing 2030-12-20 and returning 2030-12-24, "
    "for 2 travellers with a total budget of INR 60000. Interests: beaches, seafood."
)


@pytest.fixture
async def user_id(pipeline_db):
    return await insert_user(pipeline_db, "Asha Rao", "asha@test.com")


@pytest.fixture
async def trip_id(pipeline_db, user_id):
    return await create_trip(pipeline_db, user_id, SENTENCE)


async def load(db, trip_id) -> dict:
    """The trip with its `planning` block, assembled from the planner database (never stored on the trip)."""
    return await trips_repo.get(db, trip_id)


def step(doc: dict, key: str) -> dict:
    return next(s for s in doc["planning"]["steps"] if s["key"] == key)


# --- create_trip ---------------------------------------------------------------------------


async def test_create_trip_inserts_a_queued_trip(pipeline_db, user_id):
    trip_id = await create_trip(pipeline_db, user_id, SENTENCE)
    assert isinstance(trip_id, str) and ObjectId(trip_id)
    doc = await load(pipeline_db, trip_id)
    assert doc["schema_version"] == 2
    assert doc["user_id"] == user_id
    assert doc["status"] == "planning"
    assert doc["title"] == "Delhi → Goa"
    assert doc["request"] == {"source_text": SENTENCE}
    assert doc["travellers"] == [] and doc["warnings"] == []
    assert doc["headline"] is None and doc["booking"] is None and doc["verification"] is None
    assert doc["rerun_of"] is None
    assert doc["created_at"] == doc["updated_at"]
    planning = doc["planning"]
    assert planning["state"] == "queued"
    assert planning["started_at"] is None and planning["finished_at"] is None and planning["duration_ms"] is None


async def test_create_trip_starts_with_all_eight_steps_pending_in_order(pipeline_db, trip_id):
    steps = (await load(pipeline_db, trip_id))["planning"]["steps"]
    assert [s["key"] for s in steps] == list(STEP_KEYS) == [
        "understand", "flights", "hotels", "places", "itinerary", "booking", "verification", "answer",
    ]
    for s in steps:
        assert s["status"] == "pending" and s["attempts"] == 0
        assert s["started_at"] is None and s["finished_at"] is None and s["duration_ms"] is None
        assert s["note"] is None and s["warnings"] == [] and s["label"]


async def test_create_trip_counts_the_trip_on_the_user(pipeline_db, user_id):
    await create_trip(pipeline_db, user_id, SENTENCE)
    await create_trip(pipeline_db, user_id, SENTENCE)
    user = await pipeline_db.users.find_one({"_id": ObjectId(user_id)})
    assert user["stats"]["trips"] == 2
    assert user["stats"]["bookings"] == 0
    assert user["stats"]["last_trip_at"] is not None


async def test_concurrent_trips_never_lose_a_count(pipeline_db, user_id):
    await asyncio.gather(*[create_trip(pipeline_db, user_id, SENTENCE) for _ in range(12)])
    assert (await pipeline_db.users.find_one({"_id": ObjectId(user_id)}))["stats"]["trips"] == 12


async def test_create_trip_for_a_user_without_stats_still_works(pipeline_db):
    inserted = await pipeline_db.users.insert_one(
        {
            "email": "old@test.com", "name": "Old", "password_hash": "x", "role": "user",
            "status": "active", "created_at": __import__("datetime").datetime.now(__import__("datetime").UTC),
        }
    )
    await create_trip(pipeline_db, str(inserted.inserted_id), SENTENCE)
    assert (await pipeline_db.users.find_one({"_id": inserted.inserted_id}))["stats"]["trips"] == 1


async def test_create_trip_for_an_unknown_user_still_creates_the_trip(pipeline_db):
    trip_id = await create_trip(pipeline_db, "64b000000000000000000fff", SENTENCE)
    assert await load(pipeline_db, trip_id) is not None


async def test_a_rerun_points_back_at_the_trip_it_repeats(pipeline_db, user_id, trip_id):
    again = await create_trip(pipeline_db, user_id, SENTENCE, rerun_of=trip_id)
    assert (await load(pipeline_db, again))["rerun_of"] == trip_id
    assert await pipeline_db.trips.count_documents({"rerun_of": trip_id}) == 1


async def test_an_explicit_title_wins(pipeline_db, user_id):
    trip_id = await create_trip(pipeline_db, user_id, SENTENCE, title="Goa for the holidays")
    assert (await load(pipeline_db, trip_id))["title"] == "Goa for the holidays"


@pytest.mark.parametrize(
    "text,title",
    [
        (SENTENCE, "Delhi → Goa"),
        ("somewhere warm please", "New trip"),
        ("", "New trip"),
        ("Plan a trip to Goa", "New trip"),
    ],
)
def test_the_provisional_title(text, title):
    assert provisional_title(text) == title


# --- the startup sweep ------------------------------------------------------------------------


async def make_trip_in(db, user_id, state: str) -> str:
    trip_id = await create_trip(db, user_id, SENTENCE)
    await db.runs.update_one({"trip_id": trip_id}, {"$set": {"state": state}})
    await db.trips.update_one({"_id": ObjectId(trip_id)}, {"$set": {"planning_state": state}})
    return trip_id


async def test_runs_that_were_queued_or_running_become_interrupted(pipeline_db, user_id):
    queued = await make_trip_in(pipeline_db, user_id, "queued")
    running = await make_trip_in(pipeline_db, user_id, "running")
    assert await mark_interrupted_on_startup(pipeline_db) == 2
    for trip_id in (queued, running):
        doc = await load(pipeline_db, trip_id)
        assert doc["planning"]["state"] == "interrupted"
        assert doc["status"] == "interrupted"
        assert doc["planning"]["finished_at"] is not None
        assert doc["updated_at"] >= doc["created_at"]


async def test_finished_runs_are_left_alone_by_the_sweep(pipeline_db, user_id):
    kept = {}
    for state in ("completed", "completed_with_warnings", "completed_with_errors", "failed", "cancelled", "interrupted"):
        kept[state] = await make_trip_in(pipeline_db, user_id, state)
    assert await mark_interrupted_on_startup(pipeline_db) == 0
    for state, trip_id in kept.items():
        assert (await load(pipeline_db, trip_id))["planning"]["state"] == state


async def test_the_sweep_is_idempotent(pipeline_db, user_id):
    await make_trip_in(pipeline_db, user_id, "running")
    assert await mark_interrupted_on_startup(pipeline_db) == 1
    assert await mark_interrupted_on_startup(pipeline_db) == 0


async def test_the_sweep_with_nothing_to_do_returns_zero(pipeline_db):
    assert await mark_interrupted_on_startup(pipeline_db) == 0


async def test_an_interrupted_trip_shows_no_step_as_running(pipeline_db, user_id, trip_id):
    await begin_planning(pipeline_db, trip_id)
    await step_started(pipeline_db, trip_id, "understand")
    await step_finished(pipeline_db, trip_id, "understand", status="done", note="ok")
    await step_started(pipeline_db, trip_id, "flights")
    await step_started(pipeline_db, trip_id, "hotels")
    await step_retrying(pipeline_db, trip_id, "hotels", attempt=1, error="timeout")
    assert await mark_interrupted_on_startup(pipeline_db) == 1
    doc = await load(pipeline_db, trip_id)
    statuses = {s["key"]: s["status"] for s in doc["planning"]["steps"]}
    assert statuses["understand"] == "done"
    assert statuses["flights"] == "failed" and statuses["hotels"] == "failed"
    assert {statuses[k] for k in ("places", "itinerary", "booking", "verification", "answer")} == {"skipped"}
    assert step(doc, "understand")["note"] == "ok"  # the rest of the step is untouched


async def test_a_pending_booking_claim_survives_the_sweep(pipeline_db, user_id, trip_id):
    from agentflow.db.repositories.bookings import claim

    await begin_planning(pipeline_db, trip_id)
    await claim(pipeline_db, trip_id=trip_id, user_id=user_id, kind="flight", provider="duffel", sandbox=True)
    await mark_interrupted_on_startup(pipeline_db)
    row = await pipeline_db.bookings.find_one({"trip_id": trip_id})
    assert row["status"] == "pending"  # the provider may already have booked: left for a human


# --- planning and steps ----------------------------------------------------------------------------


async def test_begin_planning_starts_the_run_and_relabels_the_steps(pipeline_db, trip_id):
    labels = {"flights": "Search flights DEL → GOI", "understand": "Understand the trip request"}
    assert await begin_planning(pipeline_db, trip_id, title="Delhi → Goa trip", labels=labels)
    doc = await load(pipeline_db, trip_id)
    assert doc["planning"]["state"] == "running"
    assert doc["planning"]["started_at"] is not None
    assert doc["title"] == "Delhi → Goa trip"
    assert step(doc, "flights")["label"] == "Search flights DEL → GOI"
    assert step(doc, "understand")["label"] == "Understand the trip request"
    assert step(doc, "hotels")["label"] == trips_repo.STEP_LABELS["hotels"]
    assert all(s["status"] == "pending" for s in doc["planning"]["steps"])


async def test_a_step_is_recorded_from_start_to_finish(pipeline_db, trip_id):
    await begin_planning(pipeline_db, trip_id)
    assert await step_started(pipeline_db, trip_id, "flights", attempt=1)
    running = step(await load(pipeline_db, trip_id), "flights")
    assert running["status"] == "running" and running["attempts"] == 1 and running["started_at"] is not None

    assert await step_finished(
        pipeline_db, trip_id, "flights", status="done", note="Found 5 flights", warnings=["a warning"],
        attempts=1, duration_ms=1234,
    )
    done = step(await load(pipeline_db, trip_id), "flights")
    assert done["status"] == "done" and done["note"] == "Found 5 flights"
    assert done["warnings"] == ["a warning"] and done["duration_ms"] == 1234 and done["attempts"] == 1
    assert done["finished_at"] is not None and done["started_at"] == running["started_at"]


async def test_a_retry_keeps_the_first_start_and_counts_the_attempts(pipeline_db, trip_id):
    await begin_planning(pipeline_db, trip_id)
    await step_started(pipeline_db, trip_id, "hotels", attempt=1)
    first_start = step(await load(pipeline_db, trip_id), "hotels")["started_at"]

    await step_retrying(pipeline_db, trip_id, "hotels", attempt=1, error="LiteAPI timed out")
    retrying = step(await load(pipeline_db, trip_id), "hotels")
    assert retrying["status"] == "retrying" and retrying["attempts"] == 1
    assert "LiteAPI timed out" in retrying["note"]

    await step_started(pipeline_db, trip_id, "hotels", attempt=2)
    again = step(await load(pipeline_db, trip_id), "hotels")
    assert again["status"] == "running" and again["attempts"] == 2
    assert again["started_at"] == first_start

    await step_finished(pipeline_db, trip_id, "hotels", status="failed", note="gave up", attempts=2)
    assert step(await load(pipeline_db, trip_id), "hotels")["status"] == "failed"


async def test_a_step_update_touches_only_that_step(pipeline_db, trip_id):
    await begin_planning(pipeline_db, trip_id)
    before = await load(pipeline_db, trip_id)
    await step_started(pipeline_db, trip_id, "places")
    after = await load(pipeline_db, trip_id)
    for s in after["planning"]["steps"]:
        if s["key"] != "places":
            assert s == step(before, s["key"])
    assert after["updated_at"] >= before["updated_at"]


async def test_parallel_steps_finishing_together_do_not_overwrite_each_other(pipeline_db, trip_id):
    # Flights, hotels and places run in parallel and finish in any order: arrayFilters on the
    # step key make each write independent. Positional updates would clobber.
    await begin_planning(pipeline_db, trip_id)
    keys = ("flights", "hotels", "places")
    await asyncio.gather(*[step_started(pipeline_db, trip_id, k) for k in keys])
    await asyncio.gather(
        *[
            step_finished(pipeline_db, trip_id, k, status="done", note=f"note for {k}", duration_ms=10 * (i + 1))
            for i, k in enumerate(keys)
        ]
    )
    doc = await load(pipeline_db, trip_id)
    for i, k in enumerate(keys):
        s = step(doc, k)
        assert (s["status"], s["note"], s["duration_ms"]) == ("done", f"note for {k}", 10 * (i + 1))
    assert len(doc["planning"]["steps"]) == 8


async def test_step_functions_report_whether_they_matched(pipeline_db, trip_id):
    assert await step_started(pipeline_db, trip_id, "not-a-step") is False
    assert await step_started(pipeline_db, "64b000000000000000000eee", "flights") is False
    assert await step_started(pipeline_db, "not an object id", "flights") is False
    assert await step_finished(pipeline_db, "not an object id", "flights", status="done") is False


async def test_a_bad_step_status_is_a_programming_error(pipeline_db, trip_id):
    with pytest.raises(ValueError):
        await step_finished(pipeline_db, trip_id, "flights", status="success")


# --- what the steps found --------------------------------------------------------------------------


async def test_set_request_merges_and_never_touches_the_source_text(pipeline_db, trip_id):
    request = {
        "origin": {"city": "Delhi", "iata": "DEL", "country_code": "IN"},
        "destination": {"city": "Goa", "iata": "GOI", "country_code": "IN", "lat": 15.49, "lon": 73.82, "timezone": "Asia/Kolkata"},
        "depart_date": "2030-12-20", "return_date": "2030-12-24", "nights": 4, "travellers": 2,
        "budget": {"amount": 60000.0, "currency": "INR"}, "interests": ["beaches"],
        "source_text": "SOMETHING ELSE",
    }
    assert await set_request(pipeline_db, trip_id, request, title="Delhi → Goa")
    doc = await load(pipeline_db, trip_id)
    assert doc["request"]["source_text"] == SENTENCE
    assert doc["request"]["destination"]["timezone"] == "Asia/Kolkata"
    assert doc["request"]["budget"] == {"amount": 60000.0, "currency": "INR"}
    assert doc["request"]["nights"] == 4


async def test_headline_booking_travellers_and_verification_are_set_whole(pipeline_db, trip_id):
    await set_headline(pipeline_db, trip_id, {"flight": None, "hotel": None, "spent": 10, "remaining": 5, "within_budget": True})
    await set_booking(pipeline_db, trip_id, {"status": "booked", "sandbox": True, "flight_booking_id": None, "hotel_booking_id": None, "booked_at": None, "notes": []})
    await set_travellers(pipeline_db, trip_id, [{"role": "lead", "given_name": "Asha", "family_name": "Rao", "email": None, "is_placeholder": False}])
    await set_verification(pipeline_db, trip_id, {"passed": True, "checks": [{"key": "sources_valid", "label": "x", "passed": True}], "issues": [], "review": None, "checked_at": __import__("datetime").datetime.now(__import__("datetime").UTC)})
    doc = await load(pipeline_db, trip_id)
    assert doc["headline"]["spent"] == 10 and doc["booking"]["status"] == "booked"
    assert doc["travellers"][0]["given_name"] == "Asha" and doc["verification"]["passed"] is True


async def test_the_validator_refuses_a_bad_write_from_the_repository(pipeline_db, trip_id):
    from pymongo.errors import WriteError

    with pytest.raises(WriteError):
        await set_booking(pipeline_db, trip_id, {"status": "confirmed"})


# --- finalise ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "state,outcome,status",
    [
        ("completed", "booked", "booked"),
        ("completed_with_warnings", "booked", "booked"),
        ("completed_with_errors", "booked", "booked"),
        ("completed", "partial", "partially_booked"),
        ("completed", "skipped", "planned"),
        ("completed", "failed", "planned"),
        ("completed", None, "planned"),
        ("completed_with_errors", None, "planned"),
        ("failed", "booked", "failed"),
        ("cancelled", None, "cancelled"),
        ("interrupted", None, "interrupted"),
        ("running", None, "planning"),
        ("queued", None, "planning"),
    ],
)
def test_the_trip_status_for_a_run_that_ended(state, outcome, status):
    assert trip_status_for(state, outcome) == status


@pytest.mark.parametrize(
    "state,status",
    [
        ("completed", "planned"),
        ("completed_with_warnings", "booked"),
        ("completed_with_errors", "partially_booked"),
        ("failed", "failed"),
        ("cancelled", "cancelled"),
        ("interrupted", "interrupted"),
    ],
)
async def test_finalise_sets_the_state_the_status_and_the_timing(pipeline_db, trip_id, state, status):
    await begin_planning(pipeline_db, trip_id)
    assert await finalise(
        pipeline_db, trip_id, state=state, status=status, duration_ms=4321, warnings=["Flights: something"]
    )
    doc = await load(pipeline_db, trip_id)
    assert doc["planning"]["state"] == state and doc["status"] == status
    assert doc["planning"]["duration_ms"] == 4321 and doc["planning"]["finished_at"] is not None
    assert doc["warnings"] == ["Flights: something"]
    assert doc["updated_at"] >= doc["created_at"]


async def test_finalise_without_a_status_derives_it_from_the_state(pipeline_db, trip_id):
    await finalise(pipeline_db, trip_id, state="cancelled")
    doc = await load(pipeline_db, trip_id)
    assert doc["status"] == "cancelled" and doc["planning"]["duration_ms"] is None


async def test_steps_that_never_ran_become_skipped(pipeline_db, trip_id):
    await begin_planning(pipeline_db, trip_id)
    await step_started(pipeline_db, trip_id, "understand")
    await step_finished(pipeline_db, trip_id, "understand", status="failed", note="Missing: budget")
    await finalise(pipeline_db, trip_id, state="failed")
    steps = {s["key"]: s["status"] for s in (await load(pipeline_db, trip_id))["planning"]["steps"]}
    assert steps["understand"] == "failed"
    assert {v for k, v in steps.items() if k != "understand"} == {"skipped"}


async def test_finalise_sets_the_summaries_it_is_given_and_leaves_the_rest(pipeline_db, trip_id):
    await set_headline(pipeline_db, trip_id, {"flight": None, "hotel": None, "spent": 1, "remaining": 2, "within_budget": True})
    await finalise(
        pipeline_db, trip_id, state="completed", status="booked",
        booking={"status": "booked", "sandbox": True, "flight_booking_id": None, "hotel_booking_id": None, "booked_at": None, "notes": []},
    )
    doc = await load(pipeline_db, trip_id)
    assert doc["booking"]["status"] == "booked"
    assert doc["headline"]["spent"] == 1  # not given, not touched


async def test_finalise_counts_bookings_on_the_user_once(pipeline_db, user_id, trip_id):
    await begin_planning(pipeline_db, trip_id)
    await finalise(pipeline_db, trip_id, state="completed", status="booked", confirmed_bookings=2)
    await finalise(pipeline_db, trip_id, state="completed", status="booked", confirmed_bookings=2)  # a repeat
    stats = (await pipeline_db.users.find_one({"_id": ObjectId(user_id)}))["stats"]
    assert stats["bookings"] == 2 and stats["trips"] == 1


async def test_finalise_counts_nothing_when_nothing_was_booked(pipeline_db, user_id, trip_id):
    await finalise(pipeline_db, trip_id, state="completed", status="planned")
    assert (await pipeline_db.users.find_one({"_id": ObjectId(user_id)}))["stats"]["bookings"] == 0


async def test_finalise_of_a_missing_trip_returns_false(pipeline_db):
    assert await finalise(pipeline_db, "64b000000000000000000eee", state="failed") is False
    assert await finalise(pipeline_db, "garbage", state="failed") is False


async def test_finalise_refuses_an_unknown_state(pipeline_db, trip_id):
    with pytest.raises(ValueError):
        await finalise(pipeline_db, trip_id, state="booked")


async def test_a_trip_that_was_swept_can_still_be_read_back_through_get(pipeline_db, trip_id):
    assert (await trips_repo.get(pipeline_db, trip_id))["_id"] == ObjectId(trip_id)
    assert await trips_repo.get(pipeline_db, "garbage") is None
