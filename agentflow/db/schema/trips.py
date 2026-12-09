"""`trips`: the trip, from the traveller's side. See docs/DATABASE.md 4.7.

One document per trip request. It holds what was asked (`request`), where the trip is in
its life (`status`), the headline numbers a list needs (`headline`), the booking summary and
the verification result. The heavy plan lives in `itineraries`; the reservations live in
`bookings`.

How the plan was made is NOT here: it lives in the planner database (`runs` and `run_steps`).
The trip keeps only two pointers to it, so a list of trips needs no second database:
`latest_run_id` (the most recent run) and `planning_state` (that run's state, copied here so
"my trips that are still planning" is one query). `run_steps` is the single source of truth
for steps; `runs` for the run's state and timings.
"""

from __future__ import annotations

from agentflow.db.schema._base import (
    BOOL,
    DATE,
    INT,
    NUMBER,
    STRING,
    CollectionSpec,
    IndexSpec,
    enum,
    nullable,
    obj,
)
from agentflow.db.schema.run_steps import STEP_KEYS, STEP_STATUSES  # noqa: F401  (re-exported)
from agentflow.db.schema.runs import (  # noqa: F401  (re-exported for callers)
    ACTIVE_STATES,
    RUN_STATES,
    TERMINAL_STATES,
)

#: The trip's life, for the traveller.
TRIP_STATUSES = (
    "planning",
    "planned",
    "booked",
    "partially_booked",
    "failed",
    "cancelled",
    "interrupted",
)

#: The run's states, the states in which it is still going, and those in which it is over.
#: Owned by the planner collections; re-exported here because the trip carries `planning_state`.
PLANNING_STATES = RUN_STATES

#: How the booking step ended, in the vocabulary the booking agent has always used, plus the
#: two states of review-before-booking: `pending` (the plan is shown, nothing is booked yet)
#: and `booking` (the traveller pressed Book and the booking is running).
BOOKING_OUTCOMES = ("booked", "partial", "skipped", "failed", "pending", "booking")

#: The travel style a trip was planned under (`agentflow.travel.models.STYLES`).
TRAVEL_STYLES = ("cheapest", "balanced", "luxury")


def _loose(properties: dict, *, nullable_object: bool = False) -> dict:
    """An object node with no required fields (`obj([], ...)` emits an empty `required`,
    which MongoDB refuses)."""
    return {
        "bsonType": ["object", "null"] if nullable_object else "object",
        "properties": properties,
    }


def _array(items: dict | None = None) -> dict:
    node: dict = {"bsonType": "array"}
    if items is not None:
        node["items"] = items
    return node


_PLACE_REF = _loose(
    {
        "city": nullable(STRING),
        "iata": nullable(STRING),
        "country_code": nullable(STRING),
        "lat": nullable(NUMBER),
        "lon": nullable(NUMBER),
        "timezone": nullable(STRING),
    },
    nullable_object=True,
)

_REQUEST = obj(
    ["source_text"],
    {
        "source_text": STRING,
        "origin": _PLACE_REF,
        "destination": _PLACE_REF,
        "depart_date": STRING,
        "return_date": STRING,
        "nights": INT,
        "travellers": INT,
        "budget": _loose({"amount": NUMBER, "currency": STRING}, nullable_object=True),
        "interests": _array(STRING),
        "style": enum(*TRAVEL_STYLES),
    },
)

_TRAVELLER = _loose(
    {
        "role": enum("lead", "companion"),
        "given_name": STRING,
        "family_name": STRING,
        "email": nullable(STRING),
        "is_placeholder": BOOL,
    }
)

_HEADLINE = _loose(
    {
        "flight": _loose(
            {
                "airline": nullable(STRING),
                "outbound_departure": nullable(STRING),
                "return_departure": nullable(STRING),
                "total": nullable(NUMBER),
                "currency": nullable(STRING),
            },
            nullable_object=True,
        ),
        "hotel": _loose(
            {
                "name": nullable(STRING),
                "stars": nullable(NUMBER),
                "total": nullable(NUMBER),
                "currency": nullable(STRING),
            },
            nullable_object=True,
        ),
        "spent": NUMBER,
        "remaining": NUMBER,
        "within_budget": BOOL,
    },
    nullable_object=True,
)

_BOOKING = _loose(
    {
        "status": enum(*BOOKING_OUTCOMES),
        "sandbox": BOOL,
        "flight_booking_id": nullable(STRING),
        "hotel_booking_id": nullable(STRING),
        "booked_at": nullable(DATE),
        "notes": _array(STRING),
        "legs": _loose({}, nullable_object=True),
    },
    nullable_object=True,
)

_VERIFICATION = _loose(
    {
        "passed": BOOL,
        "checks": _array(obj(["key", "passed"], {"key": STRING, "label": STRING, "passed": BOOL})),
        "issues": _array(STRING),
        "review": nullable(STRING),
        "checked_at": DATE,
    },
    nullable_object=True,
)

VALIDATOR = obj(
    ["user_id", "title", "status", "planning_state", "created_at"],
    {
        "schema_version": INT,
        "user_id": STRING,
        "title": STRING,
        "status": enum(*TRIP_STATUSES),
        "request": _REQUEST,
        "travellers": _array(_TRAVELLER),
        "headline": _HEADLINE,
        "booking": _BOOKING,
        # Pointers to the planner database (see the module docstring).
        "latest_run_id": nullable(STRING),
        "planning_state": enum(*RUN_STATES),
        "verification": _VERIFICATION,
        "warnings": _array(STRING),
        "rerun_of": nullable(STRING),
        "created_at": DATE,
        "updated_at": DATE,
    },
)

SPEC = CollectionSpec(
    name="trips",
    database="travel",
    description="The trip: what was asked, where it stands, the headline numbers and how planning went.",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "trips_user_recent",
            (("user_id", 1), ("created_at", -1)),
            why="My trips, newest first: the trip list and the history screen.",
        ),
        IndexSpec(
            "trips_user_status",
            (("user_id", 1), ("status", 1), ("created_at", -1)),
            why="My trips filtered by status (booked, planned, failed), and the per-status analytics counts.",
        ),
        IndexSpec(
            "trips_user_planning_state",
            (("user_id", 1), ("planning_state", 1), ("created_at", -1)),
            why="My trips filtered by the state of their planning run (the history filter), newest first.",
        ),
        IndexSpec(
            "trips_active",
            (("planning_state", 1),),
            partial={"planning_state": {"$in": list(ACTIVE_STATES)}},
            why="The startup sweep finds trips whose run is still queued or running; the index holds only those, so it stays tiny.",
        ),
        IndexSpec(
            "trips_rerun_of",
            (("rerun_of", 1),),
            sparse=True,
            why="Find the re-plans of a trip.",
        ),
    ),
)
