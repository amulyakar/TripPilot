"""Travel analytics: MongoDB aggregations over a traveller's own trips.

Several trips, statuses and currencies, so the aggregates are worked out by hand
and compared with what the aggregation returns.
"""

import json
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest

from agentflow.api.queries.analytics import travel_summary
from tests.support import trip_docs as docs

TOP_LEVEL = {
    "trips", "booked", "partially_booked", "planned", "failed", "booking_rate",
    "avg", "money", "top_destinations", "top_routes", "interests", "trips_per_day",
    "status_breakdown",
}  # fmt: skip


def ago(days: int, hours: int = 0) -> datetime:
    return datetime.now(UTC).replace(microsecond=0) - timedelta(days=days, hours=hours)


async def populate(stack, user_id: str) -> list[docs.TripDocs]:
    """Eight trips, three currencies, five outcomes."""
    specs = [
        # status, state, created, destination, origin, cc, budget, ccy, spent, nights, travellers, interests, ms
        ("booked", "completed", ago(1), "Goa", "Delhi", "IN", 60000, "INR", 41400, 4, 2, ["Beaches", "Food"], 60000),
        ("booked", "completed", ago(1, 1), "Goa", "Delhi", "IN", 50000, "INR", 40000, 3, 2, ["beaches", "seafood"], 80000),
        ("booked", "completed", ago(3), "Jaipur", "Mumbai", "IN", 45000, "INR", 30000, 3, 1, ["forts"], 70000),
        ("partially_booked", "completed_with_errors", ago(2), "Goa", "Delhi", "IN", 70000, "INR", 50000, 5, 3, [], 90000),
        ("planned", "completed", ago(2, 1), "Paris", "Delhi", "FR", 3000, "EUR", 2500, 6, 2, [], 50000),
        ("failed", "failed", ago(4), "Goa", "Delhi", "IN", 40000, "INR", None, 4, 2, [], 10000),
        ("booked", "completed", ago(40), "Dubai", "Delhi", "AE", 2000, "USD", 1500, 7, 2, [], 100000),
        ("cancelled", "cancelled", ago(5), "Goa-less", "Pune", "IN", 30000, "INR", None, 2, 1, [], None),
    ]  # fmt: skip
    out = []
    for status, state, created, dest, origin, cc, budget, ccy, spent, nights, who, interests, ms in specs:
        trip = docs.trip_with(
            user_id, status=status, state=state, created=created, destination=dest, origin=origin,
            country_code=cc, budget=budget, currency=ccy, spent=spent, nights=nights,
            travellers=who, interests=interests, duration_ms=ms,
        )  # fmt: skip
        await stack.add(trip)
        out.append(trip)
    return out


async def summary_for(stack, headers) -> dict:
    response = await stack.http.get("/api/analytics/summary", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_the_response_has_exactly_the_documented_keys(stack, alice):
    await populate(stack, alice.user_id)
    body = await summary_for(stack, alice.headers)
    assert set(body) == TOP_LEVEL
    assert set(body["avg"]) == {"currency", "budget", "spent", "nights", "travellers", "planning_seconds"}


async def test_counts_by_outcome(stack, alice):
    await populate(stack, alice.user_id)
    body = await summary_for(stack, alice.headers)
    assert body["trips"] == 8
    assert body["booked"] == 3 + 1  # three recent, one 40 days old: the counts are all-time
    assert body["partially_booked"] == 1
    assert body["planned"] == 1
    assert body["failed"] == 1
    assert body["status_breakdown"] == {
        "booked": 4, "cancelled": 1, "failed": 1, "partially_booked": 1, "planned": 1,
    }  # fmt: skip


async def test_booking_rate_is_booked_over_the_trips_that_reached_a_plan(stack, alice):
    await populate(stack, alice.user_id)
    body = await summary_for(stack, alice.headers)
    # booked 4 of (planned 1 + booked 4 + partially booked 1); the failed and cancelled trips never had a plan.
    assert body["booking_rate"] == pytest.approx(4 / 6, abs=0.001)
    assert body["booking_rate"] == round(4 / 6, 3)


async def test_averages_are_for_the_main_currency(stack, alice):
    await populate(stack, alice.user_id)
    avg = (await summary_for(stack, alice.headers))["avg"]
    assert avg["currency"] == "INR"
    assert avg["budget"] == round((60000 + 50000 + 45000 + 70000 + 40000 + 30000) / 6, 2)
    assert avg["spent"] == round((41400 + 40000 + 30000 + 50000) / 4, 2)
    assert avg["nights"] == round((4 + 3 + 3 + 5 + 6 + 4 + 7 + 2) / 8, 1)
    assert avg["travellers"] == round((2 + 2 + 1 + 3 + 2 + 2 + 2 + 1) / 8, 1)
    assert avg["planning_seconds"] == round((60 + 80 + 70 + 90 + 50 + 10 + 100) / 7, 1)


async def test_money_is_never_added_across_currencies(stack, alice):
    await populate(stack, alice.user_id)
    money = (await summary_for(stack, alice.headers))["money"]
    assert money == [
        {"currency": "INR", "budgeted": 60000 + 50000 + 45000 + 70000, "planned_spend": 41400 + 40000 + 30000 + 50000},
        {"currency": "EUR", "budgeted": 3000, "planned_spend": 2500},
        {"currency": "USD", "budgeted": 2000, "planned_spend": 1500},
    ]


async def test_money_only_counts_trips_that_got_as_far_as_a_plan(stack, alice):
    await populate(stack, alice.user_id)
    inr = next(m for m in (await summary_for(stack, alice.headers))["money"] if m["currency"] == "INR")
    # The failed (40,000) and cancelled (30,000) INR trips budgeted money but planned no spend.
    assert inr["budgeted"] == 225000


async def test_top_destinations_and_routes(stack, alice):
    await populate(stack, alice.user_id)
    body = await summary_for(stack, alice.headers)
    assert body["top_destinations"][0] == {"city": "Goa", "country_code": "IN", "trips": 4}
    assert {d["city"] for d in body["top_destinations"]} == {"Goa", "Jaipur", "Paris", "Dubai", "Goa-less"}
    assert body["top_routes"][0] == {"from": "Delhi", "to": "Goa", "trips": 4}
    assert {"from": "Mumbai", "to": "Jaipur", "trips": 1} in body["top_routes"]
    assert all(set(r) == {"from", "to", "trips"} for r in body["top_routes"])
    assert len(body["top_destinations"]) <= 5 and len(body["top_routes"]) <= 5


async def test_interests_merge_case_and_count_each_trip_once(stack, alice):
    await populate(stack, alice.user_id)
    interests = (await summary_for(stack, alice.headers))["interests"]
    assert interests == [
        {"name": "Beaches", "trips": 2},
        {"name": "Food", "trips": 1},
        {"name": "Forts", "trips": 1},
        {"name": "Seafood", "trips": 1},
    ]


async def test_a_trip_that_repeats_an_interest_counts_once(stack, alice):
    trip = docs.trip_with(
        alice.user_id, status="booked", state="completed", created=ago(1), interests=["Beaches", "beaches ", "BEACHES"]
    )
    await stack.add(trip)
    assert (await summary_for(stack, alice.headers))["interests"] == [{"name": "Beaches", "trips": 1}]


async def test_trips_per_day_covers_the_last_thirty_days_only(stack, alice):
    trips = await populate(stack, alice.user_id)
    per_day = (await summary_for(stack, alice.headers))["trips_per_day"]
    recent = [t for t in trips if t.trip["created_at"] > ago(30)]
    expected = Counter(t.trip["created_at"].strftime("%Y-%m-%d") for t in recent)
    assert {row["date"]: row["trips"] for row in per_day} == dict(expected)
    assert len(recent) == 7, "the 40-day-old trip is outside the window"
    dates = [row["date"] for row in per_day]
    assert dates == sorted(dates)
    assert all(set(row) == {"date", "trips"} for row in per_day)


async def test_only_the_callers_trips_are_counted(stack, alice, bob):
    await populate(stack, alice.user_id)
    await stack.add(docs.trip_with(bob.user_id, status="booked", state="completed", created=ago(1), budget=999999, currency="GBP", spent=1))
    mine = await summary_for(stack, alice.headers)
    theirs = await summary_for(stack, bob.headers)
    assert mine["trips"] == 8 and theirs["trips"] == 1
    assert all(m["currency"] != "GBP" for m in mine["money"])
    assert [m["currency"] for m in theirs["money"]] == ["GBP"]


async def test_an_empty_account(stack, alice):
    body = await summary_for(stack, alice.headers)
    assert body == {
        "trips": 0,
        "booked": 0,
        "partially_booked": 0,
        "planned": 0,
        "failed": 0,
        "booking_rate": 0,
        "avg": {"currency": None, "budget": 0, "spent": 0, "nights": 0, "travellers": 0, "planning_seconds": 0},
        "money": [],
        "top_destinations": [],
        "top_routes": [],
        "interests": [],
        "trips_per_day": [],
        "status_breakdown": {},
    }


async def test_only_unplanned_trips_give_a_zero_booking_rate(stack, alice):
    await stack.add(docs.failed_trip(alice.user_id))
    await stack.add(docs.queued_trip(alice.user_id))
    body = await summary_for(stack, alice.headers)
    assert body["trips"] == 2 and body["booking_rate"] == 0
    assert body["money"] == []


async def test_trips_that_never_got_a_request_do_not_break_the_aggregates(stack, alice):
    await stack.add(docs.queued_trip(alice.user_id))
    await stack.add(docs.running_trip(alice.user_id))
    body = await summary_for(stack, alice.headers)
    assert body["trips"] == 2
    assert body["status_breakdown"] == {"planning": 2}


async def test_the_sample_trip_round_trips_through_the_aggregation(stack, alice):
    await stack.add(docs.finished_trip(alice.user_id))
    body = await summary_for(stack, alice.headers)
    assert body["booked"] == 1 and body["booking_rate"] == 1
    assert body["avg"]["currency"] == "INR" and body["avg"]["budget"] == 60000
    assert body["avg"]["spent"] == 41400
    assert body["top_destinations"] == [{"city": "Goa", "country_code": "IN", "trips": 1}]
    assert body["interests"] == [{"name": "Beaches", "trips": 1}, {"name": "Seafood", "trips": 1}]


async def test_nothing_about_tokens_models_or_cost_is_reported(stack, alice):
    await populate(stack, alice.user_id)
    text = json.dumps(await summary_for(stack, alice.headers)).lower()
    for word in ("token", "model", "cost", "llm", "latency", "notional", "workflow", "agent", "prompt", "fallback"):
        assert word not in text, word


async def test_the_old_engine_keys_are_gone(stack, alice):
    body = await summary_for(stack, alice.headers)
    for key in ("total_workflows", "succeeded", "success_rate", "llm_calls", "total_tokens", "cost_usd",
                "model_distribution", "workflows_per_day", "mean_duration_ms"):  # fmt: skip
        assert key not in body


async def test_the_aggregation_can_be_called_directly_with_a_fixed_clock(stack, alice):
    await populate(stack, alice.user_id)
    later = datetime.now(UTC) + timedelta(days=60)
    body = await travel_summary(stack.db, alice.user_id, now=later)
    assert body["trips"] == 8
    assert body["trips_per_day"] == [], "everything is older than thirty days from then"


async def test_analytics_requires_auth(stack):
    assert (await stack.http.get("/api/analytics/summary")).status_code == 401
