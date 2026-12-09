"""`itineraries`: the plan, one per trip. See docs/DATABASE.md 4.8.

Holds what the trip list does not need: the options that were considered (a snapshot with
the prices seen at planning time), the choices made, the budget, the day-by-day plan, the
weather, the numbered sources and the written answer. A re-plan creates a new trip, so the
plan needs no revision history.

The shapes inside (`FlightLeg`, `HotelOption`, `Place`, `WeatherDay`, `days`, `budget`) are
exactly those in `agentflow/travel/models.py` and `tests/fixtures/travel/sample_itinerary.json`;
the validator checks the top level only, so provider payloads stay flexible.
"""

from __future__ import annotations

from agentflow.db.schema._base import (
    DATE,
    INT,
    STRING,
    CollectionSpec,
    IndexSpec,
    nullable,
    obj,
)


def _loose(properties: dict, *, nullable_object: bool = False) -> dict:
    return {
        "bsonType": ["object", "null"] if nullable_object else "object",
        "properties": properties,
    }


def _array(items: dict | None = None) -> dict:
    node: dict = {"bsonType": "array"}
    if items is not None:
        node["items"] = items
    return node


_SOURCE = obj(["n", "url"], {"n": INT, "title": STRING, "url": STRING})

_SELECTION = _loose(
    {
        "flight": _loose(
            {"outbound": _loose({}, nullable_object=True), "inbound": _loose({}, nullable_object=True)},
            nullable_object=True,
        ),
        "hotel": _loose({}, nullable_object=True),
    },
    nullable_object=True,
)

_OPTIONS = _loose(
    {
        "flights": _loose(
            {
                "outbound": _array(),
                "inbound": _array(),
                "bookable": {"bsonType": ["bool", "null"]},
            }
        ),
        "hotels": _array(),
        "places": _loose({"food": _array(), "sights": _array()}),
    }
)

VALIDATOR = obj(
    ["trip_id", "user_id", "version", "created_at"],
    {
        "schema_version": INT,
        "trip_id": STRING,
        "user_id": STRING,
        "version": INT,
        "currency": nullable(STRING),
        "selection": _SELECTION,
        "budget": _loose({}, nullable_object=True),
        "days": _array(),
        "weather": _array(),
        "options": _OPTIONS,
        "notes": _array(STRING),
        "sources": _array(_SOURCE),
        "summary_markdown": nullable(STRING),
        "created_at": DATE,
        "updated_at": DATE,
    },
)

SPEC = CollectionSpec(
    name="itineraries",
    database="travel",
    description="The plan, one per trip: options considered, choices, budget, day-by-day, sources and the written answer.",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "itineraries_trip_unique",
            (("trip_id", 1),),
            unique=True,
            why="One plan per trip, and the lookup the trip page makes; the database refuses a second plan for a trip.",
        ),
        IndexSpec(
            "itineraries_user",
            (("user_id", 1), ("created_at", -1)),
            why="A traveller's plans, newest first (exports and ownership checks).",
        ),
    ),
)
