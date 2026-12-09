"""The DAG executor, with fake agents, against a real MongoDB.

The plan is always the real trip plan (`build_trip_plan`): the same eight tasks the product runs.
The runners are fakes with controllable timing and failure, so these tests are about scheduling,
timeouts, retries, partial failure, cancellation, the events and what is recorded on the trip,
not about what the agents compute (their own tests do that).
"""

import asyncio

import pytest
from bson import ObjectId

from agentflow.agents.base import AgentResult, Claim
from agentflow.db.repositories import trips as trips_repo
from agentflow.llm.router import ModelRouter
from agentflow.orchestrator.events import EventBus
from agentflow.orchestrator.executor import WorkflowExecutor
from agentflow.travel.plan import build_trip_plan
from tests.conftest import insert_user
from tests.unit.travel.conftest import request_text

TEXT = request_text()

AGENTS = {
    1: "intake_agent",
    2: "flight_agent",
    3: "hotel_agent",
    4: "places_agent",
    5: "itinerary_agent",
    6: "booking_agent",
    7: "verification_agent",
    8: "response_agent",
}


class Tally:
    def __init__(self):
        self.active = 0
        self.max_active = 0
        self.calls: list[int] = []


def runner(tally: Tally, *, sleep: float = 0.0, fail_times: int = 0, result: AgentResult | None = None):
    """A fake agent with controllable timing and failure."""
    state = {"failures": 0}

    async def run(ctx):
        tally.active += 1
        tally.max_active = max(tally.max_active, tally.active)
        tally.calls.append(ctx.task.task_id)
        try:
            if sleep:
                await asyncio.sleep(sleep)
            if state["failures"] < fail_times:
                state["failures"] += 1
                raise RuntimeError("transient failure")
            if result is not None:
                return result
            return AgentResult(status="success", summary=f"task {ctx.task.task_id} done")
        finally:
            tally.active -= 1

    return run


def all_runners(tally: Tally, overrides: dict | None = None) -> dict:
    """Every agent succeeds unless a task id is overridden: `{2: runner(...)}`."""
    runners = {agent: runner(tally) for agent in AGENTS.values()}
    for task_id, custom in (overrides or {}).items():
        runners[AGENTS[task_id]] = custom
    return runners


def plan_with(**changes):
    """The trip plan, with per-task changes: `plan_with(**{"2": dict(max_retries=0)})`."""
    plan = build_trip_plan(TEXT)
    for task in plan.tasks:
        for name, value in changes.get(str(task.task_id), {}).items():
            setattr(task, name, value)
    return plan


@pytest.fixture
async def user_id(pipeline_db):
    return await insert_user(pipeline_db)


@pytest.fixture
async def make(pipeline_db, fake_groq, user_id):
    """`await make(runners)` -> `(executor, trip_id)`: an executor on a fresh bus and a queued trip."""

    async def build(runners: dict):
        executor = WorkflowExecutor(
            db=pipeline_db, router=ModelRouter(transport=fake_groq), bus=EventBus(), runners=runners
        )
        trip_id = await trips_repo.create_trip(pipeline_db, user_id, TEXT)
        return executor, trip_id

    return build


async def trip(db, trip_id) -> dict:
    from agentflow.db.repositories import trips as trips_repo

    return await trips_repo.get(db, trip_id)  # with its `planning` block, read from the planner database


def steps(doc) -> dict:
    return {s["key"]: s for s in doc["planning"]["steps"]}


# --- parallelism and ordering -----------------------------------------------

async def test_flights_hotels_and_places_run_in_parallel(make, user_id):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {i: runner(tally, sleep=0.05) for i in (2, 3, 4)}))
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert outcome.status == "completed"
    assert tally.max_active == 3


async def test_parallelism_is_bounded_by_the_semaphore(make, user_id):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {i: runner(tally, sleep=0.05) for i in (2, 3, 4)}))
    executor.max_parallel = 2
    await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert tally.max_active <= 2


async def test_tasks_run_in_dependency_order(make, user_id):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally))
    await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    order = {task_id: tally.calls.index(task_id) for task_id in range(1, 9)}
    assert order[1] < min(order[2], order[3], order[4])
    assert max(order[2], order[3], order[4]) < order[5] < order[6] < order[7] < order[8]


# --- timeouts and retries ----------------------------------------------------

async def test_task_timeout_is_enforced(make, user_id, pipeline_db):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {2: runner(tally, sleep=5)}))
    outcome = await executor.run(trip_id, plan_with(**{"2": dict(timeout_seconds=1, max_retries=0)}), TEXT, user_id)
    assert outcome.task_results[2].status == "failed"
    assert any("timed out" in w.lower() for w in outcome.task_results[2].warnings)
    flights = steps(await trip(pipeline_db, trip_id))["flights"]
    assert flights["status"] == "failed" and "timed out" in flights["note"]


async def test_retry_then_success(make, user_id, pipeline_db):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {2: runner(tally, fail_times=1)}))
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert outcome.task_results[2].status == "success"
    assert tally.calls.count(2) == 2
    flights = steps(await trip(pipeline_db, trip_id))["flights"]
    assert flights["status"] == "done" and flights["attempts"] == 2


async def test_retries_are_bounded(make, user_id, pipeline_db):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {2: runner(tally, fail_times=99)}))
    await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert tally.calls.count(2) == 2  # one try and one retry
    flights = steps(await trip(pipeline_db, trip_id))["flights"]
    assert flights["status"] == "failed" and flights["attempts"] == 2


async def test_booking_is_never_retried(make, user_id):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {6: runner(tally, fail_times=99)}))
    await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert tally.calls.count(6) == 1  # a timeout must never lead to a second booking


# --- partial failure ---------------------------------------------------------

async def test_an_optional_failure_does_not_kill_the_run(make, user_id, pipeline_db):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {3: runner(tally, fail_times=99)}))
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert outcome.status == "completed_with_errors"
    assert outcome.final_answer
    assert set(outcome.task_results) == set(range(1, 9))
    doc = await trip(pipeline_db, trip_id)
    assert doc["planning"]["state"] == "completed_with_errors" and doc["status"] == "planned"
    assert steps(doc)["hotels"]["status"] == "failed" and steps(doc)["answer"]["status"] == "done"


async def test_the_response_agent_is_told_what_failed(make, user_id):
    tally = Tally()
    seen = {}

    async def response_runner(ctx):
        seen["deps"] = dict(ctx.dependency_results)
        return AgentResult(status="success", summary="final")

    executor, trip_id = await make(all_runners(tally, {3: runner(tally, fail_times=99), 8: response_runner}))
    await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert seen["deps"][3].status == "failed"
    assert seen["deps"][2].status == "success"


async def test_a_critical_failure_fails_the_run_and_skips_what_never_ran(make, user_id, pipeline_db):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {1: runner(tally, fail_times=99)}))
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert outcome.status == "failed"
    assert set(outcome.task_results) == {1}
    assert tally.calls == [1, 1]
    doc = await trip(pipeline_db, trip_id)
    assert doc["planning"]["state"] == "failed" and doc["status"] == "failed"
    states = {k: v["status"] for k, v in steps(doc).items()}
    assert states["understand"] == "failed"
    assert {v for k, v in states.items() if k != "understand"} == {"skipped"}
    assert "The trip could not be planned: Request did not complete." in doc["warnings"]


async def test_unverified_claims_yield_completed_with_warnings(make, user_id, pipeline_db):
    tally = Tally()
    flagged = AgentResult(
        status="success", summary="final answer", claims=[Claim(text="unsupported thing", verified=False)]
    )
    executor, trip_id = await make(all_runners(tally, {8: runner(tally, result=flagged)}))
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert outcome.status == "completed_with_warnings"
    assert (await trip(pipeline_db, trip_id))["planning"]["state"] == "completed_with_warnings"


async def test_a_clean_run_is_simply_completed(make, user_id):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally))
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert outcome.status == "completed"
    assert outcome.final_answer == "task 8 done"


async def test_a_crashing_task_does_not_abandon_its_siblings(make, user_id):
    tally = Tally()

    async def explode(_ctx):
        raise RuntimeError("unexpected")

    executor, trip_id = await make(all_runners(tally, {2: explode, 3: runner(tally, sleep=0.05)}))
    outcome = await executor.run(trip_id, plan_with(**{"2": dict(max_retries=0)}), TEXT, user_id)
    assert 3 in tally.calls  # the sibling still ran
    assert outcome.task_results[2].status == "failed"
    assert outcome.status == "completed_with_errors"
    assert [e.type for e in executor.bus.history(trip_id)][-1] == "workflow_finished"


async def test_an_unknown_agent_fails_that_task_only(make, user_id):
    tally = Tally()
    runners = all_runners(tally)
    del runners["hotel_agent"]
    executor, trip_id = await make(runners)
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert outcome.task_results[3].status == "failed"
    assert outcome.task_results[3].warnings == ["This step is not available."]
    assert outcome.status == "completed_with_errors"


# --- cancellation ------------------------------------------------------------

async def test_cancel_before_execution_is_honoured(make, user_id, pipeline_db):
    # Cancel arrives while the plan is still being made: the ordinary case, since that is
    # when the page says "planning". `run` used to clear the flag on entry and complete anyway.
    tally = Tally()
    executor, trip_id = await make(all_runners(tally))
    await executor.cancel(trip_id)
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert outcome.status == "cancelled"
    assert tally.calls == []
    doc = await trip(pipeline_db, trip_id)
    assert doc["planning"]["state"] == "cancelled" and doc["status"] == "cancelled"
    assert {s["status"] for s in doc["planning"]["steps"]} == {"skipped"}
    assert [e.type for e in executor.bus.history(trip_id)] == ["workflow_finished"]


async def test_cancel_stops_the_run(make, user_id, pipeline_db):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {i: runner(tally, sleep=0.3) for i in (2, 3, 4)}))
    running = asyncio.create_task(executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id))
    await asyncio.sleep(0.1)
    await executor.cancel(trip_id)
    outcome = await running
    assert outcome.status == "cancelled"
    assert 5 not in tally.calls and 6 not in tally.calls
    doc = await trip(pipeline_db, trip_id)
    assert doc["status"] == "cancelled"
    assert steps(doc)["booking"]["status"] == "skipped"


async def test_cancelling_denies_a_pending_approval(make, user_id):
    class Approvals:
        cancelled: list[str] = []

        def cancel_all(self, workflow_id):
            self.cancelled.append(workflow_id)

    executor, trip_id = await make(all_runners(Tally()))
    executor.approvals = Approvals()
    await executor.cancel(trip_id)
    assert Approvals.cancelled == [trip_id]


async def test_finish_without_running_ends_the_stream_and_the_trip(make, user_id, pipeline_db):
    # A planning failure must end the stream, not just write a status: the SSE route
    # otherwise emits keep-alives forever and the UI shows a live run that already died.
    executor, trip_id = await make({})
    queue, unsubscribe = executor.bus.subscribe_queue(trip_id)
    await executor.finish_without_running(trip_id, "failed", "Planning failed: boom")

    doc = await trip(pipeline_db, trip_id)
    assert doc["planning"]["state"] == "failed" and doc["status"] == "failed"
    assert doc["warnings"] == ["Planning failed: boom"]
    assert {s["status"] for s in doc["planning"]["steps"]} == {"skipped"}
    events = executor.bus.history(trip_id)
    assert [e.type for e in events] == ["workflow_finished"]
    assert events[-1].payload == {"status": "failed", "warnings": ["Planning failed: boom"], "totals": {}}
    assert queue.get_nowait().type == "workflow_finished"
    assert executor.bus.is_sentinel(queue.get_nowait())  # the stream was closed
    unsubscribe()


# --- the events: same types and payloads as ever, in memory only -----------------

async def test_events_keep_the_legacy_types_in_order(make, user_id):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally))
    queue, unsubscribe = executor.bus.subscribe_queue(trip_id)
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)

    live = []
    while True:
        item = await asyncio.wait_for(queue.get(), timeout=2)
        if executor.bus.is_sentinel(item):
            break
        live.append(item)
    unsubscribe()

    types = [e.type for e in live]
    assert types[:2] == ["workflow_started", "plan_ready"] and types[-1] == "workflow_finished"
    assert types.count("task_started") == 8 and types.count("task_completed") == 8
    assert set(types) <= {"workflow_started", "plan_ready", "task_started", "task_completed",
                          "task_failed", "task_retrying", "workflow_finished"}
    assert "llm_call" not in types
    assert live[-1].payload["status"] == outcome.status
    # Live order is sequence order, even though tasks 2 to 4 run in parallel: the stream
    # route drops any live event whose seq is not above the last one it sent.
    assert [e.seq for e in live] == list(range(1, len(live) + 1))


async def test_event_payloads_keep_their_legacy_shape(make, user_id):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {3: runner(tally, fail_times=99), 2: runner(tally, fail_times=1)}))
    await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    events = executor.bus.history(trip_id)
    by_type: dict[str, list] = {}
    for event in events:
        by_type.setdefault(event.type, []).append(event.payload)

    assert by_type["workflow_started"] == [{"request": TEXT}]
    plan = by_type["plan_ready"][0]["plan"]
    assert [t["assigned_agent"] for t in plan["tasks"]] == list(AGENTS.values())
    assert set(plan) == {"goal", "tasks"} and "calculation_expression" in plan["tasks"][0]
    assert set(by_type["task_started"][0]) == {"task_id", "agent", "attempt", "description"}
    assert set(by_type["task_completed"][0]) == {"task_id", "agent", "summary", "warnings"}
    assert set(by_type["task_retrying"][0]) == {"task_id", "attempt", "error"}
    failed = by_type["task_failed"][0]
    assert set(failed) == {"task_id", "agent", "criticality", "warnings"}
    assert failed["criticality"] == "optional" and failed["task_id"] == 3
    finished = by_type["workflow_finished"][0]
    assert set(finished) == {"status", "totals", "warnings"}
    assert finished["status"] == "completed_with_errors" and finished["totals"] == {}


async def test_the_history_buffer_replays_a_run_for_a_late_browser(make, user_id):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally))
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    history = executor.bus.history(trip_id)
    assert history[0].type == "workflow_started" and history[-1].type == "workflow_finished"
    assert history[-1].payload["status"] == outcome.status
    assert [e.seq for e in history] == list(range(1, len(history) + 1))
    assert executor.bus.subscriber_count(trip_id) == 0  # nobody was watching; it is all still there


async def test_events_are_not_written_to_the_database(make, user_id, pipeline_db):
    executor, trip_id = await make(all_runners(Tally()))
    await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    names = set(await pipeline_db.list_collection_names())
    assert names == set(pipeline_db.collection_names())  # exactly the declared collections, nothing stray
    for gone in ("agent_events", "workflows", "workflow_tasks", "llm_calls", "research_raw", "tool_invocations"):
        assert gone not in names


async def test_no_token_totals_anywhere(make, user_id):
    executor, trip_id = await make(all_runners(Tally()))
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert not hasattr(outcome, "totals")
    assert not hasattr(executor, "_emit_totals")
    assert all(e.type != "llm_call" for e in executor.bus.history(trip_id))


async def test_the_run_leaves_no_bookkeeping_behind(make, user_id):
    executor, trip_id = await make(all_runners(Tally()))
    await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert executor._seq == {} and executor._emit_locks == {} and executor._cancelled == set()


# --- what is recorded on the trip -------------------------------------------------

async def test_the_trip_record_is_finalised(make, user_id, pipeline_db):
    tally = Tally()
    executor, trip_id = await make(all_runners(tally, {3: runner(tally, result=AgentResult(status="success", summary="three", warnings=["a caveat"]))}))
    outcome = await executor.run(trip_id, plan_with(), TEXT, user_id)
    doc = await trip(pipeline_db, trip_id)
    assert doc["planning"]["state"] == "completed" == outcome.status
    assert doc["status"] == "planned"  # nothing was booked: no booking payload came back
    assert doc["planning"]["started_at"] is not None and doc["planning"]["finished_at"] is not None
    assert doc["planning"]["duration_ms"] >= 0
    assert doc["warnings"] == ["Hotels: a caveat"]
    assert [s["key"] for s in doc["planning"]["steps"]] == list(trips_repo.STEP_KEYS)
    assert all(s["status"] == "done" and s["attempts"] == 1 for s in doc["planning"]["steps"])
    assert steps(doc)["hotels"]["note"] == "three" and steps(doc)["hotels"]["warnings"] == ["a caveat"]
    assert all(s["duration_ms"] is not None and s["finished_at"] for s in doc["planning"]["steps"])


async def test_step_labels_are_the_plans_task_descriptions(make, user_id, pipeline_db):
    executor, trip_id = await make(all_runners(Tally()))
    plan = build_trip_plan(TEXT)
    await executor.run(trip_id, plan, TEXT, user_id)
    doc = await trip(pipeline_db, trip_id)
    assert [s["label"] for s in doc["planning"]["steps"]] == [t.description for t in plan.tasks]
    assert doc["title"] == "Delhi → Goa"


async def test_a_running_trip_shows_its_progress(make, user_id, pipeline_db):
    tally = Tally()
    gate = asyncio.Event()

    async def slow_itinerary(ctx):
        await gate.wait()
        return AgentResult(status="success", summary="plan")

    executor, trip_id = await make(all_runners(tally, {5: slow_itinerary}))
    running = asyncio.create_task(executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id))
    for _ in range(200):
        doc = await trip(pipeline_db, trip_id)
        if steps(doc)["itinerary"]["status"] == "running":
            break
        await asyncio.sleep(0.02)
    doc = await trip(pipeline_db, trip_id)
    assert doc["planning"]["state"] == "running" and doc["status"] == "planning"
    assert [steps(doc)[k]["status"] for k in ("understand", "flights", "hotels", "places")] == ["done"] * 4
    assert steps(doc)["itinerary"]["status"] == "running"
    assert steps(doc)["booking"]["status"] == "pending"
    gate.set()
    await running


async def test_a_run_that_was_cut_off_is_swept_to_interrupted(make, user_id, pipeline_db):
    tally = Tally()
    gate = asyncio.Event()

    async def never_finishes(ctx):
        await gate.wait()
        return AgentResult(status="success", summary="late")

    executor, trip_id = await make(all_runners(tally, {5: never_finishes}))
    running = asyncio.create_task(executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id))
    for _ in range(200):
        if steps(await trip(pipeline_db, trip_id))["itinerary"]["status"] == "running":
            break
        await asyncio.sleep(0.02)
    # The process "restarts": a fresh start sweeps whatever was still queued or running.
    assert await trips_repo.mark_interrupted_on_startup(pipeline_db) == 1
    doc = await trip(pipeline_db, trip_id)
    assert doc["planning"]["state"] == "interrupted" and doc["status"] == "interrupted"
    assert steps(doc)["itinerary"]["status"] == "failed" and steps(doc)["understand"]["status"] == "done"
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running


async def test_a_recorder_failure_never_fails_the_run(make, user_id, monkeypatch):
    async def boom(*_args, **_kwargs):
        raise RuntimeError("the database hiccuped")

    monkeypatch.setattr(trips_repo, "step_finished", boom)
    executor, trip_id = await make(all_runners(Tally()))
    outcome = await executor.run(trip_id, build_trip_plan(TEXT), TEXT, user_id)
    assert outcome.status == "completed"
    assert executor.recorder.errors and "step_finished" in executor.recorder.errors[0]


async def test_a_run_for_a_trip_that_does_not_exist_still_runs(pipeline_db, fake_groq, user_id):
    # Nothing to write to is not a reason to refuse to run.
    executor = WorkflowExecutor(
        db=pipeline_db, router=ModelRouter(transport=fake_groq), bus=EventBus(), runners=all_runners(Tally())
    )
    outcome = await executor.run("not-an-object-id", build_trip_plan(TEXT), TEXT, user_id)
    assert outcome.status == "completed"
    assert executor.recorder.errors == []


async def test_the_default_runners_are_the_eight_trip_agents():
    from agentflow.orchestrator.executor import default_runners

    assert set(default_runners()) == set(AGENTS.values())
