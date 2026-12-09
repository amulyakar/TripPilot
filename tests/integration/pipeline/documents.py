"""Realistic `trips`, `itineraries` and `bookings` documents (and the planner database's `runs`
and `run_steps` that go with a trip), built by hand from
`tests/fixtures/travel/sample_itinerary.json` and `sample_booking.json`.

The schema tests insert these directly (no repository in between), so a validator that
drifts from the documented shape is caught here whatever the repositories do.
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "travel"

USER_ID = "64b000000000000000000001"
TRIP_ID = "64b000000000000000000002"
RUN_ID = "64b000000000000000000003"


def sample_itinerary() -> dict:
    return json.loads((_FIXTURES / "sample_itinerary.json").read_text(encoding="utf-8"))


def sample_booking() -> dict:
    return json.loads((_FIXTURES / "sample_booking.json").read_text(encoding="utf-8"))


def now() -> datetime:
    return datetime.now(UTC)


STEP_ROWS = (
    ("understand", "Understand the request"),
    ("flights", "Search flights DEL → GOI"),
    ("hotels", "Find hotels in Goa"),
    ("places", "Find restaurants, sights and weather in Goa"),
    ("itinerary", "Build the day-by-day itinerary and budget"),
    ("booking", "Book the selected flight and hotel"),
    ("verification", "Check prices, totals and bookings"),
    ("answer", "Write the trip plan"),
)


def step_docs(*, run_id: str = RUN_ID, trip_id: str = TRIP_ID, user_id: str = USER_ID, status: str = "done") -> list[dict]:
    """The eight `run_steps` documents of a run in which every step ended as `status`."""
    return [
        {
            "schema_version": 2,
            "run_id": run_id,
            "trip_id": trip_id,
            "user_id": user_id,
            "key": key,
            "order": order,
            "label": label,
            "status": status,
            "attempts": 1,
            "started_at": now(),
            "finished_at": now(),
            "duration_ms": 1200,
            "note": f"{key} done",
            "warnings": [],
            "error": None,
        }
        for order, (key, label) in enumerate(STEP_ROWS, start=1)
    ]


def run_doc(**overrides) -> dict:
    """The planner database's `runs` document for `trip_doc`: one finished run of eight done steps."""
    doc = {
        "schema_version": 2,
        "trip_id": TRIP_ID,
        "user_id": USER_ID,
        "number": 1,
        "request": "Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24 ...",
        "state": "completed",
        "started_at": now(),
        "finished_at": now(),
        "duration_ms": 61234,
        "steps_summary": {
            "total": 8, "pending": 0, "running": 0, "retrying": 0, "done": 8, "failed": 0, "skipped": 0,
        },
        "warning_count": 0,
        "error": None,
        "created_at": now(),
        "updated_at": now(),
    }
    doc.update(overrides)
    return doc


async def insert_trip(db, *, state: str = "completed", user_id: str = USER_ID, step_status: str = "done", **trip_overrides) -> str:
    """Store a trip the way the application does and return its id (hex): the trip in the
    travel database pointing at a run, and the run with its eight steps in the planner
    database. `state` is the run's state (and the trip's copy of it)."""
    from bson import ObjectId

    trip_oid, run_oid = ObjectId(), ObjectId()
    trip_id, run_id = str(trip_oid), str(run_oid)
    await db.runs.insert_one(
        {**run_doc(trip_id=trip_id, user_id=user_id, state=state), "_id": run_oid}
    )
    await db.run_steps.insert_many(step_docs(run_id=run_id, trip_id=trip_id, user_id=user_id, status=step_status))
    trip = trip_doc(user_id=user_id, latest_run_id=run_id, planning_state=state, **trip_overrides)
    trip["_id"] = trip_oid
    await db.trips.insert_one(trip)
    return trip_id


def trip_doc(**overrides) -> dict:
    """A booked trip as DATABASE.md shows it: with `latest_run_id` and `planning_state`, and no
    record of how it was planned (that is `run_doc` and `step_docs`)."""
    itinerary = sample_itinerary()
    doc = {
        "schema_version": 2,
        "user_id": USER_ID,
        "title": "Delhi → Goa",
        "status": "booked",
        "request": {
            "source_text": "Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24 ...",
            "origin": {"city": "Delhi", "iata": "DEL", "country_code": "IN"},
            "destination": {
                "city": "Goa",
                "iata": "GOI",
                "country_code": "IN",
                "lat": 15.4909,
                "lon": 73.8278,
                "timezone": "Asia/Kolkata",
            },
            "depart_date": "2026-12-20",
            "return_date": "2026-12-24",
            "nights": 4,
            "travellers": 2,
            "budget": {"amount": 60000.0, "currency": "INR"},
            "interests": ["beaches", "seafood"],
        },
        "travellers": [
            {
                "role": "lead",
                "given_name": "Demo",
                "family_name": "User",
                "email": "demo@trippilot.app",
                "is_placeholder": False,
            },
            {
                "role": "companion",
                "given_name": "Traveller",
                "family_name": "Two",
                "email": None,
                "is_placeholder": True,
            },
        ],
        "headline": {
            "flight": {
                "airline": "IndiGo",
                "outbound_departure": "2026-12-20T06:15",
                "return_departure": "2026-12-24T19:30",
                "total": 23000,
                "currency": "INR",
            },
            "hotel": {"name": "Seaside Residency Candolim", "stars": 4.0, "total": 18400, "currency": "INR"},
            "spent": 41400,
            "remaining": 18600,
            "within_budget": True,
        },
        "booking": {
            "status": "booked",
            "sandbox": True,
            "flight_booking_id": "64b0000000000000000000f1",
            "hotel_booking_id": "64b0000000000000000000f2",
            "booked_at": now(),
            "notes": list(sample_booking()["notes"]),
        },
        "latest_run_id": RUN_ID,
        "planning_state": "completed",
        "verification": {
            "passed": True,
            "checks": [
                {"key": "sources_valid", "label": "Every source is a real link", "passed": True},
                {"key": "claimed_actions_have_tool_results", "label": "Booking confirmed", "passed": True},
            ],
            "issues": [],
            "review": "Checked by code: every price has a source, every total adds up, and every booking has a confirmation.",
            "checked_at": now(),
        },
        "warnings": [],
        "rerun_of": None,
        "created_at": now(),
        "updated_at": now(),
    }
    assert itinerary["trip"]["destination_city"] == "Goa"  # the fixture this was built from
    doc.update(overrides)
    return doc


def itinerary_doc(**overrides) -> dict:
    """The plan for `trip_doc`, built from `sample_itinerary.json`."""
    sample = sample_itinerary()
    doc = {
        "schema_version": 2,
        "trip_id": TRIP_ID,
        "user_id": USER_ID,
        "version": 1,
        "currency": "INR",
        "selection": {"flight": copy.deepcopy(sample["flight"]), "hotel": copy.deepcopy(sample["hotel"])},
        "budget": copy.deepcopy(sample["budget"]),
        "days": copy.deepcopy(sample["days"]),
        "weather": copy.deepcopy(sample["weather"]),
        "options": {
            "flights": {
                "outbound": [copy.deepcopy(sample["flight"]["outbound"])],
                "inbound": [copy.deepcopy(sample["flight"]["inbound"])],
                "bookable": True,
            },
            "hotels": [copy.deepcopy(sample["hotel"])],
            "places": {"food": [], "sights": []},
        },
        "notes": list(sample["notes"]),
        "sources": [
            {"n": 101, "title": "Open-Meteo geocoding: Goa", "url": "https://geocoding-api.open-meteo.com/v1/search?name=Goa"},
            {"n": 201, "title": "Google Flights: DEL to GOI on 2026-12-20", "url": "https://www.google.com/travel/flights?q=DEL-GOI"},
        ],
        "summary_markdown": "# Delhi → Goa: 5-day trip\n\n## Summary\n",
        "created_at": now(),
        "updated_at": now(),
    }
    doc.update(overrides)
    return doc


def flight_booking_doc(**overrides) -> dict:
    """The flight leg of `sample_booking.json` as a `bookings` document (DATABASE.md 4.9)."""
    leg = sample_booking()["flight"]
    doc = {
        "schema_version": 2,
        "trip_id": TRIP_ID,
        "user_id": USER_ID,
        "kind": "flight",
        "provider": "duffel",
        "status": "confirmed",
        "sandbox": True,
        "reference": {"code": leg["reference"], "provider_order_id": leg["order_id"], "confirmation_code": None},
        "price": {"amount": leg["total_amount"], "currency": leg["currency"]},
        "travellers": [
            {"given_name": "Demo", "family_name": "User", "is_placeholder": False},
            {"given_name": "Traveller", "family_name": "Two", "is_placeholder": True},
        ],
        "flight": {"slices": copy.deepcopy(leg["slices"])},
        "hotel": None,
        "attempts": [
            {"at": now(), "offer_id": "off_1", "outcome": "error", "message": "The airline responded with an internal_error"},
            {"at": now(), "offer_id": "off_2", "outcome": "ok", "message": None},
        ],
        "source_url": leg["source_url"],
        "booked_at": now(),
        "cancelled_at": None,
        "created_at": now(),
        "updated_at": now(),
    }
    doc.update(overrides)
    return doc


def hotel_booking_doc(**overrides) -> dict:
    leg = sample_booking()["hotel"]
    doc = {
        "schema_version": 2,
        "trip_id": TRIP_ID,
        "user_id": USER_ID,
        "kind": "hotel",
        "provider": "liteapi",
        "status": "confirmed",
        "sandbox": True,
        "reference": {"code": leg["booking_id"], "provider_order_id": None, "confirmation_code": leg["confirmation_code"]},
        "price": {"amount": leg["total_amount"], "currency": leg["currency"]},
        "travellers": [{"given_name": "Demo", "family_name": "User", "is_placeholder": False}],
        "flight": None,
        "hotel": {
            "hotel_id": "lp1a2b3",
            "name": leg["hotel_name"],
            "address": "Candolim Beach Road, Goa",
            "checkin": leg["checkin"],
            "checkout": leg["checkout"],
            "nights": 4,
            "rooms": 1,
            "board": "Breakfast included",
            "refundable": True,
            "map_url": leg["source_url"],
        },
        "attempts": [{"at": now(), "offer_id": "off_sample_123", "outcome": "ok", "message": None}],
        "source_url": leg["source_url"],
        "booked_at": now(),
        "cancelled_at": None,
        "created_at": now(),
        "updated_at": now(),
    }
    doc.update(overrides)
    return doc
