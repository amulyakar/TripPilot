"""Bookings (the write side), and the one-booking-per-leg guarantee. See docs/DATABASE.md 4.9.

A flight or a hotel is booked at most once per trip. That is enforced by a unique index on
`(trip_id, kind)`, not by checking first: two deliveries of the same task would both pass a
read check and both book. Instead the booking agent *claims* the leg by inserting a `pending`
record. The database refuses the second insert, so only one caller ever reaches the provider.

Statuses: `pending` (claimed, outcome not yet recorded), `confirmed`, `failed` (the provider
reported no order was created, so a retry may claim the leg again) and `cancelled`.
A `pending` record that never finished is left alone on purpose: the provider call may have
succeeded before the process died, and booking again could charge twice. It needs a human
to look.

`attempts` is the booking history: each offer tried and how it went. It replaces the old
tool-call log and is travel information, not engine bookkeeping.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from agentflow.db.schema import SCHEMA_VERSION
from agentflow.db.schema.bookings import ATTEMPT_OUTCOMES, KINDS, STATUSES  # noqa: F401


def _now() -> datetime:
    return datetime.now(UTC)


async def claim(
    db: Any,
    *,
    trip_id: str,
    user_id: str,
    kind: str,
    provider: str,
    sandbox: bool,
) -> tuple[bool, dict]:
    """Try to take the right to book this leg. Returns `(won, record)`.

    `won` is True only for the caller that must now make the provider call. Otherwise
    `record` is what is already there: a `confirmed` record to reuse, a `pending` one to
    leave alone.
    """
    if kind not in KINDS:
        raise ValueError(f"unknown booking kind: {kind}")
    if not user_id or not trip_id:
        raise ValueError("a booking belongs to a trip and to the traveller who asked for it")
    now = _now()
    doc = {
        "schema_version": SCHEMA_VERSION,
        "trip_id": str(trip_id),
        "user_id": str(user_id),
        "kind": kind,
        "provider": provider,
        "status": "pending",
        "sandbox": sandbox,
        "reference": None,
        "price": None,
        "travellers": [],
        "flight": None,
        "hotel": None,
        "attempts": [],
        "source_url": None,
        "booked_at": None,
        "cancelled_at": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        await db.bookings.insert_one(doc)
        return True, doc
    except DuplicateKeyError:
        pass

    # A previous attempt that ended in `failed` created no order: take it back. The
    # attempts it recorded stay, so the history of the leg is not lost.
    reclaimed = await db.bookings.find_one_and_update(
        {"trip_id": str(trip_id), "kind": kind, "status": "failed"},
        {
            "$set": {
                "status": "pending",
                "provider": provider,
                "sandbox": sandbox,
                "user_id": str(user_id),
                "updated_at": _now(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if reclaimed is not None:
        return True, reclaimed

    existing = await db.bookings.find_one({"trip_id": str(trip_id), "kind": kind})
    return False, existing or {}


async def finish(
    db: Any,
    *,
    trip_id: str,
    kind: str,
    status: str,
    reference: dict | None = None,
    price: dict | None = None,
    sandbox: bool | None = None,
    travellers: list[dict] | None = None,
    flight: dict | None = None,
    hotel: dict | None = None,
    source_url: str | None = None,
) -> None:
    """Record how a claimed leg ended. Only the fields given are written."""
    if status not in STATUSES:
        raise ValueError(f"unknown booking status: {status}")
    now = _now()
    changes: dict[str, Any] = {"status": status, "updated_at": now}
    if status == "confirmed":
        changes["booked_at"] = now
    if status == "cancelled":
        changes["cancelled_at"] = now
    optional = {
        "reference": reference,
        "price": price,
        "sandbox": sandbox,
        "travellers": travellers,
        "flight": flight,
        "hotel": hotel,
        "source_url": source_url,
    }
    changes.update({name: value for name, value in optional.items() if value is not None})
    await db.bookings.update_one({"trip_id": str(trip_id), "kind": kind}, {"$set": changes})


async def add_attempt(
    db: Any,
    *,
    trip_id: str,
    kind: str,
    offer_id: str | None,
    outcome: str,
    message: str | None = None,
) -> None:
    """Append one offer tried and its outcome (`ok` or `error`) to the leg's history."""
    if outcome not in ATTEMPT_OUTCOMES:
        raise ValueError(f"unknown attempt outcome: {outcome}")
    now = _now()
    await db.bookings.update_one(
        {"trip_id": str(trip_id), "kind": kind},
        {
            "$push": {
                "attempts": {
                    "at": now,
                    "offer_id": offer_id,
                    "outcome": outcome,
                    "message": (message[:500] if message else None),
                }
            },
            "$set": {"updated_at": now},
        },
    )


async def get(db: Any, trip_id: str, kind: str) -> dict | None:
    return await db.bookings.find_one({"trip_id": str(trip_id), "kind": kind})


async def list_for_trip(db: Any, trip_id: str) -> list[dict]:
    return await db.bookings.find({"trip_id": str(trip_id)}).sort("kind", 1).to_list(10)


async def count_confirmed(db: Any, trip_id: str) -> int:
    """How many legs of this trip are confirmed. The evidence behind a booking claim."""
    return await db.bookings.count_documents({"trip_id": str(trip_id), "status": "confirmed"})
