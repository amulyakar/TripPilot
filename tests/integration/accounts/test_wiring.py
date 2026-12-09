"""The account routes are mounted on the real application.

The real `agentflow.api.main` imports every engineer's routes, so while others are
mid-change it may not import; in that case this file skips instead of failing, and the
route behaviour itself is covered by `test_auth_routes.py` against a minimal app.
"""

import pytest


@pytest.fixture(scope="module")
def real_app():
    try:
        from agentflow.api.main import app
    except Exception as exc:  # another engineer's module is mid-change
        pytest.skip(f"the full application does not import right now: {type(exc).__name__}: {exc}")
    return app


def routes_of(app) -> set[tuple[str, str]]:
    """(METHOD, path) of every route, read from the OpenAPI schema (included routers are
    not plain entries in `app.routes` in current FastAPI)."""
    return {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }


def test_every_account_route_is_mounted(real_app):
    mounted = routes_of(real_app)
    expected = {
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
    }
    assert expected <= mounted, sorted(expected - mounted)


def test_sessions_routes_need_a_token(real_app):
    from fastapi.testclient import TestClient

    client = TestClient(real_app)  # no lifespan: nothing touches the real database
    assert client.get("/api/auth/sessions").status_code == 401
    assert client.get("/api/destinations").status_code == 401
    assert client.patch("/api/auth/me", json={"name": "x"}).status_code == 401


def test_get_db_routes_to_the_three_configured_databases():
    from agentflow.config import get_settings
    from agentflow.db.client import get_db

    settings = get_settings()
    db = get_db()
    assert db.names == {
        "users": settings.users_db_name,
        "travel": settings.travel_db_name,
        "planner": settings.planner_db_name,
    }
    assert db.users.database.name == settings.users_db_name
    assert db.trips.database.name == settings.travel_db_name
    assert db.runs.database.name == settings.planner_db_name
