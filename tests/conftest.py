"""Shared test configuration.

The environment defaults below are set at import time, before any `agentflow`
module is imported, because `Settings` requires secrets and would otherwise
refuse to construct. `os.environ` outranks `.env` in pydantic-settings, so
these keep the suite hermetic even once a real `.env` exists.

Database tests run against three test databases, `<MONGODB_PREFIX>_test_users`, `..._travel`
and `..._planner`. Each engineer picks their own prefix (`$env:MONGODB_PREFIX='tp_pipeline'`;
the legacy name `MONGODB_DB` still works) so test databases never collide. The three
databases are dropped at the start and at the end of the pytest session, also when tests
failed, so nothing lingers in MongoDB.
"""

import os

os.environ.setdefault("GROQ_API_KEY", "gsk_test_key_not_real")
os.environ.setdefault("JWT_SECRET", "t" * 48)
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("LOG_LEVEL", "WARNING")
# Booking tests need deterministic safety settings whatever a developer's .env
# says. These are sandbox-shaped placeholders, never real credentials.
os.environ.setdefault("AUTO_BOOK", "true")
# The pre-existing tests exercise booking during the run; tests of review-before-booking
# switch it on with `set_settings(review_before_booking=True)`.
os.environ.setdefault("REVIEW_BEFORE_BOOKING", "false")
os.environ.setdefault("TRAVEL_SANDBOX_ONLY", "true")
os.environ.setdefault("DUFFEL_API_TOKEN", "duffel_test_not_real")
os.environ.setdefault("LITEAPI_API_KEY", "sand_not_real")

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402

from tests.fakes.db import FakeDb  # noqa: E402
from tests.fakes.groq import FakeGroqTransport  # noqa: E402


# --- settings ----------------------------------------------------------------

@pytest.fixture
def set_settings(monkeypatch):
    """Change settings for one test: `set_settings(auto_book=False)`.

    `get_settings` is cached, so the cache is cleared on the way in and again on
    the way out; without the second clear the next test would inherit this
    test's settings.
    """
    from agentflow.config import get_settings

    def apply(**values) -> None:
        for key, value in values.items():
            monkeypatch.setenv(key.upper(), str(value).lower() if isinstance(value, bool) else str(value))
        get_settings.cache_clear()

    yield apply
    monkeypatch.undo()
    get_settings.cache_clear()


# --- offline doubles ---------------------------------------------------------

@pytest.fixture
def fake_groq() -> FakeGroqTransport:
    """Groq transport serving responses recorded from the real API."""
    return FakeGroqTransport()


@pytest.fixture
def fake_db() -> FakeDb:
    """In-memory collection double, for unit tests that only record writes."""
    return FakeDb()


# --- real database -----------------------------------------------------------

@pytest.fixture(scope="session", autouse=True)
def _test_databases():
    """The three test databases, built ONCE for the whole session and dropped around it.

    Dropped before the session (so it starts fresh), then the whole schema (collections,
    validators, indexes) is created once; each test only empties the collections (`db`
    below). The databases are dropped again after the session, whatever the outcome, so
    nothing lingers in MongoDB. Synchronous, so it works outside the per-test event loops.
    If MongoDB is not running it does nothing: the tests that need it fail on their own,
    and unit tests still run.
    """
    from agentflow.config import get_settings
    from tests.support.databases import build_schema, drop_trio

    def drop() -> None:
        settings = get_settings()
        try:
            drop_trio(settings.mongodb_url, settings.test_prefix)
        except Exception:
            pass

    drop()
    settings = get_settings()
    try:
        build_schema(settings.mongodb_url, settings.test_prefix)
    except Exception:
        pass
    yield
    drop()


@pytest_asyncio.fixture
async def db():
    """A clean MongoDB test database per test: a `TripPilotDB` over the test trio.

    `<MONGODB_PREFIX>_test_users`, `..._travel` and `..._planner`, so a developer's real
    data is never the thing a test drops. The schema (every collection, validator and
    index) was created once by the session fixture above; here every collection is only
    emptied (`delete_many`), and a collection the schema does not declare is dropped, so a
    test starts clean for a few milliseconds. A test that needs a database with no schema
    at all, or that changes validators or indexes, uses `empty_db` instead.
    """
    from pymongo import AsyncMongoClient

    from agentflow.config import get_settings
    from agentflow.db.client import TripPilotDB
    from tests.support.databases import reset_documents

    settings = get_settings()
    client = AsyncMongoClient(
        settings.mongodb_url, serverSelectionTimeoutMS=3000, tz_aware=True
    )
    database = TripPilotDB.for_prefix(client, settings.test_prefix)
    try:
        await reset_documents(database)
        yield database
    finally:
        await client.close()


@pytest_asyncio.fixture
async def empty_db():
    """Three databases of this test's own with NO schema: for tests that need a pristine state.

    A unique prefix under the test prefix, dropped afterwards, so it cannot disturb the
    shared test databases that `db` relies on.
    """
    import uuid

    from pymongo import AsyncMongoClient

    from agentflow.config import get_settings
    from agentflow.db.client import TripPilotDB

    settings = get_settings()
    client = AsyncMongoClient(
        settings.mongodb_url, serverSelectionTimeoutMS=3000, tz_aware=True
    )
    database = TripPilotDB.for_prefix(client, f"{settings.test_prefix}_empty_{uuid.uuid4().hex[:8]}")
    try:
        yield database
    finally:
        await database.drop_all()
        await client.close()


@pytest_asyncio.fixture
async def schema_db(db):
    """The test database with every collection, validator and index the schema defines
    (built once per session; see `db`)."""
    return db


@pytest_asyncio.fixture
async def pipeline_db(db):
    """The test database with the collections a trip run uses, validators and indexes included
    (the whole schema exists, so this is the same database as `schema_db`)."""
    return db


async def wait_for_workflow(db, workflow_id: str, timeout: float = 15.0) -> dict:
    """Poll until a trip's build run reaches a terminal state, and return the trip.

    A trip is built by a background task, so the route returns before the run
    finishes. Polling the record exercises the real asynchronous path rather
    than reaching into the app's internals.
    """
    import asyncio

    from agentflow.db.repositories import trips as trips_repo
    from agentflow.db.schema.trips import TERMINAL_STATES

    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        # The trip, with its `planning` block read from the planner database.
        doc = await trips_repo.get(db, workflow_id)
        if doc and doc.get("planning_state") in TERMINAL_STATES:
            return doc
        await asyncio.sleep(0.02)
    raise AssertionError(f"trip {workflow_id} did not finish within {timeout}s")


@pytest_asyncio.fixture
async def client(schema_db, fake_groq):
    """An HTTP client bound to the app, with every external service faked.

    httpx's ASGITransport does not run lifespan events, so the schema is created
    here explicitly, deliberately, because the app's own startup must never touch
    the real database during a test run. The router and executor are overridden
    too, so no route can reach the real Groq or a real travel provider.
    """
    from httpx import ASGITransport, AsyncClient

    from agentflow.api.deps import get_database, get_executor, get_router
    from agentflow.api.main import app
    from agentflow.llm.router import ModelRouter
    from agentflow.orchestrator.approvals import ApprovalRegistry
    from agentflow.orchestrator.events import EventBus
    from agentflow.orchestrator.executor import WorkflowExecutor
    from tests.fakes.travel import make_fake_travel_providers

    db = schema_db
    router = ModelRouter(transport=fake_groq)
    executor = WorkflowExecutor(
        db=db,
        router=router,
        bus=EventBus(),
        approvals=ApprovalRegistry(timeout_seconds=2),
        travel=make_fake_travel_providers(),
    )

    app.dependency_overrides[get_database] = lambda: db
    app.dependency_overrides[get_router] = lambda: router
    app.dependency_overrides[get_executor] = lambda: executor
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as http:
            yield http
    finally:
        app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def other_user_token(client) -> str:
    return await _register_and_login(client, "other@test.com")


@pytest_asyncio.fixture
async def finished_workflow(client, user_token, db) -> str:
    """One finished trip belonging to user@test.com (the id of a booked trip)."""
    from tests.unit.travel.conftest import request_text

    created = await client.post(
        "/api/workflows",
        json={"user_request": request_text()},
        headers=auth(user_token),
    )
    workflow_id = created.json()["workflow_id"]
    await wait_for_workflow(db, workflow_id, timeout=60)
    return workflow_id


@pytest_asyncio.fixture
async def seeded_user_id(client, db) -> str:
    await client.post(
        "/api/auth/register",
        json={"name": "Seeded", "email": "seeded@test.com", "password": "a-good-password"},
    )
    doc = await db.users.find_one({"email": "seeded@test.com"})
    return str(doc["_id"])


async def _register_and_login(http, email: str, password: str = "a-good-password"):
    await http.post(
        "/api/auth/register",
        json={"name": "Test", "email": email, "password": password},
    )
    response = await http.post(
        "/api/auth/login", json={"email": email, "password": password}
    )
    return response.json()["access_token"]


@pytest_asyncio.fixture
async def user_token(client) -> str:
    return await _register_and_login(client, "user@test.com")


@pytest_asyncio.fixture
async def admin_token(client, db) -> str:
    token = await _register_and_login(client, "admin@test.com")
    await db.users.update_one({"email": "admin@test.com"}, {"$set": {"role": "admin"}})
    # Re-login so the new role is inside the token's claims.
    response = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "a-good-password"},
    )
    return response.json()["access_token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def insert_user(db, name: str = "Asha Rao", email: str = "asha@test.com", **extra) -> str:
    """Insert a user the way the accounts repository would, and return the id (hex string).

    Built by hand rather than through the accounts code so these tests do not depend on
    it, and complete enough to pass the `users` validator of a schema-applied database.
    """
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    doc = {
        "schema_version": 2,
        "email": email,
        "name": name,
        "password_hash": "$argon2id$not-a-real-hash",
        "role": "user",
        "status": "active",
        "profile": {"home": None, "phone": None},
        "preferences": {"currency": "INR", "interests": [], "default_travellers": 2, "default_budget": None},
        "stats": {"trips": 0, "bookings": 0, "last_trip_at": None},
        "last_login_at": None,
        "created_at": now,
        "updated_at": now,
        **extra,
    }
    inserted = await db.users.insert_one(doc)
    return str(inserted.inserted_id)


# --- agent contexts ----------------------------------------------------------

@pytest.fixture
def ctx_factory(db, fake_groq):
    """Builds an AgentContext wired entirely to offline doubles.

    The router talks to the fake transport and no travel provider is set, so no agent
    test can accidentally reach the real internet. For the trip agents with a full set
    of fake providers, use `make_ctx` in `tests/unit/travel/conftest.py`.
    """
    from agentflow.agents.base import AgentContext
    from agentflow.agents.schemas import PlanTask
    from agentflow.llm.router import ModelRouter

    workflow_id = "wf-test-0001"

    def make(
        description: str = "do the thing",
        deps: dict | None = None,
        assigned_agent: str = "verification_agent",
        user_request: str = "the overall goal",
        approve: bool | None = None,
        criticality: str = "critical",
        task_id: int = 7,
    ) -> AgentContext:
        task = PlanTask(
            task_id=task_id,
            description=description,
            assigned_agent=assigned_agent,
            depends_on=sorted(deps or {}),
            criticality=criticality,
        )
        approvals = _AlwaysApprove(approve) if approve is not None else None
        return AgentContext(
            task=task,
            user_request=user_request,
            db=db,
            router=ModelRouter(transport=fake_groq),
            dependency_results=deps or {},
            approvals=approvals,
            workflow_id=workflow_id,
        )

    make.workflow_id = workflow_id  # type: ignore[attr-defined]
    return make


class _AlwaysApprove:
    """Stands in for the approval registry with a fixed answer."""

    def __init__(self, decision: bool) -> None:
        self.decision = decision
        self.requests: list[tuple[str, dict]] = []

    async def request(self, _workflow_id: str, tool: str, args: dict) -> bool:
        self.requests.append((tool, args))
        return self.decision


def good_trip_result():
    """A clean flight-search AgentResult, for verification tests."""
    from agentflow.agents.base import AgentResult, Claim, SourceRef

    return AgentResult(
        status="success",
        summary="Found 2 outbound flights for DEL to GOI.",
        claims=[
            Claim(
                text="IndiGo 6E 6093 (DEL to GOI) departs 06:15 and costs INR 5,400 per person",
                source_number=201,
            ),
            Claim(
                text="Air India AI 882 (DEL to GOI) departs 09:30 and costs INR 6,100 per person",
                source_number=202,
            ),
        ],
        sources=[
            SourceRef(201, "Google Flights: DEL to GOI on 2026-12-20", "https://www.google.com/travel/flights?q=DEL-GOI"),
            SourceRef(202, "Google Flights: DEL to GOI on 2026-12-20 (2)", "https://www.google.com/travel/flights?q=DEL-GOI-2"),
        ],
    )


# --- the whole trip pipeline, faked at its edges ------------------------------

@pytest_asyncio.fixture
async def stack(pipeline_db, fake_groq, set_settings):
    """An executor wired like production, with fake providers, a fresh bus and one account.

    `await stack.run(text)` creates a queued trip, runs the real eight agents against the fake
    providers and the recorded Groq responses, and returns `(trip_id, outcome)`. Nothing here
    reaches a real provider.
    """
    from agentflow.db.repositories.trips import create_trip
    from agentflow.llm.router import ModelRouter
    from agentflow.orchestrator.approvals import ApprovalRegistry
    from agentflow.orchestrator.events import EventBus
    from agentflow.orchestrator.executor import WorkflowExecutor
    from agentflow.travel.plan import build_trip_plan
    from tests.fakes.travel import make_fake_travel_providers
    from tests.unit.travel.conftest import request_text

    set_settings(auto_book=True)
    db = pipeline_db
    providers = make_fake_travel_providers()
    bus = EventBus()
    approvals = ApprovalRegistry(timeout_seconds=5)
    executor = WorkflowExecutor(
        db=db, router=ModelRouter(transport=fake_groq), bus=bus, approvals=approvals, travel=providers
    )

    class Stack:
        pass

    s = Stack()
    s.db, s.executor, s.providers, s.bus, s.approvals, s.groq = db, executor, providers, bus, approvals, fake_groq
    s.user_id = await insert_user(db, "Asha Rao", "asha@test.com")

    async def new_trip(text: str | None = None, **kwargs) -> str:
        return await create_trip(db, s.user_id, text or request_text(), **kwargs)

    async def run(text: str | None = None):
        text = text or request_text()
        trip_id = await create_trip(db, s.user_id, text)
        outcome = await executor.run(trip_id, build_trip_plan(text), text, s.user_id)
        return trip_id, outcome

    async def trip(trip_id: str) -> dict:
        """The stored trip, with its `planning` block assembled from the planner database."""
        from agentflow.db.repositories import trips as trips_repo

        return await trips_repo.get(db, trip_id)

    s.new_trip, s.run, s.trip = new_trip, run, trip
    return s
