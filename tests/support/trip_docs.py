"""Trip documents for tests, built from the two sample payloads.

`tests/fixtures/travel/sample_itinerary.json` and `sample_booking.json` are the
ground truth for the shapes the frontend reads (docs/TRAVEL_CONTRACT.md section 3).
These builders turn them into the `trips`, `itineraries` and `bookings` documents
the database stores (docs/DATABASE.md section 4), so a view test can assert that
the documents map back to exactly the payloads they came from.

Everything is deterministic: fixed ids, fixed timestamps, no clock reads, so a
golden test never depends on the day it runs.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from bson import ObjectId

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "travel"

#: The sentence the frontend's trip form composes (docs/TRAVEL_CONTRACT.md section 2).
REQUEST_TEXT = (
    "Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24, "
    "for 2 travellers with a total budget of INR 60000. Interests: beaches, seafood."
)

ANSWER_MARKDOWN = "\n".join(
    [
        "# Delhi → Goa: 5-day trip",
        "",
        "## Summary",
        "A 4-night beach trip for 2 within the INR 60,000 budget [201].",
        "",
        "## Flights",
        "IndiGo 6E 6093 out on 20 Dec [201].",
        "",
        "## Hotel",
        "Seaside Residency Candolim, INR 18,400 for the stay [301].",
        "",
        "## Budget",
        "| Item | Amount |",
        "| --- | --- |",
        "| Flights | INR 23,000 |",
        "| Hotel | INR 18,400 |",
        "",
        "## Sources",
        "- [201] Google Flights DEL to GOI",
        "- [301] Seaside Residency Candolim",
    ]
)

T0 = datetime(2026, 11, 15, 9, 0, 0, tzinfo=UTC)

#: Step key, label, and its (start, finish) offsets in seconds from the run's start.
#: Flights, hotels and places run in parallel, as they do in a real run.
STEP_TIMING: dict[str, tuple[int, int]] = {
    "understand": (0, 4),
    "flights": (4, 20),
    "hotels": (4, 15),
    "places": (4, 12),
    "itinerary": (20, 35),
    "booking": (35, 55),
    "verification": (55, 56),
    "answer": (56, 57),
}
STEP_LABELS = {
    "understand": "Understand the request",
    "flights": "Search flights",
    "hotels": "Find hotels",
    "places": "Find places and weather",
    "itinerary": "Build the itinerary",
    "booking": "Book the trip",
    "verification": "Verify the plan",
    "answer": "Write the plan",
}
STEP_ORDER = tuple(STEP_TIMING)


def load_json(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def sample_itinerary() -> dict:
    """A fresh copy of the sample `itinerary` task payload."""
    return load_json("sample_itinerary.json")


def sample_booking() -> dict:
    """A fresh copy of the sample `booking` task payload."""
    return load_json("sample_booking.json")


@dataclass
class TripDocs:
    trip: dict
    itinerary: dict | None = None
    bookings: list[dict] = field(default_factory=list)

    @property
    def trip_id(self) -> str:
        return str(self.trip["_id"])

    async def insert(self, db: Any) -> "TripDocs":
        """Store the documents the way the application does: the trip in the travel database
        without a `planning` block, and that block as one run with its steps in the planner
        database (the trip keeps `latest_run_id` and `planning_state`)."""
        trip = copy.deepcopy(self.trip)
        planning = trip.pop("planning", None)
        if planning is not None:
            run_id = ObjectId()
            steps = planning.get("steps") or []
            counts = {status: 0 for status in ("pending", "running", "retrying", "done", "failed", "skipped")}
            for step in steps:
                counts[step["status"]] += 1
            await db.runs.insert_one(
                {
                    "_id": run_id,
                    "schema_version": 2,
                    "trip_id": self.trip_id,
                    "user_id": trip["user_id"],
                    "number": 1,
                    "request": (trip.get("request") or {}).get("source_text", ""),
                    "state": planning["state"],
                    "started_at": planning.get("started_at"),
                    "finished_at": planning.get("finished_at"),
                    "duration_ms": planning.get("duration_ms"),
                    "steps_summary": {"total": len(steps), **counts},
                    "warning_count": len(trip.get("warnings") or []),
                    "error": None,
                    "created_at": trip["created_at"],
                    "updated_at": trip.get("updated_at") or trip["created_at"],
                }
            )
            for order, step in enumerate(steps, start=1):
                await db.run_steps.insert_one(
                    {
                        "schema_version": 2,
                        "run_id": str(run_id),
                        "trip_id": self.trip_id,
                        "user_id": trip["user_id"],
                        "order": order,
                        "error": None,
                        **step,
                    }
                )
            trip["latest_run_id"] = str(run_id)
            trip["planning_state"] = planning["state"]
        await db.trips.insert_one(trip)
        if self.itinerary is not None:
            await db.itineraries.insert_one(copy.deepcopy(self.itinerary))
        for booking in self.bookings:
            await db.bookings.insert_one(copy.deepcopy(booking))
        return self


# --- pieces ----------------------------------------------------------------------


def _request(trip: dict) -> dict:
    """The stored request, from the sample `trip` payload."""
    return {
        "source_text": REQUEST_TEXT,
        "origin": {"city": trip["origin_city"], "iata": trip["origin_iata"], "country_code": "IN"},
        "destination": {
            "city": trip["destination_city"],
            "iata": trip["destination_iata"],
            "country_code": trip["destination_country_code"],
            "lat": trip["destination_lat"],
            "lon": trip["destination_lon"],
            "timezone": "Asia/Kolkata",
        },
        "depart_date": trip["depart_date"],
        "return_date": trip["return_date"],
        "nights": trip["nights"],
        "travellers": trip["travellers"],
        "budget": {"amount": trip["budget"], "currency": trip["currency"]},
        "interests": list(trip["interests"]),
        "style": trip.get("style", "balanced"),
    }


def _steps(
    state_by_step: dict[str, str],
    *,
    started: datetime,
    warnings: dict[str, list[str]],
    leftover: str = "pending",
) -> list[dict]:
    """The eight step records. A step the run never reached is `pending`, or `skipped`
    once the run is over (the pipeline marks it so when it finalises)."""
    steps = []
    for key in STEP_ORDER:
        status = state_by_step.get(key, leftover)
        begin, end = STEP_TIMING[key]
        never_ran = key not in state_by_step
        step: dict[str, Any] = {
            "key": key,
            "label": STEP_LABELS[key],
            "status": status,
            "attempts": 0 if never_ran else 1,
            "started_at": None if never_ran else started + timedelta(seconds=begin),
            "finished_at": (
                started + timedelta(seconds=end) if status in ("done", "failed") else None
            ),
            "duration_ms": (end - begin) * 1000 if status in ("done", "failed") else None,
            "note": None,
            "warnings": warnings.get(key, []),
        }
        steps.append(step)
    return steps


def _sources() -> list[dict]:
    return [
        {"n": 101, "title": "Open-Meteo geocoding: Goa", "url": "https://geocoding-api.open-meteo.com/v1/search?name=Goa"},
        {"n": 201, "title": "Google Flights DEL to GOI", "url": "https://www.google.com/travel/flights?q=DEL-GOI"},
        {"n": 202, "title": "Google Flights GOI to DEL", "url": "https://www.google.com/travel/flights?q=GOI-DEL"},
        {"n": 301, "title": "Seaside Residency Candolim", "url": "https://www.google.com/maps/search/?api=1&query=Seaside+Residency+Candolim+Goa"},
        {"n": 401, "title": "Fisherman's Wharf", "url": "https://www.openstreetmap.org/?mlat=15.1&mlon=73.9#map=17/15.1/73.9"},
        {"n": 402, "title": "Open-Meteo forecast: Goa", "url": "https://api.open-meteo.com/v1/forecast?latitude=15.49&longitude=73.83"},
        {"n": 501, "title": "Seaside Residency Candolim", "url": "https://www.google.com/maps/search/?api=1&query=Seaside+Residency+Candolim+Goa"},
        {"n": 601, "title": "Duffel order ord_0000sample0001", "url": "https://api.duffel.com/air/orders/ord_0000sample0001"},
        {"n": 602, "title": "LiteAPI booking lp_book_sample_9001", "url": "https://www.google.com/maps/search/?api=1&query=Seaside+Residency+Candolim+Goa"},
    ]


def build_itinerary(user_id: str, trip_id: str, *, created: datetime = T0) -> dict:
    sample = sample_itinerary()
    food = [
        item["place"]
        for day in sample["days"]
        for item in day["items"]
        if item.get("place")
    ]
    return {
        "_id": ObjectId(),
        "schema_version": 2,
        "trip_id": trip_id,
        "user_id": user_id,
        "version": 1,
        "currency": sample["budget"]["currency"],
        "selection": {"flight": sample["flight"], "hotel": sample["hotel"]},
        "budget": sample["budget"],
        "days": sample["days"],
        "weather": sample["weather"],
        "options": {
            "flights": {
                "outbound": [sample["flight"]["outbound"]],
                "inbound": [sample["flight"]["inbound"]],
                "bookable": True,
            },
            "hotels": [sample["hotel"]],
            "places": {"food": food, "sights": []},
        },
        "notes": sample["notes"],
        "sources": _sources(),
        "summary_markdown": ANSWER_MARKDOWN,
        "created_at": created,
        "updated_at": created,
    }


def build_bookings(user_id: str, trip_id: str, *, created: datetime = T0) -> list[dict]:
    """A flight and a hotel booking, from the sample booking payload."""
    sample = sample_booking()
    flight, hotel = sample["flight"], sample["hotel"]
    when = created + timedelta(seconds=50)
    return [
        {
            "_id": ObjectId(),
            "schema_version": 2,
            "trip_id": trip_id,
            "user_id": user_id,
            "kind": "flight",
            "provider": flight["provider"],
            "status": "confirmed",
            "sandbox": True,
            "reference": {
                "code": flight["reference"],
                "provider_order_id": flight["order_id"],
                "confirmation_code": None,
            },
            "price": {"amount": flight["total_amount"], "currency": flight["currency"]},
            "travellers": [
                {**p, "is_placeholder": True} for p in flight["passengers"]
            ],
            "flight": {"slices": flight["slices"]},
            "hotel": None,
            "attempts": [{"at": when, "offer_id": "off_sample", "outcome": "ok", "message": None}],
            "source_url": flight["source_url"],
            "booked_at": when,
            "cancelled_at": None,
            "created_at": when,
            "updated_at": when,
        },
        {
            "_id": ObjectId(),
            "schema_version": 2,
            "trip_id": trip_id,
            "user_id": user_id,
            "kind": "hotel",
            "provider": hotel["provider"],
            "status": "confirmed",
            "sandbox": True,
            "reference": {
                "code": hotel["booking_id"],
                "provider_order_id": None,
                "confirmation_code": hotel["confirmation_code"],
            },
            "price": {"amount": hotel["total_amount"], "currency": hotel["currency"]},
            "travellers": [],
            "flight": None,
            "hotel": {
                "hotel_id": "lp1a2b3",
                "name": hotel["hotel_name"],
                "address": "Candolim Beach Road, Goa",
                "checkin": hotel["checkin"],
                "checkout": hotel["checkout"],
                "nights": 4,
                "rooms": 1,
                "board": "Breakfast included",
                "refundable": True,
                "map_url": hotel["source_url"],
            },
            "attempts": [{"at": when, "offer_id": "off_sample_123", "outcome": "ok", "message": None}],
            "source_url": hotel["source_url"],
            "booked_at": when,
            "cancelled_at": None,
            "created_at": when,
            "updated_at": when,
        },
    ]


def _verification(created: datetime) -> dict:
    return {
        "passed": True,
        "checks": [
            {"key": "has_material_to_verify", "label": "There is material to verify", "passed": True},
            {"key": "sources_valid", "label": "Every source is a real link", "passed": True},
            {"key": "calculations_consistent", "label": "Every sum adds up", "passed": True},
        ],
        "issues": [],
        "review": "Every figure agrees with its source.",
        "checked_at": created + timedelta(seconds=56),
    }


# --- whole trips -----------------------------------------------------------------


def _trip(
    user_id: str,
    *,
    trip_id: ObjectId | None,
    created: datetime,
    status: str,
    state: str,
    steps: dict[str, str],
    request: dict,
    warnings: list[str] | None = None,
    step_warnings: dict[str, list[str]] | None = None,
    finished: bool = True,
    rerun_of: str | None = None,
) -> dict:
    started = created + timedelta(seconds=1)
    ended = started + timedelta(seconds=57)
    return {
        "_id": trip_id or ObjectId(),
        "schema_version": 2,
        "user_id": user_id,
        "title": "Delhi → Goa" if request.get("destination") else request["source_text"][:60],
        "status": status,
        "request": request,
        "warnings": list(warnings or []),
        "rerun_of": rerun_of,
        "planning": {
            "state": state,
            "started_at": None if state == "queued" else started,
            "finished_at": ended if finished else None,
            "duration_ms": 57000 if finished and state != "queued" else None,
            "steps": _steps(
                steps,
                started=started,
                warnings=step_warnings or {},
                leftover="skipped" if finished else "pending",
            ),
        },
        "created_at": created,
        "updated_at": ended if finished else created,
    }


def finished_trip(
    user_id: str,
    *,
    trip_id: ObjectId | None = None,
    created: datetime = T0,
    request_text: str = REQUEST_TEXT,
    rerun_of: str | None = None,
) -> TripDocs:
    """A completed, fully booked Delhi to Goa trip: every document the sample payloads imply."""
    trip_oid = trip_id or ObjectId()
    hex_id = str(trip_oid)
    sample = sample_itinerary()
    request = _request(sample["trip"])
    request["source_text"] = request_text
    booking = sample_booking()
    trip = _trip(
        user_id,
        trip_id=trip_oid,
        created=created,
        status="booked",
        state="completed",
        steps={key: "done" for key in STEP_ORDER},
        request=request,
        rerun_of=rerun_of,
    )
    trip["travellers"] = [
        {"role": "lead", "given_name": "Demo", "family_name": "User", "email": "demo@trippilot.app", "is_placeholder": True},
        {"role": "companion", "given_name": "Traveller", "family_name": "Two", "email": None, "is_placeholder": True},
    ]
    trip["headline"] = {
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
    }
    trip["booking"] = {
        "status": "booked",
        "sandbox": True,
        "flight_booking_id": "x",
        "hotel_booking_id": "y",
        "booked_at": created + timedelta(seconds=50),
        "notes": booking["notes"],
        "legs": {
            "flight": {"status": "booked", "message": booking["flight"]["message"]},
            "hotel": {"status": "booked", "message": booking["hotel"]["message"]},
        },
    }
    trip["verification"] = _verification(created)
    return TripDocs(
        trip,
        build_itinerary(user_id, hex_id, created=created),
        build_bookings(user_id, hex_id, created=created),
    )


def queued_trip(
    user_id: str, *, created: datetime = T0, request_text: str = REQUEST_TEXT
) -> TripDocs:
    """A trip that was just requested: only the sentence is known."""
    trip = _trip(
        user_id,
        trip_id=None,
        created=created,
        status="planning",
        state="queued",
        steps={},
        request={"source_text": request_text},
        finished=False,
    )
    return TripDocs(trip)


def running_trip(
    user_id: str, *, created: datetime = T0, request_text: str = REQUEST_TEXT
) -> TripDocs:
    """Planning is under way: the request is understood and flights are being searched."""
    sample = sample_itinerary()
    request = _request(sample["trip"])
    request["source_text"] = request_text
    trip = _trip(
        user_id,
        trip_id=None,
        created=created,
        status="planning",
        state="running",
        steps={"understand": "done", "flights": "running", "hotels": "running", "places": "done"},
        request=request,
        finished=False,
    )
    return TripDocs(trip)


def failed_trip(user_id: str, *, created: datetime = T0, reason: str = "Missing: destination") -> TripDocs:
    """A trip whose critical first step failed: nothing else ran."""
    text = "Plan something nice for me"
    trip = _trip(
        user_id,
        trip_id=None,
        created=created,
        status="failed",
        state="failed",
        steps={"understand": "failed"},
        request={"source_text": text},
        warnings=[f"Task 1: {reason}"],
        step_warnings={"understand": [reason]},
    )
    return TripDocs(trip)


def terminated_trip(user_id: str, state: str, *, created: datetime = T0) -> TripDocs:
    """A trip that stopped early: `cancelled` or `interrupted`, with flights half done."""
    sample = sample_itinerary()
    request = _request(sample["trip"])
    trip = _trip(
        user_id,
        trip_id=None,
        created=created,
        status=state,
        state=state,
        steps={"understand": "done", "flights": "failed", "hotels": "done", "places": "done"},
        request=request,
        warnings=["workflow cancelled by user"] if state == "cancelled" else ["The server restarted."],
    )
    return TripDocs(trip)


def planned_trip(user_id: str, *, created: datetime = T0, over_budget: bool = False) -> TripDocs:
    """A plan nobody booked: the booking step was skipped (over budget) so no bookings exist."""
    docs = finished_trip(user_id, created=created)
    docs.bookings = []
    docs.trip["status"] = "planned"
    docs.trip["planning"]["state"] = "completed_with_warnings" if over_budget else "completed"
    reason = (
        "Nothing was booked: the plan is over budget by INR 2,000."
        if over_budget
        else "Nothing was booked: booking was not approved."
    )
    docs.trip["booking"] = {
        "status": "skipped",
        "sandbox": True,
        "notes": [],
        "legs": {
            "flight": {"status": "skipped", "message": reason},
            "hotel": {"status": "skipped", "message": reason},
        },
    }
    if over_budget and docs.itinerary:
        budget = docs.itinerary["budget"]
        budget.update(spent=62000, remaining=-2000, within_budget=False)
    return docs


def trip_with(
    user_id: str,
    *,
    status: str,
    state: str,
    created: datetime,
    destination: str = "Goa",
    origin: str = "Delhi",
    country_code: str = "IN",
    budget: float = 60000,
    currency: str = "INR",
    spent: float | None = None,
    nights: int = 4,
    travellers: int = 2,
    interests: list[str] | None = None,
    duration_ms: int | None = 60000,
) -> TripDocs:
    """A light trip document for aggregate tests: only what analytics and lists read."""
    request = {
        "source_text": f"Plan a trip from {origin} to {destination}",
        "origin": {"city": origin, "iata": origin[:3].upper(), "country_code": "IN"},
        "destination": {
            "city": destination,
            "iata": destination[:3].upper(),
            "country_code": country_code,
            "lat": 1.0,
            "lon": 2.0,
            "timezone": "UTC",
        },
        "depart_date": "2026-12-20",
        "return_date": "2026-12-24",
        "nights": nights,
        "travellers": travellers,
        "budget": {"amount": budget, "currency": currency},
        "interests": list(interests or []),
    }
    trip = _trip(
        user_id,
        trip_id=None,
        created=created,
        status=status,
        state=state,
        steps={},
        request=request,
    )
    trip["planning"]["steps"] = []
    trip["planning"]["duration_ms"] = duration_ms
    if spent is not None:
        trip["headline"] = {
            "spent": spent,
            "remaining": budget - spent,
            "within_budget": spent <= budget,
        }
    return TripDocs(trip)
