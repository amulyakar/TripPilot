"""The read side of a trip: documents in, the existing HTTP shapes out.

The database stores travel (`trips`, `itineraries`, `bookings`), not how the
software computed it. The HTTP API still speaks in "workflows" and "tasks"
because the frontend is built against that contract (docs/PROJECT_REFERENCE.md
section 13), so these pure functions rebuild those shapes from the three
collections (docs/DATABASE.md section 5).

Nothing here touches the database, the clock or the network. Everything takes
plain documents and returns JSON-safe values, which keeps the mapping testable
against the sample payloads in tests/fixtures/travel.

What is *not* here, because it is no longer recorded: tokens and models
(`totals` is always `{}`), per-step claims (`claims` is always `[]`) and the
raw provider payloads (`raw_ref` is always `None`). Events are synthesised for a
finished trip from `planning.steps`; a running trip's events live in memory.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

# --- the fixed plan -----------------------------------------------------------------
#
# The same eight-task graph as `agentflow.travel.plan.build_trip_plan`. It is
# duplicated here on purpose so the read side does not import the write side;
# `tests/unit/test_views.py` fails if the two ever drift.

#: Booking's timeout is `min(600, max(360, approval_timeout_seconds + 60))` in the
#: plan; this is the floor, used when the setting cannot be read.
BOOKING_TIMEOUT_FLOOR = 360


@dataclass(frozen=True)
class StepDef:
    task_id: int
    key: str
    agent: str
    depends_on: tuple[int, ...]
    priority: int
    criticality: str
    timeout_seconds: int | None  # None: the booking timeout, which is configurable
    max_retries: int


STEP_DEFS: tuple[StepDef, ...] = (
    StepDef(1, "understand", "intake_agent", (), 1, "critical", 60, 1),
    StepDef(2, "flights", "flight_agent", (1,), 2, "optional", 90, 1),
    StepDef(3, "hotels", "hotel_agent", (1,), 2, "optional", 90, 1),
    StepDef(4, "places", "places_agent", (1,), 2, "optional", 90, 1),
    StepDef(5, "itinerary", "itinerary_agent", (2, 3, 4), 3, "critical", 120, 1),
    # No retries: a timeout must never lead to a second booking.
    StepDef(6, "booking", "booking_agent", (5,), 3, "optional", None, 0),
    StepDef(7, "verification", "verification_agent", (2, 3, 4, 5, 6), 4, "optional", 120, 1),
    StepDef(8, "answer", "response_agent", (1, 2, 3, 4, 5, 6, 7), 5, "critical", 60, 1),
)

STEP_BY_KEY: dict[str, StepDef] = {d.key: d for d in STEP_DEFS}
STEP_BY_TASK_ID: dict[int, StepDef] = {d.task_id: d for d in STEP_DEFS}

#: `planning.steps[].status` to the legacy task status the frontend reads.
#: `pending` has no task at all (the old engine wrote a task when it started).
_TASK_STATUS = {
    "done": "success",
    "failed": "failed",
    "running": "running",
    "retrying": "retrying",
    "skipped": "skipped",
}

#: The trip's own status, used only when a document has no `planning.state`.
_STATE_FROM_TRIP_STATUS = {
    "planning": "running",
    "planned": "completed",
    "booked": "completed",
    "partially_booked": "completed",
    "failed": "failed",
    "cancelled": "cancelled",
    "interrupted": "interrupted",
}

ACTIVE_STATES = ("queued", "running")


# --- small helpers ------------------------------------------------------------------


def _iso(value: Any) -> str | None:
    """A datetime as ISO text (naive values are taken as UTC); text is kept."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.isoformat()
    return str(value)


def _as_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _whole(value: Any) -> Any:
    """Whole floats as ints (60000.0 -> 60000), so JSON reads as the samples do."""
    if isinstance(value, float) and not isinstance(value, bool) and value.is_integer():
        return int(value)
    return value


def _clean(text: Any, limit: int = 120) -> str:
    """Whitespace collapsed and capped, as the plan labels were written."""
    value = "".join(ch if ch.isprintable() else " " for ch in str(text or ""))
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) > limit:
        value = value[: limit - 1].rstrip() + "…"
    return value


def _money(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "-"
    return f"{number:,.0f}" if number.is_integer() else f"{number:,.2f}"


def _plural(count: Any, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


# --- trip-level fields ---------------------------------------------------------------


def workflow_id_of(trip: dict) -> str:
    return str(trip.get("_id"))


def source_text(trip: dict) -> str:
    return str(_dict(trip.get("request")).get("source_text") or "")


def planning_state(trip: dict) -> str:
    """The build run's state, as stored (`queued`, `running`, `completed`, ...)."""
    state = _dict(trip.get("planning")).get("state")
    if state:
        return str(state)
    return _STATE_FROM_TRIP_STATUS.get(str(trip.get("status")), "queued")


def workflow_status(trip: dict) -> str:
    """The legacy workflow status: `planning.state`, with `queued` exposed as `pending`."""
    state = planning_state(trip)
    return "pending" if state == "queued" else state


def is_active(trip: dict) -> bool:
    """True while the run is queued or running (its events live in memory)."""
    return planning_state(trip) in ACTIVE_STATES


def style_of(trip: dict) -> str:
    """The trip travel style: as intake stored it, else as the request sentence says it."""
    stored = _dict(trip.get("request")).get("style")
    if stored in ("cheapest", "balanced", "luxury"):
        return stored
    try:
        from agentflow.travel.text import parse_style

        return parse_style(source_text(trip))[0] or "balanced"
    except Exception:
        return "balanced"


#: Run states in which a plan exists and the traveller may review it.
FINISHED_STATES = ("completed", "completed_with_warnings", "completed_with_errors")


def booking_status_of(trip: dict) -> str | None:
    """`pending | booking | booked | partial | skipped | failed`, or None before booking."""
    status = _dict(trip.get("booking")).get("status")
    if status == "partially_booked":
        status = "partial"
    known = _BOOKING_STATUSES | {"pending", "booking"}
    return str(status) if status in known else None


def awaiting_booking(trip: dict) -> bool:
    """True when the run is over and nothing is booked yet (the plan can be changed and booked)."""
    return planning_state(trip) in FINISHED_STATES and booking_status_of(trip) == "pending"


def review_flags(trip: dict, itinerary: dict | None) -> dict:
    """`can_modify`, `can_book` and `book_blocked_reason` (docs/TRAVEL_CONTRACT.md 14.2)."""
    flags: dict[str, Any] = {"can_modify": False, "can_book": False, "book_blocked_reason": None}
    if not awaiting_booking(trip) or not itinerary:
        return flags
    options = _dict(itinerary.get("options"))
    flights = _dict(options.get("flights"))
    flags["can_modify"] = bool(
        _list(flights.get("outbound")) or _list(flights.get("inbound")) or _list(options.get("hotels"))
    )
    reason = booking_refusal(trip, itinerary)
    flags["can_book"] = reason is None
    flags["book_blocked_reason"] = reason
    return flags


def booking_refusal(trip: dict, itinerary: dict | None) -> str | None:
    """The sentence POST /book would refuse with for this plan, or None when it would go ahead."""
    data = _itinerary_data(trip, itinerary)
    if data is None:
        return "There is no plan to book yet."
    try:
        from agentflow.agents.booking import plan_refusal
        from agentflow.config import get_settings
        from agentflow.travel.evidence import trip_from_dict

        parsed = trip_from_dict(data.get("trip"))
        if parsed is None:
            return "The plan has no readable trip."
        refusal = plan_refusal(data, parsed, get_settings())
    except Exception:
        return None
    return refusal.reason if refusal else None


def alternatives_view(trip: dict, itinerary: dict | None) -> dict | None:
    """The flights and hotels the plan searched, with how each compares (section 14.3), or None."""
    if not itinerary or not (itinerary.get("budget") or itinerary.get("days")):
        return None
    try:
        from agentflow.travel.alternatives import build_alternatives
        from agentflow.travel.evidence import trip_from_request

        parsed = trip_from_request(trip.get("request"))
        if parsed is None:
            return None
        editable = review_flags(trip, itinerary)["can_modify"]
        return build_alternatives(parsed, itinerary, editable=editable)
    except Exception:
        return None


def _structured_request(trip: dict) -> dict:
    """The request as `quick_parse` would return it, from the stored fields."""
    request = _dict(trip.get("request"))
    origin, destination = _dict(request.get("origin")), _dict(request.get("destination"))
    budget = _dict(request.get("budget"))
    found: dict[str, Any] = {}
    if origin.get("city"):
        found["origin_city"] = origin["city"]
    if destination.get("city"):
        found["destination_city"] = destination["city"]
    if request.get("depart_date"):
        found["depart_date"] = request["depart_date"]
    if request.get("return_date"):
        found["return_date"] = request["return_date"]
    if request.get("travellers"):
        found["travellers"] = request["travellers"]
    if budget.get("amount"):
        found["budget"] = budget["amount"]
        found["currency"] = budget.get("currency") or "INR"
    return found


def _parsed_request(trip: dict) -> dict:
    """What labels the plan: the stored request, else the sentence itself."""
    found = _structured_request(trip)
    if found.get("origin_city") and found.get("destination_city"):
        return found
    try:  # the PIPELINE module owns the parser; labels degrade without it
        from agentflow.travel.text import quick_parse

        parsed = quick_parse(source_text(trip))
    except Exception:
        parsed = {}
    return parsed or found


def _plan_labels(trip: dict) -> tuple[str, dict[int, str]]:
    """`(goal, {task_id: description})`, worded exactly as `build_trip_plan` words them."""
    parsed = _parsed_request(trip)
    origin = _clean(parsed.get("origin_city", ""), 60)
    destination = _clean(parsed.get("destination_city", ""), 60)
    route = f"{origin} → {destination}" if origin and destination else ""

    pieces: list[str] = []
    if route:
        pieces.append(route)
    if parsed.get("depart_date") and parsed.get("return_date"):
        pieces.append(f"{parsed['depart_date']} to {parsed['return_date']}")
    travellers = parsed.get("travellers")
    if travellers:
        pieces.append(f"{travellers} traveller{'s' if travellers != 1 else ''}")
    if parsed.get("budget"):
        pieces.append(f"{parsed.get('currency', 'INR')} {float(parsed['budget']):g} budget")
    goal = ("Trip plan: " + ", ".join(pieces)) if pieces else ""
    if not goal:
        text = source_text(trip)
        goal = "Trip plan: " + _clean(text, 160) if text.strip() else str(trip.get("title") or "Trip plan")

    where = f" in {destination}" if destination else ""
    descriptions = {
        1: "Understand the trip request",
        2: f"Search flights {route}" if route else "Search flights",
        3: f"Find hotels{where}",
        4: f"Find restaurants, sights and weather{where}",
        5: "Build the day-by-day itinerary and budget",
        6: "Book the selected flight and hotel",
        7: "Check prices, totals and bookings",
        8: "Write the trip plan",
    }
    return goal, descriptions


def _booking_timeout() -> int:
    try:
        from agentflow.config import get_settings

        wait = get_settings().approval_timeout_seconds
        return min(600, max(BOOKING_TIMEOUT_FLOOR, int(wait) + 60))
    except Exception:
        return BOOKING_TIMEOUT_FLOOR


def goal_of(trip: dict) -> str:
    return _plan_labels(trip)[0]


def plan_view(trip: dict) -> dict:
    """The static eight-task plan in the shape `Plan.model_dump()` gives it."""
    goal, descriptions = _plan_labels(trip)
    booking_timeout = _booking_timeout()
    return {
        "goal": goal,
        "tasks": [
            {
                "task_id": d.task_id,
                "description": descriptions[d.task_id],
                "assigned_agent": d.agent,
                "priority": d.priority,
                "depends_on": list(d.depends_on),
                "criticality": d.criticality,
                "calculation_expression": None,
                "timeout_seconds": d.timeout_seconds or booking_timeout,
                "max_retries": d.max_retries,
            }
            for d in STEP_DEFS
        ],
    }


# --- the workflow --------------------------------------------------------------------


def workflow_view(
    trip: dict,
    itinerary: dict | None = None,
    bookings: list[dict] | None = None,
    *,
    detail: bool = False,
) -> dict:
    """The `Workflow` the frontend types describe (frontend/src/api/types.ts).

    `bookings` is accepted for symmetry with the other views; a workflow own
    fields do not need it. `detail=True` (the single-trip read) adds what only a
    full plan can answer: `can_modify`, `can_book`, `book_blocked_reason`
    (docs/TRAVEL_CONTRACT.md section 14.2). `style` and `booking_status` are always there.
    """
    planning = _dict(trip.get("planning"))
    state = planning_state(trip)
    finished = planning.get("finished_at")
    if finished is None and state not in ACTIVE_STATES:
        finished = trip.get("updated_at")
    answer = _dict(itinerary).get("summary_markdown")
    view = {
        "workflow_id": workflow_id_of(trip),
        "user_request": source_text(trip),
        "goal": goal_of(trip),
        "status": "pending" if state == "queued" else state,
        "plan": plan_view(trip),
        "final_answer": answer or None,
        "warnings": [str(w) for w in _list(trip.get("warnings"))],
        "totals": {},
        "created_at": _iso(trip.get("created_at")),
        "finished_at": _iso(finished),
        "style": style_of(trip),
        "booking_status": booking_status_of(trip),
    }
    if detail:
        view.update(review_flags(trip, itinerary))
    return view


# --- the tasks -----------------------------------------------------------------------


def _steps_by_key(trip: dict) -> dict[str, dict]:
    return {
        str(step.get("key")): step
        for step in _list(_dict(trip.get("planning")).get("steps"))
        if isinstance(step, dict)
    }


def _trip_data(trip: dict) -> dict | None:
    """`{kind: "trip", trip: {...}}` from the stored request (task 1 and 5)."""
    request = _dict(trip.get("request"))
    origin, destination = _dict(request.get("origin")), _dict(request.get("destination"))
    if not destination.get("city"):
        return None
    budget = _dict(request.get("budget"))
    return {
        "origin_city": origin.get("city"),
        "origin_iata": origin.get("iata"),
        "destination_city": destination.get("city"),
        "destination_iata": destination.get("iata"),
        "depart_date": request.get("depart_date"),
        "return_date": request.get("return_date"),
        "travellers": request.get("travellers"),
        "budget": _whole(budget.get("amount")),
        "currency": budget.get("currency") or "INR",
        "interests": list(_list(request.get("interests"))),
        "destination_lat": destination.get("lat"),
        "destination_lon": destination.get("lon"),
        "destination_country_code": destination.get("country_code"),
        "nights": request.get("nights"),
        "style": style_of(trip),
    }


def _understand_data(trip: dict) -> dict | None:
    data = _trip_data(trip)
    return {"kind": "trip", "trip": data} if data else None


def _flights_data(itinerary: dict | None) -> dict | None:
    flights = _dict(_dict(_dict(itinerary).get("options")).get("flights"))
    if not flights:
        return None
    return {
        "kind": "flights",
        "outbound": list(_list(flights.get("outbound"))),
        "inbound": list(_list(flights.get("inbound"))),
        "bookable": flights.get("bookable"),
    }


def _hotels_data(itinerary: dict | None) -> dict | None:
    hotels = _dict(itinerary).get("options")
    if not isinstance(hotels, dict) or "hotels" not in hotels:
        return None
    return {"kind": "hotels", "options": list(_list(hotels.get("hotels")))}


def _places_data(itinerary: dict | None) -> dict | None:
    it = _dict(itinerary)
    places = _dict(_dict(it.get("options")).get("places"))
    if not places and not it.get("weather"):
        return None
    return {
        "kind": "places",
        "food": list(_list(places.get("food"))),
        "sights": list(_list(places.get("sights"))),
        "weather": list(_list(it.get("weather"))),
    }


def _flight_selection(itinerary: dict) -> dict | None:
    flight = _dict(_dict(itinerary.get("selection")).get("flight"))
    outbound, inbound = flight.get("outbound"), flight.get("inbound")
    if not outbound and not inbound:
        return None
    return {"outbound": outbound or None, "inbound": inbound or None}


def _itinerary_data(trip: dict, itinerary: dict | None) -> dict | None:
    if not itinerary or not (itinerary.get("budget") or itinerary.get("days")):
        return None
    selection = _dict(itinerary.get("selection"))
    return {
        "kind": "itinerary",
        "trip": _trip_data(trip),
        "flight": _flight_selection(itinerary),
        "hotel": selection.get("hotel") or None,
        "budget": itinerary.get("budget"),
        "weather": list(_list(itinerary.get("weather"))),
        "days": list(_list(itinerary.get("days"))),
        "notes": list(_list(itinerary.get("notes"))),
    }


def _verification_data(trip: dict) -> dict | None:
    verification = _dict(trip.get("verification"))
    if not verification:
        return None
    checks: dict[str, bool] = {}
    for check in _list(verification.get("checks")):
        if isinstance(check, dict) and check.get("key"):
            checks[str(check["key"])] = bool(check.get("passed"))
    return {
        "checks": checks,
        "issues": [str(i) for i in _list(verification.get("issues"))],
        "unverified_claims": [],
        "review": verification.get("review") or None,
    }


# --- bookings, in the shape of sample_booking.json -------------------------------------


_BOOKING_STATUSES = {"booked", "partial", "skipped", "failed"}


def _provider_name(row: dict, kind: str) -> str:
    return str(row.get("provider") or ("duffel" if kind == "flight" else "liteapi"))


def _failure_message(row: dict) -> str:
    for attempt in reversed(_list(row.get("attempts"))):
        message = _dict(attempt).get("message")
        if message and _dict(attempt).get("outcome") != "ok":
            return str(message)
    return "The booking did not complete."


def _booked_message(row: dict, kind: str) -> str:
    name = "Duffel" if kind == "flight" else "LiteAPI"
    if row.get("sandbox") is False:
        return f"Booked with {name}."
    return f"Booked in the {name} sandbox. No money moved."


def _flight_leg(row: dict) -> dict:
    reference = _dict(row.get("reference"))
    price = _dict(row.get("price"))
    return {
        "status": "booked",
        "provider": _provider_name(row, "flight"),
        "order_id": reference.get("provider_order_id"),
        "reference": reference.get("code"),
        "total_amount": price.get("amount"),
        "currency": price.get("currency"),
        "slices": list(_list(_dict(row.get("flight")).get("slices"))),
        "passengers": [
            {"given_name": p.get("given_name"), "family_name": p.get("family_name")}
            for p in _list(row.get("travellers"))
            if isinstance(p, dict)
        ],
        "source_url": row.get("source_url"),
        "message": _booked_message(row, "flight"),
    }


def _hotel_leg(row: dict) -> dict:
    reference = _dict(row.get("reference"))
    hotel = _dict(row.get("hotel"))
    price = _dict(row.get("price"))
    return {
        "status": "booked",
        "provider": _provider_name(row, "hotel"),
        "booking_id": reference.get("code"),
        "confirmation_code": reference.get("confirmation_code"),
        "hotel_name": hotel.get("name"),
        "checkin": hotel.get("checkin"),
        "checkout": hotel.get("checkout"),
        "total_amount": price.get("amount"),
        "currency": price.get("currency"),
        "source_url": row.get("source_url"),
        "message": _booked_message(row, "hotel"),
    }


_LEG_STATUSES = {"booked", "skipped", "failed"}


def _stored_leg(stored: dict, kind: str) -> dict:
    """What the booking step reported for a leg: `{status, message}` (`trips.booking.legs`)."""
    leg = _dict(_dict(stored.get("legs")).get(kind))
    return {
        "status": leg.get("status") if leg.get("status") in _LEG_STATUSES else None,
        "message": str(leg["message"]) if leg.get("message") else None,
    }


def _leg(row: dict | None, kind: str, reported: dict) -> dict | None:
    """The leg for a stored booking row, or None when there is no row.

    The booking step's own words (`reported`) win over text derived here, because
    they say *why* a leg was skipped or failed.
    """
    if row is None:
        return None
    status = row.get("status")
    provider = _provider_name(row, kind)
    if status == "confirmed":
        leg = _flight_leg(row) if kind == "flight" else _hotel_leg(row)
        if reported["status"] == "booked" and reported["message"]:
            leg["message"] = reported["message"]
        return leg
    if status == "failed":
        return {
            "status": "failed",
            "provider": provider,
            "message": (reported["message"] if reported["status"] == "failed" else None)
            or _failure_message(row),
        }
    if status == "cancelled":
        return {"status": "skipped", "provider": provider, "message": "This booking was cancelled."}
    # `pending`: a claim whose outcome was never recorded. It is deliberately not
    # retried, because the provider may already have booked.
    return {
        "status": "skipped",
        "provider": provider,
        "message": (reported["message"] if reported["status"] == "skipped" else None)
        or (
            "An earlier attempt to book this is on record without an outcome. It was not "
            "repeated, to avoid booking twice. Check the provider dashboard."
        ),
    }


PENDING_LEG_MESSAGE = "Not booked yet."


def _pending_booking(stored: dict) -> dict:
    """Review before booking: nothing is booked yet, and nothing is claimed."""
    legs = _dict(stored.get("legs"))
    return {
        "kind": "booking",
        "sandbox": bool(stored.get("sandbox", True)),
        "status": "pending",
        "flight": {
            "status": "pending",
            "message": _dict(legs.get("flight")).get("message") or PENDING_LEG_MESSAGE,
        },
        "hotel": {
            "status": "pending",
            "message": _dict(legs.get("hotel")).get("message") or PENDING_LEG_MESSAGE,
        },
        "notes": [],
    }


def _booking_data(trip: dict, itinerary: dict | None, bookings: list[dict]) -> dict | None:
    stored = _dict(trip.get("booking"))
    rows = {str(b.get("kind")): b for b in bookings if isinstance(b, dict)}
    if not rows and not stored and not itinerary:
        return None
    if stored.get("status") == "pending":
        return _pending_booking(stored)

    selection = _dict(_dict(itinerary).get("selection"))
    flight_plan = _flight_selection(itinerary or {}) if itinerary else None
    want_flight = bool(
        (flight_plan and flight_plan.get("outbound") and flight_plan.get("inbound"))
        or "flight" in rows
    )
    want_hotel = bool(selection.get("hotel") or "hotel" in rows)

    flight = _leg(rows.get("flight"), "flight", _stored_leg(stored, "flight"))
    hotel = _leg(rows.get("hotel"), "hotel", _stored_leg(stored, "hotel"))

    if flight is None:
        # No row, so nothing was booked: believe the step's report only if it says so.
        reported = _stored_leg(stored, "flight")
        said = reported["status"] in ("skipped", "failed")
        flight = {
            "status": reported["status"] if said else "skipped",
            "message": (reported["message"] if said else None)
            or "No round-trip flight is in the plan.",
        }
    if hotel is None:
        reported = _stored_leg(stored, "hotel")
        said = reported["status"] in ("skipped", "failed")
        if said and reported["message"]:
            message = reported["message"]
        elif want_flight and flight["status"] != "booked":
            message = (
                "The hotel was not booked because the flight could not be: a hotel "
                "without the flight would leave the trip half arranged."
            )
        else:
            message = "No hotel is in the plan."
        hotel = {"status": reported["status"] if said else "skipped", "message": message}

    planned = [k for k, wanted in (("flight", want_flight), ("hotel", want_hotel)) if wanted]
    legs = {"flight": flight, "hotel": hotel}
    booked = [k for k in planned if legs[k]["status"] == "booked"]
    stored_status = {"partially_booked": "partial"}.get(stored.get("status"), stored.get("status"))
    if stored_status in _BOOKING_STATUSES:
        status = stored_status
    elif planned and len(booked) == len(planned):
        status = "booked"
    elif booked:
        status = "partial"
    elif any(legs[k]["status"] == "failed" for k in planned):
        status = "failed"
    else:
        status = "skipped"

    sandbox = stored.get("sandbox")
    if sandbox is None:
        sandbox = all(b.get("sandbox", True) is not False for b in rows.values())
    return {
        "kind": "booking",
        "sandbox": bool(sandbox),
        "status": status,
        "flight": flight,
        "hotel": hotel,
        "notes": [str(n) for n in _list(stored.get("notes"))],
    }


# --- sources, summaries and the result envelope ---------------------------------------


#: The same shapes under public names, for `agentflow/orchestrator/review.py`, which rebuilds the
#: results of a stored trip so that what it re-checks is exactly what the traveller reads.
itinerary_data = _itinerary_data
booking_data = _booking_data


def sources_view(itinerary: dict | None) -> list[dict]:
    """`itineraries.sources` as `[{source_number, title, url}]`, by number."""
    out = []
    for source in _list(_dict(itinerary).get("sources")):
        if not isinstance(source, dict) or source.get("n") is None:
            continue
        try:
            number = int(source["n"])
        except (TypeError, ValueError):
            continue
        out.append(
            {"source_number": number, "title": source.get("title", ""), "url": source.get("url", "")}
        )
    return sorted(out, key=lambda s: s["source_number"])


def _sources_for(task_id: int, sources: list[dict]) -> list[dict]:
    if task_id == STEP_BY_KEY["answer"].task_id:
        return list(sources)  # the answer cites everything
    return [s for s in sources if s["source_number"] // 100 == task_id]


def _default_summary(
    key: str, trip: dict, itinerary: dict | None, data: Any, *, source_count: int = 0
) -> str:
    """A one-line outcome, for a step that stored no `note`."""
    request = _dict(trip.get("request"))
    data = data if isinstance(data, (dict, list)) else None
    if key == "understand" and isinstance(data, dict):
        t = _dict(data.get("trip"))
        return (
            f"{t.get('origin_city')} → {t.get('destination_city')}, {t.get('depart_date')} to "
            f"{t.get('return_date')} ({t.get('nights')} nights), {_plural(t.get('travellers'), 'traveller')}, "
            f"budget {t.get('currency')} {_money(t.get('budget'))}."
        )
    if key == "flights" and isinstance(data, dict):
        o, d = _dict(request.get("origin")).get("iata"), _dict(request.get("destination")).get("iata")
        where = f" for {o} to {d}" if o and d else ""
        return (
            f"Found {len(data['outbound'])} outbound and {len(data['inbound'])} return flights{where}."
        )
    if key == "hotels" and isinstance(data, dict):
        count = len(data["options"])
        city = _dict(request.get("destination")).get("city")
        return f"Found {_plural(count, 'hotel option')}" + (f" in {city}." if city else ".")
    if key == "places" and isinstance(data, dict):
        return (
            f"Found {len(data['sights'])} sights, {len(data['food'])} restaurants and "
            f"{len(data['weather'])} days of weather."
        )
    if key == "itinerary" and isinstance(data, dict):
        budget = _dict(data.get("budget"))
        currency = budget.get("currency") or ""
        return (
            f"Planned {len(data['days'])} days"
            + (
                f". {currency} {_money(budget.get('remaining'))} of "
                f"{currency} {_money(budget.get('total_budget'))} remains."
                if budget
                else "."
            )
        )
    if key == "booking" and isinstance(data, dict):
        status = data.get("status")
        if status == "pending":
            return "Not booked yet. Review the plan, then book it when you are happy."
        if status == "booked":
            return "Booked the trip" + (" in the sandbox; no money moved." if data.get("sandbox") else ".")
        if status == "partial":
            return "Partly done: one leg is booked, but the other could not be. See the warnings."
        if status == "failed":
            return "No trip bookings were made: a provider call failed. See the warnings."
        return "No trip bookings were made: see the warnings for the reason."
    if key == "verification" and isinstance(data, dict):
        checks = data["checks"]
        passed = sum(1 for ok in checks.values() if ok)
        issues = len(data["issues"])
        if checks and passed == len(checks) and not issues:
            return f"All {len(checks)} checks passed."
        return f"{passed} of {len(checks)} checks passed" + (
            f"; {_plural(issues, 'issue')} found." if issues else "."
        )
    if key == "answer":
        return f"Wrote your trip summary, citing {_plural(source_count, 'source')}."
    return ""


def _data_for(
    key: str, trip: dict, itinerary: dict | None, bookings: list[dict]
) -> dict | None:
    if key == "understand":
        return _understand_data(trip)
    if key == "flights":
        return _flights_data(itinerary)
    if key == "hotels":
        return _hotels_data(itinerary)
    if key == "places":
        return _places_data(itinerary)
    if key == "itinerary":
        return _itinerary_data(trip, itinerary)
    if key == "booking":
        return _booking_data(trip, itinerary, bookings)
    if key == "verification":
        return _verification_data(trip)
    return None  # the answer carries its text in `summary`


def tasks_view(
    trip: dict, itinerary: dict | None = None, bookings: list[dict] | None = None
) -> list[dict]:
    """The legacy tasks: one per step that has started, in task order.

    A step that is still `pending`, or was `skipped` without ever starting (the run
    ended first), has no task, as in the old engine (a task record appeared when its
    run began). A running step has no `result` yet.
    """
    bookings = bookings or []
    steps = _steps_by_key(trip)
    _goal, descriptions = _plan_labels(trip)
    sources = sources_view(itinerary)

    tasks: list[dict] = []
    for definition in STEP_DEFS:
        step = steps.get(definition.key)
        status = _TASK_STATUS.get(str(_dict(step).get("status")))
        if step is None or status is None:
            continue
        if status == "skipped" and not step.get("started_at") and not step.get("attempts"):
            continue  # it never ran (the run ended first), so it has no task, as when pending

        attempt = step.get("attempts") or 1
        result: dict | None = None
        if status in ("success", "skipped", "failed"):
            warnings = [str(w) for w in _list(step.get("warnings"))]
            if status == "failed":
                # A failure that carries only a note (a retry's reason, left behind by
                # a restart) still says why.
                if not warnings and step.get("note"):
                    warnings = [str(step["note"])]
                result = {
                    "status": "failed",
                    "summary": "",
                    "claims": [],
                    "sources": [],
                    "warnings": warnings,
                    "raw_ref": None,
                    "data": None,
                }
            else:
                data = _data_for(definition.key, trip, itinerary, bookings)
                # One short line about the step. The written plan itself is only in
                # `workflow.final_answer`; the answer task carries every source.
                summary = str(step.get("note") or "") or _default_summary(
                    definition.key, trip, itinerary, data, source_count=len(sources)
                )
                result = {
                    "status": "success" if status == "success" else "skipped",
                    "summary": summary,
                    "claims": [],
                    "sources": _sources_for(definition.task_id, sources),
                    "warnings": warnings,
                    "raw_ref": None,
                    "data": data,
                }
        tasks.append(
            {
                "task_id": definition.task_id,
                "agent": definition.agent,
                "description": str(step.get("label") or "") or descriptions[definition.task_id],
                "dependencies": list(definition.depends_on),
                "criticality": definition.criticality,
                "status": status,
                "attempt": attempt,
                "started_at": _iso(step.get("started_at")),
                "finished_at": _iso(step.get("finished_at")),
                "duration_ms": step.get("duration_ms"),
                "result": result,
            }
        )
    return tasks


# --- the events ----------------------------------------------------------------------


def events_view(
    trip: dict, itinerary: dict | None = None, bookings: list[dict] | None = None
) -> list[dict]:
    """The event timeline of a finished (or partly finished) trip, synthesised.

    `workflow_started`, `plan_ready`, a `task_started` and a `task_completed` or
    `task_failed` per step that ran, then `workflow_finished`, numbered from 1 in
    time order with the stored timestamps. `llm_call` events do not exist any
    more. A run that ended before it began (cancelled, or planning failed) is a
    lone `workflow_finished`, as the old engine wrote it.

    This is for trips that are over. A running trip's events come from the
    in-memory bus, because their sequence numbers belong to the live run.
    """
    planning = _dict(trip.get("planning"))
    tasks = tasks_view(trip, itinerary, bookings)
    created = _as_dt(trip.get("created_at"))
    started = _as_dt(planning.get("started_at"))
    finished = _as_dt(planning.get("finished_at")) or _as_dt(trip.get("updated_at"))
    state = planning_state(trip)

    entries: list[tuple[datetime | None, str, dict]] = []
    began = started is not None or bool(tasks)
    if began:
        first = started or created
        entries.append((first, "workflow_started", {"request": source_text(trip)}))
        entries.append((first, "plan_ready", {"plan": plan_view(trip)}))

    for task in tasks:
        base = {"task_id": task["task_id"], "agent": task["agent"]}
        began_at = _as_dt(task["started_at"])
        ended_at = _as_dt(task["finished_at"]) or began_at
        entries.append(
            (
                began_at,
                "task_started",
                {
                    **base,
                    "attempt": task["attempt"],
                    "description": task["description"],
                },
            )
        )
        result = task.get("result")
        if result is None:
            continue  # still running when the record was last written
        if task["status"] == "failed":
            entries.append(
                (
                    ended_at,
                    "task_failed",
                    {**base, "criticality": task["criticality"], "warnings": result["warnings"]},
                )
            )
        else:
            entries.append(
                (
                    ended_at,
                    "task_completed",
                    {**base, "summary": result["summary"][:500], "warnings": result["warnings"]},
                )
            )

    if state not in ACTIVE_STATES:
        # The finish is the last thing that happened, whatever the stored clocks say.
        latest = max((when for when, _kind, _payload in entries if when), default=None)
        if latest is not None and (finished is None or finished < latest):
            finished = latest
        entries.append(
            (
                finished,
                "workflow_finished",
                {
                    "status": state,
                    "totals": {},
                    "warnings": [str(w) for w in _list(trip.get("warnings"))][:50],
                },
            )
        )

    # Steps 2 to 4 run in parallel, so natural order is not time order. Sort by
    # the stored timestamps; an entry without one inherits the one before it, and
    # the sort is stable, so a step's start still precedes its end.
    stamped: list[tuple[datetime, int, str, dict]] = []
    last = created or datetime.fromtimestamp(0, UTC)
    for index, (when, kind, payload) in enumerate(entries):
        last = when or last
        stamped.append((last, index, kind, payload))
    stamped.sort(key=lambda item: (item[0], item[1]))

    wid = workflow_id_of(trip)
    return [
        {
            "workflow_id": wid,
            "seq": seq,
            "type": kind,
            "payload": payload,
            "ts": when.isoformat(),
        }
        for seq, (when, _index, kind, payload) in enumerate(stamped, start=1)
    ]
