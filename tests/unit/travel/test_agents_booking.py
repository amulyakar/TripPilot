import asyncio
import json
from pathlib import Path

import pytest

from agentflow.agents.base import AgentResult
from agentflow.agents.booking import MAX_OFFER_ATTEMPTS, candidate_offers, closest_offer, run_booking
from agentflow.agents.itinerary import run_itinerary
from agentflow.agents.verification import _ACTION_PATTERNS
from agentflow.travel.models import ProviderResponse
from tests.conftest import insert_user
from tests.unit.travel.conftest import (
    ScriptedApprovals,
    assert_claims_have_evidence,
    make_trip,
    run_upstream,
    trip_result,
)

SAMPLE = json.loads(
    (Path(__file__).resolve().parents[2] / "fixtures" / "travel" / "sample_booking.json").read_text(encoding="utf-8")
)


async def plan(make_ctx, trip=None, providers=None) -> AgentResult:
    """The real itinerary for the trip, as the booking task receives it."""
    upstream = await run_upstream(make_ctx, trip, providers=providers)
    ctx = make_ctx(
        agent="itinerary_agent", task_id=5, deps=upstream, upstream={1: trip_result(trip)}, providers=providers
    )
    return await run_itinerary(ctx)


async def book(make_ctx, itinerary, **kwargs):
    ctx = make_ctx(agent="booking_agent", task_id=6, deps={5: itinerary}, **kwargs)
    return ctx, await run_booking(ctx)


@pytest.fixture
async def user_id(indexed_db):
    return await insert_user(indexed_db, "Asha Rao", "asha@test.com")


TRIP_ID = "wf-travel-0001"


async def row(db, kind, trip_id=TRIP_ID):
    return await db.bookings.find_one({"trip_id": trip_id, "kind": kind})


async def attempts(db, kind, outcome=None, trip_id=TRIP_ID):
    """The offers tried for one leg, from the booking record itself."""
    record = await row(db, kind, trip_id)
    return [a for a in (record or {}).get("attempts", []) if outcome is None or a["outcome"] == outcome]


def assert_never_claims_a_booking(result: AgentResult) -> None:
    haystack = " ".join([result.summary] + [c.text for c in result.claims])
    assert not any(p.search(haystack) for p in _ACTION_PATTERNS), haystack


# --- the happy path -------------------------------------------------------------------------


async def test_books_the_flight_and_the_hotel(make_ctx, travel, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    ctx, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.status == "success"
    data = result.data
    assert data["kind"] == "booking" and data["status"] == "booked" and data["sandbox"] is True
    assert data["flight"]["status"] == "booked"
    assert data["flight"]["reference"].startswith("SBX")
    assert data["flight"]["order_id"].startswith("ord_")
    assert data["hotel"]["status"] == "booked"
    assert data["hotel"]["confirmation_code"].startswith("HCN-")
    assert data["hotel"]["hotel_name"] == "Seaside Residency Candolim"
    assert travel.count("flight_booking.create_order") == 1
    assert travel.count("hotels.book") == 1


async def test_output_has_the_sample_shape(make_ctx, user_id):
    itinerary = await plan(make_ctx)
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    data = result.data
    assert list(data) == list(SAMPLE)
    assert set(data["flight"]) == set(SAMPLE["flight"])
    assert set(data["hotel"]) == set(SAMPLE["hotel"])
    assert "sandbox_booking" not in data["hotel"]
    assert set(data["flight"]["slices"][0]) == set(SAMPLE["flight"]["slices"][0])


async def test_the_booking_records_keep_the_offers_tried_and_no_passenger_details(make_ctx, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    await book(make_ctx, itinerary, user_id=user_id)
    flight, hotel = await row(indexed_db, "flight"), await row(indexed_db, "hotel")
    for record in (flight, hotel):
        assert record["status"] == "confirmed" and record["sandbox"] is True
        assert [a["outcome"] for a in record["attempts"]] == ["ok"]
        assert record["attempts"][0]["offer_id"] and record["attempts"][0]["message"] is None
        assert record["booked_at"] is not None and record["cancelled_at"] is None
    assert flight["reference"]["code"].startswith("SBX") and flight["reference"]["provider_order_id"].startswith("ord_")
    assert hotel["reference"]["confirmation_code"].startswith("HCN-")
    # Names are kept (who travels); contact and identity details are not.
    dumped = json.dumps({k: v for k, v in flight.items() if k != "_id"}, default=str).lower()
    for private in ("asha@test.com", "born_on", "phone", "1995-01-01", "+9199"):
        assert private not in dumped


async def test_booking_records_exist_per_leg(make_ctx, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    ctx, _ = await book(make_ctx, itinerary, user_id=user_id)
    rows = {d["kind"]: d for d in await indexed_db.bookings.find({"trip_id": ctx.workflow_id}).to_list(10)}
    assert set(rows) == {"flight", "hotel"}
    assert rows["flight"]["provider"] == "duffel" and rows["hotel"]["provider"] == "liteapi"
    for record in rows.values():
        assert record["status"] == "confirmed" and record["sandbox"] is True
        assert record["user_id"] == user_id and record["schema_version"] == 2
        assert record["price"]["amount"] is not None and record["price"]["currency"]
        assert record["created_at"] and record["source_url"].startswith("https://")
        assert [t["given_name"] for t in record["travellers"]] == ["Asha", "Traveller"]
        # The lead is the account holder; the companion's name is invented.
        assert [t["is_placeholder"] for t in record["travellers"]] == [False, True]
    assert rows["flight"]["flight"]["slices"] and rows["flight"]["hotel"] is None
    assert rows["hotel"]["flight"] is None
    assert rows["hotel"]["hotel"]["name"] == "Seaside Residency Candolim"
    assert rows["hotel"]["hotel"]["nights"] == 4 and rows["hotel"]["hotel"]["checkin"]
    assert rows["hotel"]["reference"]["code"] and rows["hotel"]["reference"]["provider_order_id"] is None


async def test_claims_cite_the_provider_record_and_follow_the_booked_pattern(make_ctx, user_id):
    itinerary = await plan(make_ctx)
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert [s.source_number for s in result.sources] == [601, 602]
    assert_claims_have_evidence(result)
    assert len(result.claims) == 2
    flight, hotel = result.claims
    assert flight.text.startswith("Booked flight DEL to GOI") and "with reference SBX" in flight.text
    assert hotel.text.startswith("Booked hotel Seaside Residency Candolim") and "confirmation code HCN-" in hotel.text
    assert result.sources[0].url.startswith("https://api.duffel.com/air/orders/ord_")
    assert result.sources[1].url.startswith("https://")


async def test_travellers_are_the_account_holder_plus_placeholders(make_ctx, travel, user_id):
    itinerary = await plan(make_ctx)
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    travellers = travel.calls_to("flight_booking.create_order")[0][0][1]
    assert [(t.given_name, t.family_name) for t in travellers] == [("Asha", "Rao"), ("Traveller", "Two")]
    assert all(t.email == "asha@test.com" and t.is_placeholder for t in travellers)
    assert travel.calls_to("flight_booking.find_offers")[-1][0][4] == 2  # passengers
    assert len(travel.calls_to("hotels.book")[0][0][1]) == 2
    assert any("Asha Rao" in w and "placeholders" in w for w in result.warnings)
    assert any("Traveller 2 is a placeholder" in w for w in result.warnings)
    assert any("Date of birth" in n for n in result.data["notes"])


async def test_a_missing_account_uses_a_placeholder_holder_and_says_so(make_ctx):
    itinerary = await plan(make_ctx)
    _, result = await book(make_ctx, itinerary, user_id="000000000000000000000000")
    assert result.data["status"] == "booked"
    assert any("account holder's name or email was not found" in w for w in result.warnings)


async def test_the_offer_closest_to_the_chosen_outbound_is_booked(make_ctx, travel, user_id):
    itinerary = await plan(make_ctx)
    await book(make_ctx, itinerary, user_id=user_id)
    offer = travel.calls_to("flight_booking.create_order")[0][0][0]
    # IndiGo leaves at 06:15; the sandbox offers leave at 06:10, 09:45 and 18:00.
    assert offer["slices"][0]["flight_number"] == "ZZ 1001"
    assert offer["total_amount"] != min(190.0, 197.5, 206.4)  # not simply the cheapest


def test_closest_offer_ties_go_to_the_cheaper_one():
    offers = [
        {"offer_id": "dear", "total_amount": 500, "slices": [{"departing_at": "2030-01-01T06:00:00"}]},
        {"offer_id": "cheap", "total_amount": 300, "slices": [{"departing_at": "2030-01-01T06:00:00"}]},
        {"offer_id": "far", "total_amount": 100, "slices": [{"departing_at": "2030-01-01T12:00:00"}]},
    ]
    assert closest_offer(offers, "2030-01-01T06:00")["offer_id"] == "cheap"


def test_closest_offer_with_unreadable_times_takes_the_cheapest():
    offers = [{"offer_id": "a", "total_amount": 9, "slices": []}, {"offer_id": "b", "total_amount": 3, "slices": []}]
    assert closest_offer(offers, "2030-01-01T06:00")["offer_id"] == "b"


async def test_fresh_offers_are_requested_for_the_trips_dates(make_ctx, travel, user_id):
    itinerary = await plan(make_ctx)
    travel.reset_counts()
    await book(make_ctx, itinerary, user_id=user_id)
    trip = itinerary.data["trip"]
    args, _ = travel.calls_to("flight_booking.find_offers")[0]
    assert args == ("DEL", "GOI", trip["depart_date"], trip["return_date"], 2)


# --- the sandbox guard ---------------------------------------------------------------------------


async def test_a_live_duffel_key_refuses_everything(make_ctx, travel, indexed_db, set_settings, user_id):
    itinerary = await plan(make_ctx)
    travel.reset_counts()
    set_settings(duffel_api_token="duffel_live_abc123")
    ctx, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["status"] == "skipped"
    assert "sandbox" in result.warnings[0].lower() and "Duffel" in result.warnings[0]
    assert "duffel_live_abc123" not in json.dumps(result.to_dict())
    assert travel.count("flight_booking.create_order") == 0
    assert travel.count("flight_booking.find_offers") == 0
    assert travel.count("hotels.book") == 0
    assert await indexed_db.bookings.count_documents({}) == 0
    assert await indexed_db.audit_log.count_documents({"event": "booking_refused"}) == 1


async def test_a_live_liteapi_key_refuses_the_flight_too(make_ctx, travel, indexed_db, set_settings, user_id):
    itinerary = await plan(make_ctx)
    travel.reset_counts()
    set_settings(liteapi_api_key="prod_live_key")
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["status"] == "skipped"
    assert travel.count("flight_booking.create_order") == 0 and travel.count("hotels.book") == 0
    assert await indexed_db.bookings.count_documents({}) == 0


async def test_a_missing_hotel_key_only_matters_when_a_hotel_is_in_the_plan(make_ctx, travel, set_settings, user_id):
    travel.fail("hotels")  # no hotel in the plan
    itinerary = await plan(make_ctx, providers=travel)
    travel.heal("hotels")
    set_settings(liteapi_api_key="")
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["flight"]["status"] == "booked"
    assert result.data["hotel"]["status"] == "skipped"
    assert result.data["status"] == "booked"


async def test_sandbox_only_off_with_live_keys_still_refuses_placeholder_travellers(
    make_ctx, travel, set_settings, indexed_db, user_id
):
    itinerary = await plan(make_ctx)
    travel.reset_counts()
    set_settings(travel_sandbox_only=False, duffel_api_token="duffel_live_abc123")
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["status"] == "skipped"
    assert "placeholder" in result.warnings[0]
    assert travel.count("flight_booking.create_order") == 0
    assert await indexed_db.bookings.count_documents({}) == 0


async def test_the_guard_is_checked_again_right_before_the_provider_call(
    make_ctx, travel, set_settings, indexed_db, user_id
):
    itinerary = await plan(make_ctx)
    travel.reset_counts()

    # The key goes live after the first guard has passed, as a refactor or a
    # config reload could make it.
    real_claim = __import__("agentflow.db.repositories.bookings", fromlist=["claim"]).claim

    async def claim_then_go_live(*args, **kwargs):
        outcome = await real_claim(*args, **kwargs)
        set_settings(duffel_api_token="duffel_live_abc123")
        return outcome

    import agentflow.agents.booking as booking_module

    original = booking_module.booking_repo.claim
    booking_module.booking_repo.claim = claim_then_go_live
    try:
        _, result = await book(make_ctx, itinerary, user_id=user_id)
    finally:
        booking_module.booking_repo.claim = original
    assert result.data["flight"]["status"] == "skipped"
    assert travel.count("flight_booking.create_order") == 0
    assert travel.count("flight_booking.find_offers") == 0
    # The claim was released, so a later, legitimate attempt is possible.
    row = await indexed_db.bookings.find_one({"kind": "flight"})
    assert row["status"] == "failed"


async def test_a_live_mode_order_is_never_presented_as_a_sandbox_booking(make_ctx, travel, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    def live_order(offer, travellers):
        return ProviderResponse(
            ok=True,
            data={
                "order_id": "ord_live_1", "booking_reference": "LIVE01", "total_amount": 10,
                "currency": "GBP", "live_mode": True, "slices": [], "passengers": [],
            },
            sandbox=False,
        )

    travel.script("flight_booking.create_order", live_order)
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["flight"]["status"] == "failed"
    assert "live-mode order" in result.data["flight"]["message"]
    assert result.data["sandbox"] is False
    assert result.claims == []
    assert result.data["hotel"]["status"] == "skipped" and travel.count("hotels.book") == 0
    # The order exists, so the record says so, as a real order and not as a sandbox one,
    # and the attempt that produced it is marked as an error.
    record = await row(indexed_db, "flight")
    assert record["status"] == "confirmed" and record["sandbox"] is False
    assert [a["outcome"] for a in record["attempts"]] == ["error"]
    assert "live-mode order" in record["attempts"][0]["message"]
    assert_never_claims_a_booking(result)


# --- the other gates --------------------------------------------------------------------------------


async def test_over_budget_books_nothing(make_ctx, travel, indexed_db, user_id):
    itinerary = await plan(make_ctx, make_trip(budget=15000.0))
    assert itinerary.data["budget"]["within_budget"] is False
    travel.reset_counts()
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["status"] == "skipped"
    assert "over budget" in result.data["flight"]["message"]
    assert travel.count("flight_booking.create_order") == 0 and travel.count("hotels.book") == 0
    assert await indexed_db.bookings.count_documents({}) == 0
    assert_never_claims_a_booking(result)


async def test_a_plan_with_no_budget_check_books_nothing(make_ctx, travel, user_id):
    itinerary = await plan(make_ctx)
    itinerary.data["budget"] = None
    travel.reset_counts()
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["status"] == "skipped"
    assert travel.count("flight_booking.create_order") == 0


async def test_cancelled_books_nothing(make_ctx, travel, user_id):
    itinerary = await plan(make_ctx)
    travel.reset_counts()
    _, result = await book(make_ctx, itinerary, user_id=user_id, cancelled=lambda: True)
    assert result.data["status"] == "skipped"
    assert "cancelled" in result.warnings[0]
    assert travel.count("flight_booking.create_order") == 0
    assert_never_claims_a_booking(result)


async def test_no_flight_and_no_hotel_means_nothing_to_book(make_ctx, travel, user_id):
    travel.fail("flight_search", "hotels")
    itinerary = await plan(make_ctx, providers=travel)
    travel.heal()
    travel.reset_counts()
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["status"] == "skipped"
    assert "nothing to book" in result.warnings[0]
    assert travel.count("flight_booking.create_order") == 0
    assert_never_claims_a_booking(result)


async def test_no_itinerary_fails(make_ctx):
    ctx = make_ctx(agent="booking_agent", task_id=6)
    assert (await run_booking(ctx)).status == "failed"


async def test_booking_providers_not_configured_skip_the_legs(make_ctx, travel, user_id):
    itinerary = await plan(make_ctx)
    travel.make_unavailable("flight_booking", "hotels")
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["status"] == "skipped"
    assert result.data["flight"]["status"] == "skipped" and result.data["hotel"]["status"] == "skipped"
    assert_never_claims_a_booking(result)


# --- idempotency ------------------------------------------------------------------------------------


async def test_running_twice_books_once(make_ctx, travel, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    travel.reset_counts()
    _, first = await book(make_ctx, itinerary, user_id=user_id)
    _, second = await book(make_ctx, itinerary, user_id=user_id)
    assert travel.count("flight_booking.create_order") == 1
    assert travel.count("hotels.book") == 1
    assert await indexed_db.bookings.count_documents({"trip_id": TRIP_ID}) == 2  # flight + hotel
    assert second.data["status"] == "booked"
    assert second.data["flight"]["reference"] == first.data["flight"]["reference"]
    assert second.data["hotel"]["confirmation_code"] == first.data["hotel"]["confirmation_code"]
    assert "nothing was booked again" in second.data["flight"]["message"]
    # No new attempts were recorded: the second delivery never reached a provider.
    assert [len(await attempts(indexed_db, kind)) for kind in ("flight", "hotel")] == [1, 1]


async def test_concurrent_deliveries_of_the_same_task_book_once(make_ctx, travel, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    travel.reset_counts()
    results = await asyncio.gather(
        *[run_booking(make_ctx(agent="booking_agent", task_id=6, deps={5: itinerary}, user_id=user_id)) for _ in range(3)]
    )
    assert travel.count("flight_booking.create_order") == 1
    assert travel.count("hotels.book") == 1
    assert await indexed_db.bookings.count_documents({}) == 2
    assert sum(1 for r in results if r.data["flight"]["message"].startswith("Booked in the Duffel")) == 1


async def test_a_second_trip_may_book_again(make_ctx, travel, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    travel.reset_counts()
    await book(make_ctx, itinerary, user_id=user_id, workflow_id="wf-a")
    await book(make_ctx, itinerary, user_id=user_id, workflow_id="wf-b")
    assert travel.count("flight_booking.create_order") == 2


async def test_the_database_itself_refuses_a_duplicate_leg(indexed_db, user_id):
    from datetime import UTC, datetime

    from pymongo.errors import DuplicateKeyError

    from agentflow.db.repositories.bookings import claim

    won, _ = await claim(indexed_db, trip_id="t1", user_id=user_id, kind="flight", provider="duffel", sandbox=True)
    assert won
    with pytest.raises(DuplicateKeyError):
        await indexed_db.bookings.insert_one(
            {"trip_id": "t1", "user_id": user_id, "kind": "flight", "provider": "duffel",
             "status": "pending", "sandbox": True, "created_at": datetime.now(UTC)}
        )
    won, _ = await claim(indexed_db, trip_id="t1", user_id=user_id, kind="hotel", provider="liteapi", sandbox=True)
    assert won


async def test_a_failed_attempt_may_be_retried(make_ctx, travel, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    travel.script("flight_booking.create_order", [ProviderResponse(ok=False, warnings=["offer expired"]), ])
    _, first = await book(make_ctx, itinerary, user_id=user_id)
    assert first.data["flight"]["status"] == "failed"
    travel.heal()
    travel.script("flight_booking.create_order", lambda offer, travellers: __import__("tests.fakes.travel", fromlist=["x"])._ok(
        {"order_id": "ord_retry", "booking_reference": "RETRY1", "total_amount": 1, "currency": "GBP",
         "live_mode": False, "slices": [], "passengers": []}, sandbox=True, source_url="https://api.duffel.com/air/orders/ord_retry"))
    _, second = await book(make_ctx, itinerary, user_id=user_id)
    assert second.data["flight"]["status"] == "booked" and second.data["flight"]["reference"] == "RETRY1"
    assert await indexed_db.bookings.count_documents({"kind": "flight"}) == 1
    # Every offer the failed run tried stays on the record next to the one that worked.
    assert [a["outcome"] for a in await attempts(indexed_db, "flight")] == ["error"] * MAX_OFFER_ATTEMPTS + ["ok"]
    assert "offer expired" in (await attempts(indexed_db, "flight", "error"))[0]["message"]


async def test_an_unfinished_attempt_is_never_repeated(make_ctx, travel, indexed_db, user_id):
    # A `pending` record means a provider call may have succeeded before the
    # process died. Booking again could charge twice, so it waits for a human.
    itinerary = await plan(make_ctx)
    travel.reset_counts()
    from agentflow.db.repositories.bookings import claim

    await claim(indexed_db, trip_id=TRIP_ID, user_id=user_id, kind="flight", provider="duffel", sandbox=True)
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["flight"]["status"] == "skipped"
    assert "avoid booking twice" in result.data["flight"]["message"]
    assert travel.count("flight_booking.create_order") == 0
    assert result.data["hotel"]["status"] == "skipped"  # not booked without its flight


# --- approval ---------------------------------------------------------------------------------------------


async def test_auto_book_off_waits_for_approval_then_books(make_ctx, travel, set_settings, user_id):
    itinerary = await plan(make_ctx)
    set_settings(auto_book=False)
    approvals = ScriptedApprovals(True)
    ctx, result = await book(make_ctx, itinerary, user_id=user_id, approvals=approvals)
    assert len(approvals.requests) == 1
    workflow_id, tool, args = approvals.requests[0]
    assert (workflow_id, tool) == ("wf-travel-0001", "book_trip")
    assert "DEL to GOI" in args["flight"] and "Seaside Residency Candolim" in args["hotel"]
    assert args["sandbox"] is True
    assert result.data["status"] == "booked"


async def test_auto_book_on_never_asks(make_ctx, user_id):
    itinerary = await plan(make_ctx)
    approvals = ScriptedApprovals(True)
    await book(make_ctx, itinerary, user_id=user_id, approvals=approvals)
    assert approvals.requests == []


async def test_denial_skips_booking_and_is_recorded(make_ctx, travel, set_settings, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    set_settings(auto_book=False)
    travel.reset_counts()
    _, result = await book(make_ctx, itinerary, user_id=user_id, approvals=ScriptedApprovals(False))
    assert result.data["status"] == "skipped"
    assert "not approved" in result.warnings[0]
    assert travel.count("flight_booking.create_order") == 0 and travel.count("hotels.book") == 0
    assert await indexed_db.bookings.count_documents({}) == 0
    denied = await indexed_db.audit_log.find({"event": "booking_denied"}).to_list(5)
    assert len(denied) == 1 and denied[0]["trip_id"] == "wf-travel-0001" and denied[0]["user_id"] == user_id
    assert_never_claims_a_booking(result)


async def test_no_approval_channel_counts_as_denied(make_ctx, travel, set_settings, user_id):
    itinerary = await plan(make_ctx)
    set_settings(auto_book=False)
    travel.reset_counts()
    _, result = await book(make_ctx, itinerary, user_id=user_id, approvals=None)
    assert result.data["status"] == "skipped"
    assert travel.count("flight_booking.create_order") == 0


async def test_cancelling_during_the_approval_wait_books_nothing(make_ctx, travel, set_settings, user_id):
    itinerary = await plan(make_ctx)
    set_settings(auto_book=False)
    travel.reset_counts()
    state = {"cancelled": False}

    class CancelsWhileAsking:
        async def request(self, workflow_id, tool, args):
            state["cancelled"] = True
            return True

    _, result = await book(
        make_ctx, itinerary, user_id=user_id, approvals=CancelsWhileAsking(), cancelled=lambda: state["cancelled"]
    )
    assert result.data["status"] == "skipped"
    assert travel.count("flight_booking.create_order") == 0


# --- partial and failed outcomes, reported truthfully ---------------------------------------------------------


async def test_partial_success_is_reported_as_partial(make_ctx, travel, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    travel.fail("hotels.book", message="LiteAPI prebook expired")
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    data = result.data
    assert data["status"] == "partial"
    assert data["flight"]["status"] == "booked" and data["hotel"]["status"] == "failed"
    assert "prebook expired" in data["hotel"]["message"]
    # Only the booking that happened is claimed.
    assert [c.text.split(" ")[1] for c in result.claims] == ["flight"]
    assert [s.source_number for s in result.sources] == [601]
    assert result.summary.startswith("Partly done")
    assert any("prebook expired" in w for w in result.warnings)
    assert result.status == "success"  # the executor would discard a failed task's payload
    flight_row = await indexed_db.bookings.find_one({"kind": "flight"})
    hotel_row = await indexed_db.bookings.find_one({"kind": "hotel"})
    assert flight_row["status"] == "confirmed" and hotel_row["status"] == "failed"
    assert [a["outcome"] for a in flight_row["attempts"]] == ["ok"]
    assert [a["outcome"] for a in hotel_row["attempts"]] == ["error"]
    assert "prebook expired" in hotel_row["attempts"][0]["message"]
    assert await indexed_db.audit_log.count_documents({"event": "booking_confirmed"}) == 1
    assert await indexed_db.audit_log.count_documents({"event": "booking_failed"}) == 1


async def test_a_failed_flight_means_no_hotel_is_booked_either(make_ctx, travel, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    travel.fail("flight_booking.create_order", message="sold out")
    travel.reset_counts()
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    data = result.data
    assert data["status"] == "failed"
    assert data["flight"]["status"] == "failed" and "sold out" in data["flight"]["message"]
    assert data["hotel"]["status"] == "skipped" and "half arranged" in data["hotel"]["message"]
    assert travel.count("hotels.book") == 0
    assert result.claims == [] and result.sources == []
    assert_never_claims_a_booking(result)
    assert await indexed_db.bookings.count_documents({"status": "confirmed"}) == 0
    # Every offer tried is on the record, none hidden: one error attempt per offer.
    assert travel.count("flight_booking.create_order") == MAX_OFFER_ATTEMPTS
    assert len(await attempts(indexed_db, "flight", "error")) == MAX_OFFER_ATTEMPTS
    assert (await row(indexed_db, "flight"))["status"] == "failed"
    assert await row(indexed_db, "hotel") is None


FAILED_OFFER = ProviderResponse(
    ok=False, warnings=["The airline responded with an internal_error error. (HTTP 502)"]
)


def fallback_order(reference="FALLBK"):
    return ProviderResponse(
        ok=True,
        sandbox=True,
        source_url="https://api.duffel.com/air/orders/ord_fallback0001",
        data={
            "order_id": "ord_fallback0001",
            "booking_reference": reference,
            "total_amount": 190.0,
            "currency": "GBP",
            "live_mode": False,
            "slices": [],
            "passengers": [{"given_name": "Asha", "family_name": "Rao"}],
        },
    )


async def test_a_partner_airline_failure_falls_back_to_another_offer(make_ctx, travel, indexed_db, user_id):
    # A real run got HTTP 502 from a partner airline's sandbox and booked nothing.
    itinerary = await plan(make_ctx)
    travel.script("flight_booking.create_order", [FAILED_OFFER, fallback_order()])
    travel.reset_counts()
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    data = result.data
    assert data["status"] == "booked" and data["flight"]["reference"] == "FALLBK"
    assert travel.count("flight_booking.create_order") == 2
    assert any("trying another offer" in w for w in result.warnings)
    assert [a["outcome"] for a in await attempts(indexed_db, "flight")] == ["error", "ok"]
    assert "internal_error" in (await attempts(indexed_db, "flight", "error"))[0]["message"]
    # Only the booking that happened is claimed.
    assert [c.text for c in result.claims if "flight" in c.text] and "FALLBK" in result.claims[0].text


async def test_verification_does_not_ask_a_model_to_second_guess_a_trip(make_ctx, fake_groq, user_id):
    # A real run had a model flag a correctly cited booking as "no evidence" and
    # correct arithmetic as a "contradiction", downgrading a clean plan.
    from agentflow.agents.verification import TRIP_REVIEW_NOTE, run_verification

    itinerary = await plan(make_ctx)
    _, booking = await book(make_ctx, itinerary, user_id=user_id)
    fake_groq.respond_structured("verification", {"review": "bad", "issues": ["Invented problem"]})
    ctx = make_ctx(agent="verification_agent", task_id=7, deps={5: itinerary, 6: booking})
    result = await run_verification(ctx)
    assert fake_groq.structured_calls("verification") == []  # the model was never asked
    assert result.data.issues == [] and result.data.review == TRIP_REVIEW_NOTE
    assert all(result.data.checks.values())
    assert not any("Invented problem" in w for w in result.warnings)


def _offer(offer_id, departs, owner, price=100):
    return {"offer_id": offer_id, "owner": owner, "total_amount": price, "slices": [{"departing_at": departs}]}


def test_candidate_offers_are_the_closest_then_the_house_airline_then_the_next_closest():
    # Two dead partner airlines in a row cost a real run most of two minutes, so
    # the reliable test airline goes second.
    offers = [
        _offer("near", "2030-01-01T06:05:00", "IndiGo"),
        _offer("near2", "2030-01-01T06:30:00", "Air India"),
        _offer("mid", "2030-01-01T09:00:00", "British Airways"),
        _offer("house", "2030-01-01T15:00:00", "Duffel Airways"),
    ]
    ids = [o["offer_id"] for o in candidate_offers(offers, "2030-01-01T06:00")]
    assert ids == ["near", "house", "near2"]


def test_when_the_closest_offer_is_the_house_airline_it_is_not_listed_twice():
    offers = [
        _offer("house", "2030-01-01T06:05:00", "Duffel Airways"),
        _offer("near2", "2030-01-01T06:30:00", "Air India"),
        _offer("mid", "2030-01-01T09:00:00", "British Airways"),
    ]
    ids = [o["offer_id"] for o in candidate_offers(offers, "2030-01-01T06:00")]
    assert ids == ["house", "near2", "mid"]


def test_candidate_offers_without_a_house_airline_use_the_next_closest():
    offers = [
        _offer("near", "2030-01-01T06:05:00", "IndiGo"),
        _offer("near2", "2030-01-01T06:30:00", "Air India"),
        _offer("mid", "2030-01-01T09:00:00", "British Airways"),
    ]
    assert [o["offer_id"] for o in candidate_offers(offers, "2030-01-01T06:00")] == ["near", "near2", "mid"]


def test_candidate_offers_never_exceed_the_attempt_limit():
    many = [_offer(str(i), f"2030-01-01T{6 + i:02d}:00:00", "X") for i in range(10)]
    assert len(candidate_offers(many, "2030-01-01T06:00")) == MAX_OFFER_ATTEMPTS
    assert candidate_offers([], "2030-01-01T06:00") == []


async def test_no_offers_for_the_route_fails_the_flight_honestly(make_ctx, travel, user_id):
    itinerary = await plan(make_ctx)
    travel.script("flight_booking.find_offers", ProviderResponse(ok=True, data=[]))
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["flight"]["status"] == "failed"
    assert "no offers" in result.data["flight"]["message"]
    assert result.claims == []
    assert_never_claims_a_booking(result)


async def test_every_claim_is_backed_by_a_confirmed_booking(make_ctx, indexed_db, user_id):
    itinerary = await plan(make_ctx)
    ctx, result = await book(make_ctx, itinerary, user_id=user_id)
    confirmed = await indexed_db.bookings.count_documents({"trip_id": ctx.workflow_id, "status": "confirmed"})
    assert confirmed >= len(result.claims) == 2


async def test_a_hotel_only_plan_books_the_hotel(make_ctx, travel, user_id):
    travel.fail("flight_search")
    itinerary = await plan(make_ctx, providers=travel)
    travel.heal()
    travel.reset_counts()
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["status"] == "booked"
    assert result.data["flight"]["status"] == "skipped"
    assert result.data["hotel"]["status"] == "booked"
    assert travel.count("flight_booking.create_order") == 0


async def test_one_flight_direction_is_not_booked_as_a_round_trip(make_ctx, travel, user_id):
    from tests.fakes.travel import _flights

    travel.script(
        "flight_search.search",
        lambda origin, destination, date, currency: (
            ProviderResponse(ok=False, warnings=["no return fares"]) if origin == "GOI"
            else _flights(origin, destination, date, currency)
        ),
    )
    itinerary = await plan(make_ctx, providers=travel)
    travel.reset_counts()
    _, result = await book(make_ctx, itinerary, user_id=user_id)
    assert result.data["flight"]["status"] == "skipped"
    assert travel.count("flight_booking.create_order") == 0
    assert result.data["hotel"]["status"] == "booked"
