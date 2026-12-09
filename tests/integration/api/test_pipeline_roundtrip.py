"""The read layer against what the real pipeline writes.

The strongest check the views can have: run the real eight-step pipeline (real
executor, real agents, faked providers), then compare what the API rebuilds from the
stored `trips`, `itineraries` and `bookings` with what the agents themselves produced
in memory. Those in-memory results are exactly what the old engine persisted per task,
so equality here means the frontend gets the same payloads it was built against.
"""

import json

from bson import ObjectId

from agentflow.agents.base import to_storable
from agentflow.api import views
from agentflow.api.queries import trips as trip_queries
from agentflow.db.repositories import trips as trips_repo
from agentflow.travel.plan import build_trip_plan
from tests.fakes.stack import make_fake_stack
from tests.unit.travel.conftest import request_text

DATA_TASKS = {1: "trip", 2: "flights", 3: "hotels", 4: "places", 5: "itinerary", 6: "booking"}


async def run_trip(stack, user_id: str, text: str | None = None, *, executor=None):
    text = text or request_text()
    executor = executor or make_fake_stack(stack.db)[1]
    trip_id = await trips_repo.create_trip(stack.db, user_id, text)
    outcome = await executor.run(trip_id, build_trip_plan(text), text, user_id)
    return trip_id, outcome, executor


async def detail(stack, trip_id: str, headers: dict) -> dict:
    response = await stack.http.get(f"/api/workflows/{trip_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def same(a, b) -> bool:
    return json.loads(json.dumps(a, default=str)) == json.loads(json.dumps(b, default=str))


async def test_the_payloads_equal_what_the_agents_produced(stack, alice):
    trip_id, outcome, _ = await run_trip(stack, alice.user_id)
    body = await detail(stack, trip_id, alice.headers)
    by_id = {t["task_id"]: t for t in body["tasks"]}
    assert sorted(by_id) == list(range(1, 9))

    for task_id, kind in DATA_TASKS.items():
        produced = to_storable(outcome.task_results[task_id].data)
        assert produced["kind"] == kind
        assert same(by_id[task_id]["result"]["data"], produced), f"task {task_id} ({kind}) differs"


async def test_the_verification_report_and_the_answer_survive(stack, alice):
    trip_id, outcome, _ = await run_trip(stack, alice.user_id)
    body = await detail(stack, trip_id, alice.headers)
    by_id = {t["task_id"]: t for t in body["tasks"]}

    produced = to_storable(outcome.task_results[7].data)
    data = by_id[7]["result"]["data"]
    assert data["checks"] == produced["checks"]
    assert data["issues"] == produced["issues"]
    assert data["review"] == produced["review"]

    assert body["workflow"]["final_answer"] == outcome.final_answer
    # The answer task carries a short note, not the report (which is `final_answer`).
    summary = by_id[8]["result"]["summary"]
    assert summary and outcome.final_answer not in summary and "\n" not in summary
    assert len(summary) < 200
    assert body["workflow"]["status"] == outcome.status


async def test_each_tasks_sources_are_the_ones_it_cited(stack, alice):
    trip_id, outcome, _ = await run_trip(stack, alice.user_id)
    body = await detail(stack, trip_id, alice.headers)
    for task in body["tasks"][:-1]:  # the answer carries every source
        produced = sorted(s.source_number for s in outcome.task_results[task["task_id"]].sources)
        mine = [s["source_number"] for s in task["result"]["sources"]]
        assert mine == produced, f"task {task['task_id']}"
    every = [s["source_number"] for s in body["tasks"][-1]["result"]["sources"]]
    assert every == sorted(set(every)) and len(every) >= 4


async def test_a_clean_run_reads_back_as_the_completed_workflow_the_frontend_expects(stack, alice):
    trip_id, outcome, _ = await run_trip(stack, alice.user_id)
    workflow = (await detail(stack, trip_id, alice.headers))["workflow"]
    assert workflow["status"] in ("completed", "completed_with_warnings")
    assert workflow["totals"] == {}
    assert workflow["goal"].startswith("Trip plan: Delhi → Goa")
    assert workflow["finished_at"] is not None
    assert [t["assigned_agent"] for t in workflow["plan"]["tasks"]][0] == "intake_agent"
    # The workflow plan is the plan the executor actually ran.
    ran = build_trip_plan(request_text()).model_dump()
    assert same(workflow["plan"], ran)


async def test_the_synthesised_events_have_the_shape_of_the_live_ones(stack, alice):
    """Run once with a spy on the bus, then compare what streamed with what is replayed."""
    _router, executor = make_fake_stack(stack.db, bus=stack.bus)
    trip_id, _outcome, _ = await run_trip(stack, alice.user_id, executor=executor)
    live = [e.to_dict() for e in stack.bus.history(trip_id)]
    replayed = (await detail(stack, trip_id, alice.headers))["events"]

    def shape(events):
        return sorted({(e["type"], tuple(sorted(e["payload"]))) for e in events if e["type"] != "llm_call"})

    live_shapes = {s for s in shape(live) if s[0] != "task_retrying"}
    assert set(shape(replayed)) == live_shapes
    assert replayed[0]["type"] == "workflow_started" and replayed[-1]["type"] == "workflow_finished"
    assert {e["payload"]["task_id"] for e in replayed if e["type"] == "task_completed"} == set(range(1, 9))


async def test_the_replayed_timeline_has_the_same_steps_in_a_compatible_order(stack, alice):
    _router, executor = make_fake_stack(stack.db, bus=stack.bus)
    trip_id, _outcome, _ = await run_trip(stack, alice.user_id, executor=executor)
    live = [e.to_dict() for e in stack.bus.history(trip_id)]
    replayed = (await detail(stack, trip_id, alice.headers))["events"]

    def started(events):
        return [e["payload"]["task_id"] for e in events if e["type"] == "task_started"]

    def finished(events):
        return {e["payload"]["task_id"] for e in events if e["type"] in ("task_completed", "task_failed")}

    assert sorted(started(replayed)) == sorted(started(live)) == list(range(1, 9))
    assert finished(replayed) == finished(live)
    # Dependencies still hold in the replay: a task starts after everything it depends on finished.
    plan = {t["task_id"]: t["depends_on"] for t in views.plan_view({"request": {"source_text": request_text()}})["tasks"]}
    done: set[int] = set()
    for event in replayed:
        if event["type"] == "task_started":
            assert set(plan[event["payload"]["task_id"]]) <= done, event
        elif event["type"] in ("task_completed", "task_failed"):
            done.add(event["payload"]["task_id"])


async def test_a_run_that_cannot_understand_the_request_reads_back_as_failed(stack, alice):
    # The "model" finds no destination in a request that names none, so intake (critical) fails.
    from tests.fakes.groq import FakeGroqTransport

    transport = FakeGroqTransport()
    transport.respond_structured(
        "trip_intake",
        {
            "origin_city": "Delhi", "origin_iata": "DEL", "destination_city": None,
            "destination_iata": None, "depart_date": None, "return_date": None,
            "travellers": 2, "budget": None, "currency": "INR", "interests": [],
        },
    )  # fmt: skip
    _router, executor = make_fake_stack(stack.db, transport=transport)
    trip_id, outcome, _ = await run_trip(
        stack, alice.user_id, "Take me somewhere nice please", executor=executor
    )
    assert outcome.status == "failed"
    body = await detail(stack, trip_id, alice.headers)
    assert body["workflow"]["status"] == "failed"
    assert [(t["task_id"], t["status"]) for t in body["tasks"]] == [(1, "failed")]
    assert body["tasks"][0]["result"]["warnings"], "the reason is kept"
    assert body["events"][-1]["payload"]["status"] == "failed"
    assert body["workflow"]["warnings"]
    # ...and it still has a report and a stream.
    assert (await stack.http.get(f"/api/workflows/{trip_id}/report.pdf", headers=alice.headers)).status_code == 200
    frames = await stack.sse(trip_id, alice.headers)
    assert frames[-1]["type"] == "workflow_finished"


async def test_an_over_budget_plan_is_unbooked_and_says_why(stack, alice):
    text = request_text(budget=1000)
    trip_id, outcome, _ = await run_trip(stack, alice.user_id, text)
    body = await detail(stack, trip_id, alice.headers)
    booking = next(t for t in body["tasks"] if t["task_id"] == 6)["result"]["data"]
    produced = to_storable(outcome.task_results[6].data)
    assert booking["status"] == "skipped" == produced["status"]
    assert booking["flight"]["message"] == produced["flight"]["message"]
    assert booking["hotel"]["message"] == produced["hotel"]["message"]
    assert "over budget" in booking["flight"]["message"]
    assert await stack.db.bookings.count_documents({}) == 0


async def test_a_flight_only_failure_reads_back_as_a_partial_booking(stack, alice):
    router, executor = make_fake_stack(stack.db)
    executor.travel.fail("hotels.book")
    trip_id, outcome, _ = await run_trip(stack, alice.user_id, executor=executor)
    body = await detail(stack, trip_id, alice.headers)
    booking = next(t for t in body["tasks"] if t["task_id"] == 6)["result"]["data"]
    produced = to_storable(outcome.task_results[6].data)
    assert produced["status"] == "partial"
    assert booking["status"] == "partial"
    assert booking["flight"]["status"] == "booked"
    assert booking["hotel"]["status"] == "failed"
    assert booking["hotel"]["message"] == produced["hotel"]["message"]
    assert same(booking["flight"], produced["flight"])


async def test_a_trips_documents_agree_with_each_other(stack, alice):
    """What the list, the detail and the analytics say about one trip must be the same story."""
    trip_id, _outcome, _ = await run_trip(stack, alice.user_id)
    page = (await stack.http.get("/api/workflows", headers=alice.headers)).json()
    item = page["items"][0]
    one = (await detail(stack, trip_id, alice.headers))["workflow"]
    # The single-trip read adds what only a full plan can answer (docs/TRAVEL_CONTRACT.md 14.2).
    detail_only = {"can_modify", "can_book", "book_blocked_reason"}
    assert item == {k: v for k, v in one.items() if k not in detail_only}

    trip = await trip_queries.get_trip(stack.db, trip_id, alice.user_id)
    summary = (await stack.http.get("/api/analytics/summary", headers=alice.headers)).json()
    assert summary["status_breakdown"] == {trip["status"]: 1}
    assert summary["trips"] == 1
    assert summary["top_destinations"][0]["city"] == trip["request"]["destination"]["city"]
    assert summary["money"][0]["planned_spend"] == trip["headline"]["spent"]


async def test_a_second_user_sees_none_of_it(stack, alice, bob):
    trip_id, _outcome, _ = await run_trip(stack, alice.user_id)
    assert (await stack.http.get(f"/api/workflows/{trip_id}", headers=bob.headers)).status_code == 404
    assert (await stack.http.get("/api/workflows", headers=bob.headers)).json()["total"] == 0
    assert (await stack.http.get("/api/analytics/summary", headers=bob.headers)).json()["trips"] == 0
    assert (await stack.http.get(f"/api/workflows/{trip_id}/report.pdf", headers=bob.headers)).status_code == 404
    assert await stack.db.trips.count_documents({"_id": ObjectId(trip_id)}) == 1


async def test_what_the_pipeline_wrote_reads_back_without_engine_vocabulary(stack, alice):
    """The views add no such wording, and the pipeline's own notes and warnings carry none."""
    from tests.unit.test_pdf import pdf_text
    from tests.unit.test_views import ENGINE_WORDS, readable_strings

    trip_id, _outcome, _ = await run_trip(stack, alice.user_id)
    body = await detail(stack, trip_id, alice.headers)
    summary = (await stack.http.get("/api/analytics/summary", headers=alice.headers)).json()
    report = await stack.http.get(f"/api/workflows/{trip_id}/report.pdf", headers=alice.headers)

    texts = {
        "the workflow response": "\n".join(readable_strings(body)),
        "the analytics": "\n".join(readable_strings(summary)),
        "the report": pdf_text(report.content),
    }
    for where, text in texts.items():
        for word in ENGINE_WORDS:
            assert word not in text.lower(), f"{where} says {word!r}"
