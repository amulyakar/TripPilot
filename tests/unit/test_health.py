"""/health and /health/ready: configured-or-not booleans, never key values.

These run without MongoDB: the router is mounted on a bare FastAPI app, the
database dependency is a stub, and settings are built in memory. The fake
credentials below are distinctive on purpose, so the "no secret ever appears in
the response" test would catch even a partial leak.
"""

import json

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from agentflow.api.deps import get_database
from agentflow.api.routes import health
from agentflow.config import Settings

SECRETS = {
    "groq_api_key": "gsk_SECRET_groq_value_1",
    "serpapi_api_key": "serp_SECRET_serpapi_value_3",
    "duffel_api_token": "duffel_test_SECRET_duffel_value_4",
    "liteapi_api_key": "sand_SECRET_liteapi_value_5",
    "geoapify_api_key": "geo_SECRET_geoapify_value_6",
    "jwt_secret": "j" * 40,
}


def make_settings(**overrides) -> Settings:
    values = {**SECRETS, **overrides}
    # _env_file=None: never read the developer's real .env in a unit test.
    return Settings(_env_file=None, **values)


class StubDb:
    def __init__(self, up: bool = True) -> None:
        self.up = up

    async def command(self, _name: str) -> dict:
        if not self.up:
            raise ConnectionError("mongodb is down")
        return {"ok": 1}

    async def status(self) -> dict:
        """What `TripPilotDB.status()` reports, for a database whose schema is complete."""
        return {
            role: {"name": f"tp_{role}", "collections": [], "missing": [], "ready": True}
            for role in ("users", "travel", "planner")
        }


@pytest.fixture
def make_client(monkeypatch):
    async def build(settings: Settings, db: StubDb | None = None) -> AsyncClient:
        monkeypatch.setattr(health, "get_settings", lambda: settings)
        app = FastAPI()
        app.include_router(health.router)
        app.dependency_overrides[get_database] = lambda: db or StubDb()
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")

    return build


# --- the helpers --------------------------------------------------------------

def test_configured_providers_are_booleans():
    flags = health.configured_providers(make_settings())
    assert set(flags) == {"groq", "serpapi", "duffel", "liteapi", "geoapify"}
    assert all(value is True for value in flags.values())


def test_a_blank_key_reads_as_not_configured():
    flags = health.configured_providers(make_settings(serpapi_api_key="", geoapify_api_key=""))
    assert flags["serpapi"] is False and flags["geoapify"] is False
    assert flags["groq"] is True


def test_booking_is_available_with_two_sandbox_keys():
    assert health.booking_available(make_settings()) is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"duffel_api_token": ""},
        {"liteapi_api_key": ""},
        {"duffel_api_token": "duffel_live_SECRET_not_a_test_token"},
        {"liteapi_api_key": "prod_SECRET_not_a_sandbox_key"},
    ],
    ids=["no-duffel", "no-liteapi", "live-duffel", "live-liteapi"],
)
def test_booking_is_unavailable_when_sandbox_only_is_violated_or_a_key_is_missing(overrides):
    assert health.booking_available(make_settings(travel_sandbox_only=True, **overrides)) is False


def test_live_keys_are_allowed_only_when_sandbox_only_is_switched_off():
    live = {
        "duffel_api_token": "duffel_live_SECRET_x",
        "liteapi_api_key": "prod_SECRET_x",
    }
    assert health.booking_available(make_settings(travel_sandbox_only=False, **live)) is True
    # ...but even then a missing key means nothing can be booked.
    assert (
        health.booking_available(
            make_settings(travel_sandbox_only=False, **{**live, "liteapi_api_key": ""})
        )
        is False
    )


# --- the endpoints ---------------------------------------------------------------

async def test_health_is_a_plain_liveness_probe(make_client):
    async with await make_client(make_settings()) as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_reports_the_sandbox_flag_booking_and_providers(make_client):
    settings = make_settings(travel_sandbox_only=True, auto_book=False, serpapi_api_key="")
    async with await make_client(settings) as client:
        body = (await client.get("/health/ready")).json()

    assert body["status"] == "ready"
    assert body["mongodb"] is True
    assert body["sandbox_only"] is True
    assert body["auto_book"] is False
    assert body["booking_available"] is True
    assert body["providers"]["serpapi"] is False
    assert body["providers"]["duffel"] is True
    # Earlier clients read this top-level key.
    assert body["groq_configured"] is True


async def test_ready_has_no_workflow_mode_and_no_search_provider(make_client):
    async with await make_client(make_settings()) as client:
        body = (await client.get("/health/ready")).json()
    assert "workflow_mode" not in body
    assert "tavily_configured" not in body
    assert "tavily" not in body["providers"]


async def test_ready_has_exactly_the_documented_keys(make_client):
    async with await make_client(make_settings()) as client:
        body = (await client.get("/health/ready")).json()
    assert set(body) == {
        "status",
        "mongodb",
        "databases",
        "groq_configured",
        "providers",
        "sandbox_only",
        "auto_book",
        "review_before_booking",
        "booking_available",
    }


async def test_ready_reflects_a_disabled_sandbox_rule(make_client):
    async with await make_client(make_settings(travel_sandbox_only=False)) as client:
        body = (await client.get("/health/ready")).json()
    assert body["sandbox_only"] is False


async def test_ready_reports_the_three_databases(make_client):
    settings = make_settings(mongodb_prefix="tp_unit")
    async with await make_client(settings) as client:
        body = (await client.get("/health/ready")).json()
    assert set(body["databases"]) == {"users", "travel", "planner"}
    assert all(row["ready"] is True and row["missing"] == [] for row in body["databases"].values())
    assert body["status"] == "ready"


async def test_ready_is_degraded_when_a_database_lacks_collections(make_client):
    class HalfBuilt(StubDb):
        async def status(self) -> dict:
            report = await super().status()
            report["planner"] = {"name": "tp_planner", "collections": [], "missing": ["runs"], "ready": False}
            return report

    async with await make_client(make_settings(), HalfBuilt()) as client:
        body = (await client.get("/health/ready")).json()
    assert body["mongodb"] is True
    assert body["status"] == "degraded"
    assert body["databases"]["planner"] == {"name": "tp_planner", "ready": False, "missing": ["runs"]}
    assert body["databases"]["users"]["ready"] is True


async def test_ready_degrades_when_mongodb_is_down(make_client):
    async with await make_client(make_settings(), StubDb(up=False)) as client:
        response = await client.get("/health/ready")
    assert response.status_code == 200  # a readiness body, not a crash
    body = response.json()
    assert body["status"] == "degraded"
    assert body["mongodb"] is False
    # Every database is named and reported not ready, from the configured prefix.
    assert {row["ready"] for row in body["databases"].values()} == {False}
    assert body["databases"]["travel"]["name"].endswith("_travel")


async def test_ready_never_returns_a_key_value(make_client):
    async with await make_client(make_settings()) as client:
        text = (await client.get("/health/ready")).text

    for name, secret in SECRETS.items():
        assert secret not in text, f"{name} leaked into /health/ready"
    # Provider entries are strictly booleans, and so is everything else that is a flag.
    body = json.loads(text)
    assert all(isinstance(value, bool) for value in body["providers"].values())
    for key in ("mongodb", "groq_configured", "sandbox_only", "auto_book", "booking_available"):
        assert isinstance(body[key], bool), key
