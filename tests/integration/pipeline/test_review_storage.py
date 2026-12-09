"""What review before booking stores, and the repository guards behind it.

The booking state is claimed with one atomic update; the schema accepts the new states and styles;
a re-check rebuilds exactly what a fresh run would have written; a restart in the middle of a booking is
settled from the confirmed records.
"""

from __future__ import annotations

import asyncio
import copy

import pytest
from bson import ObjectId
from pymongo.errors import WriteError

from agentflow.db.repositories import bookings as bookings_repo
from agentflow.db.repositories import itineraries as itineraries_repo
from agentflow.db.repositories import trips as trips_repo
from agentflow.db.schema import trips as trips_schema
from agentflow.orchestrator import review
from agentflow.travel.models import STYLES
from tests.integration.pipeline.documents import insert_trip, trip_doc


async def load(db, trip_id) -> dict:
    """The trip with its `planning` block, assembled from the planner database."""
    return await trips_repo.get(db, trip_id)


def step(doc: dict, key: str) -> dict:
    return next(s for s in doc["planning"]["steps"] if s["key"] == key)


# --- the schema ---------------------------------------------------------------------------------------


def test_the_schema_styles_are_the_models_styles():
    assert trips_schema.TRAVEL_STYLES == STYLES


async def test_the_trip_schema_accepts_the_review_states_and_a_style(pipeline_db):
    for status in ("pending", "booking", "booked", "partial", "skipped", "failed"):
        doc = trip_doc()
        doc["booking"]["status"] = status
        doc["request"]["style"] = "luxury"
        await pipeline_db.trips.insert_one(doc)


@pytest.mark.parametrize("dotted, value", [("booking.status", "confirmed"), ("request.style", "platinum")])
async def test_the_trip_schema_still_refuses_bad_values(pipeline_db, dotted, value):
    doc = trip_doc()
    head, tail = dotted.split(".")
    doc[head][tail] = value
    with pytest.raises(WriteError):
        await pipeline_db.trips.insert_one(doc)


# --- claiming the booking ----------------------------------------------------------------------------------


async def pending_trip(db, user_id="64b000000000000000000001", **booking) -> str:
    """A finished trip whose booking is waiting for the traveller (review before booking)."""
    trip_id = await insert_trip(
        db,
        user_id=user_id,
        booking={"status": "pending", "sandbox": True, "notes": [], **booking},
    )
    await db.run_steps.update_one(
        {"trip_id": trip_id, "key": "booking"}, {"$set": {"note": "Not booked yet."}}
    )
    return trip_id


async def test_claiming_moves_pending_to_booking_and_shows_the_step_running(pipeline_db):
    trip_id = await pending_trip(pipeline_db)
    assert await trips_repo.claim_booking(pipeline_db, trip_id, "64b000000000000000000001") is True
    doc = await load(pipeline_db, trip_id)
    assert doc["booking"]["status"] == "booking"
    booking = step(doc, "booking")
    assert booking["status"] == "running" and booking["finished_at"] is None and booking["note"] is None
    assert step(doc, "answer")["status"] == "done"  # the other steps are untouched


async def test_a_claim_can_only_be_won_once(pipeline_db):
    trip_id = await pending_trip(pipeline_db)
    owner = "64b000000000000000000001"
    wins = await asyncio.gather(*[trips_repo.claim_booking(pipeline_db, trip_id, owner) for _ in range(8)])
    assert wins.count(True) == 1 and wins.count(False) == 7


@pytest.mark.parametrize("status", ["booking", "booked", "partial", "skipped", "failed"])
async def test_only_a_pending_booking_can_be_claimed(pipeline_db, status):
    trip_id = await pending_trip(pipeline_db, status=status)
    assert await trips_repo.claim_booking(pipeline_db, trip_id, "64b000000000000000000001") is False
    assert (await load(pipeline_db, trip_id))["booking"]["status"] == status


@pytest.mark.parametrize("state", ["queued", "running", "failed", "cancelled", "interrupted"])
async def test_a_run_that_is_not_finished_cannot_be_claimed(pipeline_db, state):
    trip_id = await pending_trip(pipeline_db)
    await pipeline_db.trips.update_one({"_id": ObjectId(trip_id)}, {"$set": {"planning_state": state}})
    assert await trips_repo.claim_booking(pipeline_db, trip_id, "64b000000000000000000001") is False


async def test_someone_elses_trip_cannot_be_claimed(pipeline_db):
    trip_id = await pending_trip(pipeline_db)
    assert await trips_repo.claim_booking(pipeline_db, trip_id, "64b0000000000000000000ff") is False
    assert await trips_repo.claim_booking(pipeline_db, "not-an-id", "64b000000000000000000001") is False


async def test_a_booking_that_cannot_even_be_recorded_does_not_stay_booking(pipeline_db):
    trip_id = await pending_trip(pipeline_db, status="booking")
    await trips_repo.set_booking_failed(pipeline_db, trip_id, "stopped")
    doc = await load(pipeline_db, trip_id)
    assert doc["booking"]["status"] == "failed" and doc["booking"]["notes"] == ["stopped"]
    assert step(doc, "booking")["status"] == "failed"


async def test_a_step_note_can_change_without_touching_its_timings(pipeline_db):
    trip_id = await pending_trip(pipeline_db)
    before = step(await load(pipeline_db, trip_id), "itinerary")
    await trips_repo.set_step_fields(pipeline_db, trip_id, "itinerary", note="new note", warnings=["w"])
    after = step(await load(pipeline_db, trip_id), "itinerary")
    assert (after["note"], after["warnings"]) == ("new note", ["w"])
    assert (after["started_at"], after["finished_at"], after["duration_ms"], after["status"]) == (
        before["started_at"], before["finished_at"], before["duration_ms"], before["status"],
    )


async def test_only_a_finished_state_may_be_set_after_a_recheck(pipeline_db):
    trip_id = await pending_trip(pipeline_db)
    await trips_repo.set_planning_state(pipeline_db, trip_id, "completed_with_warnings")
    assert (await load(pipeline_db, trip_id))["planning"]["state"] == "completed_with_warnings"
    with pytest.raises(ValueError):
        await trips_repo.set_planning_state(pipeline_db, trip_id, "running")


# --- the itinerary's sources ---------------------------------------------------------------------------------------


async def test_replacing_the_itinerary_sources_keeps_everyone_elses(pipeline_db):
    await itineraries_repo.upsert_for_trip(
        pipeline_db, "t1", "u1", {"currency": "INR"},
        sources=[
            {"n": 201, "title": "flights", "url": "https://a"},
            {"n": 501, "title": "old hotel", "url": "https://b"},
            {"n": 502, "title": "old place", "url": "https://c"},
            {"n": 601, "title": "order", "url": "https://d"},
        ],
    )
    await itineraries_repo.replace_sources(
        pipeline_db, "t1", drop_tasks=(5,),
        add=[{"n": 501, "title": "new hotel", "url": "https://e"}, {"n": 201, "title": "dupe", "url": "https://x"}],
    )
    doc = await pipeline_db.itineraries.find_one({"trip_id": "t1"})
    assert [(s["n"], s["title"]) for s in doc["sources"]] == [
        (201, "flights"), (501, "new hotel"), (601, "order"),
    ]
    await itineraries_repo.replace_sources(pipeline_db, "missing", drop_tasks=(5,), add=[])  # nothing to do


# --- a re-check writes what a fresh run would have written ----------------------------------------------------------------------


async def test_rechecking_an_untouched_plan_changes_nothing_the_traveller_reads(stack, set_settings):
    set_settings(review_before_booking=True)
    trip_id, _outcome = await stack.run()
    before = await load(stack.db, trip_id)
    itinerary_before = await stack.db.itineraries.find_one({"trip_id": trip_id})

    await review.refresh_trip(stack.db, trip_id, stack.user_id)

    after = await load(stack.db, trip_id)
    itinerary_after = await stack.db.itineraries.find_one({"trip_id": trip_id})
    assert itinerary_after["summary_markdown"] == itinerary_before["summary_markdown"]
    assert itinerary_after["sources"] == itinerary_before["sources"]
    assert after["warnings"] == before["warnings"]
    assert after["planning"]["state"] == before["planning"]["state"] == "completed"
    assert after["headline"] == before["headline"]
    assert [(c["key"], c["passed"]) for c in after["verification"]["checks"]] == [
        (c["key"], c["passed"]) for c in before["verification"]["checks"]
    ]
    assert [(s["key"], s["note"], s["warnings"]) for s in after["planning"]["steps"]] == [
        (s["key"], s["note"], s["warnings"]) for s in before["planning"]["steps"]
    ]


async def test_rechecking_a_trip_that_booked_during_the_run_changes_nothing_either(stack, set_settings):
    set_settings(review_before_booking=False, auto_book=True)
    trip_id, _outcome = await stack.run()
    before = await stack.db.itineraries.find_one({"trip_id": trip_id})
    trip_before = await load(stack.db, trip_id)

    await review.refresh_trip(stack.db, trip_id, stack.user_id)

    after = await stack.db.itineraries.find_one({"trip_id": trip_id})
    assert after["summary_markdown"] == before["summary_markdown"]
    assert after["sources"] == before["sources"]
    trip_after = await load(stack.db, trip_id)
    assert trip_after["warnings"] == trip_before["warnings"]
    assert trip_after["status"] == "booked"


async def test_pending_is_what_the_recorder_stores_in_review_mode(stack, set_settings):
    set_settings(review_before_booking=True)
    trip_id, outcome = await stack.run()
    assert outcome.status == "completed"
    doc = await load(stack.db, trip_id)
    assert doc["status"] == "planned"
    assert doc["booking"]["status"] == "pending"
    assert doc["booking"]["notes"] == []
    assert doc["booking"]["legs"] == {
        "flight": {"status": "pending", "message": "Not booked yet."},
        "hotel": {"status": "pending", "message": "Not booked yet."},
    }
    assert step(doc, "booking")["status"] == "done"
    assert doc["warnings"] == []
    assert await stack.db.bookings.count_documents({}) == 0
    assert (await stack.db.users.find_one({"_id": ObjectId(stack.user_id)}))["stats"]["bookings"] == 0


# --- a restart in the middle of a booking ------------------------------------------------------------------------------------------


async def booking_in_progress(stack, set_settings, *, confirm: tuple[str, ...]) -> str:
    """A review-mode trip that was `booking` when the process died, with some legs confirmed."""
    set_settings(review_before_booking=True)
    trip_id, _ = await stack.run()
    await stack.db.trips.update_one({"_id": ObjectId(trip_id)}, {"$set": {"booking.status": "booking"}})
    for kind in confirm:
        won, _record = await bookings_repo.claim(
            stack.db, trip_id=trip_id, user_id=stack.user_id, kind=kind,
            provider="duffel" if kind == "flight" else "liteapi", sandbox=True,
        )
        assert won
        await bookings_repo.finish(
            stack.db, trip_id=trip_id, kind=kind, status="confirmed", sandbox=True,
            reference={"code": "ABC123", "provider_order_id": "ord_1", "confirmation_code": "HCN-1"},
            price={"amount": 100.0, "currency": "EUR"},
            travellers=[{"given_name": "Asha", "family_name": "Rao", "is_placeholder": False}],
            flight={"slices": []} if kind == "flight" else None,
            hotel={"name": "Seaside", "checkin": "x", "checkout": "y"} if kind == "hotel" else None,
            source_url="https://example.com/order",
        )
    return trip_id


async def test_a_restart_with_nothing_confirmed_leaves_a_failed_booking_and_a_plain_note(stack, set_settings):
    trip_id = await booking_in_progress(stack, set_settings, confirm=())
    assert await review.recover_interrupted_bookings(stack.db) == 1
    doc = await load(stack.db, trip_id)
    assert doc["booking"]["status"] == "failed" and doc["status"] == "planned"
    assert doc["booking"]["notes"] == [review.INTERRUPTED_NOTE]
    assert step(doc, "booking")["status"] == "done"
    assert await review.recover_interrupted_bookings(stack.db) == 0  # settled once


async def test_a_restart_after_the_flight_was_confirmed_is_a_partial_booking(stack, set_settings):
    trip_id = await booking_in_progress(stack, set_settings, confirm=("flight",))
    await review.recover_interrupted_bookings(stack.db)
    doc = await load(stack.db, trip_id)
    assert doc["booking"]["status"] == "partial" and doc["status"] == "partially_booked"
    assert doc["booking"]["flight_booking_id"] and doc["booking"]["hotel_booking_id"] is None
    answer = (await stack.db.itineraries.find_one({"trip_id": trip_id}))["summary_markdown"]
    assert "Flight: booked" in answer and "Only part of the trip was booked" in answer


async def test_a_restart_after_both_were_confirmed_is_a_booked_trip(stack, set_settings):
    trip_id = await booking_in_progress(stack, set_settings, confirm=("flight", "hotel"))
    await review.recover_interrupted_bookings(stack.db)
    doc = await load(stack.db, trip_id)
    assert doc["booking"]["status"] == "booked" and doc["status"] == "booked"
    assert doc["booking"]["notes"] == []
    # nothing is retried: the records are what they were
    assert await stack.db.bookings.count_documents({"trip_id": trip_id}) == 2
    assert stack.providers.count("flight_booking.create_order") == 0


async def test_a_restart_never_touches_a_trip_that_was_not_booking(stack, set_settings):
    set_settings(review_before_booking=True)
    trip_id, _ = await stack.run()
    before = copy.deepcopy(await load(stack.db, trip_id))
    assert await review.recover_interrupted_bookings(stack.db) == 0
    assert await load(stack.db, trip_id) == before
