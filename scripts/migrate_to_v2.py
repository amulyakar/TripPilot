"""Convert a database from the previous (engine-shaped) layout to schema version 2.

    python -m scripts.migrate_to_v2                  # DRY RUN: report what would change
    python -m scripts.migrate_to_v2 --apply          # do it
    python -m scripts.migrate_to_v2 --db NAME        # a database other than `travel_planner`

This converts a database of the previous layout IN PLACE, inside that one database. The
application itself now uses three databases (`<prefix>_users`, `<prefix>_travel`,
`<prefix>_planner`, see `agentflow/db/layout.py`); this script works on a single plain
database and creates only the collections of the single-database version 2 layout (not
`runs` and `run_steps`, which belong to the planner database). It is the first step when
the old database is older than that layout; moving its data into the three databases is
a separate migration (docs/DATABASE.md).

docs/DATABASE.md section 9. In order:

1. `users` are converted in place: `is_active` becomes `status`, `last_login` becomes
   `last_login_at`, and `profile`, `preferences`, `stats`, `updated_at` and
   `schema_version: 2` are added. Nothing is lost (hashes, names, roles, ids stay).
2. The legacy `bookings` collection is dropped, but only if it holds no document with
   `schema_version: 2`. Those rows are sandbox test bookings from the old layout (the
   bookings exist only in the providers' sandboxes); the new `bookings` is shaped around
   trips, not workflow runs, and its unique index cannot be built over the old rows.
3. Every collection in `LEGACY_COLLECTIONS` is dropped (workflows, tasks, agent events,
   model calls, raw research, search cache, tool invocations, refresh tokens). Old trips
   are not migrated: they are test runs. Everyone signs in again once, because
   sessions are new.
4. Indexes that the schema does not declare are dropped from the collections it keeps
   (for example `users.email_unique`, now `users_email_unique`: the same key under an
   old name would block the new index).
5. The schema is ensured: every collection with its validator and named indexes.

`audit_log`, `provider_cache` and `login_attempts` stay in place (their documents are
compatible: old audit event names are understood by the audit repository).

It is idempotent: running it again reports "nothing to do". A dry run writes nothing.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def say(text: str = "") -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(encoding, "replace").decode(encoding))


# A user needs converting if it was not written by the new code.
USERS_NEED_CONVERSION: dict[str, Any] = {
    "$or": [
        {"schema_version": {"$ne": 2}},
        {"is_active": {"$exists": True}},
        {"status": {"$exists": False}},
    ]
}


def users_conversion_pipeline() -> list[dict]:
    """One aggregation-pipeline update, applied per document and safe to repeat: every
    field keeps its value when it already exists (`$ifNull`)."""
    return [
        {
            "$set": {
                "status": {
                    "$ifNull": [
                        "$status",
                        {
                            "$cond": [
                                {"$eq": [{"$ifNull": ["$is_active", True]}, False]},
                                "suspended",
                                "active",
                            ]
                        },
                    ]
                },
                "last_login_at": {"$ifNull": ["$last_login_at", {"$ifNull": ["$last_login", None]}]},
                "profile": {"$ifNull": ["$profile", {"$literal": {"home": None, "phone": None}}]},
                "preferences": {
                    "$ifNull": [
                        "$preferences",
                        {
                            "$literal": {
                                "currency": "INR",
                                "interests": [],
                                "default_travellers": 2,
                                "default_budget": None,
                            }
                        },
                    ]
                },
                "stats": {
                    "$ifNull": [
                        "$stats",
                        {"$literal": {"trips": 0, "bookings": 0, "last_trip_at": None}},
                    ]
                },
                "updated_at": {"$ifNull": ["$updated_at", {"$ifNull": ["$created_at", "$$NOW"]}]},
                "schema_version": 2,
            }
        },
        {"$unset": ["is_active", "last_login"]},
    ]


async def _count(db: Any, name: str, query: dict | None = None) -> int:
    return await db[name].count_documents(query or {})


def v2_specs(*, allow_missing: bool = False) -> list:
    """The specs of the single-database version 2 layout: everything except the planner database."""
    from agentflow.db.schema import load_specs

    return [spec for spec in load_specs(allow_missing=allow_missing) if spec.database != "planner"]


async def plan(db: Any) -> dict:
    """What a migration would do to this database. Reads only."""
    from agentflow.db.schema import LEGACY_COLLECTIONS

    specs = v2_specs(allow_missing=True)
    existing = set(await db.list_collection_names())

    users_total = await _count(db, "users") if "users" in existing else 0
    users_convert = (
        await _count(db, "users", USERS_NEED_CONVERSION) if "users" in existing else 0
    )

    bookings: dict[str, Any] = {
        "present": "bookings" in existing, "docs": 0, "v2_docs": 0, "new_shape_docs": 0,
        "action": "absent",
    }
    if bookings["present"]:
        bookings["docs"] = await _count(db, "bookings")
        bookings["v2_docs"] = await _count(db, "bookings", {"schema_version": 2})
        # A booking keyed by `trip_id` was written by the new code even if it somehow lacks
        # `schema_version`; never drop those.
        bookings["new_shape_docs"] = await _count(db, "bookings", {"trip_id": {"$exists": True}})
        declared = next(
            ({i.name for i in s.indexes} for s in specs if s.name == "bookings"), set()
        )
        old_indexes = set(await db.bookings.index_information()) - {"_id_"} - declared
        # Legacy: nothing in it is v2, and it either holds old rows or still carries an
        # index from the old layout. (A new-layout collection that is merely empty stays,
        # which is what makes a second run a no-op.)
        is_legacy = not (bookings["v2_docs"] or bookings["new_shape_docs"]) and (
            bookings["docs"] > 0 or bool(old_indexes)
        )
        bookings["action"] = "drop" if is_legacy else "keep"

    drop_collections = [
        {"name": name, "docs": await _count(db, name)}
        for name in LEGACY_COLLECTIONS
        if name in existing
    ]

    stale_indexes: dict[str, list[str]] = {}
    for spec in specs:
        if spec.name not in existing or (spec.name == "bookings" and bookings["action"] == "drop"):
            continue
        declared = {i.name for i in spec.indexes}
        stale = sorted(n for n in await db[spec.name].index_information() if n != "_id_" and n not in declared)
        if stale:
            stale_indexes[spec.name] = stale

    dropping = {c["name"] for c in drop_collections} | ({"bookings"} if bookings["action"] == "drop" else set())
    create = [s.name for s in specs if s.name not in existing or s.name in dropping]

    return {
        "database": db.name,
        "users": {"present": "users" in existing, "total": users_total, "to_convert": users_convert},
        "bookings": bookings,
        "drop_collections": drop_collections,
        "stale_indexes": stale_indexes,
        "create_collections": create,
        "nothing_to_do": not (
            users_convert
            or bookings["action"] == "drop"
            or drop_collections
            or stale_indexes
            or create
        ),
    }


async def snapshot(db: Any) -> dict[str, dict]:
    """Per collection: documents, index names, and documents that do not satisfy the
    validator (left in place, not validated until they are next rewritten)."""
    specs = v2_specs(allow_missing=True)
    existing = set(await db.list_collection_names())
    out: dict[str, dict] = {}
    for name in sorted(n for n in existing if not n.startswith("system.")):
        spec = next((s for s in specs if s.name == name), None)
        non_conforming = None
        if spec is not None and spec.validator:
            non_conforming = await _count(db, name, {"$nor": [{"$jsonSchema": spec.validator}]})
        out[name] = {
            "docs": await _count(db, name),
            "indexes": sorted(n for n in await db[name].index_information() if n != "_id_"),
            "non_conforming": non_conforming,
            "in_schema": spec is not None,
        }
    return out


async def apply_plan(db: Any, the_plan: dict) -> list[str]:
    """Carry out a plan. Returns one line per thing that changed."""
    from agentflow.db.client import TripPilotDB
    from agentflow.db.schema import drop_legacy, ensure_collection

    actions: list[str] = []

    if the_plan["users"]["to_convert"]:
        result = await db.users.update_many(USERS_NEED_CONVERSION, users_conversion_pipeline())
        actions.append(f"users: converted {result.modified_count} document(s) to the v2 shape")

    if the_plan["bookings"]["action"] == "drop":
        await db.drop_collection("bookings")
        actions.append(
            f"bookings: dropped the legacy collection ({the_plan['bookings']['docs']} document(s), "
            "none with schema_version 2)"
        )

    dropped = await drop_legacy(db)
    by_name = {c["name"]: c["docs"] for c in the_plan["drop_collections"]}
    for name in dropped:
        actions.append(f"{name}: dropped ({by_name.get(name, '?')} document(s))")

    for collection, names in the_plan["stale_indexes"].items():
        for name in names:
            await db[collection].drop_index(name)
            actions.append(f"{collection}: dropped index {name} (not declared by the schema)")

    # One plain database holds every collection of this layout: the facade in `single` mode.
    # Strict: a missing schema module fails loudly.
    single = TripPilotDB.single(db)
    results = [await ensure_collection(single, spec) for spec in v2_specs()]
    for row in results:
        if row["created"]:
            actions.append(f"{row['collection']}: created with {len(row['indexes'])} index(es) and its validator")
    return actions


# --- reporting ------------------------------------------------------------------------------


def format_plan(the_plan: dict) -> str:
    lines = [f"Database: {the_plan['database']}", ""]
    users = the_plan["users"]
    if users["present"]:
        lines.append(
            f"users: {users['total']} document(s), {users['to_convert']} to convert "
            "(is_active -> status, last_login -> last_login_at, + profile, preferences, stats, "
            "updated_at, schema_version)"
        )
    else:
        lines.append("users: no collection yet")
    bookings = the_plan["bookings"]
    if bookings["action"] == "drop":
        lines.append(
            f"bookings: legacy collection, {bookings['docs']} document(s) and none with "
            "schema_version 2 -> will be DROPPED and recreated"
        )
    elif bookings["action"] == "keep":
        lines.append(
            f"bookings: new layout ({bookings['docs']} document(s), {bookings['v2_docs']} with "
            "schema_version 2) -> kept as is"
        )
    else:
        lines.append("bookings: no collection yet")
    if the_plan["drop_collections"]:
        lines.append("legacy collections to drop:")
        lines += [f"  - {c['name']} ({c['docs']} document(s))" for c in the_plan["drop_collections"]]
    else:
        lines.append("legacy collections to drop: none")
    if the_plan["stale_indexes"]:
        lines.append("indexes to drop (not declared by the schema):")
        lines += [f"  - {c}: {', '.join(n)}" for c, n in the_plan["stale_indexes"].items()]
    else:
        lines.append("indexes to drop: none")
    if the_plan["create_collections"]:
        lines.append("collections to create: " + ", ".join(the_plan["create_collections"]))
    else:
        lines.append("collections to create: none")
    return "\n".join(lines)


def format_snapshot(title: str, snap: dict[str, dict]) -> str:
    width = max([len(n) for n in snap] + [len("collection")])
    lines = [title, f"  {'collection'.ljust(width)}  {'docs':>6}  {'idx':>3}  notes"]
    lines.append(f"  {'-' * width}  {'-' * 6}  {'-' * 3}  {'-' * 30}")
    for name, info in snap.items():
        notes = []
        if not info["in_schema"]:
            notes.append("legacy (not in the v2 schema)")
        if info["non_conforming"]:
            notes.append(f"{info['non_conforming']} document(s) predate the validator")
        lines.append(
            f"  {name.ljust(width)}  {info['docs']:>6}  {len(info['indexes']):>3}  {'; '.join(notes)}"
        )
    return "\n".join(lines)


async def run(db_name: str | None, apply: bool) -> int:
    from pymongo import AsyncMongoClient

    from agentflow.config import get_settings
    from agentflow.db.layout import LEGACY_DB_NAME

    settings = get_settings()
    name = db_name or LEGACY_DB_NAME
    client = AsyncMongoClient(settings.mongodb_url, serverSelectionTimeoutMS=5000, tz_aware=True)
    try:
        try:
            await client.admin.command("ping")
        except Exception as exc:
            print(f"FAILED: cannot reach MongoDB: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1

        db = client[name]
        if name not in await client.list_database_names():
            say(f"Database '{name}' does not exist; nothing to migrate.")
            if not apply:
                return 0

        the_plan = await plan(db)
        say("MIGRATE TO SCHEMA VERSION 2  -  " + ("APPLYING" if apply else "DRY RUN (nothing will be changed)"))
        say()
        say(format_plan(the_plan))
        say()
        before = await snapshot(db)
        say(format_snapshot("Before:", before))

        if not apply:
            say()
            say(
                "Nothing to do." if the_plan["nothing_to_do"]
                else "Dry run only. Re-run with --apply to make these changes."
            )
            return 0

        actions = await apply_plan(db, the_plan)
        say()
        say("Changed:" if actions else "Changed: nothing (already at schema version 2).")
        for line in actions:
            say(f"  - {line}")
        say()
        say(format_snapshot("After:", await snapshot(db)))
        say()
        say("Next: python -m scripts.init_db   (seeds the destinations; demo accounts if missing)")
        return 0
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        await client.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert a database from the previous layout to schema version 2 "
        "(dry run unless --apply is given)."
    )
    parser.add_argument("--apply", action="store_true", help="make the changes (default: only report)")
    parser.add_argument("--db", help="the database to convert (default: travel_planner, the previous layout's)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    args = parse_args(argv)
    return asyncio.run(run(args.db, args.apply))


if __name__ == "__main__":
    sys.exit(main())
