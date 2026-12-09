"""Fixtures for the database-split tests: private, throwaway trios of databases.

Each test gets databases of its own (`<test prefix>_split_<random>_users|travel|planner`) and
they are always dropped afterwards, so these tests never touch the shared test databases or
anyone else's.
"""

from __future__ import annotations

import uuid

import pytest_asyncio


@pytest_asyncio.fixture
async def mongo_client():
    from pymongo import AsyncMongoClient

    from agentflow.config import get_settings

    client = AsyncMongoClient(get_settings().mongodb_url, serverSelectionTimeoutMS=3000, tz_aware=True)
    try:
        yield client
    finally:
        await client.close()


@pytest_asyncio.fixture
async def prefix(mongo_client):
    """A unique prefix; its three databases and a bystander database next to them are dropped after."""
    from agentflow.config import get_settings
    from agentflow.db.layout import database_names

    name = f"{get_settings().test_prefix}_split_{uuid.uuid4().hex[:8]}"
    doomed = [*database_names(name).values(), f"{name}_bystander", name]
    for each in doomed:
        await mongo_client.drop_database(each)
    yield name
    for each in doomed:
        await mongo_client.drop_database(each)


@pytest_asyncio.fixture
async def trio(mongo_client, prefix):
    """A `TripPilotDB` over the three scratch databases (nothing created yet)."""
    from agentflow.db.client import TripPilotDB

    return TripPilotDB.for_prefix(mongo_client, prefix)


@pytest_asyncio.fixture
async def built(trio):
    """The same trio with the whole schema created in it."""
    from agentflow.db.schema import ensure_schema

    await ensure_schema(trio)
    return trio
