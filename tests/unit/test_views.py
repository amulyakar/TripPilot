"""The views rebuild the existing HTTP shapes from trips, itineraries and bookings.

Golden tests: the sample payloads in tests/fixtures/travel are the ground truth
for what the frontend reads. Documents are built from them
(tests/support/trip_docs.py), pushed through the views, and the output must equal
the payloads they came from, field for field. The frontend's own fixtures
(frontend/src/test/trip.ts) pin the same whole-response shape.
"""

import copy
import json
from datetime import timedelta

import pytest

from agentflow.api import views
from tests.support import trip_docs as docs

USER = "u" * 24

#: The agent each legacy task is named after, in task order.
AGENTS = [
    "intake_agent",
    "flight_agent",
    "hotel_agent",
    "places_agent",
    "itinerary_agent",
    "booking_agent",
    "verification_agent",
    "response_agent",
]

RESULT_KEYS = {"status", "summary", "claims", "sources", "warnings", "raw_ref", "data"}
TASK_KEYS = {
    "task_id",
    "agent",
    "description",
    "dependencies",
    "criticality",
    "status",
    "attempt",
    "started_at",
    "finished_at",
    "duration_ms",
    "result",
}
WORKFLOW_KEYS = {
    "style",
    "booking_status",
    "workflow_id",
    "user_request",
    "goal",
    "status",
    "plan",
    "final_answer",
    "warnings",
    "totals",
    "created_at",
    "finished_at",
}


@pytest.fixture
def finished():
    return docs.finished_trip(USER)


def tasks_of(bundle):
    return views.tasks_view(bundle.trip, bundle.itinerary, bundle.bookings)


def data_of(tasks, task_id):
    return next(t for t in tasks if t["task_id"] == task_id)["result"]["data"]


# --- the workflow ---------------------------------------------------------------


def test_workflow_has_exactly_the_documented_fields(finished):
    workflow = views.workflow_view(finished.trip, finished.itinerary, finished.bookings)
    assert set(workflow) == WORKFLOW_KEYS


def test_workflow_of_a_finished_trip(finished):
    workflow = views.workflow_view(finished.trip, finished.itinerary, finished.bookings)
    assert workflow["workflow_id"] == finished.trip_id
    assert workflow["user_request"] == docs.REQUEST_TEXT
    assert workflow["status"] == "completed"
    assert workflow["final_answer"] == docs.ANSWER_MARKDOWN
    assert workflow["warnings"] == []
    assert workflow["created_at"] == "2026-11-15T09:00:00+00:00"
    assert workflow["finished_at"] == "2026-11-15T09:00:58+00:00"


def test_totals_are_empty_because_tokens_are_not_recorded(finished):
    assert views.workflow_view(finished.trip)["totals"] == {}


def test_a_queued_trip_is_exposed_as_pending():
    queued = docs.queued_trip(USER)
    workflow = views.workflow_view(queued.trip)
    assert workflow["status"] == "pending"
    assert workflow["final_answer"] is None
    assert workflow["finished_at"] is None
    assert workflow["plan"]["tasks"], "the plan is fixed, so it is known before anything runs"


@pytest.mark.parametrize(
    "state",
    [
        "running",
        "completed",
        "completed_with_warnings",
        "completed_with_errors",
        "failed",
        "cancelled",
        "interrupted",
    ],
)
def test_the_planning_state_is_the_workflow_status(state):
    trip = docs.finished_trip(USER).trip
    trip["planning"]["state"] = state
    assert views.workflow_status(trip) == state
    assert views.workflow_view(trip)["status"] == state


def test_the_goal_reads_like_the_plan_goal(finished):
    goal = views.workflow_view(finished.trip)["goal"]
    assert goal == "Trip plan: Delhi → Goa, 2026-12-20 to 2026-12-24, 2 travellers, INR 60000 budget"


def test_warnings_are_the_trips_warnings(finished):
    finished.trip["warnings"] = ["Weather is typical, not a forecast."]
    assert views.workflow_view(finished.trip)["warnings"] == ["Weather is typical, not a forecast."]


def test_every_view_is_json_serialisable(finished):
    bundle = finished
    json.dumps(views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings))
    json.dumps(tasks_of(bundle))
    json.dumps(views.events_view(bundle.trip, bundle.itinerary, bundle.bookings))


# --- the plan: the same graph as agentflow.travel.plan -------------------------------


def _comparable(plan: dict) -> dict:
    return json.loads(json.dumps(plan))


@pytest.mark.parametrize(
    "text",
    [
        docs.REQUEST_TEXT,
        "Plan something nice for me",
        "Plan a trip from Mumbai to Jaipur, departing 2026-12-27 and returning 2026-12-30, "
        "for 1 traveller with a total budget of USD 900. Interests: forts.",
    ],
    ids=["full-sentence", "free-text", "one-traveller-usd"],
)
def test_the_plan_matches_build_trip_plan(text):
    """Fails if the duplicated graph in views.py drifts from the pipeline's plan."""
    from agentflow.travel.plan import build_trip_plan

    trip = docs.queued_trip(USER, request_text=text).trip
    assert _comparable(views.plan_view(trip)) == _comparable(build_trip_plan(text).model_dump())


def test_the_plan_also_matches_once_the_request_is_structured(finished):
    from agentflow.travel.plan import build_trip_plan

    assert _comparable(views.plan_view(finished.trip)) == _comparable(
        build_trip_plan(docs.REQUEST_TEXT).model_dump()
    )


def test_step_keys_map_to_the_legacy_task_ids_and_agents():
    assert [(d.task_id, d.agent) for d in views.STEP_DEFS] == list(zip(range(1, 9), AGENTS))
    assert [d.key for d in views.STEP_DEFS] == list(docs.STEP_ORDER)


def test_the_plan_matches_the_frontend_fixture_graph(finished):
    plan = views.plan_view(finished.trip)
    frontend = {
        1: (AGENTS[0], [], "critical"),
        2: (AGENTS[1], [1], "optional"),
        3: (AGENTS[2], [1], "optional"),
        4: (AGENTS[3], [1], "optional"),
        5: (AGENTS[4], [2, 3, 4], "critical"),
        6: (AGENTS[5], [5], "optional"),
        7: (AGENTS[6], [2, 3, 4, 5, 6], "optional"),
        8: (AGENTS[7], [1, 2, 3, 4, 5, 6, 7], "critical"),
    }
    assert {
        t["task_id"]: (t["assigned_agent"], t["depends_on"], t["criticality"]) for t in plan["tasks"]
    } == frontend
    assert plan["tasks"][5]["max_retries"] == 0, "booking must never retry"


# --- the tasks: golden against the sample payloads --------------------------------------


def test_eight_tasks_in_order_with_the_legacy_envelope(finished):
    tasks = tasks_of(finished)
    assert [t["task_id"] for t in tasks] == list(range(1, 9))
    assert [t["agent"] for t in tasks] == AGENTS
    for task in tasks:
        assert set(task) == TASK_KEYS
        assert task["status"] == "success"
        assert task["attempt"] == 1
        assert set(task["result"]) == RESULT_KEYS
        assert task["result"]["status"] == "success"
        assert task["result"]["claims"] == []
        assert task["result"]["raw_ref"] is None
        assert isinstance(task["result"]["warnings"], list)


def test_task_dependencies_and_criticality_follow_the_plan(finished):
    by_id = {t["task_id"]: t for t in tasks_of(finished)}
    assert by_id[5]["dependencies"] == [2, 3, 4]
    assert by_id[5]["criticality"] == "critical"
    assert by_id[6]["criticality"] == "optional"
    assert by_id[8]["dependencies"] == [1, 2, 3, 4, 5, 6, 7]


def test_task_1_is_the_trip_of_the_sample_itinerary(finished):
    assert data_of(tasks_of(finished), 1) == {"kind": "trip", "trip": docs.sample_itinerary()["trip"]}


def test_task_2_lists_the_flights_considered(finished):
    sample = docs.sample_itinerary()
    assert data_of(tasks_of(finished), 2) == {
        "kind": "flights",
        "outbound": [sample["flight"]["outbound"]],
        "inbound": [sample["flight"]["inbound"]],
        "bookable": True,
    }


def test_task_3_lists_the_hotels_considered(finished):
    assert data_of(tasks_of(finished), 3) == {"kind": "hotels", "options": [docs.sample_itinerary()["hotel"]]}


def test_task_4_carries_places_and_weather(finished):
    sample = docs.sample_itinerary()
    data = data_of(tasks_of(finished), 4)
    assert data["kind"] == "places"
    assert data["food"] == [sample["days"][0]["items"][2]["place"]]
    assert data["sights"] == []
    assert data["weather"] == sample["weather"]


def test_task_5_is_exactly_the_sample_itinerary(finished):
    assert data_of(tasks_of(finished), 5) == docs.sample_itinerary()


def test_task_6_is_exactly_the_sample_booking(finished):
    assert data_of(tasks_of(finished), 6) == docs.sample_booking()


def test_task_7_is_the_verification_report(finished):
    data = data_of(tasks_of(finished), 7)
    assert data == {
        "checks": {
            "has_material_to_verify": True,
            "sources_valid": True,
            "calculations_consistent": True,
        },
        "issues": [],
        "unverified_claims": [],
        "review": "Every figure agrees with its source.",
    }


def test_task_8_carries_a_short_note_and_every_source_not_the_report(finished):
    task = tasks_of(finished)[7]
    assert task["result"]["summary"] == "Wrote your trip summary, citing 9 sources."
    assert docs.ANSWER_MARKDOWN not in json.dumps(task), "the report is only in workflow.final_answer"
    assert task["result"]["data"] is None
    assert [s["source_number"] for s in task["result"]["sources"]] == [
        101, 201, 202, 301, 401, 402, 501, 601, 602,
    ]
    workflow = views.workflow_view(finished.trip, finished.itinerary, finished.bookings)
    assert workflow["final_answer"] == docs.ANSWER_MARKDOWN


def test_the_answer_tasks_summary_is_the_steps_own_note_when_it_has_one(finished):
    finished.trip["planning"]["steps"][7]["note"] = "Wrote your trip summary, citing 22 sources"
    task = tasks_of(finished)[7]
    assert task["result"]["summary"] == "Wrote your trip summary, citing 22 sources"
    assert len(task["result"]["sources"]) == 9, "the note does not limit the sources"


def test_each_task_gets_the_sources_numbered_for_it(finished):
    by_id = {t["task_id"]: t["result"]["sources"] for t in tasks_of(finished)}
    numbers = {task_id: [s["source_number"] for s in sources] for task_id, sources in by_id.items()}
    assert numbers[1] == [101]
    assert numbers[2] == [201, 202]
    assert numbers[3] == [301]
    assert numbers[4] == [401, 402]
    assert numbers[5] == [501]
    assert numbers[6] == [601, 602]
    assert numbers[7] == []
    assert by_id[2][0] == {
        "source_number": 201,
        "title": "Google Flights DEL to GOI",
        "url": "https://www.google.com/travel/flights?q=DEL-GOI",
    }


def test_the_whole_response_matches_the_frontend_fixture_shape(finished):
    """Mirrors frontend/src/test/trip.ts: the same payloads under the same task ids."""
    sample, booking = docs.sample_itinerary(), docs.sample_booking()
    by_id = {t["task_id"]: t["result"]["data"] for t in tasks_of(finished)}
    assert by_id[1] == {"kind": "trip", "trip": sample["trip"]}
    assert by_id[2]["outbound"] == [sample["flight"]["outbound"]]
    assert by_id[3]["options"] == [sample["hotel"]]
    assert by_id[5] == sample
    assert by_id[6] == booking


def test_a_step_note_becomes_the_task_summary(finished):
    finished.trip["planning"]["steps"][0]["note"] = "Delhi to Goa, 4 nights"
    assert tasks_of(finished)[0]["result"]["summary"] == "Delhi to Goa, 4 nights"


def test_a_missing_note_gets_a_sensible_summary(finished):
    summaries = {t["task_id"]: t["result"]["summary"] for t in tasks_of(finished)}
    assert summaries[1].startswith("Delhi → Goa, 2026-12-20 to 2026-12-24 (4 nights), 2 travellers")
    assert "INR 60,000" in summaries[1]
    assert "1 outbound and 1 return" in summaries[2]
    assert "1 hotel option" in summaries[3]
    assert "Planned 1 days" in summaries[5]
    assert summaries[7] == "All 3 checks passed."


def test_step_warnings_become_task_warnings(finished):
    finished.trip["planning"]["steps"][1]["warnings"] = ["SerpApi returned fewer fares."]
    assert tasks_of(finished)[1]["result"]["warnings"] == ["SerpApi returned fewer fares."]


def test_task_times_come_from_the_step(finished):
    task = tasks_of(finished)[1]
    assert task["started_at"] == "2026-11-15T09:00:05+00:00"
    assert task["finished_at"] == "2026-11-15T09:00:21+00:00"


def test_no_task_mentions_tokens_or_models(finished):
    text = json.dumps(tasks_of(finished)).lower()
    for word in ("token", "llm", "groq", "prompt_tokens", "cost_usd"):
        assert word not in text


# --- unfinished and failed trips ----------------------------------------------------------


def test_a_queued_trip_has_no_tasks_and_no_events():
    queued = docs.queued_trip(USER)
    assert views.tasks_view(queued.trip) == []
    assert views.events_view(queued.trip) == []


def test_a_running_trip_shows_started_steps_only():
    running = docs.running_trip(USER)
    tasks = views.tasks_view(running.trip)
    assert [(t["task_id"], t["status"]) for t in tasks] == [
        (1, "success"),
        (2, "running"),
        (3, "running"),
        (4, "success"),
    ]
    running_task = tasks[1]
    assert running_task["result"] is None
    assert running_task["finished_at"] is None
    # What the request already told us is available while flights are still being searched.
    assert tasks[0]["result"]["data"]["trip"]["destination_city"] == "Goa"


def test_a_failed_critical_step_is_a_bare_failure():
    failed = docs.failed_trip(USER)
    # The other seven steps never ran: the pipeline marks them skipped, and they have no task.
    assert [s["status"] for s in failed.trip["planning"]["steps"]].count("skipped") == 7
    tasks = views.tasks_view(failed.trip)
    assert len(tasks) == 1
    assert tasks[0]["status"] == "failed"
    assert tasks[0]["result"] == {
        "status": "failed",
        "summary": "",
        "claims": [],
        "sources": [],
        "warnings": ["Missing: destination"],
        "raw_ref": None,
        "data": None,
    }
    assert views.workflow_view(failed.trip)["status"] == "failed"


def test_an_understood_step_without_a_structured_request_has_no_data():
    queued = docs.queued_trip(USER)
    queued.trip["planning"]["steps"] = [{"key": "understand", "status": "done"}]
    assert views.tasks_view(queued.trip)[0]["result"]["data"] is None


def test_a_retried_step_reports_its_attempts_and_status():
    running = docs.running_trip(USER)
    step = running.trip["planning"]["steps"][1]
    step.update(status="retrying", attempts=2)
    task = views.tasks_view(running.trip)[1]
    assert (task["status"], task["attempt"]) == ("retrying", 2)


def test_a_step_skipped_after_it_began_keeps_its_place_with_a_skipped_status():
    docs_ = docs.finished_trip(USER)
    docs_.trip["planning"]["steps"][5]["status"] = "skipped"
    task = views.tasks_view(docs_.trip, docs_.itinerary, docs_.bookings)[5]
    assert task["status"] == "skipped"
    assert task["result"]["status"] == "skipped"


# --- bookings ------------------------------------------------------------------------------


def booking_data(bundle) -> dict:
    return data_of(tasks_of(bundle), 6)


def test_a_booked_flight_message_names_the_sandbox(finished):
    data = booking_data(finished)
    assert data["flight"]["message"] == "Booked in the Duffel sandbox. No money moved."
    assert data["hotel"]["message"] == "Booked in the LiteAPI sandbox. No money moved."


def test_a_live_booking_is_not_called_a_sandbox_one(finished):
    for row in finished.bookings:
        row["sandbox"] = False
    finished.trip["booking"]["sandbox"] = False
    finished.trip["booking"]["legs"]["flight"]["message"] = "Booked with Duffel."
    finished.trip["booking"]["legs"]["hotel"]["message"] = "Booked with LiteAPI."
    data = booking_data(finished)
    assert data["sandbox"] is False
    assert data["flight"]["message"] == "Booked with Duffel."
    assert data["hotel"]["message"] == "Booked with LiteAPI."


def test_a_partial_booking_reports_the_failed_hotel():
    bundle = docs.finished_trip(USER)
    hotel = bundle.bookings[1]
    hotel.update(status="failed", reference=None, price=None, hotel=None)
    hotel["attempts"] = [
        {"at": docs.T0, "offer_id": "off_1", "outcome": "error", "message": "No availability for those dates."}
    ]
    bundle.trip["booking"]["status"] = "partial"
    data = booking_data(bundle)
    assert data["status"] == "partial"
    assert data["flight"]["status"] == "booked"
    assert data["hotel"] == {
        "status": "failed",
        "provider": "liteapi",
        "message": "No availability for those dates.",
    }


def test_the_status_is_worked_out_when_the_trip_does_not_say():
    bundle = docs.finished_trip(USER)
    del bundle.trip["booking"]["status"]
    assert booking_data(bundle)["status"] == "booked"
    bundle.bookings = bundle.bookings[:1]
    data = booking_data(bundle)
    assert data["status"] == "partial"
    assert data["hotel"]["status"] == "skipped"
    assert "without the flight" not in data["hotel"]["message"]


def test_a_hotel_is_skipped_with_a_reason_when_the_flight_failed():
    bundle = docs.finished_trip(USER)
    bundle.bookings = [bundle.bookings[0]]
    bundle.bookings[0].update(status="failed", reference=None, price=None, flight=None, attempts=[])
    del bundle.trip["booking"]["status"]
    data = booking_data(bundle)
    assert data["status"] == "failed"
    assert data["flight"]["status"] == "failed"
    assert data["flight"]["message"] == "The booking did not complete."
    assert data["hotel"]["status"] == "skipped"
    assert "flight could not be" in data["hotel"]["message"]


def test_an_unbooked_plan_carries_the_reason_the_pipeline_stored():
    bundle = docs.planned_trip(USER, over_budget=True)
    data = booking_data(bundle)
    assert data["status"] == "skipped"
    assert data["flight"]["status"] == "skipped"
    assert data["hotel"]["status"] == "skipped"
    assert data["flight"]["message"] == "Nothing was booked: the plan is over budget by INR 2,000."
    assert data["hotel"]["message"] == data["flight"]["message"]
    assert data["notes"] == []


def test_a_claim_without_an_outcome_is_not_reported_as_booked():
    bundle = docs.finished_trip(USER)
    bundle.bookings[0]["status"] = "pending"
    del bundle.trip["booking"]["status"]
    data = booking_data(bundle)
    assert data["flight"]["status"] == "skipped"
    assert "without an outcome" in data["flight"]["message"]
    assert data["status"] == "partial"


# --- events ------------------------------------------------------------------------------


def events_of(bundle):
    return views.events_view(bundle.trip, bundle.itinerary, bundle.bookings)


def test_a_finished_trip_replays_as_the_legacy_event_sequence(finished):
    events = events_of(finished)
    types = [e["type"] for e in events]
    assert types[:2] == ["workflow_started", "plan_ready"]
    assert types[-1] == "workflow_finished"
    assert types.count("task_started") == 8
    assert types.count("task_completed") == 8
    assert "llm_call" not in types
    assert "task_failed" not in types


def test_events_are_numbered_from_one_without_gaps(finished):
    assert [e["seq"] for e in events_of(finished)] == list(range(1, 20))


def test_events_use_the_stored_timestamps_in_time_order(finished):
    events = events_of(finished)
    stamps = [e["ts"] for e in events]
    assert stamps == sorted(stamps)
    assert events[0]["ts"] == "2026-11-15T09:00:01+00:00"  # planning.started_at
    assert events[-1]["ts"] == "2026-11-15T09:00:58+00:00"  # planning.finished_at
    started = [e for e in events if e["type"] == "task_started"]
    assert [e["payload"]["task_id"] for e in started][:4] == [1, 2, 3, 4]


def test_parallel_steps_finish_in_the_order_they_finished(finished):
    completed = [
        e["payload"]["task_id"] for e in events_of(finished) if e["type"] == "task_completed"
    ]
    # places (12 s) before hotels (15 s) before flights (20 s), as they really did.
    assert completed[:4] == [1, 4, 3, 2]


def test_each_event_carries_the_payload_the_frontend_reads(finished):
    events = events_of(finished)
    by_type = {}
    for event in events:
        by_type.setdefault(event["type"], event)
    assert by_type["workflow_started"]["payload"] == {"request": docs.REQUEST_TEXT}
    assert by_type["plan_ready"]["payload"]["plan"]["tasks"][0]["assigned_agent"] == "intake_agent"
    assert set(by_type["task_started"]["payload"]) == {"task_id", "agent", "attempt", "description"}
    assert set(by_type["task_completed"]["payload"]) == {"task_id", "agent", "summary", "warnings"}
    assert by_type["workflow_finished"]["payload"] == {
        "status": "completed",
        "totals": {},
        "warnings": [],
    }
    assert all(e["workflow_id"] == finished.trip_id for e in events)


def test_a_failed_trip_ends_with_task_failed_and_a_failed_finish():
    failed = docs.failed_trip(USER)
    events = events_of(failed)
    assert [e["type"] for e in events] == [
        "workflow_started",
        "plan_ready",
        "task_started",
        "task_failed",
        "workflow_finished",
    ]
    assert events[3]["payload"] == {
        "task_id": 1,
        "agent": "intake_agent",
        "criticality": "critical",
        "warnings": ["Missing: destination"],
    }
    assert events[-1]["payload"]["status"] == "failed"
    assert events[-1]["payload"]["warnings"] == ["Task 1: Missing: destination"]


@pytest.mark.parametrize("state", ["cancelled", "interrupted"])
def test_a_stopped_trip_finishes_with_its_state(state):
    stopped = docs.terminated_trip(USER, state)
    events = events_of(stopped)
    assert events[-1]["type"] == "workflow_finished"
    assert events[-1]["payload"]["status"] == state
    # The step that was running when it stopped has a start but no completion.
    started = [e["payload"]["task_id"] for e in events if e["type"] == "task_started"]
    done = [e["payload"]["task_id"] for e in events if e["type"] == "task_completed"]
    assert 2 in started and 2 not in done


def test_a_trip_that_never_started_is_one_finished_event():
    cancelled = docs.queued_trip(USER)
    cancelled.trip["planning"]["state"] = "cancelled"
    cancelled.trip["warnings"] = ["cancelled before execution began"]
    events = events_of(cancelled)
    assert [e["type"] for e in events] == ["workflow_finished"]
    assert events[0]["payload"]["status"] == "cancelled"


def test_a_running_trip_has_no_finish_event():
    types = [e["type"] for e in events_of(docs.running_trip(USER))]
    assert "workflow_finished" not in types
    assert types[:2] == ["workflow_started", "plan_ready"]


def test_events_do_not_depend_on_document_order_of_steps(finished):
    shuffled = copy.deepcopy(finished)
    shuffled.trip["planning"]["steps"].reverse()
    assert events_of(shuffled) == events_of(finished)


def test_a_missing_timestamp_does_not_break_the_timeline(finished):
    finished.trip["planning"]["steps"][2]["started_at"] = None
    finished.trip["planning"]["steps"][2]["finished_at"] = None
    events = events_of(finished)
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert [e["ts"] for e in events] == sorted(e["ts"] for e in events)


def test_naive_datetimes_are_treated_as_utc(finished):
    finished.trip["created_at"] = finished.trip["created_at"].replace(tzinfo=None)
    assert views.workflow_view(finished.trip)["created_at"] == "2026-11-15T09:00:00+00:00"
    finished.trip["planning"]["finished_at"] = (
        finished.trip["planning"]["finished_at"].replace(tzinfo=None) + timedelta(seconds=1)
    )
    assert views.workflow_view(finished.trip)["finished_at"].endswith("+00:00")


def test_a_document_without_a_planning_block_still_maps():
    trip = docs.finished_trip(USER).trip
    del trip["planning"]
    assert views.workflow_status(trip) == "completed"
    assert views.tasks_view(trip) == []


def test_a_failed_leg_uses_the_words_the_booking_step_reported():
    bundle = docs.finished_trip(USER)
    bundle.bookings = [bundle.bookings[0]]
    bundle.trip["booking"]["status"] = "partial"
    bundle.trip["booking"]["legs"]["hotel"] = {
        "status": "failed",
        "message": "LiteAPI refused the rate: the room sold out.",
    }
    data = booking_data(bundle)
    assert data["hotel"] == {
        "status": "failed",
        "message": "LiteAPI refused the rate: the room sold out.",
    }
    assert data["flight"]["status"] == "booked"


def test_a_swept_interrupted_trip_maps_like_the_pipeline_leaves_it():
    """`mark_interrupted_on_startup` turns running steps into failed and pending into skipped."""
    bundle = docs.running_trip(USER)
    for step in bundle.trip["planning"]["steps"]:
        step["status"] = {"running": "failed", "pending": "skipped"}.get(step["status"], step["status"])
    bundle.trip["planning"]["state"] = "interrupted"
    bundle.trip["status"] = "interrupted"
    tasks = views.tasks_view(bundle.trip)
    assert [(t["task_id"], t["status"]) for t in tasks] == [
        (1, "success"),
        (2, "failed"),
        (3, "failed"),
        (4, "success"),
    ]
    events = events_of(bundle)
    assert events[-1]["type"] == "workflow_finished"
    assert events[-1]["payload"]["status"] == "interrupted"


def test_a_failed_step_with_only_a_note_still_says_why():
    running = docs.running_trip(USER)
    step = running.trip["planning"]["steps"][1]
    step.update(status="failed", note="Attempt 1 failed, trying again: provider timed out", warnings=[])
    task = views.tasks_view(running.trip)[1]
    assert task["status"] == "failed"
    assert task["result"]["warnings"] == ["Attempt 1 failed, trying again: provider timed out"]


# --- per-step timings and labels, which the live trip page uses ---------------------------


def test_every_task_carries_its_timings(finished):
    for task, step in zip(tasks_of(finished), finished.trip["planning"]["steps"]):
        assert task["started_at"] == step["started_at"].isoformat()
        assert task["finished_at"] == step["finished_at"].isoformat()
        assert task["duration_ms"] == step["duration_ms"]
    assert tasks_of(finished)[1]["duration_ms"] == 16000


def test_a_running_task_has_a_start_but_no_end_or_duration():
    task = views.tasks_view(docs.running_trip(USER).trip)[1]
    assert task["status"] == "running"
    assert task["started_at"] == "2026-11-15T09:00:05+00:00"
    assert task["finished_at"] is None
    assert task["duration_ms"] is None


def test_the_task_description_is_the_steps_label(finished):
    finished.trip["planning"]["steps"][1]["label"] = "Search flights Delhi → Goa"
    tasks = tasks_of(finished)
    assert tasks[1]["description"] == "Search flights Delhi → Goa"
    started = next(
        e for e in events_of(finished)
        if e["type"] == "task_started" and e["payload"]["task_id"] == 2
    )
    assert started["payload"]["description"] == "Search flights Delhi → Goa"


def test_a_step_without_a_label_gets_the_plans_description(finished):
    finished.trip["planning"]["steps"][2]["label"] = ""
    assert tasks_of(finished)[2]["description"] == "Find hotels in Goa"


# --- no engine vocabulary anywhere in what a traveller can read -----------------------------

ENGINE_WORDS = ("token", "model", "llm", "prompt", "agent", "fallback")
#: Contract identifiers (the task's `agent` and the plan's `assigned_agent`) are names the
#: frontend matches on, not text a traveller reads.
IDENTIFIER_KEYS = {"agent", "assigned_agent"}


def readable_strings(value, key=None):
    if isinstance(value, dict):
        for k, v in value.items():
            if k not in IDENTIFIER_KEYS:
                yield from readable_strings(k)
            yield from readable_strings(v, k)
    elif isinstance(value, list):
        for item in value:
            yield from readable_strings(item, key)
    elif isinstance(value, str) and key not in IDENTIFIER_KEYS:
        yield value


@pytest.mark.parametrize(
    "build",
    [
        lambda: docs.finished_trip(USER),
        lambda: docs.planned_trip(USER, over_budget=True),
        lambda: docs.failed_trip(USER),
        lambda: docs.running_trip(USER),
        lambda: docs.terminated_trip(USER, "interrupted"),
        lambda: docs.queued_trip(USER),
    ],
    ids=["finished", "over-budget", "failed", "running", "interrupted", "queued"],
)
def test_the_views_use_no_engine_vocabulary(build):
    bundle = build()
    output = {
        "workflow": views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings),
        "tasks": tasks_of(bundle),
        "events": events_of(bundle),
    }
    text = "\n".join(readable_strings(output)).lower()
    for word in ENGINE_WORDS:
        assert word not in text, f"the views say {word!r}"
