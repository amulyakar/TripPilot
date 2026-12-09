"""The bookings and itineraries repositories (write side), against a real MongoDB."""

from __future__ import annotations

import asyncio

import pytest
from pymongo.errors import DuplicateKeyError

from agentflow.db.repositories import bookings as bookings_repo
from agentflow.db.repositories import itineraries as itineraries_repo
from tests.conftest import insert_user
from tests.integration.pipeline.documents import TRIP_ID, USER_ID

TRIP = "64b0000000000000000000a1"
OTHER_TRIP = "64b0000000000000000000a2"


@pytest.fixture
async def user_id(pipeline_db):
    return await insert_user(pipeline_db)


async def claim(db, user_id, kind="flight", trip=TRIP, provider=None, sandbox=True):
    provider = provider or {"flight": "duffel", "hotel": "liteapi"}[kind]
    return await bookings_repo.claim(db, trip_id=trip, user_id=user_id, kind=kind, provider=provider, sandbox=sandbox)


# --- claim ---------------------------------------------------------------------------------


async def test_the_first_claim_wins_and_is_a_pending_record(pipeline_db, user_id):
    won, record = await claim(pipeline_db, user_id)
    assert won is True
    assert record["status"] == "pending" and record["sandbox"] is True
    assert record["trip_id"] == TRIP and record["user_id"] == user_id and record["kind"] == "flight"
    assert record["reference"] is None and record["price"] is None and record["attempts"] == []
    assert record["booked_at"] is None and record["cancelled_at"] is None
    assert await pipeline_db.bookings.count_documents({}) == 1


async def test_a_second_claim_loses_and_sees_the_pending_record(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    won, record = await claim(pipeline_db, user_id)
    assert won is False and record["status"] == "pending"
    assert await pipeline_db.bookings.count_documents({}) == 1


async def test_concurrent_claims_have_exactly_one_winner(pipeline_db, user_id):
    # The idempotency guarantee: ten deliveries of the same task race for one leg of one trip,
    # and the unique (trip_id, kind) index lets exactly one of them reach the provider.
    outcomes = await asyncio.gather(*[claim(pipeline_db, user_id) for _ in range(10)])
    assert sum(1 for won, _ in outcomes if won) == 1
    assert await pipeline_db.bookings.count_documents({"trip_id": TRIP, "kind": "flight"}) == 1
    losers = [record for won, record in outcomes if not won]
    assert len(losers) == 9 and all(r["status"] == "pending" for r in losers)


async def test_concurrent_claims_of_both_legs_each_have_one_winner(pipeline_db, user_id):
    outcomes = await asyncio.gather(
        *[claim(pipeline_db, user_id, "flight") for _ in range(5)],
        *[claim(pipeline_db, user_id, "hotel") for _ in range(5)],
    )
    assert sum(1 for won, _ in outcomes if won) == 2
    assert await pipeline_db.bookings.count_documents({}) == 2


async def test_the_same_leg_of_another_trip_is_a_different_claim(pipeline_db, user_id):
    assert (await claim(pipeline_db, user_id, trip=TRIP))[0]
    assert (await claim(pipeline_db, user_id, trip=OTHER_TRIP))[0]


async def test_a_confirmed_leg_cannot_be_claimed_again(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    await bookings_repo.finish(pipeline_db, trip_id=TRIP, kind="flight", status="confirmed")
    won, record = await claim(pipeline_db, user_id)
    assert won is False and record["status"] == "confirmed"


async def test_a_failed_leg_can_be_taken_back_and_keeps_its_history(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    await bookings_repo.add_attempt(
        pipeline_db, trip_id=TRIP, kind="flight", offer_id="off_1", outcome="error", message="sold out"
    )
    await bookings_repo.finish(pipeline_db, trip_id=TRIP, kind="flight", status="failed")

    won, record = await claim(pipeline_db, user_id)
    assert won is True and record["status"] == "pending"
    assert [a["offer_id"] for a in record["attempts"]] == ["off_1"]
    assert await pipeline_db.bookings.count_documents({}) == 1


async def test_concurrent_reclaims_of_a_failed_leg_have_exactly_one_winner(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    await bookings_repo.finish(pipeline_db, trip_id=TRIP, kind="flight", status="failed")
    outcomes = await asyncio.gather(*[claim(pipeline_db, user_id) for _ in range(8)])
    assert sum(1 for won, _ in outcomes if won) == 1


async def test_a_cancelled_leg_is_not_reclaimed(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    await bookings_repo.finish(pipeline_db, trip_id=TRIP, kind="flight", status="cancelled")
    won, record = await claim(pipeline_db, user_id)
    assert won is False and record["status"] == "cancelled" and record["cancelled_at"] is not None


async def test_claim_refuses_an_unknown_kind_and_a_missing_owner(pipeline_db, user_id):
    with pytest.raises(ValueError):
        await claim(pipeline_db, user_id, kind="car", provider="x")
    with pytest.raises(ValueError):
        await bookings_repo.claim(pipeline_db, trip_id=TRIP, user_id="", kind="flight", provider="duffel", sandbox=True)
    with pytest.raises(ValueError):
        await bookings_repo.claim(pipeline_db, trip_id="", user_id=user_id, kind="flight", provider="duffel", sandbox=True)
    assert await pipeline_db.bookings.count_documents({}) == 0


async def test_the_unique_index_is_what_stops_a_duplicate(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    from tests.integration.pipeline.documents import flight_booking_doc

    with pytest.raises(DuplicateKeyError):
        await pipeline_db.bookings.insert_one(flight_booking_doc(trip_id=TRIP, user_id=user_id))


# --- finish and attempts ------------------------------------------------------------------------


async def test_finish_records_a_confirmed_booking(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    await bookings_repo.finish(
        pipeline_db,
        trip_id=TRIP,
        kind="flight",
        status="confirmed",
        reference={"code": "SBX7QK", "provider_order_id": "ord_1", "confirmation_code": None},
        price={"amount": 412.8, "currency": "GBP"},
        sandbox=True,
        travellers=[{"given_name": "Asha", "family_name": "Rao", "is_placeholder": False}],
        flight={"slices": [{"origin": "DEL", "destination": "GOI"}]},
        source_url="https://api.duffel.com/air/orders/ord_1",
    )
    record = await bookings_repo.get(pipeline_db, TRIP, "flight")
    assert record["status"] == "confirmed" and record["booked_at"] is not None
    assert record["reference"]["code"] == "SBX7QK" and record["price"] == {"amount": 412.8, "currency": "GBP"}
    assert record["flight"]["slices"][0]["origin"] == "DEL" and record["source_url"].endswith("ord_1")
    assert record["updated_at"] >= record["created_at"]


async def test_finish_writes_only_the_fields_it_is_given(pipeline_db, user_id):
    await claim(pipeline_db, user_id, sandbox=True)
    await bookings_repo.finish(pipeline_db, trip_id=TRIP, kind="flight", status="failed")
    record = await bookings_repo.get(pipeline_db, TRIP, "flight")
    assert record["status"] == "failed" and record["sandbox"] is True
    assert record["reference"] is None and record["booked_at"] is None


async def test_finish_can_mark_a_live_order_as_not_sandbox(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    await bookings_repo.finish(pipeline_db, trip_id=TRIP, kind="flight", status="confirmed", sandbox=False)
    assert (await bookings_repo.get(pipeline_db, TRIP, "flight"))["sandbox"] is False


async def test_finish_refuses_an_unknown_status(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    for status in ("booked", "executed", "skipped"):
        with pytest.raises(ValueError):
            await bookings_repo.finish(pipeline_db, trip_id=TRIP, kind="flight", status=status)


async def test_attempts_are_appended_in_order_with_their_outcome(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    for offer, outcome, message in (("off_1", "error", "airline 502"), ("off_2", "error", "expired"), ("off_3", "ok", None)):
        await bookings_repo.add_attempt(pipeline_db, trip_id=TRIP, kind="flight", offer_id=offer, outcome=outcome, message=message)
    attempts = (await bookings_repo.get(pipeline_db, TRIP, "flight"))["attempts"]
    assert [(a["offer_id"], a["outcome"], a["message"]) for a in attempts] == [
        ("off_1", "error", "airline 502"), ("off_2", "error", "expired"), ("off_3", "ok", None),
    ]
    assert all(a["at"] is not None for a in attempts)


async def test_concurrent_attempts_are_all_kept(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    await asyncio.gather(
        *[
            bookings_repo.add_attempt(pipeline_db, trip_id=TRIP, kind="flight", offer_id=f"off_{i}", outcome="error", message="x")
            for i in range(10)
        ]
    )
    assert len((await bookings_repo.get(pipeline_db, TRIP, "flight"))["attempts"]) == 10


async def test_an_attempt_message_is_bounded_and_the_outcome_is_checked(pipeline_db, user_id):
    await claim(pipeline_db, user_id)
    await bookings_repo.add_attempt(pipeline_db, trip_id=TRIP, kind="flight", offer_id=None, outcome="error", message="x" * 5000)
    assert len((await bookings_repo.get(pipeline_db, TRIP, "flight"))["attempts"][0]["message"]) == 500
    with pytest.raises(ValueError):
        await bookings_repo.add_attempt(pipeline_db, trip_id=TRIP, kind="flight", offer_id=None, outcome="executed")


# --- reading ----------------------------------------------------------------------------------------


async def test_listing_and_counting_a_trips_bookings(pipeline_db, user_id):
    await claim(pipeline_db, user_id, "hotel")
    await claim(pipeline_db, user_id, "flight")
    await claim(pipeline_db, user_id, "flight", trip=OTHER_TRIP)
    await bookings_repo.finish(pipeline_db, trip_id=TRIP, kind="flight", status="confirmed")
    assert [r["kind"] for r in await bookings_repo.list_for_trip(pipeline_db, TRIP)] == ["flight", "hotel"]
    assert await bookings_repo.count_confirmed(pipeline_db, TRIP) == 1
    assert await bookings_repo.count_confirmed(pipeline_db, OTHER_TRIP) == 0
    assert await bookings_repo.count_confirmed(pipeline_db, "no-such-trip") == 0
    assert await bookings_repo.get(pipeline_db, TRIP, "car") is None


# --- itineraries ----------------------------------------------------------------------------------------


async def test_the_first_upsert_creates_the_plan(pipeline_db):
    await itineraries_repo.upsert_for_trip(pipeline_db, TRIP_ID, USER_ID, {"currency": "INR"})
    doc = await itineraries_repo.get_for_trip(pipeline_db, TRIP_ID)
    assert doc["trip_id"] == TRIP_ID and doc["user_id"] == USER_ID
    assert doc["version"] == 1 and doc["schema_version"] == 2 and doc["currency"] == "INR"
    assert doc["created_at"] is not None and doc["updated_at"] is not None


async def test_later_upserts_add_to_the_same_document(pipeline_db):
    await itineraries_repo.upsert_for_trip(pipeline_db, TRIP_ID, USER_ID, {"currency": "INR"})
    created = (await itineraries_repo.get_for_trip(pipeline_db, TRIP_ID))["created_at"]
    await itineraries_repo.upsert_for_trip(pipeline_db, TRIP_ID, USER_ID, {"budget": {"spent": 10}})
    assert await pipeline_db.itineraries.count_documents({}) == 1
    doc = await itineraries_repo.get_for_trip(pipeline_db, TRIP_ID)
    assert doc["currency"] == "INR" and doc["budget"] == {"spent": 10}
    assert doc["created_at"] == created and doc["updated_at"] >= created


async def test_dotted_paths_let_parallel_steps_write_their_own_part(pipeline_db):
    # Flights, hotels and places finish together; each upserts its own part of `options`.
    await asyncio.gather(
        itineraries_repo.upsert_for_trip(pipeline_db, TRIP_ID, USER_ID, {"options.flights": {"outbound": [], "inbound": [], "bookable": True}}),
        itineraries_repo.upsert_for_trip(pipeline_db, TRIP_ID, USER_ID, {"options.hotels": [{"name": "H"}]}),
        itineraries_repo.upsert_for_trip(pipeline_db, TRIP_ID, USER_ID, {"options.places": {"food": [], "sights": []}, "weather": []}),
    )
    assert await pipeline_db.itineraries.count_documents({}) == 1
    doc = await itineraries_repo.get_for_trip(pipeline_db, TRIP_ID)
    assert set(doc["options"]) == {"flights", "hotels", "places"}
    assert doc["options"]["flights"]["bookable"] is True and doc["options"]["hotels"][0]["name"] == "H"


async def test_sources_are_merged_by_number_and_kept_sorted(pipeline_db):
    s = lambda n: {"n": n, "title": f"source {n}", "url": f"https://x.test/{n}"}
    await itineraries_repo.upsert_for_trip(pipeline_db, TRIP_ID, USER_ID, sources=[s(301), s(302)])
    await itineraries_repo.upsert_for_trip(pipeline_db, TRIP_ID, USER_ID, sources=[s(101)])
    await itineraries_repo.upsert_for_trip(pipeline_db, TRIP_ID, USER_ID, sources=[s(302), s(201)])  # 302 again
    doc = await itineraries_repo.get_for_trip(pipeline_db, TRIP_ID)
    assert [x["n"] for x in doc["sources"]] == [101, 201, 301, 302]


async def test_an_upsert_with_nothing_but_sources_still_creates_the_plan(pipeline_db):
    await itineraries_repo.upsert_for_trip(
        pipeline_db, TRIP_ID, USER_ID, sources=[{"n": 101, "title": "t", "url": "https://x.test"}]
    )
    assert (await itineraries_repo.get_for_trip(pipeline_db, TRIP_ID))["sources"][0]["n"] == 101


async def test_two_trips_have_two_plans(pipeline_db):
    await itineraries_repo.upsert_for_trip(pipeline_db, TRIP_ID, USER_ID, {"currency": "INR"})
    await itineraries_repo.upsert_for_trip(pipeline_db, "64b0000000000000000000b2", USER_ID, {"currency": "EUR"})
    assert await pipeline_db.itineraries.count_documents({}) == 2
    assert await itineraries_repo.get_for_trip(pipeline_db, "nobody") is None
