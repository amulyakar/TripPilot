"""Fixtures for the accounts tests (users, sessions, audit, destinations, scripts).

Independent of the shared `tests/conftest.py` on purpose: that file belongs to the
pipeline engineer and wires fakes for the engine. These tests only need MongoDB and the
auth routes, so they build their own database and their own tiny FastAPI app (the real
`agentflow.api.main` imports every other engineer's routes, which can be mid-change).

Run with `MONGODB_PREFIX=tp_accounts`: the test databases are then `tp_accounts_test_users`,
`tp_accounts_test_travel` and `tp_accounts_test_planner`.
"""

from __future__ import annotations

import os
import uuid

os.environ.setdefault("GROQ_API_KEY", "gsk_test_key_not_real")
os.environ.setdefault("JWT_SECRET", "t" * 48)
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("LOG_LEVEL", "WARNING")

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402

GOOD = "a-good-password"

#: The collections this engineer owns. The others (trips, itineraries, bookings) are the
#: pipeline engineer's and are not needed here.
OWN_SPECS = (
    "users",
    "sessions",
    "login_attempts",
    "audit_log",
    "destinations",
    "provider_cache",
)


def _test_prefix() -> str:
    from agentflow.config import get_settings

    prefix = get_settings().test_prefix
    # Refuse to wipe databases that are not clearly scratch ones.
    assert prefix.endswith("_test"), prefix
    return prefix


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
async def adb(mongo_client):
    """The shared test trio (`TripPilotDB`), emptied.

    The schema (all collections, validators, indexes) was built once for the session by
    `tests/conftest.py`; here every collection is only emptied. A test that changes a
    validator or an index must restore it, or use `bare_db`.
    """
    from agentflow.db.client import TripPilotDB
    from tests.support.databases import reset_documents

    database = TripPilotDB.for_prefix(mongo_client, _test_prefix())
    await reset_documents(database)
    yield database


@pytest_asyncio.fixture
async def bare_db(mongo_client):
    """A clean, completely empty trio of its own (no collections, no indexes), dropped after.

    A unique prefix, so dropping it cannot take the shared test databases' schema with it.
    """
    from agentflow.db.client import TripPilotDB

    database = TripPilotDB.for_prefix(mongo_client, f"{_test_prefix()}_bare_{uuid.uuid4().hex[:8]}")
    yield database
    await database.drop_all()


@pytest_asyncio.fixture
async def scratch_name(mongo_client):
    """A unique scratch name for scripts that create their own databases.

    Used as a PREFIX (`scratch_trio`, `init_db --prefix NAME`: the three databases
    `NAME_users`, `NAME_travel`, `NAME_planner`) and, for the migration tests, as the name of
    one single database of the previous layout (`scratch_db`). Always derived from the
    configured prefix so it stays inside the engineer's own `tp_accounts*` namespace.
    Whatever the test created under it is dropped afterwards.
    """
    from agentflow.config import get_settings
    from agentflow.db.layout import database_names

    name = f"{get_settings().mongodb_prefix}_scratch_{uuid.uuid4().hex[:8]}"
    everything = [name, *database_names(name).values()]
    for each in everything:
        await mongo_client.drop_database(each)
    yield name
    for each in everything:
        await mongo_client.drop_database(each)


@pytest_asyncio.fixture
async def scratch_trio(mongo_client, scratch_name):
    """A `TripPilotDB` over the three scratch databases (they are dropped by `scratch_name`)."""
    from agentflow.db.client import TripPilotDB

    yield TripPilotDB.for_prefix(mongo_client, scratch_name)


@pytest_asyncio.fixture
async def scratch_db(mongo_client, scratch_name):
    """One plain database named `scratch_name`: the single-database layout of the previous version."""
    yield mongo_client[scratch_name]


def build_app(database):
    """A FastAPI app with only the account routes, bound to `database`."""
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse

    from agentflow.api.deps import get_database
    from agentflow.api.routes import auth as auth_routes
    from agentflow.api.routes import destinations as destination_routes
    from agentflow.errors import AccountLockedError, EmailTakenError, InvalidCredentialsError

    app = FastAPI()

    def handler_for(status: int):
        async def handler(_request: Request, exc: Exception) -> JSONResponse:
            return JSONResponse(status_code=status, content={"detail": str(exc)})

        return handler

    for error_type, status in (
        (EmailTakenError, 409),
        (InvalidCredentialsError, 401),
        (AccountLockedError, 429),
    ):
        app.add_exception_handler(error_type, handler_for(status))
    app.include_router(auth_routes.router, prefix="/api/auth")
    app.include_router(destination_routes.router, prefix="/api/destinations")
    app.dependency_overrides[get_database] = lambda: database
    return app


@pytest_asyncio.fixture
async def http(adb):
    """An HTTP client bound to the account routes and the clean database."""
    from httpx import ASGITransport, AsyncClient

    app = build_app(adb)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def signup(http, email: str = "a@test.com", password: str = GOOD, name: str = "A") -> dict:
    response = await http.post(
        "/api/auth/register", json={"name": name, "email": email, "password": password}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def login(http, email: str = "a@test.com", password: str = GOOD, headers: dict | None = None):
    return await http.post(
        "/api/auth/login", json={"email": email, "password": password}, headers=headers or {}
    )


@pytest_asyncio.fixture
async def user_token(http) -> str:
    """Register `a@test.com` and sign in; returns the access token."""
    await signup(http)
    response = await login(http)
    assert response.status_code == 200, response.text
    return response.json()["access_token"]
