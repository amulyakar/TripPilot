"""Owner-scoped reads of trips, itineraries and bookings.

Against a real database with the real schema (so the documents are validated as
the pipeline's would be). The rule under test: another traveller's trip is
absent, never forbidden.
"""

from datetime import timedelta

import pytest
from bson import ObjectId

from agentflow.api.queries import trips as q
from tests.support import trip_docs as docs


@pytest.fixture
async def mine(stack, alice):
    return await stack.add(docs.finished_trip(alice.user_id))


# --- one trip ----------------------------------------------------------------


async def test_get_trip_returns_the_owners_trip(stack, alice, mine):
    trip = await q.get_trip(stack.db, mine.trip_id, alice.user_id)
    assert trip is not None
    assert str(trip["_id"]) == mine.trip_id
    assert trip["request"]["source_text"] == docs.REQUEST_TEXT


async def test_another_users_trip_is_absent_not_forbidden(stack, alice, bob, mine):
    assert await q.get_trip(stack.db, mine.trip_id, bob.user_id) is None
    assert await q.get_bundle(stack.db, mine.trip_id, bob.user_id) is None


@pytest.mark.parametrize("bad_id", ["", "not-an-id", "123", "z" * 24, "6" * 23])
async def test_a_malformed_id_is_absent(stack, alice, bad_id):
    assert await q.get_trip(stack.db, bad_id, alice.user_id) is None
    assert await q.get_bundle(stack.db, bad_id, alice.user_id) is None


async def test_an_unknown_but_valid_id_is_absent(stack, alice):
    assert await q.get_trip(stack.db, str(ObjectId()), alice.user_id) is None


async def test_the_bundle_has_the_trip_its_plan_and_its_bookings(stack, alice, mine):
    bundle = await q.get_bundle(stack.db, mine.trip_id, alice.user_id)
    assert bundle is not None
    assert str(bundle.trip["_id"]) == mine.trip_id
    assert bundle.itinerary is not None and bundle.itinerary["trip_id"] == mine.trip_id
    assert [b["kind"] for b in bundle.bookings] == ["flight", "hotel"]


async def test_a_trip_without_a_plan_or_bookings_still_has_a_bundle(stack, alice):
    queued = await stack.add(docs.queued_trip(alice.user_id))
    bundle = await q.get_bundle(stack.db, queued.trip_id, alice.user_id)
    assert bundle is not None
    assert bundle.itinerary is None
    assert bundle.bookings == []


async def test_a_plan_filed_under_another_owner_is_not_read_through_my_trip(stack, alice, bob):
    """Defence in depth: the itinerary and bookings are matched on the owner too."""
    mine = docs.finished_trip(alice.user_id)
    mine.itinerary["user_id"] = bob.user_id
    for booking in mine.bookings:
        booking["user_id"] = bob.user_id
    await stack.add(mine)
    bundle = await q.get_bundle(stack.db, mine.trip_id, alice.user_id)
    assert bundle is not None
    assert bundle.itinerary is None
    assert bundle.bookings == []


# --- listing -----------------------------------------------------------------


async def make_trips(stack, user_id: str, count: int) -> list[docs.TripDocs]:
    out = []
    for index in range(count):
        trip = docs.finished_trip(user_id, created=docs.T0 + timedelta(hours=index))
        await stack.add(trip)
        out.append(trip)
    return out


async def test_list_is_newest_first(stack, alice):
    trips = await make_trips(stack, alice.user_id, 4)
    page, total = await q.list_trips(stack.db, alice.user_id)
    assert total == 4
    assert [str(t["_id"]) for t in page] == [t.trip_id for t in reversed(trips)]


async def test_list_pages_with_limit_and_skip(stack, alice):
    trips = await make_trips(stack, alice.user_id, 5)
    newest_first = [t.trip_id for t in reversed(trips)]

    first, total = await q.list_trips(stack.db, alice.user_id, limit=2, skip=0)
    second, _ = await q.list_trips(stack.db, alice.user_id, limit=2, skip=2)
    last, _ = await q.list_trips(stack.db, alice.user_id, limit=2, skip=4)
    beyond, beyond_total = await q.list_trips(stack.db, alice.user_id, limit=2, skip=10)

    assert total == 5
    assert [str(t["_id"]) for t in first] == newest_first[0:2]
    assert [str(t["_id"]) for t in second] == newest_first[2:4]
    assert [str(t["_id"]) for t in last] == newest_first[4:5]
    assert beyond == [] and beyond_total == 5


async def test_the_total_ignores_limit_and_skip(stack, alice):
    await make_trips(stack, alice.user_id, 3)
    page, total = await q.list_trips(stack.db, alice.user_id, limit=1, skip=1)
    assert len(page) == 1 and total == 3


async def test_list_only_returns_the_callers_trips(stack, alice, bob):
    await make_trips(stack, alice.user_id, 2)
    await make_trips(stack, bob.user_id, 3)
    page, total = await q.list_trips(stack.db, alice.user_id)
    assert total == 2
    assert {t["user_id"] for t in page} == {alice.user_id}
    assert await q.list_trips(stack.db, "f" * 24) == ([], 0)


async def test_the_status_filter_takes_a_legacy_workflow_status(stack, alice):
    done = await stack.add(docs.finished_trip(alice.user_id, created=docs.T0))
    failed = await stack.add(docs.failed_trip(alice.user_id, created=docs.T0 + timedelta(hours=1)))
    queued = await stack.add(docs.queued_trip(alice.user_id, created=docs.T0 + timedelta(hours=2)))
    running = await stack.add(docs.running_trip(alice.user_id, created=docs.T0 + timedelta(hours=3)))
    cancelled = await stack.add(
        docs.terminated_trip(alice.user_id, "cancelled", created=docs.T0 + timedelta(hours=4))
    )

    async def ids(status):
        page, total = await q.list_trips(stack.db, alice.user_id, status=status)
        assert total == len(page)
        return [str(t["_id"]) for t in page]

    assert await ids("completed") == [done.trip_id]
    assert await ids("failed") == [failed.trip_id]
    assert await ids("pending") == [queued.trip_id], "pending is `queued` in the database"
    assert await ids("running") == [running.trip_id]
    assert await ids("cancelled") == [cancelled.trip_id]
    assert await ids("interrupted") == []
    assert await ids("awaiting_approval") == []
    assert await ids("no-such-status") == []
    assert len(await ids(None)) == 5


async def test_the_status_filter_distinguishes_warnings_from_clean_completion(stack, alice):
    clean = docs.finished_trip(alice.user_id, created=docs.T0)
    warned = docs.finished_trip(alice.user_id, created=docs.T0 + timedelta(hours=1))
    warned.trip["planning"]["state"] = "completed_with_warnings"
    await stack.add(clean)
    await stack.add(warned)
    page, total = await q.list_trips(stack.db, alice.user_id, status="completed_with_warnings")
    assert total == 1 and str(page[0]["_id"]) == warned.trip_id


async def test_the_status_filter_is_scoped_to_the_caller(stack, alice, bob):
    await stack.add(docs.finished_trip(bob.user_id))
    assert await q.list_trips(stack.db, alice.user_id, status="completed") == ([], 0)


async def test_state_for_status_only_renames_pending():
    assert q.state_for_status("pending") == "queued"
    assert q.state_for_status("completed") == "completed"
    assert q.state_for_status("interrupted") == "interrupted"


async def test_summary_itineraries_carry_only_the_answer(stack, alice):
    trips = await make_trips(stack, alice.user_id, 2)
    found = await q.summary_itineraries(stack.db, [t.trip_id for t in trips], alice.user_id)
    assert set(found) == {t.trip_id for t in trips}
    for itinerary in found.values():
        assert set(itinerary) == {"_id", "trip_id", "summary_markdown"}


async def test_summary_itineraries_are_scoped_and_tolerate_nothing(stack, alice, bob):
    trip = await stack.add(docs.finished_trip(bob.user_id))
    assert await q.summary_itineraries(stack.db, [trip.trip_id], alice.user_id) == {}
    assert await q.summary_itineraries(stack.db, [], alice.user_id) == {}
