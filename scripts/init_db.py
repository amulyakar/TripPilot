"""Bootstrap the three TripPilot MongoDB databases. Safe to run any number of times.

    python -m scripts.init_db                 # create / verify the databases of `MONGODB_PREFIX`
    python -m scripts.init_db --test-db       # the same for the test databases (`<prefix>_test`)
    python -m scripts.init_db --prefix NAME   # the three databases of an explicitly named prefix
    python -m scripts.init_db --drop          # rebuild from scratch (asks first)
    python -m scripts.init_db --drop --yes    # ... without asking
    python -m scripts.init_db --no-seed       # skip the demo accounts and destinations
    python -m scripts.init_db --quiet         # one summary line (used by start.ps1)
    python -m scripts.init_db --strict        # a missing schema module is an error
    python -m scripts.init_db --explain       # also print why each index exists

TripPilot keeps its data in three databases named from one prefix (default `tp`, set with
`MONGODB_PREFIX`; the older name `MONGODB_DB` is read as the same setting):

    <prefix>_users    who:  users, sessions, login_attempts, audit_log
    <prefix>_travel   what: destinations, provider_cache, trips, itineraries, bookings
    <prefix>_planner  how each plan was made: runs, run_steps

What it does, in order:

1. pings the MongoDB server named by `MONGODB_URL`;
2. creates every collection, in the database its spec declares, with its validator and its
   named indexes (`agentflow/db/schema`, docs/DATABASE.md: eleven collections, schema
   version 2). Each database appears in MongoDB as soon as its first collection exists;
3. seeds the demo, admin and student accounts through the users repository;
4. seeds the curated destinations (idempotent upsert by slug);
5. prints a table per database (collection, documents, indexes by name) and exits non-zero
   on failure.

It refuses to touch databases whose users or bookings are still in the shape of the previous
layout (and says so): the new validators and unique indexes cannot share a collection with
them. A database of the previous SINGLE-database layout (`travel_planner`) is never read or
changed here; if one exists it is listed as a warning. `--drop` removes exactly the three
databases of the prefix, nothing else on the server.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import sys
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEMO_PASSWORD = "AgentFlowDemo2026"
ADMIN_PASSWORD = "AgentFlowAdmin2026"

# Deliberately not a `.local` domain: `.local` is reserved for mDNS and the API's email
# validator refuses it, so accounts seeded with one would exist but could never sign in.
#
# The addresses keep the `trippilot.app` domain from the engine this product was built
# on: changing them would invalidate every saved login and the tests that pin them.
ACCOUNTS = [
    {
        "name": "Platform Administrator",
        "email": "admin@trippilot.app",
        "password": ADMIN_PASSWORD,
        "role": "admin",
    },
    {
        "name": "Demo User",
        "email": "demo@trippilot.app",
        "password": DEMO_PASSWORD,
        "role": "user",
    },
    {
        "name": "Student Reviewer",
        "email": "student@trippilot.app",
        "password": DEMO_PASSWORD,
        "role": "user",
    },
]

DEMO_EMAIL = "demo@trippilot.app"


def say(text: str = "") -> None:
    """print() that cannot fail on a console that cannot encode the text."""
    try:
        print(text)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(encoding, "replace").decode(encoding))


def redact_url(url: str) -> str:
    """Hide any credentials embedded in a MongoDB connection string."""
    try:
        parts = urlsplit(url)
        if parts.password or parts.username:
            host = parts.hostname or ""
            if parts.port:
                host += f":{parts.port}"
            return urlunsplit(parts._replace(netloc=f"***@{host}"))
    except ValueError:
        return "<unparseable url>"
    return url


# --- seeding --------------------------------------------------------------------------------


async def seed_users(db: Any, *, quiet: bool = True) -> dict[str, str]:
    """Create any missing demo, admin and student account; return `{email: user_id}`.

    Goes through the users repository, so the documents have the current shape (status,
    profile, preferences, stats). An existing account is left untouched (its password is
    never overwritten). Exported for `scripts/seed.py` to reuse.
    """
    from agentflow.db.repositories.users import ensure_user

    ids: dict[str, str] = {}
    for account in ACCOUNTS:
        doc, created = await ensure_user(
            db,
            name=account["name"],
            email=account["email"],
            password=account["password"],
            role=account["role"],
        )
        ids[doc["email"]] = str(doc["_id"])
        if not quiet:
            say(
                f"  + {doc['email']} created ({account['role']})"
                if created
                else f"  = {doc['email']} already exists"
            )
    return ids


# --- bootstrap ------------------------------------------------------------------------------


def missing_schema_modules() -> list[str]:
    """Schema modules named in the registry whose file does not exist (yet)."""
    from agentflow.db.schema import SCHEMA_MODULES

    return [
        name
        for name in SCHEMA_MODULES
        if importlib.util.find_spec(f"agentflow.db.schema.{name}") is None
    ]


async def previous_layout_reason(db: Any) -> str | None:
    """Why these databases still hold documents of the previous layout, or None.

    Stray old collections alone are only a warning (they are listed in the summary).
    What is refused is documents in the OLD SHAPE, which the new validators and
    unique indexes cannot safely share a collection with. The three databases are new, so
    this only fires when old data was copied into them by hand.
    """
    names = set(await db.list_collection_names())
    if "users" in names and await db.users.count_documents({"schema_version": {"$ne": 2}}, limit=1):
        return "it has users that are not in schema version 2"
    if "bookings" in names and await db.bookings.count_documents({"schema_version": {"$ne": 2}}, limit=1):
        return "it has bookings in the old shape"
    return None


async def previous_database(client: Any) -> dict | None:
    """The database of the previous SINGLE-database layout, if it still exists. Reads only.

    `{"name", "collections"}`, or None. It is never opened for writing and never
    converted here: it only produces a warning so it is not forgotten.
    """
    from agentflow.db.layout import LEGACY_DB_NAME
    from agentflow.db.schema import LEGACY_COLLECTIONS, SCHEMA_MODULES

    if LEGACY_DB_NAME not in await client.list_database_names():
        return None
    ours = {*SCHEMA_MODULES, *LEGACY_COLLECTIONS}
    collections = sorted(
        name for name in await client[LEGACY_DB_NAME].list_collection_names() if name in ours
    )
    return {"name": LEGACY_DB_NAME, "collections": collections} if collections else None


async def bootstrap(
    db: Any,
    *,
    seed_accounts: bool = True,
    seed_reference: bool = True,
    strict: bool = False,
    quiet: bool = True,
) -> dict:
    """Create collections, validators and indexes in the three databases, then seed.

    `db` is a `TripPilotDB`, so tests can run this against scratch databases.
    Returns the facts the summary prints:

    * `databases`: role -> database name;
    * `collections`: one row per schema collection (`name`, `database`, `database_name`,
      `created`, `docs`, `indexes` in spec order, `stale_indexes` present in the database
      but not in the spec);
    * `missing`: schema modules that do not exist yet (an error with `strict`);
    * `legacy`: collections of the previous layout still present;
    * `previous_database`: filled in by `run`, see `previous_database`;
    * `users`, `users_created`, `destinations`, `problems` (non-empty means failure).
    """
    from agentflow.db.schema import LEGACY_COLLECTIONS, ensure_schema, load_specs

    problems: list[str] = []
    missing = missing_schema_modules()
    if missing and strict:
        problems.append("--strict: schema module(s) missing: " + ", ".join(missing))
        return {
            "databases": db.names, "collections": [], "missing": missing, "legacy": [],
            "previous_database": None, "users": 0, "users_created": 0, "destinations": None,
            "problems": problems,
        }

    # Documents in the old shape must not be mixed with the new validators (an old
    # user has no `status`, an old booking has no `trip_id`): refuse, and say how.
    reason = await previous_layout_reason(db)
    if reason:
        problems.append(
            f"The databases {', '.join(db.names.values())} hold documents of the previous layout "
            f"({reason}). Do not copy old data into them by hand: use another MONGODB_PREFIX, or "
            "migrate the old database as described in docs/DATABASE.md."
        )
        names = set(await db.list_collection_names())
        return {
            "databases": db.names, "collections": [], "missing": missing,
            "legacy": [name for name in LEGACY_COLLECTIONS if name in names],
            "previous_database": None, "users": 0, "users_created": 0, "destinations": None,
            "problems": problems,
        }

    results = await ensure_schema(db, allow_missing=True)
    created = {r["collection"]: r["created"] for r in results}

    users_before = await db.users.count_documents({})
    if seed_accounts:
        await seed_users(db, quiet=quiet)
    users_after = await db.users.count_documents({})

    destinations = None
    if seed_reference:
        from scripts.seed_destinations import seed_destinations

        destinations = await seed_destinations(db)

    rows = []
    for spec in load_specs(allow_missing=True):
        declared = [i.name for i in spec.indexes]
        actual = [n for n in await db[spec.name].index_information() if n != "_id_"]
        rows.append(
            {
                "name": spec.name,
                "database": spec.database,
                "database_name": db.databases[spec.database].name,
                "created": created.get(spec.name, False),
                "docs": await db[spec.name].count_documents({}),
                "indexes": declared,
                "why": {i.name: i.why for i in spec.indexes},
                "stale_indexes": sorted(set(actual) - set(declared)),
                "missing_indexes": sorted(set(declared) - set(actual)),
            }
        )
        if rows[-1]["missing_indexes"]:
            problems.append(f"{spec.name}: index(es) not created: {', '.join(rows[-1]['missing_indexes'])}")

    existing = set(await db.list_collection_names())
    return {
        "databases": db.names,
        "collections": rows,
        "missing": missing,
        "legacy": [name for name in LEGACY_COLLECTIONS if name in existing],
        "previous_database": None,
        "users": users_after,
        "users_created": users_after - users_before,
        "destinations": destinations,
        "problems": problems,
    }


def format_summary(
    names: Mapping[str, str], url: str, version: str, result: dict, *, explain: bool = False
) -> str:
    """The human summary: one table per database. `names` maps role -> database name."""
    from agentflow.db.layout import DATABASE_PURPOSE, DATABASE_ROLES

    rows = result["collections"]
    width = max([len(r["name"]) for r in rows] + [len("collection")])
    lines = [f"Server   : {redact_url(url)}  (MongoDB {version})"]
    total_indexes = 0
    for role in DATABASE_ROLES:
        lines += [
            "",
            f"Database : {names[role]}  ({DATABASE_PURPOSE[role]})",
            f"  {'collection'.ljust(width)}  {'docs':>6}  {'indexes':>7}  index names",
            f"  {'-' * width}  {'-' * 6}  {'-' * 7}  {'-' * 40}",
        ]
        for row in (r for r in rows if r["database"] == role):
            total_indexes += len(row["indexes"])
            marker = "  [new]" if row["created"] else ""
            lines.append(
                f"  {row['name'].ljust(width)}  {row['docs']:>6}  {len(row['indexes']):>7}  "
                f"{', '.join(row['indexes'])}{marker}"
            )
    destinations = result["destinations"]
    lines += [
        "",
        f"Databases: {len(names)}   Collections: {len(rows)}   Indexes (excl. _id): {total_indexes}   "
        f"Users: {result['users']} ({result['users_created']} created this run)"
        + (
            f"   Destinations: {destinations['total']} "
            f"({destinations['inserted']} inserted, {destinations['updated']} refreshed)"
            if destinations
            else ""
        ),
    ]
    if explain:
        lines += ["", "Why each index exists:"]
        for row in rows:
            for name in row["indexes"]:
                lines.append(f"  {row['name']}.{name}: {row['why'].get(name, '')}")
    if result["missing"]:
        lines += ["", "WARNING - schema modules not written yet (run with --strict to make this an error):"]
        lines += [f"  - agentflow/db/schema/{name}.py" for name in result["missing"]]
    stale = [(r["name"], r["stale_indexes"]) for r in rows if r["stale_indexes"]]
    if stale:
        lines += ["", "WARNING - indexes in the database that the schema does not declare:"]
        lines += [f"  - {name}: {', '.join(names)}" for name, names in stale]
    if result["legacy"]:
        lines += [
            "",
            "WARNING - collections of the previous layout are present in these databases: "
            + ", ".join(result["legacy"]),
        ]
    previous = result.get("previous_database")
    if previous:
        lines += [
            "",
            f"WARNING - the database '{previous['name']}' of the previous single-database layout "
            f"still exists ({len(previous['collections'])} collections). The application no longer "
            "reads it and init_db never changes it.",
            "  Move its data with the migration in docs/DATABASE.md, then drop it.",
        ]
    for problem in result["problems"]:
        lines.append(f"PROBLEM: {problem}")
    return "\n".join(lines)


def _confirm_drop(prefix: str, names: Mapping[str, str], assume_yes: bool) -> bool:
    if assume_yes:
        return True
    try:
        typed = input(
            f"This permanently deletes the three databases {', '.join(names.values())}. "
            f"Type their prefix ('{prefix}') to confirm: "
        )
    except EOFError:
        # No terminal to ask on (CI, a pipe, NUL on Windows reports isatty()).
        print(
            f"\nRefusing to drop the databases of '{prefix}' without a terminal to confirm on. "
            "Pass --yes to proceed non-interactively.",
            file=sys.stderr,
        )
        return False
    if typed.strip() != prefix:
        print("Prefix did not match; nothing was dropped.", file=sys.stderr)
        return False
    return True


async def run(args: argparse.Namespace) -> int:
    from pymongo import AsyncMongoClient

    from agentflow.config import get_settings
    from agentflow.db.client import TripPilotDB
    from agentflow.db.layout import check_prefix, database_names

    if args.db:
        print(
            "FAILED: --db is gone: TripPilot now uses three databases. Name them with "
            "--prefix NAME (databases NAME_users, NAME_travel, NAME_planner).",
            file=sys.stderr,
        )
        return 2

    settings = get_settings()
    explicit = bool(args.prefix or args.test_db)
    prefix = args.prefix or (settings.test_prefix if args.test_db else settings.mongodb_prefix)
    try:
        names = database_names(check_prefix(prefix))
    except ValueError as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 2

    client = AsyncMongoClient(settings.mongodb_url, serverSelectionTimeoutMS=5000, tz_aware=True)
    try:
        try:
            await client.admin.command("ping")
            version = (await client.admin.command("buildInfo")).get("version", "?")
        except Exception as exc:
            print(
                f"FAILED: cannot reach MongoDB at {redact_url(settings.mongodb_url)}: "
                f"{type(exc).__name__}: {exc}\n"
                "Is the MongoDB service running?  (Get-Service MongoDB*)",
                file=sys.stderr,
            )
            return 1

        db = TripPilotDB.for_prefix(client, prefix)
        if args.drop:
            if not _confirm_drop(prefix, names, args.yes):
                return 2
            dropped = await db.drop_all(force=True)
            if not args.quiet:
                say(f"Dropped {', '.join(dropped) if dropped else 'nothing (none existed)'}.\n")

        # A test database is wiped by the suite before every test, so seeding it
        # would only mislead.
        seed = not (args.no_seed or args.test_db)
        result = await bootstrap(
            db,
            seed_accounts=seed,
            seed_reference=seed,
            strict=args.strict,
            quiet=args.quiet,
        )
        if not explicit:
            result["previous_database"] = await previous_database(client)

        if args.quiet:
            indexes = sum(len(r["indexes"]) for r in result["collections"])
            note = f", {len(result['missing'])} schema module(s) missing" if result["missing"] else ""
            say(
                f"init_db: '{prefix}' ready - {len(names)} databases ({', '.join(names.values())}), "
                f"{len(result['collections'])} collections, {indexes} indexes, {result['users']} users{note}"
            )
            for problem in result["problems"]:
                print(f"PROBLEM: {problem}", file=sys.stderr)
            if result["previous_database"]:
                print(
                    f"WARNING: the database '{result['previous_database']['name']}' of the previous "
                    "layout still exists and is not used.",
                    file=sys.stderr,
                )
        else:
            say(format_summary(names, settings.mongodb_url, version, result, explain=args.explain))

        if result["problems"]:
            print("FAILED: see the problems above.", file=sys.stderr)
            return 1
        return 0
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        if getattr(exc, "code", None) in (27, 85, 86):
            print(
                "This looks like a database that already has an index under another name "
                "(the previous layout). Use another --prefix, or migrate it as described in "
                "docs/DATABASE.md.",
                file=sys.stderr,
            )
        return 1
    finally:
        await client.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create / verify the three TripPilot MongoDB databases (idempotent)."
    )
    parser.add_argument(
        "--drop", action="store_true", help="drop the three databases of the prefix first"
    )
    parser.add_argument("--yes", action="store_true", help="do not ask before --drop")
    parser.add_argument(
        "--test-db",
        action="store_true",
        help="bootstrap the test databases (<MONGODB_PREFIX>_test_users, ...) instead",
    )
    parser.add_argument(
        "--prefix",
        help="bootstrap the three databases of this prefix (NAME_users, NAME_travel, NAME_planner)",
    )
    parser.add_argument("--db", help=argparse.SUPPRESS)  # removed: answered with a pointer to --prefix
    parser.add_argument(
        "--no-seed",
        action="store_true",
        help="do not create the demo accounts or the destinations (implied by --test-db)",
    )
    parser.add_argument("--quiet", "-q", action="store_true", help="print a single summary line")
    parser.add_argument(
        "--explain", action="store_true", help="also print, for every index, why it exists"
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="exit non-zero when a collection's schema module does not exist yet",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    # Windows consoles default to cp1252; never let a print fail the bootstrap.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    return asyncio.run(run(parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
