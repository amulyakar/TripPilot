"""The planner records written by the real repositories and the real pipeline.

`runs` and `run_steps` in the planner database are where how a plan was made is stored; the
trip only points at them. These tests drive the trips repository (which keeps the two sides in
step: planner first, then trip) and the whole faked pipeline, and read the planner database
directly.
"""

from __future__ import annotations

from bson import ObjectId

from agentflow.db.repositories import trips as trips_repo


async def steps_of(db, trip_id) -> dict[str, dict]:
    """`{key: run_steps document}` of the trip's latest run, read straight from the planner database."""
    run = await db.runs.find_one({"trip_id": trip_id}, sort=[("number", -1)])
    return {s["key"]: s async for s in db.run_steps.find({"run_id": str(run["_id"])})}


async def test_a_failed_step_is_recorded_with_its_note_and_the_run_says_so(stack):
    trip_id = await stack.new_trip()
    await trips_repo.begin_planning(stack.db, trip_id)
    await trips_repo.step_started(stack.db, trip_id, "flights")
    await trips_repo.step_finished(
        stack.db, trip_id, "flights", status="failed", note="No flights found", warnings=["Search failed"], attempts=2, duration_ms=900
    )
    step = (await steps_of(stack.db, trip_id))["flights"]
    assert (step["status"], step["note"], step["warnings"], step["attempts"], step["duration_ms"]) == (
        "failed", "No flights found", ["Search failed"], 2, 900,
    )
    run = await stack.db.runs.find_one({"trip_id": trip_id})
    assert run["steps_summary"]["failed"] == 1 and run["steps_summary"]["pending"] == 7

    await trips_repo.finalise(stack.db, trip_id, state="completed_with_errors", warnings=["Flights failed"])
    run = await stack.db.runs.find_one({"trip_id": trip_id})
    assert run["state"] == "completed_with_errors" and run["warning_count"] == 1
    assert run["steps_summary"] == {
        "total": 8, "pending": 0, "running": 0, "retrying": 0, "done": 0, "failed": 1, "skipped": 7,
    }
    assert (await stack.db.trips.find_one({"_id": ObjectId(trip_id)}))["planning_state"] == "completed_with_errors"


async def test_a_retried_step_keeps_its_first_start_and_counts_attempts(stack):
    trip_id = await stack.new_trip()
    await trips_repo.begin_planning(stack.db, trip_id)
    await trips_repo.step_started(stack.db, trip_id, "hotels", attempt=1)
    first = (await steps_of(stack.db, trip_id))["hotels"]["started_at"]
    await trips_repo.step_retrying(stack.db, trip_id, "hotels", attempt=1, error="timed out")
    retrying = (await steps_of(stack.db, trip_id))["hotels"]
    assert retrying["status"] == "retrying" and "timed out" in retrying["note"]
    assert (await stack.db.runs.find_one({"trip_id": trip_id}))["steps_summary"]["retrying"] == 1
    await trips_repo.step_started(stack.db, trip_id, "hotels", attempt=2)
    await trips_repo.step_finished(stack.db, trip_id, "hotels", status="done", note="Found 4 hotels", attempts=2)
    final = (await steps_of(stack.db, trip_id))["hotels"]
    assert final["status"] == "done" and final["attempts"] == 2 and final["started_at"] == first


# --- the startup sweep ---------------------------------------------------------------------------------------


async def test_a_run_that_was_cut_off_is_swept_at_startup_in_both_databases(stack):
    cut_off = await stack.new_trip()
    await trips_repo.begin_planning(stack.db, cut_off)
    await trips_repo.step_started(stack.db, cut_off, "understand")
    await trips_repo.step_finished(stack.db, cut_off, "understand", status="done", note="ok")
    await trips_repo.step_started(stack.db, cut_off, "flights")
    await trips_repo.step_started(stack.db, cut_off, "hotels")
    await trips_repo.step_retrying(stack.db, cut_off, "hotels", attempt=1, error="timeout")
    finished_trip, _outcome = await stack.run()

    assert await trips_repo.mark_interrupted_on_startup(stack.db) == 1

    run = await stack.db.runs.find_one({"trip_id": cut_off})
    assert run["state"] == "interrupted" and run["finished_at"] is not None
    statuses = {k: s["status"] for k, s in (await steps_of(stack.db, cut_off)).items()}
    assert statuses["understand"] == "done"
    assert statuses["flights"] == "failed" and statuses["hotels"] == "failed"
    assert {statuses[k] for k in ("places", "itinerary", "booking", "verification", "answer")} == {"skipped"}
    assert run["steps_summary"]["running"] == 0 and run["steps_summary"]["retrying"] == 0
    trip = await stack.db.trips.find_one({"_id": ObjectId(cut_off)})
    assert trip["planning_state"] == "interrupted" and trip["status"] == "interrupted"
    # a finished trip is left alone, and a second sweep finds nothing
    assert (await stack.db.trips.find_one({"_id": ObjectId(finished_trip)}))["planning_state"].startswith("completed")
    assert await trips_repo.mark_interrupted_on_startup(stack.db) == 0


async def test_the_sweep_finishes_a_trip_whose_run_already_ended(stack):
    """A crash between the two writes (planner first, then trip) leaves the trip behind its run."""
    trip_id = await stack.new_trip()
    await trips_repo.begin_planning(stack.db, trip_id)
    await stack.db.runs.update_one({"trip_id": trip_id}, {"$set": {"state": "failed"}})  # the run ended; the trip did not hear
    assert (await stack.db.trips.find_one({"_id": ObjectId(trip_id)}))["planning_state"] == "running"
    assert await trips_repo.mark_interrupted_on_startup(stack.db) == 1
    trip = await stack.db.trips.find_one({"_id": ObjectId(trip_id)})
    assert trip["planning_state"] == "failed" and trip["status"] == "failed"



async def test_the_claim_shows_the_booking_step_running_in_run_steps(stack):
    trip_id, _ = await stack.run()
    await stack.db.trips.update_one(
        {"_id": ObjectId(trip_id)}, {"$set": {"booking": {"status": "pending", "sandbox": True, "notes": []}}}
    )
    assert await trips_repo.claim_booking(stack.db, trip_id, stack.user_id) is True
    step = (await steps_of(stack.db, trip_id))["booking"]
    assert step["status"] == "running" and step["finished_at"] is None and step["note"] is None
    assert (await stack.db.runs.find_one({"trip_id": trip_id}))["steps_summary"]["running"] == 1
    assert await trips_repo.claim_booking(stack.db, trip_id, stack.user_id) is False  # the guard is on the trip


