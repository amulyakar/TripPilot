"""How the application starts, and the route table the frontend is built against.

The startup test runs the app's real lifespan (schema, then the sweep for runs a
restart orphaned) against the test database, by pointing `get_db` at it. The route
table test pins the whole HTTP surface: if a route appears or disappears, this fails.
"""

import pytest
from bson import ObjectId

from agentflow.db.repositories import trips as trips_repo
from agentflow.api.main import app
from agentflow.db.schema import SCHEMA_MODULES, load_specs
from tests.support import trip_docs as docs

#: Method and path of every route the API serves. The first block is the contract in
#: docs/PROJECT_REFERENCE.md section 13.1 plus the changes in docs/DATABASE.md section 7.
EXPECTED_ROUTES = {
    ("GET", "/"),
    ("GET", "/health"),
    ("GET", "/health/ready"),
    ("POST", "/api/auth/register"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/refresh"),
    ("POST", "/api/auth/logout"),
    ("GET", "/api/auth/me"),
    ("PATCH", "/api/auth/me"),
    ("POST", "/api/auth/password"),
    ("GET", "/api/auth/sessions"),
    ("DELETE", "/api/auth/sessions/{session_id}"),
    ("POST", "/api/auth/sessions/revoke-others"),
    ("GET", "/api/destinations"),
    ("POST", "/api/workflows"),
    ("GET", "/api/workflows"),
    ("GET", "/api/workflows/{workflow_id}"),
    ("GET", "/api/workflows/{workflow_id}/report.pdf"),
    ("POST", "/api/workflows/{workflow_id}/cancel"),
    ("POST", "/api/workflows/{workflow_id}/rerun"),
    ("POST", "/api/workflows/{workflow_id}/select"),
    ("POST", "/api/workflows/{workflow_id}/book"),
    ("GET", "/api/workflows/{workflow_id}/approvals"),
    ("POST", "/api/workflows/{workflow_id}/approvals/{request_id}"),
    ("GET", "/api/workflows/{workflow_id}/stream"),
    ("GET", "/api/analytics/summary"),
    ("GET", "/api/admin/users"),
    ("PATCH", "/api/admin/users/{user_id}"),
    ("GET", "/api/admin/audit"),
    ("GET", "/api/admin/health"),
}


def served_routes() -> set[tuple[str, str]]:
    paths = app.openapi()["paths"]
    return {(method.upper(), path) for path, operations in paths.items() for method in operations}


def test_the_route_table_is_exactly_the_contract():
    assert served_routes() == EXPECTED_ROUTES


def test_the_agents_route_is_not_served():
    assert not [path for _method, path in served_routes() if path.startswith("/api/agents")]


# --- startup ------------------------------------------------------------------------------------


@pytest.fixture
def started(db, monkeypatch):
    """Run the real lifespan against the test database (never the application's own)."""

    async def no_close():
        return None

    monkeypatch.setattr("agentflow.db.client.get_db", lambda: db)
    monkeypatch.setattr("agentflow.db.client.close_client", no_close)
    return app.router.lifespan_context(app)


async def test_startup_creates_the_whole_schema(db, started):
    async with started:
        names = set(await db.list_collection_names())
    assert {spec.name for spec in load_specs()} <= names
    assert len(SCHEMA_MODULES) == 11
    indexes = await db.trips.index_information()
    assert {"trips_user_recent", "trips_user_status", "trips_user_planning_state", "trips_active", "trips_rerun_of"} <= set(indexes)
    assert {"runs_trip_number", "runs_active"} <= set(await db.runs.index_information())
    assert {"run_steps_run_key", "run_steps_run_order"} <= set(await db.run_steps.index_information())


async def test_startup_applies_the_validators(db, started):
    from pymongo.errors import WriteError

    async with started:
        with pytest.raises(WriteError):
            await db.trips.insert_one({"user_id": "x"})  # missing title, status, planning_state, created_at


async def test_startup_is_safe_to_repeat(db, started, monkeypatch):
    async with started:
        pass
    async with app.router.lifespan_context(app):
        pass
    assert "trips" in await db.list_collection_names()


async def test_startup_marks_orphaned_runs_interrupted_and_leaves_finished_ones(db, started):
    user = "a" * 24
    from agentflow.db.schema import ensure_schema

    await ensure_schema(db)
    queued = await docs.queued_trip(user).insert(db)
    running = await docs.running_trip(user).insert(db)
    finished = await docs.finished_trip(user).insert(db)

    async with started:
        pass

    async def state(trip):
        doc = await trips_repo.get(db, trip.trip_id)
        return doc["planning"]["state"], doc["status"]

    assert await state(queued) == ("interrupted", "interrupted")
    assert await state(running) == ("interrupted", "interrupted")
    assert await state(finished) == ("completed", "booked")


async def test_an_interrupted_trip_reads_back_without_a_step_still_running(stack):
    from agentflow.db.repositories import trips as trips_repo

    alice = await stack.user("alice@test.com")
    running = await stack.add(docs.running_trip(alice.user_id))
    await trips_repo.mark_interrupted_on_startup(stack.db)

    body = (await stack.http.get(f"/api/workflows/{running.trip_id}", headers=alice.headers)).json()
    assert body["workflow"]["status"] == "interrupted"
    assert body["workflow"]["finished_at"] is not None
    assert "running" not in {t["status"] for t in body["tasks"]}
    assert body["events"][-1]["type"] == "workflow_finished"
    assert body["events"][-1]["payload"]["status"] == "interrupted"
    frames = await stack.sse(running.trip_id, alice.headers)
    assert frames[-1]["payload"]["status"] == "interrupted"


async def test_destinations_are_mounted(stack):
    alice = await stack.user("alice@test.com")
    response = await stack.http.get("/api/destinations", headers=alice.headers)
    assert response.status_code == 200
    assert response.json() == {"items": []}
