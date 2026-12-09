"""The TripPilot database layout, as code.

Eleven collections in three databases (`agentflow/db/layout.py`):

    users    who:  users, sessions, login_attempts, audit_log
    travel   what: destinations, provider_cache, trips, itineraries, bookings
    planner  how each plan was made: runs, run_steps

Travel is about who the traveller is, how they are signed in, what trip they asked for, the
plan we built, what was booked and the reference data behind it. The planner database is
the record of how each plan was produced: which run, which steps, how long, how it ended.
Nothing about models is stored anywhere: no model names, no token counts, no prompts.
Rationale and the research behind it: docs/DATABASE.md.

Each collection is defined in its own module exporting a `SPEC` (a `CollectionSpec`), which
also declares the database the collection lives in. `ensure_schema` creates everything, each
collection in its own database, and is safe to run repeatedly.
"""

from __future__ import annotations

import importlib
from typing import Any

from agentflow.db.layout import DATABASE_ROLES
from agentflow.db.schema._base import (  # noqa: F401
    SCHEMA_VERSION,
    CollectionSpec,
    IndexSpec,
    ensure_collection,
)

#: Creation order. Names are module names under `agentflow.db.schema`.
SCHEMA_MODULES: tuple[str, ...] = (
    "users",
    "sessions",
    "login_attempts",
    "audit_log",
    "destinations",
    "provider_cache",
    "trips",
    "itineraries",
    "bookings",
    "runs",
    "run_steps",
)

#: Collections from the previous (engine-shaped) layout. `drop_legacy` removes them from a
#: database of that layout. None of them is a collection of the current schema.
LEGACY_COLLECTIONS: tuple[str, ...] = (
    "workflows",
    "workflow_tasks",
    "agent_events",
    "llm_calls",
    "research_raw",
    "search_cache",
    "tool_invocations",
    "refresh_tokens",
)


def load_specs(*, allow_missing: bool = False) -> list[CollectionSpec]:
    """Import every schema module and collect its `SPEC`.

    Every spec must declare its database (`users`, `travel` or `planner`).
    """
    specs: list[CollectionSpec] = []
    for name in SCHEMA_MODULES:
        try:
            module = importlib.import_module(f"agentflow.db.schema.{name}")
        except ModuleNotFoundError as exc:
            if allow_missing and exc.name == f"agentflow.db.schema.{name}":
                continue
            raise
        spec = module.SPEC
        if spec.database is None:
            raise ValueError(
                f"agentflow/db/schema/{name}.py: SPEC must declare `database` "
                f"({', '.join(DATABASE_ROLES)})"
            )
        specs.append(spec)
    return specs


def collection_names() -> list[str]:
    return [spec.name for spec in load_specs()]


def collections_by_database(*, allow_missing: bool = False) -> dict[str, list[str]]:
    """`{"users": [...], "travel": [...], "planner": [...]}`: the declared collections of each."""
    grouped: dict[str, list[str]] = {role: [] for role in DATABASE_ROLES}
    for spec in load_specs(allow_missing=allow_missing):
        grouped[spec.database].append(spec.name)
    return grouped


async def ensure_schema(db: Any, *, validate: bool = True, allow_missing: bool = False) -> list[dict[str, Any]]:
    """Create or update every collection, its validator and its indexes. Idempotent.

    `db` is the application's `TripPilotDB`: each collection is created in the database its
    spec declares, and each database appears as soon as its first collection exists. The
    result has one row per collection (`collection`, `database`, `database_name`, `created`,
    `indexes`).
    """
    from agentflow.db.client import TripPilotDB

    if not isinstance(db, TripPilotDB):
        raise TypeError(
            "ensure_schema needs the application's TripPilotDB (get_db() or "
            "TripPilotDB.for_prefix(...)); wrap a database of the previous single-database "
            "layout with TripPilotDB.single(database)"
        )
    return [
        await ensure_collection(db, spec, validate=validate)
        for spec in load_specs(allow_missing=allow_missing)
    ]


async def drop_legacy(database: Any) -> list[str]:
    """Drop the old engine-shaped collections that exist in `database`. Returns the names dropped.

    `database` is ONE plain MongoDB database: the single database of the previous layout. The
    three current databases are never a target, and nothing but the names in
    `LEGACY_COLLECTIONS` is ever dropped (none of which is a current collection, so even a
    database that mixes old and new collections keeps every new one).
    """
    from agentflow.db.client import TripPilotDB

    if isinstance(database, TripPilotDB):
        raise TypeError(
            "drop_legacy works on one database of the previous layout, never on the three "
            "TripPilot databases"
        )
    existing = set(await database.list_collection_names())
    dropped = [name for name in LEGACY_COLLECTIONS if name in existing]
    for name in dropped:
        await database.drop_collection(name)
    return dropped
