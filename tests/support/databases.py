"""Helpers for the test databases: the three databases of a prefix, created and dropped.

The suite never touches the application's own databases. It works on the test trio
`<MONGODB_PREFIX>_test_users`, `..._travel` and `..._planner` (plus scratch trios some tests
build for themselves), and drops them at the start and at the end of the pytest session, so
nothing stays behind in MongoDB Compass. Two engineers running at once keep apart by using
different `MONGODB_PREFIX` values.
"""

from __future__ import annotations

from typing import Any

from agentflow.db.layout import database_names


def drop_trio(url: str, prefix: str) -> list[str]:
    """Drop the three databases of `prefix` (synchronously). Returns the names that existed.

    Synchronous on purpose: session-level setup and teardown run outside any event loop.
    Only `<prefix>_users`, `<prefix>_travel` and `<prefix>_planner` are ever dropped.
    """
    from pymongo import MongoClient

    names = list(database_names(prefix).values())
    with MongoClient(url, serverSelectionTimeoutMS=3000, tz_aware=True) as client:
        existing = set(client.list_database_names())
        dropped = [name for name in names if name in existing]
        for name in dropped:
            client.drop_database(name)
    return dropped


def trio_exists(url: str, prefix: str) -> list[str]:
    """The databases of `prefix` that currently exist (synchronously)."""
    from pymongo import MongoClient

    names = set(database_names(prefix).values())
    with MongoClient(url, serverSelectionTimeoutMS=3000, tz_aware=True) as client:
        return sorted(names & set(client.list_database_names()))


def build_schema(url: str, prefix: str) -> None:
    """Create the whole schema (collections, validators, indexes) in the three databases of
    `prefix`, synchronously. Idempotent. Run once per pytest session."""
    import asyncio

    from pymongo import AsyncMongoClient

    from agentflow.db.client import TripPilotDB
    from agentflow.db.schema import ensure_schema

    async def build() -> None:
        client = AsyncMongoClient(url, serverSelectionTimeoutMS=3000, tz_aware=True)
        try:
            await ensure_schema(TripPilotDB.for_prefix(client, prefix), allow_missing=True)
        finally:
            await client.close()

    asyncio.run(build())


async def reset_documents(db: Any) -> None:
    """Empty every collection of a `TripPilotDB` and drop any collection the schema does not
    declare. Collections, validators and indexes stay, so a test starts from a clean database
    at the cost of a few `delete_many` calls instead of rebuilding the schema.

    The names present are read from the server, so a stray collection a test created is
    never left behind for the next one.
    """
    import asyncio

    declared = set(db.collection_names())

    async def clear(database: Any, names: list[str]) -> None:
        for name in names:
            if name in declared:
                await database[name].delete_many({})
            else:
                await database.drop_collection(name)

    databases = {d.name: d for d in db.databases.values()}.values()
    present = await asyncio.gather(*(d.list_collection_names() for d in databases))
    await asyncio.gather(*(clear(d, names) for d, names in zip(databases, present)))


async def wipe_collections(db: Any) -> None:
    """Drop every collection of the three databases of a `TripPilotDB`, keeping the databases.

    The names are read from the server, never hard-coded, so a collection added to or
    removed from the schema can never be left behind. Dropping collections rather than the
    databases keeps a long suite quick.
    """
    for database in {d.name: d for d in db.databases.values()}.values():
        for name in await database.list_collection_names():
            await database.drop_collection(name)
