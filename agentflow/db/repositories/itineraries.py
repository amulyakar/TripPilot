"""Itineraries: the plan, one document per trip (the write side). See docs/DATABASE.md 4.8.

The document is created by the first thing that has something to put in it (intake's
geocoding source, then the flight options, and so on) and grows as the pipeline runs, so one
upsert keyed on `trip_id` serves every step. The unique index on `trip_id` makes concurrent
first writes (flights, hotels and places run in parallel) safe: both upsert, one inserts.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from agentflow.db.schema import SCHEMA_VERSION


def _now() -> datetime:
    return datetime.now(UTC)


async def upsert_for_trip(
    db: Any,
    trip_id: str,
    user_id: str,
    fields: dict[str, Any] | None = None,
    *,
    sources: list[dict] | None = None,
) -> None:
    """Create the trip's itinerary if it does not exist, and set `fields` on it.

    `fields` may use dotted paths (`"options.flights"`), so parallel steps each write only
    their own part. `sources` are `{"n", "title", "url"}` dicts; they are merged into the
    document's `sources` by number (a number already present is not added twice), kept sorted.
    """
    now = _now()
    set_fields = {**(fields or {}), "updated_at": now}
    update: dict[str, Any] = {
        "$setOnInsert": {
            "schema_version": SCHEMA_VERSION,
            "trip_id": str(trip_id),
            "user_id": str(user_id),
            "version": 1,
            "created_at": now,
        },
        "$set": set_fields,
    }
    if sources:
        # Merged in two steps below: `$addToSet` cannot de-duplicate on one key.
        existing = await db.itineraries.find_one({"trip_id": str(trip_id)}, {"sources.n": 1})
        have = {s.get("n") for s in (existing or {}).get("sources", [])}
        fresh = [s for s in sources if s.get("n") not in have]
        if fresh:
            update["$push"] = {"sources": {"$each": fresh, "$sort": {"n": 1}}}
    await db.itineraries.update_one({"trip_id": str(trip_id)}, update, upsert=True)


async def get_for_trip(db: Any, trip_id: str) -> dict | None:
    return await db.itineraries.find_one({"trip_id": str(trip_id)})


async def replace_sources(
    db: Any, trip_id: str, *, drop_tasks: tuple[int, ...], add: list[dict]
) -> None:
    """Swap the sources of some tasks for new ones, keeping the rest.

    Source numbers are `task_id * 100 + i`, so `drop_tasks=(5,)` removes the itinerary's own
    re-listed sources (501, 502, ...) before the rebuilt ones go in. `add` entries whose number
    is already present (and not dropped) are not added twice. The list stays sorted by number.
    """
    doc = await db.itineraries.find_one({"trip_id": str(trip_id)}, {"sources": 1})
    if doc is None:
        return
    kept = [s for s in doc.get("sources") or [] if int(s.get("n", 0)) // 100 not in drop_tasks]
    have = {s.get("n") for s in kept}
    merged = kept + [s for s in add if s.get("n") not in have]
    merged.sort(key=lambda s: s.get("n", 0))
    await db.itineraries.update_one(
        {"trip_id": str(trip_id)}, {"$set": {"sources": merged, "updated_at": _now()}}
    )
