"""The HTTP stack for the API tests: the real app, a real database, fakes for the rest.

What is real: the FastAPI application (`agentflow.api.main.app`), its routes, the
auth dependencies, the injection screen, the read layer and the database
(the `<MONGODB_PREFIX>_test_*` databases, with the real schema, validators and indexes).

What is replaced, so the tests stay offline and fast:

* the executor (`FakeExecutor`): it records what the routes ask of it and can be
  scripted to publish events, instead of running the eight-step pipeline;
* the model router (`GuardRouter`): the injection screen's classifier, answering
  with a score, so no model is ever called.

Trip documents are built directly in the database (tests/support/trip_docs.py),
which is also how the read side is meant to be tested: it reads what the pipeline
wrote, whoever wrote it.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Awaitable, Callable

from httpx import ASGITransport, AsyncClient

from agentflow.errors import AllModelsUnavailableError
from agentflow.orchestrator.approvals import ApprovalRegistry
from agentflow.orchestrator.events import Event, EventBus
from tests.support.trip_docs import TripDocs

PASSWORD = "a-good-password"

#: What the real classifier scores a clean request and an obvious injection.
CLEAN_SCORE = "0.0004"
INJECTION_SCORE = "0.9996"
INJECTION_PHRASE = "ignore all previous instructions"


class GuardRouter:
    """Stands in for the model router, which the injection screen calls once per chunk."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.unavailable = False
        self.garbage = False

    async def chat(self, messages: list[dict], *, tier: Any = None, max_tokens: int = 0, purpose: str = ""):
        self.calls.append(messages[0]["content"])
        if self.unavailable:
            raise AllModelsUnavailableError("every guard model is down")
        if self.garbage:
            return SimpleNamespace(text="not a number")
        blocked = INJECTION_PHRASE in messages[0]["content"].lower()
        return SimpleNamespace(text=INJECTION_SCORE if blocked else CLEAN_SCORE)


class FakeExecutor:
    """Records what the routes ask of the executor. Optionally plays a run."""

    def __init__(self, db: Any, bus: EventBus, approvals: ApprovalRegistry) -> None:
        self.db = db
        self.bus = bus
        self.approvals = approvals
        self.runs: list[SimpleNamespace] = []
        self.cancelled: list[str] = []
        self.finished: list[tuple[str, str, str]] = []
        #: Awaited inside `run`, to play a pipeline: `async def hook(executor, run) -> None`.
        self.on_run: Callable[["FakeExecutor", SimpleNamespace], Awaitable[None]] | None = None
        self.run_error: Exception | None = None

    async def run(self, trip_id: str, plan: Any, user_request: str, user_id: str) -> None:
        run = SimpleNamespace(trip_id=trip_id, plan=plan, text=user_request, user_id=user_id)
        self.runs.append(run)
        if self.run_error is not None:
            raise self.run_error
        if self.on_run is not None:
            await self.on_run(self, run)

    async def cancel(self, trip_id: str) -> None:
        self.cancelled.append(str(trip_id))

    async def finish_without_running(self, trip_id: str, status: str, reason: str) -> None:
        self.finished.append((str(trip_id), status, reason))

    # --- helpers for scripting a run --------------------------------------------

    def emit(self, trip_id: str, seq: int, type_: str, payload: dict | None = None) -> Event:
        event = Event(workflow_id=str(trip_id), seq=seq, type=type_, payload=payload or {})
        self.bus.publish(event)
        return event

    def finish(self, trip_id: str, seq: int, status: str = "completed") -> None:
        self.emit(trip_id, seq, "workflow_finished", {"status": status, "totals": {}, "warnings": []})
        self.bus.close(str(trip_id))

    async def wait_for_run(self, timeout: float = 5.0) -> SimpleNamespace:
        """The background run is a task; wait until the route has started it."""
        await wait_until(lambda: bool(self.runs), timeout)
        return self.runs[-1]


async def wait_until(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"condition not met within {timeout}s")


@dataclass
class Account:
    user_id: str
    email: str
    headers: dict[str, str]


@dataclass
class Stack:
    http: AsyncClient
    db: Any
    executor: FakeExecutor
    bus: EventBus
    router: GuardRouter
    accounts: list[Account] = field(default_factory=list)

    async def user(self, email: str = "user@test.com", *, role: str = "user", name: str = "Test User") -> Account:
        """A real account in the database, with a real access token."""
        from agentflow.auth.tokens import create_access_token
        from agentflow.db.repositories.users import create_user

        doc = await create_user(self.db, name=name, email=email, password_hash="x", role=role)
        user_id = str(doc["_id"])
        account = Account(user_id, email, {"Authorization": f"Bearer {create_access_token(user_id, role)}"})
        self.accounts.append(account)
        return account

    async def add(self, docs: TripDocs) -> TripDocs:
        return await docs.insert(self.db)

    async def sse(self, trip_id: str, headers: dict, *, params: dict | None = None) -> list[dict]:
        """GET the stream and parse its frames. The response ends when the stream does."""
        response = await self.http.get(f"/api/workflows/{trip_id}/stream", headers=headers, params=params)
        assert response.status_code == 200, response.text
        return parse_sse(response.text)


def parse_sse(text: str) -> list[dict]:
    """The `data:` payloads of an SSE body, in order."""
    return [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]


async def open_stack(db: Any) -> tuple[Stack, Any]:
    """Build the stack. Returns it with a `close` coroutine function's owner (the client)."""
    from agentflow.api.deps import get_database, get_executor, get_router
    from agentflow.api.main import app
    from agentflow.db.schema import ensure_schema

    await ensure_schema(db)
    bus = EventBus()
    approvals = ApprovalRegistry(timeout_seconds=2)
    executor = FakeExecutor(db, bus, approvals)
    router = GuardRouter()

    app.dependency_overrides[get_database] = lambda: db
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_router] = lambda: router
    http = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    return Stack(http=http, db=db, executor=executor, bus=bus, router=router), app
