"""`users`: accounts, travel profile and preferences, counters. See docs/DATABASE.md 4.1."""

from __future__ import annotations

from agentflow.db.schema._base import (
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

ROLES = ("user", "admin")
STATUSES = ("active", "suspended")

def _loose(properties: dict, *, nullable_object: bool = False) -> dict:
    """An object node with no required fields (`obj([], ...)` would emit an empty
    `required`, which MongoDB refuses)."""
    return {
        "bsonType": ["object", "null"] if nullable_object else "object",
        "properties": properties,
    }


_HOME = _loose(
    {
        "city": nullable(STRING),
        "iata": nullable(STRING),
        "country_code": nullable(STRING),
    },
    nullable_object=True,
)

_PROFILE = _loose({"home": _HOME, "phone": nullable(STRING)})

_PREFERENCES = _loose(
    {
        "currency": STRING,
        "interests": {"bsonType": "array", "items": STRING},
        "default_travellers": INT,
        "default_budget": nullable(NUMBER),
    }
)

_STATS = _loose({"trips": INT, "bookings": INT, "last_trip_at": nullable(DATE)})

VALIDATOR = obj(
    ["email", "name", "password_hash", "role", "status", "created_at"],
    {
        "schema_version": INT,
        "email": STRING,
        "name": STRING,
        "password_hash": STRING,
        "role": enum(*ROLES),
        "status": enum(*STATUSES),
        "profile": _PROFILE,
        "preferences": _PREFERENCES,
        "stats": _STATS,
        "last_login_at": nullable(DATE),
        "created_at": DATE,
        "updated_at": DATE,
    },
)

SPEC = CollectionSpec(
    name="users",
    database="users",
    description="Accounts, travel profile and preferences, trip counters.",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "users_email_unique",
            (("email", 1),),
            unique=True,
            why="Sign-in lookup, and the database (not a read-then-write check) refuses a duplicate registration.",
        ),
        IndexSpec(
            "users_role",
            (("role", 1),),
            why="The admin screen lists administrators and users separately.",
        ),
        IndexSpec(
            "users_created",
            (("created_at", -1),),
            why="The admin user list shows the newest accounts first.",
        ),
    ),
)
