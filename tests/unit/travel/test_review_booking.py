"""Review before booking, at the level of the agents.

With `REVIEW_BEFORE_BOOKING` on, the booking step books nothing and says so, cleanly; the checks
and the written plan treat that as "nothing booked yet". The same `run_booking` still books when the
traveller presses Book (`on_demand=True`), behind every refusal and every sandbox guard.
"""

from __future__ import annotations

import pytest

from agentflow.agents.base import AgentResult
from agentflow.agents.booking import (
    PENDING_MESSAGE,
    pending_result,
    plan_refusal,
    run_booking,
)
from agentflow.agents.itinerary import run_itinerary
from agentflow.agents.travel_response import run_travel_response
from agentflow.agents.verification import run_verification
from agentflow.config import get_settings
from tests.conftest import insert_user
from tests.unit.travel.conftest import (
    ScriptedApprovals,
    make_trip,
    run_upstream,
    trip_result,
)


async def plan(make_ctx, trip=None) -> tuple[dict, AgentResult]:
    upstream = await run_upstream(make_ctx, trip)
    ctx = make_ctx(agent="itinerary_agent", task_id=5, deps=upstream, upstream={1: trip_result(trip)})
    return upstream, await run_itinerary(ctx)


@pytest.fixture
async def user_id(indexed_db):
    return await insert_user(indexed_db, "Asha Rao", "asha@test.com")


@pytest.fixture
def review(set_settings):
    set_settings(review_before_booking=True)


# --- the pending result ----------------------------------------------------------------------------


def test_the_pending_result_is_clean():
    result = pending_result()
    assert result.status == "success"
    assert result.summary == PENDING_MESSAGE == "Not booked yet. Review the plan, then book it when you are happy."
    assert result.warnings == [] and result.claims == [] and result.sources == []
    assert result.data == {
        "kind": "booking",
        "sandbox": True,
        "status": "pending",
        "flight": {"status": "pending", "message": "Not booked yet."},
        "hotel": {"status": "pending", "message": "Not booked yet."},
        "notes": [],
    }


async def test_review_mode_books_nothing_and_asks_nobody(make_ctx, travel, indexed_db, user_id, review):
    _upstream, itinerary = await plan(make_ctx)
    searched = travel.count("flight_booking.find_offers")  # the flight search checked availability
    approvals = ScriptedApprovals(True)
    ctx = make_ctx(agent="booking_agent", task_id=6, deps={5: itinerary}, user_id=user_id, approvals=approvals)
    result = await run_booking(ctx)

    assert result.data["status"] == "pending"
    assert travel.count("flight_booking.find_offers") == searched
    assert travel.count("flight_booking.create_order") == 0
    assert travel.count("hotels.book") == 0
    assert approvals.requests == []
    assert await indexed_db.bookings.count_documents({}) == 0


async def test_review_mode_is_pending_even_for_a_plan_that_could_not_be_booked(
    make_ctx, travel, review, user_id
):
    """Over budget or not, the step only says "not booked yet"; the reason shows when Book is pressed."""
    _upstream, itinerary = await plan(make_ctx, make_trip(budget=9000.0))
    assert itinerary.data["budget"]["within_budget"] is False
    ctx = make_ctx(agent="booking_agent", task_id=6, deps={5: itinerary}, user_id=user_id)
    assert (await run_booking(ctx)).data["status"] == "pending"


async def test_review_off_books_in_the_run_as_before(make_ctx, travel, user_id, set_settings):
    set_settings(review_before_booking=False, auto_book=True)
    _upstream, itinerary = await plan(make_ctx)
    ctx = make_ctx(agent="booking_agent", task_id=6, deps={5: itinerary}, user_id=user_id)
    result = await run_booking(ctx)
    assert result.data["status"] == "booked"
    assert travel.count("flight_booking.create_order") == 1


async def test_review_off_with_auto_book_off_still_asks_for_approval(make_ctx, travel, user_id, set_settings):
    set_settings(review_before_booking=False, auto_book=False)
    _upstream, itinerary = await plan(make_ctx)
    approvals = ScriptedApprovals(False)
    ctx = make_ctx(agent="booking_agent", task_id=6, deps={5: itinerary}, user_id=user_id, approvals=approvals)
    result = await run_booking(ctx)
    assert [tool for _wf, tool, _args in approvals.requests] == ["book_trip"]
    assert result.data["status"] == "skipped"


# --- on demand: the traveller pressed Book ---------------------------------------------------------------


async def test_on_demand_books_even_in_review_mode_and_needs_no_approval(
    make_ctx, travel, indexed_db, user_id, review, set_settings
):
    set_settings(review_before_booking=True, auto_book=False)  # the click is the approval
    _upstream, itinerary = await plan(make_ctx)
    approvals = ScriptedApprovals(False)
    ctx = make_ctx(agent="booking_agent", task_id=6, deps={5: itinerary}, user_id=user_id, approvals=approvals)
    result = await run_booking(ctx, on_demand=True)

    assert result.data["status"] == "booked"
    assert approvals.requests == []
    assert travel.count("flight_booking.create_order") == 1 and travel.count("hotels.book") == 1
    assert await indexed_db.bookings.count_documents({"status": "confirmed"}) == 2


async def test_on_demand_keeps_every_refusal(make_ctx, travel, indexed_db, user_id, review):
    _upstream, itinerary = await plan(make_ctx, make_trip(budget=9000.0))
    ctx = make_ctx(agent="booking_agent", task_id=6, deps={5: itinerary}, user_id=user_id)
    result = await run_booking(ctx, on_demand=True)
    assert result.data["status"] == "skipped"
    assert "over budget by INR" in result.data["flight"]["message"]
    assert travel.count("flight_booking.create_order") == 0
    assert await indexed_db.bookings.count_documents({}) == 0


async def test_on_demand_keeps_the_sandbox_guard(make_ctx, travel, indexed_db, user_id, review, set_settings):
    _upstream, itinerary = await plan(make_ctx)
    searched = travel.count("flight_booking.find_offers")
    set_settings(duffel_api_token="duffel_live_not_a_sandbox_key")
    ctx = make_ctx(agent="booking_agent", task_id=6, deps={5: itinerary}, user_id=user_id)
    result = await run_booking(ctx, on_demand=True)
    assert result.data["status"] == "skipped"
    assert "TRAVEL_SANDBOX_ONLY is on" in result.data["flight"]["message"]
    assert travel.count("flight_booking.find_offers") == searched
    assert travel.count("flight_booking.create_order") == 0
    assert await indexed_db.bookings.count_documents({}) == 0


async def test_plan_refusal_is_the_one_rule_book_for_the_step_and_the_route(make_ctx, review):
    _upstream, itinerary = await plan(make_ctx)
    data = itinerary.data
    trip = make_trip()
    settings = get_settings()
    assert plan_refusal(data, trip, settings) is None

    over = {**data, "budget": {**data["budget"], "within_budget": False, "remaining": -1200}}
    assert plan_refusal(over, trip, settings).reason == "Nothing was booked: the plan is over budget by INR 1,200."

    unchecked = {**data, "budget": {**data["budget"], "within_budget": None}}
    assert "no budget check" in plan_refusal(unchecked, trip, settings).reason

    empty = {**data, "flight": None, "hotel": None}
    assert plan_refusal(empty, trip, settings).reason.startswith("There is no flight or hotel in the plan")

    one_way = {**data, "flight": {"outbound": data["flight"]["outbound"], "inbound": None}, "hotel": None}
    assert "a round trip needs both" in plan_refusal(one_way, trip, settings).reason

    assert plan_refusal(data, trip, settings, cancelled=True).reason.startswith("The trip was cancelled")


async def test_plan_refusal_marks_the_safety_rules_for_the_audit_log(make_ctx, review, set_settings):
    _upstream, itinerary = await plan(make_ctx)
    set_settings(liteapi_api_key="live_not_a_sandbox_key")
    refusal = plan_refusal(itinerary.data, make_trip(), get_settings())
    assert refusal.audit is True and "LiteAPI key is not a sandbox key" in refusal.reason


# --- verification and the answer treat pending as "nothing booked yet" ---------------------------------------------


async def checked_and_written(make_ctx, user_id):
    upstream, itinerary = await plan(make_ctx)
    pending = pending_result()
    deps = {**upstream, 5: itinerary, 6: pending}
    verification = await run_verification(
        make_ctx(agent="verification_agent", task_id=7, deps={k: deps[k] for k in (2, 3, 4, 5, 6)}, user_id=user_id)
    )
    answer = await run_travel_response(
        make_ctx(
            agent="response_agent",
            task_id=8,
            deps={1: trip_result(), **deps, 7: verification},
            user_id=user_id,
        )
    )
    return verification, answer


async def test_verification_finds_nothing_wrong_with_a_pending_booking(make_ctx, user_id):
    verification, _answer = await checked_and_written(make_ctx, user_id)
    assert all(verification.data.checks.values()), verification.data.checks
    assert verification.data.issues == []
    assert verification.warnings == []


async def test_the_answer_makes_no_booking_claim_for_a_pending_booking(make_ctx, user_id):
    _verification, answer = await checked_and_written(make_ctx, user_id)
    text = answer.summary
    assert "## Bookings\nNot booked yet. Review the plan, then book it when you are happy." in text
    assert "not booked yet; review the plan, then book it when you are happy." in text
    assert "SANDBOX" not in text and "unconfirmed" not in text and "skipped" not in text.lower()
    assert answer.warnings == []
    assert "Verification did not complete" not in text
