"""Owner-scoped reads of trips, itineraries and bookings.

Every read filters on the trip id **and** the caller's id together, so another
traveller's trip is absent (a 404 at the route), never forbidden: a 403 would
confirm that the id exists, which is itself a leak. The itinerary and the
bookings are looked up by `trip_id` *and* `user_id` as well, so even a document
written under the wrong owner could not be read through someone else's trip.

This module reads straight from the database and returns documents. Turning
them into the HTTP shapes is `agentflow.api.views`.

How a trip was planned (its state, timings and the eight steps) is stored in the planner
database, not on the trip. A trip read here carries a `planning` block assembled in memory from
the runs and run_steps collections (`runs_repo.attach_planning`), so the views read it exactly
as they always did. A list page asks for the run header only, never the steps.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from bson import ObjectId

from agentflow.db.repositories import runs as runs_repo

#: The legacy workflow statuses the history filter still accepts, mapped to the
#: trip's `planning_state`. Only `pending` differs: it is `queued` in the database.
_STATE_FOR_STATUS = {"pending": "queued"}

#: Upper bound on the bookings of one trip: at most one flight and one hotel.
_MAX_BOOKINGS = 10


@dataclass
class TripBundle:
    """A trip with the plan and the reservations that belong to it."""

    trip: dict
    itinerary: dict | None = None
    bookings: list[dict] = field(default_factory=list)


def _oid(value: str) -> ObjectId | None:
    try:
        return ObjectId(str(value))
    except Exception:
        return None


def state_for_status(status: str) -> str:
    """The `planning_state` a legacy `status` filter value stands for."""
    return _STATE_FOR_STATUS.get(status, status)


def _owner_filter(user_id: str, status: str | None) -> dict[str, Any]:
    query: dict[str, Any] = {"user_id": str(user_id)}
    if status:
        query["planning_state"] = state_for_status(status)
    return query


async def get_trip(db: Any, trip_id: str, user_id: str) -> dict | None:
    """The caller's own trip with its `planning` block (steps included), or None (the same
    answer for 'missing' and 'not yours')."""
    oid = _oid(trip_id)
    if oid is None:
        return None
    trip = await db.trips.find_one({"_id": oid, "user_id": str(user_id)})
    if trip is not None:
        await runs_repo.attach_planning(db, [trip])
    return trip


async def get_itinerary(db: Any, trip_id: str, user_id: str) -> dict | None:
    return await db.itineraries.find_one({"trip_id": str(trip_id), "user_id": str(user_id)})


async def get_bookings(db: Any, trip_id: str, user_id: str) -> list[dict]:
    cursor = db.bookings.find({"trip_id": str(trip_id), "user_id": str(user_id)}).sort("kind", 1)
    return await cursor.to_list(_MAX_BOOKINGS)


async def get_bundle(db: Any, trip_id: str, user_id: str) -> TripBundle | None:
    """The trip with its itinerary and bookings, or None when it is not the caller's."""
    trip = await get_trip(db, trip_id, user_id)
    if trip is None:
        return None
    key = str(trip["_id"])
    return TripBundle(
        trip=trip,
        itinerary=await get_itinerary(db, key, user_id),
        bookings=await get_bookings(db, key, user_id),
    )


async def list_trips(
    db: Any,
    user_id: str,
    *,
    limit: int = 25,
    skip: int = 0,
    status: str | None = None,
) -> tuple[list[dict], int]:
    """One page of the caller's trips, newest first, and the total that match.

    `status` is a legacy workflow status (`completed`, `failed`, `pending`, ...)
    and filters on the trip's `planning_state`. Each trip carries the run's state and timings
    as its `planning` block, without the steps.
    """
    query = _owner_filter(user_id, status)
    cursor = db.trips.find(query).sort([("created_at", -1), ("_id", -1)]).skip(skip).limit(limit)
    trips = await cursor.to_list(limit)
    await runs_repo.attach_planning(db, trips, steps=False)
    return trips, await db.trips.count_documents(query)


async def summary_itineraries(db: Any, trip_ids: list[str], user_id: str) -> dict[str, dict]:
    """`{trip_id: itinerary}` carrying only what a list row needs (the answer text).

    A list page shows twenty-odd trips; loading each whole plan (every option the
    search considered) to read one string would be the slowest part of the page.
    """
    if not trip_ids:
        return {}
    cursor = db.itineraries.find(
        {"trip_id": {"$in": [str(t) for t in trip_ids]}, "user_id": str(user_id)},
        {"trip_id": 1, "summary_markdown": 1},
    )
    return {doc["trip_id"]: doc for doc in await cursor.to_list(len(trip_ids))}
