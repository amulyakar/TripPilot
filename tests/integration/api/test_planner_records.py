"""How a plan was made lives in the planner database: `runs` and `run_steps`.

The pipeline runs for real on faked providers, over HTTP; these tests then read what was stored
in the planner database and check the trip document only points at it. The HTTP shapes
(docs/TRAVEL_CONTRACT.md) are covered by the other API tests; here the point is where the
numbers come from.
"""

from __future__ import annotations

from bson import ObjectId

from agentflow.db.schema.run_steps import STEP_KEYS
from tests.conftest import auth, wait_for_workflow
from tests.integration.api.test_review_flow import (  # the same setup the review tests use
    executor,  # noqa: F401  (fixture)
    option,
    plan,
    read,
    review,  # noqa: F401  (fixture)
    wait_for_booking,
)
from tests.unit.travel.conftest import request_text


async def steps_of(db, trip_id) -> dict[str, dict]:
    """`{key: run_steps document}` of the trip's latest run, read straight from the planner database."""
    run = await db.runs.find_one({"trip_id": trip_id}, sort=[("number", -1)])
    return {s["key"]: s async for s in db.run_steps.find({"run_id": str(run["_id"])})}


# --- a completed run ----------------------------------------------------------------------------------


async def test_a_completed_run_is_one_run_of_eight_steps_in_the_planner_database(client, db, user_token, executor, review):
    workflow_id = await plan(client, db, user_token)

    trip = await db.trips.find_one({"_id": ObjectId(workflow_id)})
    assert "planning" not in trip, "the trip does not carry how it was planned"
    assert trip["planning_state"] == "completed"
    runs = await db.runs.find({"trip_id": workflow_id}).to_list(10)
    assert len(runs) == 1 and str(runs[0]["_id"]) == trip["latest_run_id"]
    run = runs[0]
    assert run["number"] == 1 and run["state"] == "completed"
    assert run["request"] == request_text()
    assert run["user_id"] == trip["user_id"]
    assert run["started_at"] is not None and run["finished_at"] >= run["started_at"]
    assert run["duration_ms"] is not None and run["duration_ms"] >= 0
    assert run["steps_summary"] == {
        "total": 8, "pending": 0, "running": 0, "retrying": 0, "done": 8, "failed": 0, "skipped": 0,
    }

    steps = await steps_of(db, workflow_id)
    assert list(steps) != [] and set(steps) == set(STEP_KEYS)
    assert [s["order"] for s in sorted(steps.values(), key=lambda s: s["order"])] == list(range(1, 9))
    for key, step in steps.items():
        assert step["status"] == "done" and step["attempts"] >= 1, key
        assert step["run_id"] == str(run["_id"]) and step["trip_id"] == workflow_id
        assert step["started_at"] is not None and step["finished_at"] is not None
        assert step["label"] and isinstance(step["warnings"], list)
    assert "DEL" in steps["flights"]["label"] or "Delhi" in steps["flights"]["label"]  # built from the request


async def test_the_api_reads_the_same_steps_back_from_the_planner_database(client, db, user_token, executor, review):
    workflow_id = await plan(client, db, user_token)
    body = await read(client, user_token, workflow_id)
    # one task per step that ran, each with the stored timings
    assert len(body["tasks"]) == 8
    assert {t["status"] for t in body["tasks"]} == {"success"}
    # change a stored step and the API follows: the planner database is the source of truth
    await db.run_steps.update_one(
        {"trip_id": workflow_id, "key": "flights"}, {"$set": {"status": "failed", "note": "from the planner database"}}
    )
    changed = await read(client, user_token, workflow_id)
    flights = next(t for t in changed["tasks"] if t["task_id"] == 2)
    assert flights["status"] == "failed"


async def test_a_trip_list_row_reads_the_run_without_the_steps(client, db, user_token, executor, review):
    workflow_id = await plan(client, db, user_token)
    listing = (await client.get("/api/workflows", headers=auth(user_token))).json()
    row = next(item for item in listing["items"] if item["workflow_id"] == workflow_id)
    assert row["status"] == "completed"
    run = await db.runs.find_one({"trip_id": workflow_id})
    assert row["finished_at"].startswith(run["finished_at"].strftime("%Y-%m-%dT%H:%M:%S"))


# --- /book and /select -------------------------------------------------------------------------------------------


async def test_book_flips_the_booking_step_through_run_steps(client, db, user_token, executor, review):
    workflow_id = await plan(client, db, user_token)
    before = await steps_of(db, workflow_id)
    assert before["booking"]["status"] == "done"  # review mode: planned, nothing booked yet
    assert before["booking"]["note"].startswith("Not booked yet.")
    run_before = await db.runs.find_one({"trip_id": workflow_id})

    started = await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
    assert started.status_code == 202
    body = await wait_for_booking(client, user_token, workflow_id)
    assert body["workflow"]["booking_status"] == "booked"

    after = await steps_of(db, workflow_id)
    assert after["booking"]["status"] == "done"
    assert not after["booking"]["note"].startswith("Not booked yet.")
    assert after["booking"]["finished_at"] is not None
    # the other seven steps keep what they had, and it is still one run
    for key in STEP_KEYS:
        if key not in ("booking", "verification", "answer"):  # these two are re-checked after a booking
            assert after[key]["status"] == before[key]["status"] and after[key]["note"] == before[key]["note"], key
    assert await db.runs.count_documents({"trip_id": workflow_id}) == 1
    run_after = await db.runs.find_one({"trip_id": workflow_id})
    assert run_after["_id"] == run_before["_id"] and run_after["steps_summary"]["done"] == 8
    trip = await db.trips.find_one({"_id": ObjectId(workflow_id)})
    assert trip["booking"]["status"] == "booked" and trip["status"] == "booked"
    assert trip["planning_state"].startswith("completed")


async def test_select_changes_the_plan_and_leaves_the_steps_alone(client, db, user_token, executor, review):
    workflow_id = await plan(client, db, user_token)
    before = await steps_of(db, workflow_id)
    runs_before = await db.runs.find({"trip_id": workflow_id}).to_list(10)
    started_at = {k: s["started_at"] for k, s in before.items()}

    body = await read(client, user_token, workflow_id)
    cheaper = option(body, "hotels", name="Baga Beach Rooms")
    response = await client.post(
        f"/api/workflows/{workflow_id}/select", json={"hotel_id": cheaper["id"]}, headers=auth(user_token)
    )
    assert response.status_code == 200, response.text

    after = await steps_of(db, workflow_id)
    assert set(after) == set(before)
    for key in STEP_KEYS:  # same statuses, same attempts, same timings: nothing re-ran
        assert after[key]["status"] == before[key]["status"] == "done", key
        assert after[key]["attempts"] == before[key]["attempts"]
        assert after[key]["started_at"] == started_at[key] and after[key]["duration_ms"] == before[key]["duration_ms"]
    runs_after = await db.runs.find({"trip_id": workflow_id}).to_list(10)
    assert [r["_id"] for r in runs_after] == [r["_id"] for r in runs_before]  # no second run
    assert runs_after[0]["duration_ms"] == runs_before[0]["duration_ms"]
    assert (await db.trips.find_one({"_id": ObjectId(workflow_id)}))["latest_run_id"] == str(runs_before[0]["_id"])


# --- a rerun is a new trip with its own run --------------------------------------------------------------------------


async def test_a_rerun_is_a_new_trip_with_its_own_run(client, db, user_token, executor, review):
    first = await plan(client, db, user_token)
    again = await client.post(f"/api/workflows/{first}/rerun", headers=auth(user_token))
    assert again.status_code == 201, again.text
    second = again.json()["workflow_id"]
    await wait_for_workflow(db, second, timeout=60)
    assert first != second
    for trip_id in (first, second):
        assert await db.runs.count_documents({"trip_id": trip_id}) == 1
        assert await db.run_steps.count_documents({"trip_id": trip_id}) == 8
