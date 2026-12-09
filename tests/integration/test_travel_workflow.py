"""The whole trip pipeline, end to end, with every external service faked.

Real MongoDB, the real executor, the real eight agents, real verification and the real response
composition. Only Groq (recorded fixtures) and the travel providers (`tests/fakes/travel.py`) are
replaced, so a passing run shows the pieces agree about shapes, source numbers, evidence, the
booking rules and what ends up in the database. What the stored documents contain, field by field,
is in `tests/integration/pipeline/test_recorder.py`.
"""

import asyncio
import re

import pytest
from bson import ObjectId

from agentflow.agents.verification import _ACTION_PATTERNS
from agentflow.orchestrator.executor import WorkflowExecutor
from agentflow.travel.plan import build_trip_plan
from tests.conftest import auth, wait_for_workflow
from tests.unit.travel.conftest import DEPART, RETURN, request_text

HEADINGS = [
    "## Summary",
    "## Flights",
    "## Hotel",
    "## Budget",
    "## Day-by-day plan",
    "## Weather",
    "## Bookings",
    "## Sources",
]

#: Every collection the three databases may contain: the eleven of docs/DATABASE.md.
NEW_LAYOUT = {
    "users", "sessions", "login_attempts", "audit_log", "destinations", "provider_cache",
    "trips", "itineraries", "bookings", "runs", "run_steps",
}


def headings_in_order(answer: str) -> None:
    positions = [answer.index(h) for h in HEADINGS]
    assert positions == sorted(positions), "headings out of order"


# --- the happy path ---------------------------------------------------------------------------


async def test_a_trip_is_planned_and_booked_end_to_end(stack):
    trip_id, outcome = await stack.run()

    assert outcome.status == "completed", outcome.warnings
    assert set(outcome.task_results) == set(range(1, 9))
    assert all(r.status == "success" for r in outcome.task_results.values())
    assert stack.executor.recorder.errors == []

    answer = outcome.final_answer
    assert answer.startswith("# Delhi → Goa: 5-day trip")
    headings_in_order(answer)
    assert "### Day 1 — " + DEPART in answer
    assert "### Day 5 — " + RETURN in answer
    assert "| Remaining | INR 18,600 |" in answer
    assert "**SANDBOX**" in answer
    assert "**Flight: booked.**" in answer and "**Hotel: booked.**" in answer
    assert "Seaside Residency Candolim" in answer
    assert re.search(r"\[201\]", answer) and re.search(r"\[301\]", answer)

    trip = await stack.trip(trip_id)
    assert trip["planning"]["state"] == "completed" and trip["status"] == "booked"
    itinerary = await stack.db.itineraries.find_one({"trip_id": trip_id})
    assert itinerary["summary_markdown"] == answer


async def test_the_database_holds_only_the_new_layout_afterwards(stack):
    await stack.run()
    names = set(await stack.db.list_collection_names())
    assert names <= NEW_LAYOUT, f"unexpected collections: {sorted(names - NEW_LAYOUT)}"
    assert {"trips", "itineraries", "bookings"} <= names
    assert await stack.db.trips.count_documents({}) == 1
    assert await stack.db.itineraries.count_documents({}) == 1
    assert await stack.db.bookings.count_documents({}) == 2


async def test_the_plan_event_carries_all_eight_tasks(stack):
    trip_id, _ = await stack.run()
    plan_ready = next(e for e in stack.bus.history(trip_id) if e.type == "plan_ready")
    agents = [t["assigned_agent"] for t in plan_ready.payload["plan"]["tasks"]]
    assert agents == [
        "intake_agent", "flight_agent", "hotel_agent", "places_agent",
        "itinerary_agent", "booking_agent", "verification_agent", "response_agent",
    ]


async def test_sse_events_cover_every_task_and_end_with_the_workflow(stack):
    trip_id = await stack.new_trip()
    queue, unsubscribe = stack.bus.subscribe_queue(trip_id)
    outcome = await stack.executor.run(trip_id, build_trip_plan(request_text()), request_text(), stack.user_id)

    live = []
    while True:
        item = await asyncio.wait_for(queue.get(), timeout=2)
        if stack.bus.is_sentinel(item):
            break
        live.append(item)
    unsubscribe()

    types = [e.type for e in live]
    assert types[0] == "workflow_started" and types[1] == "plan_ready"
    assert types[-1] == "workflow_finished"
    assert types.count("task_started") == 8 and types.count("task_completed") == 8
    assert "task_failed" not in types and "llm_call" not in types
    assert live[-1].payload["status"] == outcome.status
    # What was streamed live is what a reconnecting browser can replay.
    assert [(e.seq, e.type) for e in stack.bus.history(trip_id)] == [(e.seq, e.type) for e in live]
    # Live order is sequence order. Tasks 2 to 4 run in parallel, and the stream route drops
    # any live event whose seq is not above the last one it sent, so an out-of-order publish
    # would silently lose a task's "completed" event.
    assert [e.seq for e in live] == list(range(1, len(live) + 1))


async def test_verification_passes_every_check(stack):
    _, outcome = await stack.run()
    report = outcome.task_results[7].data
    assert report.checks == {
        "has_material_to_verify": True,
        "sources_valid": True,
        "upstream_ok": True,
        "citations_resolve": True,
        "all_claims_cited": True,
        "calculations_consistent": True,
        "claimed_actions_have_tool_results": True,
    }
    assert report.issues == []


async def test_no_claim_anywhere_lacks_a_source_or_a_calculation(stack):
    _, outcome = await stack.run()
    assert WorkflowExecutor._has_unverified(outcome.task_results) is False
    for task_id, result in outcome.task_results.items():
        own = {s.source_number for s in result.sources}
        for claim in result.claims:
            assert claim.source_number is not None or claim.calculation, (task_id, claim.text)
            if claim.source_number is not None and task_id != 8:
                assert claim.source_number in own, (task_id, claim.text)


async def test_source_numbers_never_collide_across_tasks(stack):
    _, outcome = await stack.run()
    seen: dict[int, str] = {}
    for task_id, result in outcome.task_results.items():
        for source in result.sources:
            if task_id != 8:  # the response agent re-lists, by design
                assert source.source_number // 100 == task_id, (task_id, source.source_number)
            assert seen.setdefault(source.source_number, source.url) == source.url
    assert {1, 2, 3, 4, 5, 6} <= {n // 100 for n in seen}


async def test_sources_listed_in_the_answer_are_the_ones_it_cites(stack):
    _, outcome = await stack.run()
    answer = outcome.final_answer
    body, _, sources = answer.partition("## Sources")
    cited = {int(n) for n in re.findall(r"\[(\d{3})\]", body)}
    listed = {int(n) for n in re.findall(r"- \[(\d{3})\]", sources)}
    assert cited and cited == listed
    assert all(url.startswith("http") for url in re.findall(r"— (https?://\S+)", sources))


async def test_both_legs_are_confirmed_bookings_of_this_trip(stack):
    trip_id, _ = await stack.run()
    rows = await stack.db.bookings.find({"trip_id": trip_id}).to_list(10)
    assert sorted(r["kind"] for r in rows) == ["flight", "hotel"]
    assert all(r["status"] == "confirmed" and r["sandbox"] is True and r["user_id"] == stack.user_id for r in rows)
    assert all(len(r["attempts"]) == 1 and r["attempts"][0]["outcome"] == "ok" for r in rows)


async def test_every_step_is_recorded_on_the_trip(stack):
    trip_id, _ = await stack.run()
    steps = (await stack.trip(trip_id))["planning"]["steps"]
    assert [(s["key"], s["status"]) for s in steps] == [
        ("understand", "done"), ("flights", "done"), ("hotels", "done"), ("places", "done"),
        ("itinerary", "done"), ("booking", "done"), ("verification", "done"), ("answer", "done"),
    ]


async def test_the_model_is_only_called_where_the_contract_allows(stack):
    await stack.run()
    names = [
        (c.get("response_format") or {}).get("json_schema", {}).get("name")
        for c in stack.groq.calls
        if c.get("response_format")
    ]
    # intake (fast) and itinerary (strong). Nothing else: the response and booking
    # agents never call a model, and verification does not ask one to review a
    # trip (it checks by code; a model review invented problems in a real run).
    assert sorted(names) == ["itinerary_days", "trip_intake"]
    assert len(stack.groq.calls) == 2


async def test_nothing_in_the_answer_claims_an_action_without_a_confirmed_booking(stack):
    trip_id, outcome = await stack.run()
    # The booking summary and claims pass verification's own action patterns because
    # confirmed records exist; remove them and the same text must fail.
    booking = outcome.task_results[6]
    text = " ".join([booking.summary] + [c.text for c in booking.claims])
    assert any(p.search(text) for p in _ACTION_PATTERNS)
    assert await stack.db.bookings.count_documents({"trip_id": trip_id, "status": "confirmed"}) == 2


# --- degraded runs, reported plainly --------------------------------------------------------------


async def test_provider_outages_degrade_the_plan_and_say_so(stack):
    stack.providers.fail("hotels", message="LiteAPI returned 503")
    stack.providers.fail("flight_search", message="SerpApi quota exceeded")
    trip_id, outcome = await stack.run()

    assert outcome.status == "completed_with_errors"
    assert outcome.task_results[2].status == "failed" and outcome.task_results[3].status == "failed"
    assert outcome.task_results[5].status == "success" and outcome.task_results[8].status == "success"
    answer = outcome.final_answer
    assert "Flight search failed" in answer and "SerpApi quota exceeded" in answer
    assert "Hotel search failed" in answer and "LiteAPI returned 503" in answer
    assert "No bookings" in answer or "nothing to book" in answer
    assert "## Not established" in answer
    assert stack.providers.count("flight_booking.create_order") == 0
    assert await stack.db.bookings.count_documents({"trip_id": trip_id}) == 0
    failures = [e.payload["criticality"] for e in stack.bus.history(trip_id) if e.type == "task_failed"]
    assert failures == ["optional", "optional"]
    assert (await stack.trip(trip_id))["status"] == "planned"


async def test_over_budget_trip_is_planned_but_never_booked(stack):
    trip_id, outcome = await stack.run(request_text(budget=15000))
    assert outcome.status.startswith("completed")
    answer = outcome.final_answer
    assert "**Over budget**" in answer
    assert "Nothing is booked for a plan over budget" in answer
    assert "Hotel: skipped" in answer and "Flight: skipped" in answer
    assert stack.providers.count("flight_booking.create_order") == 0
    assert await stack.db.bookings.count_documents({"trip_id": trip_id}) == 0
    assert (await stack.trip(trip_id))["status"] == "planned"


async def test_a_partial_booking_is_reported_as_partial(stack):
    stack.providers.fail("hotels.book", message="LiteAPI prebook expired")
    trip_id, outcome = await stack.run()
    assert outcome.task_results[6].data["status"] == "partial"
    answer = outcome.final_answer
    assert "**Flight: booked.**" in answer
    assert "**Hotel: failed.**" in answer and "prebook expired" in answer
    assert "Only part of the trip was booked" in answer
    # Verification still passes: one confirmed record backs the one booking claimed.
    assert outcome.task_results[7].data.checks["claimed_actions_have_tool_results"] is True
    assert (await stack.trip(trip_id))["status"] == "partially_booked"


async def test_model_outage_still_produces_a_complete_plan(stack):
    for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
        stack.groq.fail_always(model, 500)
    trip_id, outcome = await stack.run()
    # Intake read the sentence itself and the itinerary used the standard arrangement.
    # Both said so.
    assert outcome.status.startswith("completed")
    assert outcome.task_results[1].status == "success"
    assert any("read from its text directly" in w for w in outcome.task_results[1].warnings)
    assert any("standard layout" in w for w in outcome.task_results[5].warnings)
    assert "## Day-by-day plan" in outcome.final_answer
    assert outcome.task_results[6].data["status"] == "booked"
    # What reached the database never names a model, even though the warning came from one.
    assert (await stack.trip(trip_id))["status"] == "booked"
    trip = await stack.trip(trip_id)
    assert not any("gpt-oss" in w or "qwen" in w for w in trip["warnings"])


async def test_a_missing_budget_stops_the_run_with_a_readable_reason(stack):
    text = "Plan a trip from Delhi to Goa, departing {} and returning {}, for 2 travellers.".format(DEPART, RETURN)
    trip_id, outcome = await stack.run(text)
    assert outcome.status == "failed"
    assert set(outcome.task_results) == {1}
    assert any("Missing: budget" in w for w in outcome.warnings)
    events = stack.bus.history(trip_id)
    assert events[-1].type == "workflow_finished" and events[-1].payload["status"] == "failed"
    assert stack.providers.count("flight_search.search") == 0
    assert await stack.db.bookings.count_documents({}) == 0
    assert (await stack.trip(trip_id))["status"] == "failed"


async def test_a_past_date_stops_the_run(stack):
    from tests.unit.travel.conftest import future

    trip_id, outcome = await stack.run(request_text(depart=future(-5), ret=future(-1)))
    assert outcome.status == "failed"
    assert any("in the past" in w for w in outcome.warnings)
    assert (await stack.trip(trip_id))["status"] == "failed"


# --- approval ----------------------------------------------------------------------------------------


async def _run_with_approval(stack, decision: bool):
    text = request_text()
    trip_id = await stack.new_trip(text)
    run = asyncio.create_task(stack.executor.run(trip_id, build_trip_plan(text), text, stack.user_id))
    pending = []
    for _ in range(500):
        pending = stack.approvals.pending(trip_id)
        if pending or run.done():
            break
        await asyncio.sleep(0.02)
    assert pending, "booking never asked for approval"
    request = pending[0]
    assert request.tool == "book_trip"
    assert stack.providers.count("flight_booking.create_order") == 0  # nothing before the answer
    stack.approvals.decide(request.request_id, decision, workflow_id=trip_id)
    return trip_id, await asyncio.wait_for(run, timeout=30), request


async def test_auto_book_off_waits_for_a_person_then_books(stack, set_settings):
    set_settings(auto_book=False)
    trip_id, outcome, request = await _run_with_approval(stack, True)
    assert outcome.task_results[6].data["status"] == "booked"
    assert "Seaside Residency Candolim" in request.args["hotel"]
    assert stack.providers.count("flight_booking.create_order") == 1
    assert (await stack.trip(trip_id))["status"] == "booked"


async def test_a_denied_approval_books_nothing(stack, set_settings):
    set_settings(auto_book=False)
    trip_id, outcome, _ = await _run_with_approval(stack, False)
    assert outcome.task_results[6].data["status"] == "skipped"
    assert stack.providers.count("flight_booking.create_order") == 0
    assert await stack.db.bookings.count_documents({"trip_id": trip_id}) == 0
    assert "Booking was not approved" in outcome.final_answer
    assert (await stack.trip(trip_id))["status"] == "planned"
    assert await stack.db.audit_log.count_documents({"event": "booking_denied", "trip_id": trip_id}) == 1


async def test_cancelling_while_waiting_for_approval_books_nothing(stack, set_settings):
    set_settings(auto_book=False)
    text = request_text()
    trip_id = await stack.new_trip(text)
    run = asyncio.create_task(stack.executor.run(trip_id, build_trip_plan(text), text, stack.user_id))
    for _ in range(500):
        if stack.approvals.pending(trip_id) or run.done():
            break
        await asyncio.sleep(0.02)
    await stack.executor.cancel(trip_id)  # also denies the pending approval
    outcome = await asyncio.wait_for(run, timeout=30)
    assert stack.providers.count("flight_booking.create_order") == 0
    assert await stack.db.bookings.count_documents({}) == 0
    assert outcome.status in ("cancelled", "completed", "completed_with_warnings", "completed_with_errors")
    assert (await stack.trip(trip_id))["status"] in ("cancelled", "planned")


async def test_the_booking_timeout_outlasts_the_approval_wait(stack):
    from agentflow.config import get_settings

    booking = next(t for t in build_trip_plan(request_text()).tasks if t.assigned_agent == "booking_agent")
    assert booking.timeout_seconds > get_settings().approval_timeout_seconds
    assert booking.max_retries == 0


# --- through the HTTP API ------------------------------------------------------------------------------


async def test_the_api_runs_a_trip_and_stores_it_under_the_caller(client, db, user_token):
    created = await client.post(
        "/api/workflows", json={"user_request": request_text()}, headers=auth(user_token)
    )
    assert created.status_code == 201
    trip_id = created.json()["workflow_id"]
    trip = await wait_for_workflow(db, trip_id, timeout=60)
    assert trip["planning"]["state"] == "completed", trip.get("warnings")
    assert trip["status"] == "booked"

    user = await db.users.find_one({"email": "user@test.com"})
    assert trip["user_id"] == str(user["_id"])
    rows = await db.bookings.find({"trip_id": trip_id}).to_list(10)
    assert sorted(r["kind"] for r in rows) == ["flight", "hotel"]
    assert all(r["user_id"] == str(user["_id"]) for r in rows)
    # The traveller on the order is the account holder.
    assert rows[0]["travellers"][0]["given_name"] == "Test"
    assert set(await db.list_collection_names()) <= NEW_LAYOUT

    body = (await client.get(f"/api/workflows/{trip_id}", headers=auth(user_token))).json()
    assert len(body["tasks"]) == 8
    assert body["workflow"]["status"] == "completed"
    headings_in_order(body["workflow"]["final_answer"])


async def test_the_apis_trip_belongs_to_nobody_else(client, db, user_token, other_user_token):
    created = await client.post(
        "/api/workflows", json={"user_request": request_text()}, headers=auth(user_token)
    )
    trip_id = created.json()["workflow_id"]
    await wait_for_workflow(db, trip_id, timeout=60)
    assert (await client.get(f"/api/workflows/{trip_id}", headers=auth(other_user_token))).status_code == 404
