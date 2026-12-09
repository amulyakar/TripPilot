"""Move the old single database into the three-database layout.

    python -m scripts.migrate_to_v3 --dry-run            # report what would be copied, change nothing
    python -m scripts.migrate_to_v3                      # copy, merging by _id (idempotent)
    python -m scripts.migrate_to_v3 --replace            # clear the targets first, then copy
    python -m scripts.migrate_to_v3 --from NAME          # the source database (default: travel_planner)
    python -m scripts.migrate_to_v3 --prefix NAME        # the target prefix (default: MONGODB_PREFIX)

The source is ONE database of schema version 2 (`users`, `sessions`, `login_attempts`,
`audit_log`, `destinations`, `provider_cache`, `trips`, `itineraries`, `bookings`; a database
older than that is first converted with `scripts.migrate_to_v2`). The targets are
`<prefix>_users`, `<prefix>_travel` and `<prefix>_planner`:

* `users`, `sessions`, `login_attempts`, `audit_log`            -> `<prefix>_users`
* `destinations`, `provider_cache`, `itineraries`, `bookings`   -> `<prefix>_travel`, unchanged
* `trips`                                                       -> `<prefix>_travel`, each trip loses its
  embedded `planning` block and gets `latest_run_id` and `planning_state` instead;
* that `planning` block becomes one `runs` document and its steps one `run_steps` document each,
  in `<prefix>_planner`.

Every document keeps its `_id`, so the run is safe to repeat: it upserts by `_id`, and the ids of
the runs and steps it creates are derived from the trip's, so a second run replaces rather than
duplicates. `--replace` empties the target collections first; it is needed when the targets
already hold other data (init_db seeds demo accounts whose ids would not match the old users'
trips and sessions). It touches only the eleven collections of the three target databases.

The source is NEVER modified or dropped. After copying, the source and target counts are
compared per collection and the script exits non-zero on any mismatch (a collection with a TTL
index may legitimately lose documents that expired while copying; that is allowed for and
named in the report).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

#: Copied unchanged, in this order.
PLAIN_COLLECTIONS = (
    "users", "sessions", "login_attempts", "audit_log", "destinations", "provider_cache",
    "itineraries", "bookings",
)

#: Collections whose documents expire on their own: a copied document may be gone by the time
#: the count is taken, and that is not a failure.
EXPIRING = {"sessions": "expires_at", "login_attempts": "expires_at", "provider_cache": "expires_at"}

BATCH = 500


def say(text: str = "") -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(encoding, "replace").decode(encoding))


def _derived_id(*parts: str):
    """A stable ObjectId from the given strings, so repeating the migration upserts the same ids."""
    from bson import ObjectId

    return ObjectId(hashlib.sha1(":".join(parts).encode()).hexdigest()[:24])


def split_trip(trip: dict) -> tuple[dict, dict | None, list[dict]]:
    """`(new trip, run, steps)` for one old trip document. Pure: no database."""
    from agentflow.db.schema.run_steps import STEP_KEYS, STEP_STATUSES
    from agentflow.db.schema.runs import RUN_STATES

    trip = dict(trip)
    planning = trip.pop("planning", None)
    trip_id = str(trip["_id"])
    if planning is None:
        # Nothing to split (already in the new shape, or a trip that never had a block).
        trip.setdefault("planning_state", "queued")
        trip.setdefault("latest_run_id", None)
        return trip, None, []

    state = planning.get("state")
    if state not in RUN_STATES:
        state = {"planned": "completed", "booked": "completed", "partially_booked": "completed",
                 "failed": "failed", "cancelled": "cancelled", "interrupted": "interrupted"}.get(
            trip.get("status"), "interrupted")
    run_oid = _derived_id("run", trip_id)
    run_id = str(run_oid)
    steps: list[dict] = []
    for step in planning.get("steps") or []:
        key = step.get("key")
        if key not in STEP_KEYS:
            continue
        steps.append(
            {
                "_id": _derived_id("step", run_id, key),
                "schema_version": 2,
                "run_id": run_id,
                "trip_id": trip_id,
                "user_id": trip["user_id"],
                "key": key,
                "order": STEP_KEYS.index(key) + 1,
                "label": step.get("label") or key,
                "status": step.get("status") or "pending",
                "attempts": step.get("attempts") or 0,
                "started_at": step.get("started_at"),
                "finished_at": step.get("finished_at"),
                "duration_ms": step.get("duration_ms"),
                "note": step.get("note"),
                "warnings": list(step.get("warnings") or []),
                "error": None,
            }
        )
    counts = {status: 0 for status in STEP_STATUSES}
    for step in steps:
        if step["status"] in counts:
            counts[step["status"]] += 1
    warnings = list(trip.get("warnings") or [])
    created = trip.get("created_at") or datetime.now(UTC)
    run = {
        "_id": run_oid,
        "schema_version": 2,
        "trip_id": trip_id,
        "user_id": trip["user_id"],
        "number": 1,
        "request": (trip.get("request") or {}).get("source_text") or "",
        "state": state,
        "started_at": planning.get("started_at"),
        "finished_at": planning.get("finished_at"),
        "duration_ms": planning.get("duration_ms"),
        "steps_summary": {"total": len(steps), **counts},
        "warning_count": len(warnings),
        "error": str(warnings[0])[:500] if state == "failed" and warnings else None,
        "created_at": created,
        "updated_at": trip.get("updated_at") or created,
    }
    trip["latest_run_id"] = run_id
    trip["planning_state"] = state
    return trip, run, steps


async def _upsert(collection: Any, documents: list[dict]) -> int:
    """Upsert documents by `_id` in batches; returns how many were written."""
    from pymongo import ReplaceOne

    written = 0
    for start in range(0, len(documents), BATCH):
        batch = documents[start:start + BATCH]
        await collection.bulk_write([ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in batch], ordered=True)
        written += len(batch)
    return written


async def _drop_stale_indexes(target: Any) -> list[str]:
    """Drop indexes the schema no longer declares (an earlier init_db left `trips_planning_state`)."""
    from agentflow.db.schema import load_specs

    dropped = []
    for spec in load_specs():
        collection = target[spec.name]
        if spec.name not in await target.list_collection_names():
            continue
        declared = {i.name for i in spec.indexes}
        for name in await collection.index_information():
            if name != "_id_" and name not in declared:
                await collection.drop_index(name)
                dropped.append(f"{spec.name}.{name}")
    return dropped


async def migrate(
    source: Any,
    target: Any,
    *,
    dry_run: bool = False,
    replace: bool = False,
    out=say,
) -> dict:
    """Copy `source` (one plain database) into `target` (a `TripPilotDB`). Returns the report:
    `{"rows": [{collection, source, target, ok, note}], "ok": bool, ...}`."""
    from agentflow.db.schema import collection_names, ensure_schema

    if source.name in target.names.values():
        raise ValueError(f"the source '{source.name}' is one of the target databases")
    present = set(await source.list_collection_names())
    needed = {*PLAIN_COLLECTIONS, "trips"}
    if "trips" not in present:
        raise ValueError(f"'{source.name}' has no trips collection: is it a TripPilot database?")
    if await source.users.count_documents({"schema_version": {"$ne": 2}}, limit=1):
        raise ValueError(
            f"'{source.name}' has users that are not in schema version 2: convert it first with "
            "python -m scripts.migrate_to_v2 --apply"
        )

    source_counts = {name: (await source[name].count_documents({}) if name in present else 0) for name in sorted(needed)}
    trips = [t async for t in source.trips.find({})] if "trips" in present else []
    split = [split_trip(t) for t in trips]
    runs = [r for _t, r, _s in split if r is not None]
    steps = [s for _t, _r, ss in split for s in ss]
    out(f"source '{source.name}' -> targets {', '.join(target.names.values())}")
    for name in sorted(needed):
        out(f"  {name:<16} {source_counts[name]:>6} document(s)")
    out(f"  trips split into {len(runs)} run(s) and {len(steps)} step(s) in {target.names['planner']}")

    report: dict[str, Any] = {"rows": [], "ok": True, "dry_run": dry_run, "stale_indexes_dropped": []}
    if dry_run:
        out("dry run: nothing was changed")
        return report

    await ensure_schema(target)
    report["stale_indexes_dropped"] = await _drop_stale_indexes(target)
    if replace:
        for name in collection_names():
            await target[name].delete_many({})
        out("targets cleared (--replace)")

    # planner first, then trips, then the rest
    copied_expiring: dict[str, int] = {}
    await _upsert(target.runs, runs)
    await _upsert(target.run_steps, steps)
    await _upsert(target.trips, [t for t, _r, _s in split])
    now = datetime.now(UTC)
    for name in PLAIN_COLLECTIONS:
        documents = [d async for d in source[name].find({})] if name in present else []
        await _upsert(target[name], documents)
        if name in EXPIRING:
            field = EXPIRING[name]
            copied_expiring[name] = sum(
                1 for d in documents
                if isinstance(d.get(field), datetime) and d[field].replace(tzinfo=d[field].tzinfo or UTC) <= now
            )

    expected = {**source_counts, "runs": len(runs), "run_steps": len(steps)}
    for name in [*PLAIN_COLLECTIONS, "trips", "runs", "run_steps"]:
        got = await target[name].count_documents({})
        want = expected[name]
        slack = copied_expiring.get(name, 0)
        ok = got == want or (name in EXPIRING and want - slack <= got <= want)
        note = f"{want - got} expired while copying" if ok and got != want else ""
        report["rows"].append({"collection": name, "source": want, "target": got, "ok": ok, "note": note})
        report["ok"] = report["ok"] and ok

    # every trip must point at a run that exists and says the same state
    if runs:
        run_states = {str(r["_id"]): r["state"] async for r in target.runs.find({}, {"state": 1})}
        bad = [
            str(t["_id"]) async for t in target.trips.find({"latest_run_id": {"$ne": None}}, {"latest_run_id": 1, "planning_state": 1})
            if run_states.get(t["latest_run_id"]) != t["planning_state"]
        ]
        report["rows"].append({"collection": "trips -> runs", "source": len(runs), "target": len(runs) - len(bad),
                               "ok": not bad, "note": f"{len(bad)} trip(s) out of step with their run" if bad else ""})
        report["ok"] = report["ok"] and not bad
    out("")
    out(f"  {'collection':<16} {'source':>7} {'target':>7}  result")
    for row in report["rows"]:
        out(f"  {row['collection']:<16} {row['source']:>7} {row['target']:>7}  {'ok' if row['ok'] else 'MISMATCH'} {row['note']}".rstrip())
    return report


async def run(args: argparse.Namespace) -> int:
    from pymongo import AsyncMongoClient

    from agentflow.config import get_settings
    from agentflow.db.client import TripPilotDB
    from agentflow.db.layout import LEGACY_DB_NAME, check_prefix

    settings = get_settings()
    prefix = check_prefix(args.prefix or settings.mongodb_prefix)
    client = AsyncMongoClient(settings.mongodb_url, serverSelectionTimeoutMS=5000, tz_aware=True)
    try:
        source_name = args.source or LEGACY_DB_NAME
        if source_name not in await client.list_database_names():
            print(f"FAILED: the source database '{source_name}' does not exist", file=sys.stderr)
            return 1
        report = await migrate(
            client[source_name], TripPilotDB.for_prefix(client, prefix), dry_run=args.dry_run, replace=args.replace
        )
        if not report["ok"]:
            print("FAILED: the target does not match the source (see MISMATCH above).", file=sys.stderr)
            return 1
        if report["stale_indexes_dropped"]:
            say("dropped stale indexes: " + ", ".join(report["stale_indexes_dropped"]))
        if not args.dry_run:
            say("migrated. The source database was not changed.")
        return 0
    except Exception as exc:
        hint = ""
        if getattr(exc, "code", None) == 11000 or "E11000" in str(exc):
            hint = " (the targets already hold other data with the same unique keys: use --replace)"
        print(f"FAILED: {type(exc).__name__}: {exc}{hint}", file=sys.stderr)
        return 1
    finally:
        await client.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Copy the old single database into the three-database layout.")
    parser.add_argument("--from", dest="source", help="the source database (default: travel_planner)")
    parser.add_argument("--prefix", help="the target prefix (default: MONGODB_PREFIX)")
    parser.add_argument("--dry-run", action="store_true", help="report only; change nothing")
    parser.add_argument("--replace", action="store_true", help="empty the target collections first")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    return asyncio.run(run(parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
