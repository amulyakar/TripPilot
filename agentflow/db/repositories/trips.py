"""Trips: the write side. See docs/DATABASE.md.

A trip is created when the request arrives (`planning_state: queued`) and is then written to as
the pipeline runs: the request fields intake extracted, the headline numbers, the booking
summary, the verification result and, at the end, the final state. All of it is travel
information. Nothing here stores tokens, model names, claims or tool logs.

HOW the plan was made lives in the planner database (`agentflow/db/repositories/runs.py`: one
`runs` document per planning run, one `run_steps` document per step). The trip keeps two
pointers to it, `latest_run_id` and `planning_state`, and this module keeps them in step with
the run. The rule is always the same: **write the planner side first, then the trip side**, so
a crash between the two leaves a trip that is behind its run (the startup sweep fixes that),
never a run that is behind its trip. The one exception is `claim_booking`, whose atomic update
of the trip document is the guard against a double booking and must come first.

Every write is one atomic update on one document (a standalone mongod has no multi-document
transactions). A step is its own document, so two steps that finish at the same moment never
overwrite each other's record.

The functions never raise for a trip id that is not an ObjectId: they match nothing and
return False, as the old workflow repository did.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from agentflow.db.repositories import runs as runs_repo
from agentflow.db.repositories.runs import (  # noqa: F401  (the steps live in the planner database)
    STEP_LABELS,
    set_step_fields,
    step_finished,
    step_retrying,
    step_started,
)
from agentflow.db.schema import SCHEMA_VERSION
from agentflow.db.schema.trips import (  # noqa: F401  (re-exported for callers)
    ACTIVE_STATES,
    PLANNING_STATES,
    STEP_KEYS,
    STEP_STATUSES,
    TERMINAL_STATES,
    TRIP_STATUSES,
)
from agentflow.logging import get_logger
from agentflow.travel.text import clean, quick_parse

log = get_logger("agentflow.trips")

#: How a finished build run maps to the trip's own status when nothing more is known.
_STATUS_FOR_STATE = {
    "failed": "failed",
    "cancelled": "cancelled",
    "interrupted": "interrupted",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _oid(value: Any) -> ObjectId | None:
    try:
        return ObjectId(str(value))
    except Exception:
        return None


def provisional_title(source_text: str) -> str:
    """"Delhi → Goa" when the request sentence names a route, else a neutral title."""
    parsed = quick_parse(source_text or "")
    origin = clean(parsed.get("origin_city", ""), 60)
    destination = clean(parsed.get("destination_city", ""), 60)
    if origin and destination:
        return f"{origin} → {destination}"
    if destination:
        return f"Trip to {destination}"
    return "New trip"


def trip_status_for(state: str, booking_outcome: str | None = None) -> str:
    """The trip's status once the build run has ended in `state`.

    A completed run is `booked` when every leg the plan includes was booked,
    `partially_booked` when only one was, and `planned` otherwise (an itinerary exists but
    nothing is booked: over budget, booking skipped, or the providers were unavailable).
    """
    if state in _STATUS_FOR_STATE:
        return _STATUS_FOR_STATE[state]
    if state.startswith("completed"):
        return {"booked": "booked", "partial": "partially_booked"}.get(booking_outcome or "", "planned")
    return "planning"


# --- creating, sweeping ---------------------------------------------------------------


async def _bump_user(db: Any, user_id: str, inc: dict, set_: dict | None = None) -> None:
    """Keep `users.stats` in step. A convenience counter must never fail a trip."""
    oid = _oid(user_id)
    if oid is None:
        return
    update: dict[str, Any] = {"$inc": inc}
    if set_:
        update["$set"] = set_
    try:
        await db.users.update_one({"_id": oid}, update)
    except PyMongoError as exc:
        log.warning("user_stats_failed", error=type(exc).__name__)


async def create_trip(
    db: Any,
    user_id: str,
    source_text: str,
    *,
    rerun_of: str | None = None,
    title: str | None = None,
) -> str:
    """Insert a queued run, then the trip that points at it, and count the trip on the user.

    Returns the trip id (hex string). The planner side is written first; if the trip cannot be
    written the run is removed again.
    """
    now = _now()
    trip_oid = ObjectId()
    run_id = await runs_repo.create_run(db, str(trip_oid), str(user_id), source_text)
    doc = {
        "_id": trip_oid,
        "schema_version": SCHEMA_VERSION,
        "user_id": str(user_id),
        "title": title or provisional_title(source_text),
        "status": "planning",
        "request": {"source_text": source_text},
        "travellers": [],
        "headline": None,
        "booking": None,
        "latest_run_id": run_id,
        "planning_state": "queued",
        "verification": None,
        "warnings": [],
        "rerun_of": str(rerun_of) if rerun_of else None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        await db.trips.insert_one(doc)
    except Exception:
        await runs_repo.delete_run(db, run_id)
        raise
    await _bump_user(db, user_id, {"stats.trips": 1}, {"stats.last_trip_at": now})
    return str(trip_oid)


async def mark_interrupted_on_startup(db: Any) -> int:
    """Flag runs orphaned by a restart (execution state is in-process). Returns how many trips.

    The planner side first: every run still `queued` or `running` becomes `interrupted`, its
    steps left `running` or `retrying` become `failed` and those still `pending` become
    `skipped`, so an interrupted trip never shows a step as running. Then the trip side: every
    trip that still says its planning is active is brought in line with its run (a trip whose
    run is missing, or ended in a crash between the two writes, is handled the same way).
    Bookings left `pending` are deliberately left alone: the provider may already have booked.
    """
    await runs_repo.sweep_interrupted(db)
    stuck = await db.trips.find(
        {"planning_state": {"$in": list(ACTIVE_STATES)}}, {"latest_run_id": 1}
    ).to_list(100_000)
    if not stuck:
        return 0
    oids = [oid for oid in (_oid(t.get("latest_run_id")) for t in stuck if t.get("latest_run_id")) if oid]
    states = {
        str(run["_id"]): run.get("state")
        for run in await db.runs.find({"_id": {"$in": oids}}, {"state": 1}).to_list(len(oids) or 1)
    }
    now = _now()
    swept = 0
    for trip in stuck:
        state = states.get(str(trip.get("latest_run_id")))
        if state is None or state in ACTIVE_STATES:
            state = "interrupted"
        changes: dict[str, Any] = {"planning_state": state, "updated_at": now}
        if state in _STATUS_FOR_STATE:  # a finished plan keeps the status the recorder gave it
            changes["status"] = _STATUS_FOR_STATE[state]
        result = await db.trips.update_one(
            {"_id": trip["_id"], "planning_state": {"$in": list(ACTIVE_STATES)}}, {"$set": changes}
        )
        swept += result.modified_count
    return swept


# --- planning ----------------------------------------------------------------------------


async def begin_planning(
    db: Any,
    trip_id: str,
    *,
    title: str | None = None,
    labels: dict[str, str] | None = None,
) -> bool:
    """The plan is ready and the run starts: the run is `running` and its steps get their labels
    (planner side), then the trip says `running` too."""
    oid = _oid(trip_id)
    if oid is None:
        return False
    begun = await runs_repo.begin(db, trip_id, labels=labels)
    changes: dict[str, Any] = {"planning_state": "running", "updated_at": _now()}
    if title:
        changes["title"] = title
    result = await db.trips.update_one({"_id": oid}, {"$set": changes})
    return begun and result.matched_count > 0


# `step_started`, `step_retrying` and `step_finished` are imported from the runs repository
# above: a step is a `run_steps` document, not part of the trip.


# --- what the steps found ------------------------------------------------------------------


async def _set(db: Any, trip_id: str, changes: dict[str, Any]) -> bool:
    oid = _oid(trip_id)
    if oid is None:
        return False
    result = await db.trips.update_one(
        {"_id": oid}, {"$set": {**changes, "updated_at": _now()}}
    )
    return result.matched_count > 0


async def set_request(db: Any, trip_id: str, request: dict, *, title: str | None = None) -> bool:
    """Merge the fields intake extracted into `request`. `source_text` is never touched."""
    changes = {f"request.{name}": value for name, value in request.items() if name != "source_text"}
    if title:
        changes["title"] = title
    return await _set(db, trip_id, changes)


async def set_travellers(db: Any, trip_id: str, travellers: list[dict]) -> bool:
    return await _set(db, trip_id, {"travellers": travellers})


async def set_headline(db: Any, trip_id: str, headline: dict | None) -> bool:
    return await _set(db, trip_id, {"headline": headline})


async def set_booking(db: Any, trip_id: str, booking: dict | None) -> bool:
    return await _set(db, trip_id, {"booking": booking})


async def set_verification(db: Any, trip_id: str, verification: dict | None) -> bool:
    return await _set(db, trip_id, {"verification": verification})


# --- finishing --------------------------------------------------------------------------------


async def finalise(
    db: Any,
    trip_id: str,
    *,
    state: str,
    status: str | None = None,
    duration_ms: int | None = None,
    warnings: list[str] | None = None,
    headline: dict | None = None,
    booking: dict | None = None,
    verification: dict | None = None,
    confirmed_bookings: int = 0,
) -> bool:
    """End the build run: the run's state and timing (planner side), then the trip's
    `planning_state`, `status` and warnings.

    `headline`, `booking` and `verification` are set only when given (the recorder normally
    writes them as their steps finish), so a booking state written earlier is never lost.
    Steps still `pending` become `skipped`: they never ran. `users.stats.bookings` grows by
    `confirmed_bookings`, once, on the transition out of an active state.
    """
    if state not in PLANNING_STATES:
        raise ValueError(f"unknown planning state: {state}")
    oid = _oid(trip_id)
    if oid is None:
        return False
    now = _now()
    run = await runs_repo.finish(
        db,
        trip_id,
        state=state,
        duration_ms=duration_ms,
        warning_count=len(warnings or []),
        error=(warnings or [None])[0] if state == "failed" else None,
    )
    changes: dict[str, Any] = {
        "planning_state": state,
        "status": status or trip_status_for(state),
        "updated_at": now,
    }
    if warnings is not None:
        changes["warnings"] = list(warnings)
    for name, value in (("headline", headline), ("booking", booking), ("verification", verification)):
        if value is not None:
            changes[name] = value

    before = await db.trips.find_one_and_update(
        {"_id": oid},
        {"$set": changes},
        projection={"user_id": 1, "planning_state": 1},
        return_document=ReturnDocument.BEFORE,
    )
    if before is None:
        return False
    was_active = (
        run["was_active"] if run is not None else before.get("planning_state") in ACTIVE_STATES
    )
    if confirmed_bookings and was_active:
        await _bump_user(db, before.get("user_id", ""), {"stats.bookings": int(confirmed_bookings)})
    return True


# --- review before booking: changes made after the run ---------------------------------------


#: Run states in which the plan exists and the traveller may change it and book it.
FINISHED_STATES = ("completed", "completed_with_warnings", "completed_with_errors")


# `set_step_fields(db, trip_id, key, **changes)` is imported from the runs repository above.


async def set_planning_state(db: Any, trip_id: str, state: str) -> bool:
    """Move a finished run between `completed` and `completed_with_warnings` after a re-check:
    the run first, then the trip's copy of its state."""
    if state not in FINISHED_STATES:
        raise ValueError(f"not a finished state: {state}")
    await runs_repo.set_state(db, trip_id, state)
    return await _set(db, trip_id, {"planning_state": state})


async def set_warnings(db: Any, trip_id: str, warnings: list[str]) -> bool:
    return await _set(db, trip_id, {"warnings": list(warnings)})


async def set_status(db: Any, trip_id: str, status: str) -> bool:
    if status not in TRIP_STATUSES:
        raise ValueError(f"unknown trip status: {status}")
    return await _set(db, trip_id, {"status": status})


async def claim_booking(db: Any, trip_id: str, user_id: str) -> bool:
    """`pending` -> `booking`, in one atomic update. True only for the single caller that wins.

    This is the guard against a double click: the filter requires the state to still be
    `pending`, so a second request finds `booking` and matches nothing. The booking step is
    shown as running meanwhile (planner side, written after the claim).
    """
    oid = _oid(trip_id)
    if oid is None:
        return False
    result = await db.trips.update_one(
        {
            "_id": oid,
            "user_id": str(user_id),
            "planning_state": {"$in": list(FINISHED_STATES)},
            "booking.status": "pending",
        },
        {"$set": {"booking.status": "booking", "updated_at": _now()}},
    )
    if result.modified_count != 1:
        return False
    # The claim above is the guard and had to come first; the step is only for display.
    try:
        await runs_repo.start_booking_step(db, trip_id)
    except Exception as exc:
        log.warning("booking_step_not_updated", error=type(exc).__name__)
    return True


async def set_booking_failed(db: Any, trip_id: str, note: str) -> bool:
    """Last resort: the trip must not stay `booking`. Its confirmed records (if any) still stand."""
    await runs_repo.step_finished(db, trip_id, "booking", status="failed", warnings=[note], error=note)
    return await _set(
        db, trip_id, {"booking.status": "failed", "booking.notes": [note], "booking.sandbox": True}
    )


async def count_user_bookings(db: Any, user_id: str, confirmed: int) -> None:
    """`users.stats.bookings` grows by the legs a booking confirmed."""
    if confirmed:
        await _bump_user(db, user_id, {"stats.bookings": int(confirmed)})


async def trips_booking_in_progress(db: Any) -> list[dict]:
    """Trips whose on-demand booking was running (a restart interrupted it)."""
    return await db.trips.find({"booking.status": "booking"}, {"user_id": 1}).to_list(1000)


# --- reading (for the writers' own needs) -------------------------------------------------------


async def get(db: Any, trip_id: str, *, planning: bool = True) -> dict | None:
    """The trip document, or None. Scoped reads for HTTP live in the API's query layer.

    With `planning` (the default) the document also carries a `planning` block (run state,
    timings and the eight steps), read from the planner database and attached in memory; it
    is never stored on the trip. `planning=False` skips those two extra queries.
    """
    oid = _oid(trip_id)
    if oid is None:
        return None
    trip = await db.trips.find_one({"_id": oid})
    if trip is not None and planning:
        await runs_repo.attach_planning(db, [trip])
    return trip
