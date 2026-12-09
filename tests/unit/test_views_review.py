"""The read side of review before booking: style, booking state, the flags, the pending booking.

Pure functions over stored documents, built from the sample payloads (`tests/support/trip_docs.py`),
so these run without a database.
"""

from __future__ import annotations

import copy
import json

import pytest

from agentflow.api import views
from tests.support import trip_docs as docs

USER = "uuuuuuuuuuuuuuuuuuuuuuuu"


def pending_trip(**changes):
    """The sample trip, as review-before-booking leaves it: planned, nothing booked."""
    bundle = docs.finished_trip(USER)
    bundle.bookings = []
    bundle.trip["status"] = "planned"
    bundle.trip["booking"] = {
        "status": "pending",
        "sandbox": True,
        "flight_booking_id": None,
        "hotel_booking_id": None,
        "booked_at": None,
        "notes": [],
        "legs": {
            "flight": {"status": "pending", "message": "Not booked yet."},
            "hotel": {"status": "pending", "message": "Not booked yet."},
        },
    }
    bundle.trip.update(changes)
    return bundle


# --- style ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("style", ["cheapest", "balanced", "luxury"])
def test_the_stored_style_is_shown(style):
    bundle = docs.finished_trip(USER)
    bundle.trip["request"]["style"] = style
    assert views.workflow_view(bundle.trip)["style"] == style
    trip_data = views.tasks_view(bundle.trip, bundle.itinerary, bundle.bookings)[0]["result"]["data"]["trip"]
    assert trip_data["style"] == style


def test_style_is_read_from_the_sentence_while_planning_is_still_running():
    queued = docs.queued_trip(USER, request_text=docs.REQUEST_TEXT + " Style: luxury.")
    assert "style" not in queued.trip["request"]
    assert views.workflow_view(queued.trip)["style"] == "luxury"


def test_a_trip_from_before_styles_is_budget_friendly():
    bundle = docs.finished_trip(USER)
    bundle.trip["request"].pop("style", None)
    assert views.workflow_view(bundle.trip)["style"] == "balanced"


def test_an_unknown_stored_style_is_not_passed_through():
    bundle = docs.finished_trip(USER)
    bundle.trip["request"]["style"] = "platinum"
    assert views.workflow_view(bundle.trip)["style"] == "balanced"


# --- the booking state -------------------------------------------------------------------------------------


def test_a_finished_booked_trip_reports_booked():
    bundle = docs.finished_trip(USER)
    workflow = views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings, detail=True)
    assert workflow["booking_status"] == "booked"
    assert (workflow["can_modify"], workflow["can_book"], workflow["book_blocked_reason"]) == (False, False, None)


def test_partially_booked_reads_as_partial():
    bundle = docs.finished_trip(USER)
    bundle.trip["booking"]["status"] = "partial"
    assert views.workflow_view(bundle.trip)["booking_status"] == "partial"


def test_a_trip_before_booking_has_no_booking_status():
    assert views.workflow_view(docs.queued_trip(USER).trip)["booking_status"] is None


def test_list_items_carry_style_and_booking_status_but_not_the_flags():
    bundle = pending_trip()
    item = views.workflow_view(bundle.trip, {"summary_markdown": "x"})
    assert item["booking_status"] == "pending" and "style" in item
    assert not {"can_modify", "can_book", "book_blocked_reason"} & set(item)


def test_a_pending_trip_can_be_changed_and_booked():
    bundle = pending_trip()
    workflow = views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings, detail=True)
    assert workflow["booking_status"] == "pending"
    assert workflow["can_modify"] is True and workflow["can_book"] is True
    assert workflow["book_blocked_reason"] is None


def test_an_over_budget_plan_can_be_changed_but_not_booked_and_says_why():
    bundle = pending_trip()
    bundle.itinerary["budget"].update(spent=62000, remaining=-2000, within_budget=False)
    workflow = views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings, detail=True)
    assert workflow["can_modify"] is True and workflow["can_book"] is False
    assert workflow["book_blocked_reason"] == "Nothing was booked: the plan is over budget by INR 2,000."


@pytest.mark.parametrize("state", ["queued", "running", "failed", "cancelled", "interrupted"])
def test_nothing_can_be_changed_or_booked_unless_the_run_finished(state):
    bundle = pending_trip()
    bundle.trip["planning"]["state"] = state
    workflow = views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings, detail=True)
    assert (workflow["can_modify"], workflow["can_book"]) == (False, False)


@pytest.mark.parametrize("state", ["completed", "completed_with_warnings", "completed_with_errors"])
def test_every_finished_state_allows_review(state):
    bundle = pending_trip()
    bundle.trip["planning"]["state"] = state
    workflow = views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings, detail=True)
    assert workflow["can_modify"] is True


def test_while_booking_nothing_can_be_changed_or_booked():
    bundle = pending_trip()
    bundle.trip["booking"]["status"] = "booking"
    workflow = views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings, detail=True)
    assert workflow["booking_status"] == "booking"
    assert (workflow["can_modify"], workflow["can_book"]) == (False, False)


def test_the_sandbox_guard_shows_up_as_the_reason(set_settings):
    set_settings(liteapi_api_key="live_not_a_sandbox_key")
    bundle = pending_trip()
    workflow = views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings, detail=True)
    assert workflow["can_book"] is False
    assert workflow["book_blocked_reason"].startswith("Booking was refused: TRAVEL_SANDBOX_ONLY is on")


# --- the pending booking task ---------------------------------------------------------------------------------------


def booking_task(bundle):
    return next(t for t in views.tasks_view(bundle.trip, bundle.itinerary, bundle.bookings) if t["task_id"] == 6)


def test_the_pending_booking_step_reads_as_not_booked_yet():
    bundle = pending_trip()
    task = booking_task(bundle)
    assert task["status"] == "success"
    assert task["result"]["data"] == {
        "kind": "booking",
        "sandbox": True,
        "status": "pending",
        "flight": {"status": "pending", "message": "Not booked yet."},
        "hotel": {"status": "pending", "message": "Not booked yet."},
        "notes": [],
    }
    assert task["result"]["summary"] == "Not booked yet. Review the plan, then book it when you are happy."


def test_a_running_booking_step_has_no_result_yet():
    bundle = pending_trip()
    bundle.trip["booking"]["status"] = "booking"
    for step in bundle.trip["planning"]["steps"]:
        if step["key"] == "booking":
            step.update(status="running", finished_at=None, duration_ms=None, note=None)
    task = booking_task(bundle)
    assert task["status"] == "running" and task["result"] is None


def test_the_pending_views_are_json_and_use_no_engine_words():
    bundle = pending_trip()
    payload = {
        "workflow": views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings, detail=True),
        "tasks": views.tasks_view(bundle.trip, bundle.itinerary, bundle.bookings),
        "alternatives": views.alternatives_view(bundle.trip, bundle.itinerary),
    }
    text = json.dumps(payload).lower()
    for word in ("token", "prompt", "language model", "llm"):
        assert word not in text


# --- alternatives -----------------------------------------------------------------------------------------------------


def test_alternatives_need_a_plan():
    queued = docs.queued_trip(USER)
    assert views.alternatives_view(queued.trip, None) is None
    assert views.alternatives_view(queued.trip, {"options": {"hotels": []}}) is None


def test_alternatives_are_editable_only_while_pending():
    pending = pending_trip()
    assert views.alternatives_view(pending.trip, pending.itinerary)["editable"] is True
    booked = docs.finished_trip(USER)
    assert views.alternatives_view(booked.trip, booked.itinerary)["editable"] is False


def test_the_sample_plan_lists_its_single_options_as_selected():
    bundle = pending_trip()
    alt = views.alternatives_view(bundle.trip, bundle.itinerary)
    assert alt["currency"] == "INR" and alt["budget"] == 60000 and alt["travellers"] == 2
    only = alt["hotels"]["options"][0]
    assert only["selected"] is True and alt["hotels"]["selected_id"] == only["id"]
    assert only["price_difference"] == 0 and only["within_budget"] is True
    assert alt["flights"]["outbound"]["selected_id"] == alt["flights"]["outbound"]["options"][0]["id"]


def test_the_views_do_not_mutate_the_documents():
    bundle = pending_trip()
    before = copy.deepcopy((bundle.trip, bundle.itinerary))
    views.workflow_view(bundle.trip, bundle.itinerary, bundle.bookings, detail=True)
    views.alternatives_view(bundle.trip, bundle.itinerary)
    views.tasks_view(bundle.trip, bundle.itinerary, bundle.bookings)
    assert (bundle.trip, bundle.itinerary) == before


# --- the PDF of a plan that is not booked yet -----------------------------------------------------------------------------


def test_the_pdf_of_a_pending_plan_says_not_booked_yet_and_claims_nothing():
    from agentflow.reports.pdf import render_trip_pdf_bytes
    from tests.unit.test_pdf import pdf_text

    bundle = pending_trip()
    text = pdf_text(render_trip_pdf_bytes(bundle.trip, bundle.itinerary, bundle.bookings))
    assert "Not booked yet. Review the plan, then book it when you are happy." in text
    assert "SANDBOX BOOKING" not in text and "Bookings marked SANDBOX" not in text
    assert "No flight was booked." not in text


def test_the_pdf_of_a_booked_plan_is_as_before():
    from agentflow.reports.pdf import render_trip_pdf_bytes
    from tests.unit.test_pdf import pdf_text

    bundle = docs.finished_trip(USER)
    text = pdf_text(render_trip_pdf_bytes(bundle.trip, bundle.itinerary, bundle.bookings))
    assert "SANDBOX BOOKING" in text and "Not booked yet" not in text
