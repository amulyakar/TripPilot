"""Shared HTTP plumbing, the provider cache, and the provider factory.

Nothing here touches the network: every client is built on `httpx.MockTransport`.
The cache tests use a real MongoDB database (`provider_db`, private to this module), because a
unique index, a TTL index and upsert semantics are exactly what a fake would lie about.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import pytest_asyncio
from pymongo import AsyncMongoClient
from pymongo.errors import DuplicateKeyError

from agentflow.config import get_settings

from agentflow.db.schema import ensure_collection
from agentflow.db.schema import provider_cache as provider_cache_schema
from agentflow.travel.cache import cached_call, read_cached, write_cached
from agentflow.travel.providers import (
    TravelProviders,
    close_travel_providers,
    default_travel_providers,
)
from agentflow.travel.providers._http import HttpResult, error_message, redact, send


def client_for(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest_asyncio.fixture
async def provider_db():
    """A private database for the cache tests.

    The shared `db` fixture drops every collection of the test databases at
    the start of each test, so a parallel run by another engineer (or a second
    pytest process) can delete this module's data mid-test. Three databases of its
    own (`<test prefix>_providers_users|travel|planner`) remove that race; they are
    dropped on the way out.
    """
    from agentflow.db.client import TripPilotDB

    settings = get_settings()
    client = AsyncMongoClient(settings.mongodb_url, serverSelectionTimeoutMS=3000, tz_aware=True)
    database = TripPilotDB.for_prefix(client, f"{settings.test_prefix}_providers")
    await database.drop_all()
    try:
        yield database
    finally:
        await database.drop_all()
        await client.close()


# --- send(): retry, timeouts, never raising ------------------------------------------


async def test_a_503_is_retried_once_then_succeeds():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503) if len(calls) == 1 else httpx.Response(200, json={"a": 1})

    async with client_for(handler) as client:
        result = await send(client, "GET", "https://x.test/v", provider="t", backoff=0)

    assert result.ok and result.data == {"a": 1}
    assert result.attempts == 2 and len(calls) == 2


async def test_persistent_5xx_gives_up_after_one_retry_without_raising():
    def handler(request):
        return httpx.Response(502, json={"message": "bad gateway"})

    async with client_for(handler) as client:
        result = await send(client, "GET", "https://x.test/v", provider="t", backoff=0)

    assert not result.ok and result.status == 502 and result.attempts == 2


async def test_timeouts_are_reported_as_a_result_not_raised():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    async with client_for(handler) as client:
        result = await send(client, "GET", "https://x.test/v", provider="t", backoff=0)

    assert not result.ok and result.timed_out and result.attempts == 2
    assert "timed out" in error_message(result)


async def test_a_non_idempotent_call_is_not_retried_after_a_timeout():
    """A booking POST that timed out may have succeeded; retrying would double-book."""
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("slow", request=request)

    async with client_for(handler) as client:
        result = await send(
            client, "POST", "https://x.test/book", provider="t", backoff=0, idempotent=False
        )

    assert not result.ok and len(calls) == 1 and result.attempts == 1


async def test_a_non_idempotent_call_is_not_retried_after_a_5xx():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(500)

    async with client_for(handler) as client:
        result = await send(
            client, "POST", "https://x.test/book", provider="t", backoff=0, idempotent=False
        )

    assert result.status == 500 and len(calls) == 1


async def test_a_429_is_retried_even_for_a_non_idempotent_call():
    """The vendor refused before acting, so nothing can be doubled."""
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(201, json={"ok": True})

    async with client_for(handler) as client:
        result = await send(
            client, "POST", "https://x.test/book", provider="t", backoff=0, idempotent=False
        )

    assert result.ok and len(calls) == 2


async def test_a_refused_connection_is_retried_even_for_a_non_idempotent_call():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, json={})

    async with client_for(handler) as client:
        result = await send(
            client, "POST", "https://x.test/book", provider="t", backoff=0, idempotent=False
        )

    assert result.ok and len(calls) == 2


async def test_invalid_json_on_a_200_is_an_error_not_an_exception():
    def handler(request):
        return httpx.Response(200, text="<html>maintenance</html>")

    async with client_for(handler) as client:
        result = await send(client, "GET", "https://x.test/v", provider="t", backoff=0)

    assert not result.ok and "not valid JSON" in error_message(result)


async def test_an_unexpected_client_error_is_contained():
    def handler(request):
        raise RuntimeError("boom")

    async with client_for(handler) as client:
        result = await send(client, "GET", "https://x.test/v", provider="t", backoff=0)

    assert not result.ok and "RuntimeError" in (result.error or "")


async def test_secrets_are_redacted_from_bodies_and_messages():
    secret = "sk_live_supersecret"

    def handler(request):
        return httpx.Response(401, json={"message": f"Invalid key {secret}"})

    async with client_for(handler) as client:
        result = await send(
            client, "GET", "https://x.test/v", provider="t", secrets=(secret,), backoff=0
        )

    assert secret not in result.text
    assert secret not in error_message(result, secret)
    assert redact(f"a {secret} b", secret) == "a *** b"


def test_error_message_understands_each_vendor_envelope():
    duffel = HttpResult(status=422, data={"errors": [{"message": "Field 'x' is bad", "code": "c"}]})
    liteapi = HttpResult(status=400, data={"error": {"code": 4002, "description": "invalid offerId"}})
    serpapi = HttpResult(status=401, data={"error": "Invalid API key."})
    geoapify = HttpResult(status=400, data={"message": "Invalid parameters."})
    bare = HttpResult(status=500, data=None)
    assert "Field 'x' is bad" in error_message(duffel)
    assert "invalid offerId" in error_message(liteapi)
    assert "Invalid API key." in error_message(serpapi)
    assert "Invalid parameters." in error_message(geoapify)
    assert error_message(bare) == "HTTP 500"


# --- the cache ---------------------------------------------------------------------------


async def test_cached_call_serves_the_second_call_from_mongo(provider_db):
    calls = 0

    async def fetch():
        nonlocal calls
        calls += 1
        return {"price": 9765}

    first = await cached_call(provider_db, "k1", 10, fetch)
    second = await cached_call(provider_db, "k1", 10, fetch)

    assert first == ({"price": 9765}, False)
    assert second == ({"price": 9765}, True)
    assert calls == 1


async def test_cache_entries_are_keyed_independently(provider_db):
    async def one():
        return 1

    async def two():
        return 2

    assert (await cached_call(provider_db, "a", 10, one))[0] == 1
    assert (await cached_call(provider_db, "b", 10, two))[0] == 2
    assert (await cached_call(provider_db, "a", 10, two)) == (1, True)


async def test_an_expired_entry_is_refetched(provider_db):
    await write_cached(provider_db, "k", {"old": True}, ttl_minutes=-5)
    assert await read_cached(provider_db, "k") is None

    async def fetch():
        return {"new": True}

    assert await cached_call(provider_db, "k", 10, fetch) == ({"new": True}, False)
    assert await read_cached(provider_db, "k") == {"new": True}


async def test_a_failed_fetch_is_not_cached(provider_db):
    calls = 0

    async def failing():
        nonlocal calls
        calls += 1
        return None

    assert await cached_call(provider_db, "k", 10, failing) == (None, False)
    assert await cached_call(provider_db, "k", 10, failing) == (None, False)
    assert calls == 2


async def test_ttl_for_can_shorten_the_life_of_some_payloads(provider_db):
    async def fetch():
        return {"error": "no results"}

    await cached_call(
        provider_db, "k", 720, fetch, ttl_for=lambda p: 30 if p.get("error") else 720
    )
    doc = await provider_db.provider_cache.find_one({"key": "k"})
    lifetime = doc["expires_at"] - doc["created_at"]
    assert timedelta(minutes=29) < lifetime < timedelta(minutes=31)


async def test_the_cache_document_has_the_contract_shape(provider_db):
    await write_cached(provider_db, "k", {"x": 1}, ttl_minutes=60)
    doc = await provider_db.provider_cache.find_one({"key": "k"})
    assert set(doc) >= {"key", "payload", "created_at", "expires_at"}
    assert doc["payload"] == {"x": 1}
    expires = doc["expires_at"]
    expires = expires if expires.tzinfo else expires.replace(tzinfo=UTC)
    assert expires > datetime.now(UTC) + timedelta(minutes=59)


async def test_without_a_database_nothing_is_cached():
    calls = 0

    async def fetch():
        nonlocal calls
        calls += 1
        return {"x": 1}

    assert await cached_call(None, "k", 10, fetch) == ({"x": 1}, False)
    assert await cached_call(None, "k", 10, fetch) == ({"x": 1}, False)
    assert calls == 2


async def test_a_broken_database_degrades_to_a_plain_fetch():
    class Broken:
        def __getitem__(self, name):
            raise RuntimeError("mongo is down")

    async def fetch():
        return {"x": 1}

    assert await cached_call(Broken(), "k", 10, fetch) == ({"x": 1}, False)


async def test_concurrent_identical_calls_make_one_fetch(provider_db):
    calls = 0

    async def fetch():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return {"x": 1}

    results = await asyncio.gather(*(cached_call(provider_db, "same", 10, fetch) for _ in range(4)))
    assert calls == 1
    assert sorted(from_cache for _, from_cache in results) == [False, True, True, True]


async def test_provider_cache_indexes_exist_and_are_enforced(provider_db):
    await ensure_collection(provider_db, provider_cache_schema.SPEC)
    info = await provider_db.provider_cache.index_information()
    unique_key = [s for s in info.values() if list(s["key"]) == [("key", 1)]]
    ttl = [s for s in info.values() if list(s["key"]) == [("expires_at", 1)]]
    assert unique_key and unique_key[0].get("unique")
    assert ttl and ttl[0].get("expireAfterSeconds") == 0

    now = datetime.now(UTC)
    entry = {"key": "dup", "created_at": now, "expires_at": now + timedelta(hours=1)}
    await provider_db.provider_cache.insert_one({**entry, "payload": 1})
    with pytest.raises(DuplicateKeyError):
        await provider_db.provider_cache.insert_one({**entry, "payload": 2})


async def test_what_the_cache_writes_satisfies_the_provider_cache_validator(provider_db):
    await ensure_collection(provider_db, provider_cache_schema.SPEC)
    await write_cached(provider_db, "serpapi:google_flights:DEL:GOI:2030-01-01:INR:v1", {"flights": [1, 2]}, ttl_minutes=30)
    await write_cached(provider_db, "k", {"flights": [3]}, ttl_minutes=30)
    doc = await provider_db.provider_cache.find_one({"key": "serpapi:google_flights:DEL:GOI:2030-01-01:INR:v1"})
    assert doc["schema_version"] == 2 and doc["payload"] == {"flights": [1, 2]}
    assert doc["provider"] == "serpapi"
    assert doc["expires_at"] > doc["created_at"]
    # A key with no known provider prefix is still stored, without a provider.
    other = await provider_db.provider_cache.find_one({"key": "k"})
    assert other["schema_version"] == 2 and "provider" not in other


@pytest.mark.parametrize(
    "key,provider",
    [
        ("serpapi:google_flights:DEL:GOI:2030-01-01:INR:v1", "serpapi"),
        ("duffel:places:goa", "duffel"),
        ("liteapi:hotels:goa", "liteapi"),
        ("geoapify:places:15.4:73.8", "geoapify"),
        ("open-meteo:forecast:15.4:73.8", "open-meteo"),
        ("OPEN-METEO:forecast", "open-meteo"),
        ("k", None),
        ("unknown:thing", None),
        ("", None),
    ],
)
def test_the_provider_is_the_prefix_of_the_key(key, provider):
    from agentflow.travel.cache import provider_of

    assert provider_of(key) == provider


# --- the factory ---------------------------------------------------------------------------


async def test_default_travel_providers_builds_all_six_sharing_one_client():
    providers = default_travel_providers(None)
    try:
        assert isinstance(providers, TravelProviders)
        members = [
            providers.geo,
            providers.weather,
            providers.places,
            providers.flight_search,
            providers.flight_booking,
            providers.hotels,
        ]
        assert all(m is not None for m in members)
        assert len({m.name for m in members}) == 6
        # Keyless providers are always available.
        assert providers.geo.available() and providers.weather.available()
    finally:
        await close_travel_providers(providers)


async def test_default_travel_providers_accepts_an_injected_client_and_does_not_close_it():
    def handler(request):
        return httpx.Response(200, json={"results": []})

    client = client_for(handler)
    providers = default_travel_providers(None, client=client)
    await providers.geo.geocode("Nowhere")
    await close_travel_providers(providers)
    assert not client.is_closed  # the caller owns it
    await client.aclose()
