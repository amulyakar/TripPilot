"""Planning runs: the write and read side of the planner database (`runs`, `run_steps`).

Every time a trip is planned there is one run, and the run has eight steps. This is the one
place that records how that went: the run's state and timings (`runs`) and each step's status,
attempts, timings, note and warnings (`run_steps`). The trip document in the travel database
keeps only two pointers to it, `latest_run_id` and `planning_state`
(`agentflow/db/repositories/trips.py` writes those, always AFTER the planner side).

Nothing here stores tokens, model names, prompts, claims or tool logs.

Every write is one atomic update on one document (a standalone mongod has no multi-document
transactions); a step is its own document, so two steps that finish at the same moment never
overwrite each other. `runs.steps_summary` is a counter recomputed from the steps after each
transition, never trusted on its own.

Reads give back the "planning block" (`{state, started_at, finished_at, duration_ms, steps}`)
the API's views have always consumed, assembled from these two collections
(`attach_planning`).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument, UpdateOne
from pymongo.errors import DuplicateKeyError

from agentflow.db.schema import SCHEMA_VERSION
from agentflow.db.schema.run_steps import STEP_KEYS, STEP_STATUSES
from agentflow.db.schema.runs import ACTIVE_STATES, RUN_STATES, STEPS_SUMMARY_KEYS
from agentflow.logging import get_logger
from agentflow.travel.text import clean

log = get_logger("agentflow.runs")

#: Default step labels. `begin` replaces them with the plan's own task descriptions
#: ("Search flights DEL → GOI") when the plan is ready.
STEP_LABELS = {
    "understand": "Understand the request",
    "flights": "Search flights",
    "hotels": "Find hotels",
    "places": "Find places and weather",
    "itinerary": "Build the itinerary and budget",
    "booking": "Book the flight and hotel",
    "verification": "Verify the figures",
    "answer": "Write the trip plan",
}

#: A run that ends before it began is still a run: its unstarted steps become `skipped`.
_FINISHED_BY_SWEEP = {"running": "failed", "retrying": "failed", "pending": "skipped"}


def _now() -> datetime:
    return datetime.now(UTC)


def _oid(value: Any) -> ObjectId | None:
    try:
        return ObjectId(str(value))
    except Exception:
        return None


def new_step_doc(
    run_id: str,
    trip_id: str,
    user_id: str,
    key: str,
    *,
    label: str | None = None,
) -> dict:
    """A pending step document. `order` is the step's place in the run, counted from 1."""
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": str(run_id),
        "trip_id": str(trip_id),
        "user_id": str(user_id),
        "key": key,
        "order": STEP_KEYS.index(key) + 1,
        "label": label or STEP_LABELS[key],
        "status": "pending",
        "attempts": 0,
        "started_at": None,
        "finished_at": None,
        "duration_ms": None,
        "note": None,
        "warnings": [],
        "error": None,
    }


def empty_summary() -> dict[str, int]:
    return {"total": len(STEP_KEYS), **{status: 0 for status in STEP_STATUSES}, "pending": len(STEP_KEYS)}


# --- creating a run ----------------------------------------------------------------------------


async def create_run(db: Any, trip_id: str, user_id: str, request: str) -> str:
    """Insert a queued run for the trip and its eight pending steps. Returns the run id (hex).

    The run number is one more than the trip's latest; the unique `(trip_id, number)` index
    settles a race between two creators, and the loser takes the next number.
    """
    now = _now()
    run_id: str | None = None
    for _attempt in range(5):
        latest = await db.runs.find_one({"trip_id": str(trip_id)}, {"number": 1}, sort=[("number", -1)])
        run = {
            "schema_version": SCHEMA_VERSION,
            "trip_id": str(trip_id),
            "user_id": str(user_id),
            "number": int((latest or {}).get("number", 0)) + 1,
            "request": request,
            "state": "queued",
            "started_at": None,
            "finished_at": None,
            "duration_ms": None,
            "steps_summary": empty_summary(),
            "warning_count": 0,
            "error": None,
            "created_at": now,
            "updated_at": now,
        }
        try:
            run_id = str((await db.runs.insert_one(run)).inserted_id)
            break
        except DuplicateKeyError:
            continue
    if run_id is None:
        raise RuntimeError(f"could not number a new run for trip {trip_id}")
    await db.run_steps.insert_many(
        [new_step_doc(run_id, trip_id, user_id, key) for key in STEP_KEYS], ordered=True
    )
    return run_id


async def delete_run(db: Any, run_id: str) -> None:
    """Undo `create_run` (the trip that was to point at it could not be written)."""
    await db.run_steps.delete_many({"run_id": str(run_id)})
    oid = _oid(run_id)
    if oid is not None:
        await db.runs.delete_one({"_id": oid})


# --- finding a run -------------------------------------------------------------------------------


async def latest_run(db: Any, trip_id: str) -> dict | None:
    """The trip's most recent run (highest number), or None."""
    return await db.runs.find_one({"trip_id": str(trip_id)}, sort=[("number", -1)])


async def _latest_run_id(db: Any, trip_id: str) -> str | None:
    found = await db.runs.find_one({"trip_id": str(trip_id)}, {"_id": 1}, sort=[("number", -1)])
    return str(found["_id"]) if found else None


# --- the run's life -------------------------------------------------------------------------------


async def refresh_summary(db: Any, run_id: str) -> dict[str, int]:
    """Recount the run's steps by status into `runs.steps_summary` (the steps are the truth)."""
    oid = _oid(run_id)
    summary = {"total": 0, **{status: 0 for status in STEP_STATUSES}}
    cursor = await db.run_steps.aggregate([
        {"$match": {"run_id": str(run_id)}},
        {"$group": {"_id": "$status", "n": {"$sum": 1}}},
    ])
    for row in await cursor.to_list(len(STEP_STATUSES) + 1):
        if row["_id"] in summary:
            summary[row["_id"]] = int(row["n"])
            summary["total"] += int(row["n"])
    if oid is not None:
        await db.runs.update_one({"_id": oid}, {"$set": {"steps_summary": summary, "updated_at": _now()}})
    return summary


async def begin(db: Any, trip_id: str, *, labels: dict[str, str] | None = None) -> bool:
    """The plan is ready and the run starts: state `running`, the steps get their labels."""
    run = await latest_run(db, trip_id)
    if run is None:
        return False
    run_id = str(run["_id"])
    now = _now()
    labels = labels or {}
    # Upserts, so a step document that is somehow missing is created rather than lost.
    await db.run_steps.bulk_write(
        [
            UpdateOne(
                {"run_id": run_id, "key": key},
                {
                    "$set": {"label": labels.get(key) or STEP_LABELS[key]},
                    "$setOnInsert": {
                        k: v
                        for k, v in new_step_doc(run_id, trip_id, run["user_id"], key).items()
                        if k not in ("label", "run_id", "key")  # the filter and `$set` give those
                    },
                },
                upsert=True,
            )
            for key in STEP_KEYS
        ],
        ordered=False,
    )
    result = await db.runs.update_one(
        {"_id": run["_id"]}, {"$set": {"state": "running", "started_at": now, "updated_at": now}}
    )
    await refresh_summary(db, run_id)
    return result.matched_count > 0


async def finish(
    db: Any,
    trip_id: str,
    *,
    state: str,
    duration_ms: int | None = None,
    warning_count: int = 0,
    error: str | None = None,
) -> dict | None:
    """End the latest run in `state`. Steps still `pending` never ran: they become `skipped`.

    Returns `{"run_id", "was_active", "finished_at"}`, or None when the trip has no run.
    """
    if state not in RUN_STATES:
        raise ValueError(f"unknown run state: {state}")
    run_id = await _latest_run_id(db, trip_id)
    if run_id is None:
        return None
    now = _now()
    before = await db.runs.find_one_and_update(
        {"_id": ObjectId(run_id)},
        {
            "$set": {
                "state": state,
                "finished_at": now,
                "duration_ms": duration_ms,
                "warning_count": int(warning_count),
                "error": clean(error, 500) if error else None,
                "updated_at": now,
            }
        },
        projection={"state": 1},
        return_document=ReturnDocument.BEFORE,
    )
    await db.run_steps.update_many({"run_id": run_id, "status": "pending"}, {"$set": {"status": "skipped"}})
    await refresh_summary(db, run_id)
    return {
        "run_id": run_id,
        "was_active": (before or {}).get("state") in ACTIVE_STATES,
        "finished_at": now,
    }


async def set_state(db: Any, trip_id: str, state: str) -> bool:
    """Move the latest run to another state (`completed` <-> `completed_with_warnings`)."""
    if state not in RUN_STATES:
        raise ValueError(f"unknown run state: {state}")
    run_id = await _latest_run_id(db, trip_id)
    if run_id is None:
        return False
    result = await db.runs.update_one(
        {"_id": ObjectId(run_id)}, {"$set": {"state": state, "updated_at": _now()}}
    )
    return result.matched_count > 0


async def sweep_interrupted(db: Any) -> list[dict]:
    """End every run still `queued` or `running` as `interrupted` (their process is gone).

    Steps left `running` or `retrying` become `failed` and steps still `pending` become
    `skipped`, so an interrupted run never shows a step as running. Returns the runs swept
    (`{"run_id", "trip_id"}`). Safe to run twice: a swept run is no longer active.
    """
    active = await db.runs.find({"state": {"$in": list(ACTIVE_STATES)}}, {"trip_id": 1}).to_list(100_000)
    if not active:
        return []
    now = _now()
    run_ids = [str(run["_id"]) for run in active]
    for status, becomes in _FINISHED_BY_SWEEP.items():
        await db.run_steps.update_many(
            {"run_id": {"$in": run_ids}, "status": status}, {"$set": {"status": becomes}}
        )
    await db.runs.update_many(
        {"_id": {"$in": [run["_id"] for run in active]}, "state": {"$in": list(ACTIVE_STATES)}},
        {"$set": {"state": "interrupted", "finished_at": now, "updated_at": now}},
    )
    for run_id in run_ids:
        await refresh_summary(db, run_id)
    return [{"run_id": str(run["_id"]), "trip_id": run["trip_id"]} for run in active]


# --- the steps ---------------------------------------------------------------------------------------


async def _update_step(db: Any, trip_id: str, key: str, changes: dict[str, Any]) -> bool:
    if key not in STEP_KEYS:
        return False
    run_id = await _latest_run_id(db, trip_id)
    if run_id is None:
        return False
    result = await db.run_steps.update_one({"run_id": run_id, "key": key}, {"$set": changes})
    if result.matched_count and "status" in changes:
        await refresh_summary(db, run_id)
    return result.matched_count > 0


async def step_started(db: Any, trip_id: str, key: str, *, attempt: int = 1) -> bool:
    """A step's attempt begins. `started_at` is the first attempt's start."""
    changes: dict[str, Any] = {"status": "running", "attempts": attempt}
    if attempt <= 1:
        changes["started_at"] = _now()
    return await _update_step(db, trip_id, key, changes)


async def step_retrying(db: Any, trip_id: str, key: str, *, attempt: int, error: str = "") -> bool:
    """An attempt failed and another will follow."""
    note = f"Trying again after a problem: {clean(error, 200)}" if error else None
    return await _update_step(db, trip_id, key, {"status": "retrying", "attempts": attempt, "note": note})


async def step_finished(
    db: Any,
    trip_id: str,
    key: str,
    *,
    status: str,
    note: str | None = None,
    warnings: list[str] | None = None,
    attempts: int | None = None,
    duration_ms: int | None = None,
    error: str | None = None,
) -> bool:
    """A step ends as `done`, `failed` or `skipped`."""
    if status not in STEP_STATUSES:
        raise ValueError(f"unknown step status: {status}")
    changes: dict[str, Any] = {
        "status": status,
        "finished_at": _now(),
        "duration_ms": duration_ms,
        "note": note,
        "warnings": list(warnings or []),
        "error": clean(error, 500) if error else None,
    }
    if attempts is not None:
        changes["attempts"] = attempts
    return await _update_step(db, trip_id, key, changes)


async def set_step_fields(db: Any, trip_id: str, key: str, **changes: Any) -> bool:
    """Change fields of one step (its note and warnings, say) without touching its timings."""
    return await _update_step(db, trip_id, key, changes)


async def start_booking_step(db: Any, trip_id: str) -> bool:
    """The traveller pressed Book: the booking step is shown as running again, from scratch."""
    return await _update_step(
        db,
        trip_id,
        "booking",
        {
            "status": "running",
            "attempts": 1,
            "started_at": _now(),
            "finished_at": None,
            "duration_ms": None,
            "note": None,
            "warnings": [],
            "error": None,
        },
    )


# --- reading: the planning block the views consume ---------------------------------------------------


_STEP_FIELDS = ("key", "label", "status", "attempts", "started_at", "finished_at", "duration_ms", "note", "warnings")


def step_view(step: dict) -> dict:
    """A step in the shape the views read (`trips.planning.steps[]` had exactly these fields)."""
    shaped = {name: step.get(name) for name in _STEP_FIELDS}
    shaped["warnings"] = list(step.get("warnings") or [])
    shaped["attempts"] = step.get("attempts") or 0
    return shaped


def planning_block(run: dict | None, steps: list[dict] | None = None, *, fallback_state: str | None = None) -> dict:
    """`{state, started_at, finished_at, duration_ms, steps}` from a run and its steps.

    Without a run (a trip whose run is missing) the block carries only the trip's own copy of
    the state, so the read side degrades instead of failing.
    """
    block: dict[str, Any] = {
        "state": (run or {}).get("state") or fallback_state,
        "started_at": (run or {}).get("started_at"),
        "finished_at": (run or {}).get("finished_at"),
        "duration_ms": (run or {}).get("duration_ms"),
    }
    if steps is not None:
        ordered = sorted(steps, key=lambda step: step.get("order") or 0)
        block["steps"] = [step_view(step) for step in ordered]
    return block


async def attach_planning(db: Any, trips: list[dict], *, steps: bool = True) -> list[dict]:
    """Give each trip a `planning` block, read from the planner database, in place.

    Two queries for any number of trips (the runs, then their steps). `steps=False` is for
    list pages, which need the run's state and timings but not the steps. A trip with no
    `latest_run_id` gets a block with only its own `planning_state`.
    """
    wanted = {str(t["latest_run_id"]): t for t in trips if t.get("latest_run_id")}
    runs: dict[str, dict] = {}
    by_run: dict[str, list[dict]] = {}
    if wanted:
        oids = [oid for oid in (_oid(run_id) for run_id in wanted) if oid is not None]
        runs = {str(r["_id"]): r for r in await db.runs.find({"_id": {"$in": oids}}).to_list(len(oids))}
        if steps:
            cursor = db.run_steps.find({"run_id": {"$in": list(wanted)}})
            for step in await cursor.to_list(len(wanted) * len(STEP_KEYS) + 8):
                by_run.setdefault(step["run_id"], []).append(step)
    for trip in trips:
        run_id = str(trip.get("latest_run_id") or "")
        trip["planning"] = planning_block(
            runs.get(run_id),
            by_run.get(run_id, []) if steps and run_id in runs else None,
            fallback_state=trip.get("planning_state"),
        )
    return trips


__all__ = [
    "STEP_LABELS",
    "attach_planning",
    "begin",
    "create_run",
    "delete_run",
    "empty_summary",
    "finish",
    "latest_run",
    "new_step_doc",
    "planning_block",
    "refresh_summary",
    "set_state",
    "set_step_fields",
    "start_booking_step",
    "step_finished",
    "step_retrying",
    "step_started",
    "sweep_interrupted",
]
