"""`bookings`: reservations, flight and hotel in one collection. See docs/DATABASE.md 4.9.

The attributes of a flight and a hotel differ but the lifecycle is the same, so there is one
collection with a `kind`. A trip has at most one booking per kind, and the database enforces it
(unique `(trip_id, kind)`): a `pending` claim is inserted before the provider is called, so a
retry or a second delivery cannot book twice. A `pending` record that never finished is left
alone on purpose, because the provider may already have booked.

`attempts` is the booking history (each offer tried and its outcome) and replaces the old
tool-call log: it is travel information ("the first airline failed, the second booked").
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

KINDS = ("flight", "hotel")
STATUSES = ("pending", "confirmed", "failed", "cancelled")
ATTEMPT_OUTCOMES = ("ok", "error")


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


_REFERENCE = _loose(
    {
        "code": nullable(STRING),
        "provider_order_id": nullable(STRING),
        "confirmation_code": nullable(STRING),
    },
    nullable_object=True,
)

_PRICE = _loose({"amount": nullable(NUMBER), "currency": nullable(STRING)}, nullable_object=True)

_TRAVELLER = _loose({"given_name": STRING, "family_name": STRING, "is_placeholder": BOOL})

_FLIGHT = _loose({"slices": _array()}, nullable_object=True)

_HOTEL = _loose(
    {
        "hotel_id": nullable(STRING),
        "name": nullable(STRING),
        "address": nullable(STRING),
        "checkin": nullable(STRING),
        "checkout": nullable(STRING),
        "nights": nullable(INT),
        "rooms": nullable(INT),
        "board": nullable(STRING),
        "refundable": {"bsonType": ["bool", "null"]},
        "map_url": nullable(STRING),
    },
    nullable_object=True,
)

_ATTEMPT = obj(
    ["at", "outcome"],
    {
        "at": DATE,
        "offer_id": nullable(STRING),
        "outcome": enum(*ATTEMPT_OUTCOMES),
        "message": nullable(STRING),
    },
)

VALIDATOR = obj(
    ["trip_id", "user_id", "kind", "provider", "status", "sandbox", "created_at"],
    {
        "schema_version": INT,
        "trip_id": STRING,
        "user_id": STRING,
        "kind": enum(*KINDS),
        "provider": STRING,
        "status": enum(*STATUSES),
        "sandbox": BOOL,
        "reference": _REFERENCE,
        "price": _PRICE,
        "travellers": _array(_TRAVELLER),
        "flight": _FLIGHT,
        "hotel": _HOTEL,
        "attempts": _array(_ATTEMPT),
        "source_url": nullable(STRING),
        "booked_at": nullable(DATE),
        "cancelled_at": nullable(DATE),
        "created_at": DATE,
        "updated_at": DATE,
    },
)

SPEC = CollectionSpec(
    name="bookings",
    database="travel",
    description="Flight and hotel reservations, at most one of each per trip, with the offers tried.",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "bookings_trip_kind_unique",
            (("trip_id", 1), ("kind", 1)),
            unique=True,
            why="The idempotency guard: the second claim for a leg of a trip fails in the database, so nothing is booked twice.",
        ),
        IndexSpec(
            "bookings_user_recent",
            (("user_id", 1), ("created_at", -1)),
            why="A traveller's bookings, newest first.",
        ),
        IndexSpec(
            "bookings_reference",
            (("reference.code", 1),),
            sparse=True,
            why="Find a booking from the code a provider or a traveller quotes.",
        ),
    ),
)
