"""SerpApi Google Flights: normalisation on a recorded real response, and the cache.

The free plan is 250 searches a month, so the property that matters most is that a
repeat of the same query makes ZERO HTTP calls. Every transport here counts its calls.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from pymongo import AsyncMongoClient

from agentflow.config import get_settings
from agentflow.travel.models import FlightLeg
from agentflow.travel.providers.serpapi_flights import (
    SerpApiFlights,
    normalise_flights,
    trim_payload,
)

FIXTURES = Path(__file__).parent.parent.parent / "fixtures" / "travel" / "providers"
KEY = "serp-test-key-xyz"
GF_URL = (
    "https://www.google.com/travel/flights?hl=en&gl=in&curr=INR&tfs="
    "CBwQAhoeEgoyMDI2LTEyLTIwagcIARIDREVMcgcIARIDR09JQAFIAXABmAEC&tfu=EgIIAQ"
)


def load() -> dict:
    return json.loads((FIXTURES / "serpapi_google_flights_del_goi.json").read_text(encoding="utf-8"))


class CountingTransport:
    """A MockTransport that records every request it serves."""

    def __init__(self, responder) -> None:
        self.requests: list[httpx.Request] = []
        self._responder = responder
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._responder(request)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self.transport)


def ok_responder(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=load())


@pytest_asyncio.fixture
async def provider_db():
    """Databases private to this module (the shared `db` fixture is wiped by other runs)."""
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


def make(transport: CountingTransport, db=None, **kw) -> SerpApiFlights:
    kw.setdefault("backoff", 0)
    return SerpApiFlights(api_key=KEY, client=transport.client(), db=db, **kw)


# --- normalisation -----------------------------------------------------------------------


def test_normalise_picks_at_most_five_cheapest_first_with_the_contract_fields():
    legs = normalise_flights(trim_payload(load()), "DEL", "GOI", "INR")

    assert 1 <= len(legs) <= 5
    assert all(isinstance(leg, FlightLeg) for leg in legs)
    prices = [leg.price for leg in legs]
    assert prices == sorted(prices)
    first = legs[0]
    assert (first.origin, first.destination) == ("DEL", "GOI")
    assert first.airline == "IndiGo" and first.flight_number == "6E 2150"
    assert first.price == 9765.0 and first.currency == "INR"
    assert first.duration_minutes == 155 and first.stops == 0
    assert first.source_url == GF_URL


def test_times_are_local_iso_without_seconds_or_a_space():
    for leg in normalise_flights(trim_payload(load()), "DEL", "GOI", "INR"):
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", leg.departure_time), leg.departure_time
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", leg.arrival_time), leg.arrival_time
    first = normalise_flights(trim_payload(load()), "DEL", "GOI", "INR")[0]
    assert (first.departure_time, first.arrival_time) == ("2026-12-20T17:10", "2026-12-20T19:45")


def test_a_flight_google_lists_without_a_price_is_left_out():
    legs = normalise_flights(trim_payload(load()), "DEL", "GOI", "INR")
    assert "IX 1196" not in {leg.flight_number for leg in legs}


def test_a_connecting_itinerary_reports_its_stops_and_joins_the_segments():
    payload = trim_payload(load())
    payload["best_flights"] = []  # force the connecting ones into the pick
    legs = normalise_flights(payload, "DEL", "GOI", "INR")
    connecting = next(leg for leg in legs if leg.stops == 1)
    assert connecting.flight_number == "6E 912 + 6E 885"
    assert connecting.airline == "IndiGo"
    assert connecting.duration_minutes == 320
    assert (connecting.origin, connecting.destination) == ("DEL", "GOI")  # not the layover airport
    assert connecting.arrival_time == "2026-12-20T19:00"


def test_trim_payload_drops_what_nothing_needs():
    trimmed = trim_payload(load())
    text = json.dumps(trimmed)
    assert "booking_token" not in text and "airline_logo" not in text
    assert trimmed["search_metadata"]["google_flights_url"] == GF_URL


def test_garbage_in_the_payload_gives_no_flights_rather_than_an_exception():
    assert normalise_flights({}, "DEL", "GOI", "INR") == []
    assert normalise_flights({"best_flights": [{"price": 1, "flights": []}, "junk"]}, "DEL", "GOI", "INR") == []


# --- search(): request shape -------------------------------------------------------------


async def test_search_asks_for_a_one_way_single_adult_google_flights_search():
    transport = CountingTransport(ok_responder)
    resp = await make(transport).search("del", "goi", "2026-12-20", "inr")

    assert resp.ok and len(transport.requests) == 1
    request = transport.requests[0]
    assert str(request.url).startswith("https://serpapi.com/search.json?")
    params = dict(request.url.params)
    assert params["engine"] == "google_flights"
    assert params["type"] == "2"  # one-way
    assert params["adults"] == "1"  # so `price` is per person
    assert params["departure_id"] == "DEL" and params["arrival_id"] == "GOI"
    assert params["outbound_date"] == "2026-12-20" and params["currency"] == "INR"
    assert params["api_key"] == KEY
    assert params["hl"] == "en" and params["gl"] == "in"  # the market the recording was made in


async def test_an_unmapped_currency_leaves_the_market_to_google():
    transport = CountingTransport(ok_responder)
    await make(transport).search("DEL", "GOI", "2026-12-20", "CHF")
    assert "gl" not in dict(transport.requests[0].url.params)


async def test_search_returns_legs_the_citation_url_and_the_trimmed_raw_payload():
    resp = await make(CountingTransport(ok_responder)).search("DEL", "GOI", "2026-12-20", "INR")

    assert resp.ok and resp.from_cache is False
    assert resp.source_url == GF_URL
    assert len(resp.data) <= 5 and resp.data[0].price == 9765.0
    assert KEY not in json.dumps(resp.raw)


# --- the cache: a repeat never hits the network --------------------------------------------


async def test_a_repeat_query_is_served_from_mongo_with_zero_http_calls(provider_db):
    transport = CountingTransport(ok_responder)
    provider = make(transport, provider_db)

    first = await provider.search("DEL", "GOI", "2026-12-20", "INR")
    assert first.ok and first.from_cache is False and len(transport.requests) == 1

    second = await provider.search("DEL", "GOI", "2026-12-20", "INR")
    assert second.ok and second.from_cache is True
    assert len(transport.requests) == 1  # <- the whole point: no second search spent
    assert [leg.to_dict() for leg in second.data] == [leg.to_dict() for leg in first.data]
    assert second.source_url == first.source_url


async def test_a_cache_hit_works_even_with_the_network_down(provider_db):
    await make(CountingTransport(ok_responder), provider_db).search("DEL", "GOI", "2026-12-20", "INR")

    def down(request):
        raise httpx.ConnectError("offline", request=request)

    offline = CountingTransport(down)
    resp = await make(offline, provider_db).search("DEL", "GOI", "2026-12-20", "INR")
    assert resp.ok and resp.from_cache and not offline.requests


async def test_a_new_provider_instance_shares_the_cache(provider_db):
    """The cache lives in Mongo, not in the object: a restart does not cost searches."""
    t1, t2 = CountingTransport(ok_responder), CountingTransport(ok_responder)
    await make(t1, provider_db).search("DEL", "GOI", "2026-12-20", "INR")
    await make(t2, provider_db).search("DEL", "GOI", "2026-12-20", "INR")
    assert len(t1.requests) == 1 and len(t2.requests) == 0


async def test_different_queries_do_not_share_a_cache_entry(provider_db):
    transport = CountingTransport(ok_responder)
    provider = make(transport, provider_db)
    await provider.search("DEL", "GOI", "2026-12-20", "INR")
    await provider.search("GOI", "DEL", "2026-12-24", "INR")
    await provider.search("DEL", "GOI", "2026-12-21", "INR")
    await provider.search("DEL", "GOI", "2026-12-20", "USD")
    assert len(transport.requests) == 4


async def test_input_case_does_not_defeat_the_cache(provider_db):
    transport = CountingTransport(ok_responder)
    provider = make(transport, provider_db)
    await provider.search("DEL", "GOI", "2026-12-20", "INR")
    await provider.search("del", " goi ", "2026-12-20", "inr")
    assert len(transport.requests) == 1


async def test_the_cached_document_never_contains_the_api_key(provider_db):
    await make(CountingTransport(ok_responder), provider_db).search("DEL", "GOI", "2026-12-20", "INR")
    docs = [d async for d in provider_db.provider_cache.find({})]
    assert len(docs) == 1
    assert KEY not in json.dumps(docs[0], default=str)
    assert docs[0]["key"].startswith("serpapi:google_flights:DEL:GOI:2026-12-20:INR")


async def test_a_damaged_cache_entry_is_a_warning_not_a_crash(provider_db):
    await provider_db.provider_cache.insert_one(
        {"key": SerpApiFlights.cache_key("DEL", "GOI", "2026-12-20", "INR"), "payload": "garbage"}
    )
    transport = CountingTransport(ok_responder)
    resp = await make(transport, provider_db).search("DEL", "GOI", "2026-12-20", "INR")
    assert not resp.ok and "damaged" in resp.warnings[0]
    assert not transport.requests


async def test_without_a_database_every_search_hits_the_network():
    transport = CountingTransport(ok_responder)
    provider = make(transport, None)
    await provider.search("DEL", "GOI", "2026-12-20", "INR")
    await provider.search("DEL", "GOI", "2026-12-20", "INR")
    assert len(transport.requests) == 2


# --- failures ------------------------------------------------------------------------------


async def test_a_vendor_error_is_a_warning_and_is_not_cached(provider_db):
    def rejected(request):
        return httpx.Response(401, json={"error": f"Invalid API key. Your API key should be here: {KEY}"})

    transport = CountingTransport(rejected)
    provider = make(transport, provider_db)
    first = await provider.search("DEL", "GOI", "2026-12-20", "INR")
    second = await provider.search("DEL", "GOI", "2026-12-20", "INR")

    assert not first.ok and "Invalid API key" in first.warnings[0]
    assert KEY not in json.dumps(first.warnings)
    assert not second.ok and len(transport.requests) == 2  # a failure must be retried, not remembered


async def test_a_no_results_answer_is_remembered_so_a_retry_costs_nothing(provider_db):
    def empty(request):
        return httpx.Response(
            200, json={"error": "Google Flights hasn't returned any results for this query."}
        )

    transport = CountingTransport(empty)
    provider = make(transport, provider_db)
    first = await provider.search("DEL", "XXX", "2026-12-20", "INR")
    second = await provider.search("DEL", "XXX", "2026-12-20", "INR")

    assert not first.ok and "No flights found" in first.warnings[0]
    assert not second.ok and second.from_cache is True
    assert len(transport.requests) == 1


async def test_rate_limiting_and_server_errors_do_not_raise():
    transport = CountingTransport(lambda r: httpx.Response(429, json={"error": "Your account has run out of searches."}))
    resp = await make(transport).search("DEL", "GOI", "2026-12-20", "INR")
    assert not resp.ok and "run out of searches" in resp.warnings[0]

    transport = CountingTransport(lambda r: httpx.Response(503))
    resp = await make(transport).search("DEL", "GOI", "2026-12-20", "INR")
    assert not resp.ok and "HTTP 503" in resp.warnings[0]
    assert len(transport.requests) == 2  # one retry


async def test_a_timeout_is_a_warning():
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    resp = await make(CountingTransport(slow)).search("DEL", "GOI", "2026-12-20", "INR")
    assert not resp.ok and "timed out" in resp.warnings[0]


async def test_a_response_with_no_flight_lists_is_reported_as_unexpected():
    transport = CountingTransport(lambda r: httpx.Response(200, json={"search_metadata": {}}))
    resp = await make(transport).search("DEL", "GOI", "2026-12-20", "INR")
    assert not resp.ok and "unexpected response shape" in resp.warnings[0]


async def test_a_response_where_nothing_has_a_price_is_ok_false():
    payload = {"search_metadata": {"google_flights_url": GF_URL}, "best_flights": [{"price": None, "flights": [{}]}], "other_flights": []}
    transport = CountingTransport(lambda r: httpx.Response(200, json=payload))
    resp = await make(transport).search("DEL", "GOI", "2026-12-20", "INR")
    assert not resp.ok and "no priced flights" in resp.warnings[0]


async def test_missing_key_means_unavailable_and_no_http_call():
    transport = CountingTransport(ok_responder)
    provider = SerpApiFlights(api_key="", client=transport.client())
    assert provider.available() is False
    resp = await provider.search("DEL", "GOI", "2026-12-20", "INR")
    assert not resp.ok and "SERPAPI_API_KEY" in resp.warnings[0]
    assert not transport.requests


@pytest.mark.parametrize(
    "origin,destination,date",
    [("DELHI", "GOI", "2026-12-20"), ("DEL", "", "2026-12-20"), ("DEL", "GOI", "20-12-2026"), ("DEL", "GOI", "")],
)
async def test_bad_input_is_rejected_without_spending_a_search(origin, destination, date):
    transport = CountingTransport(ok_responder)
    resp = await make(transport).search(origin, destination, date, "INR")
    assert not resp.ok and resp.warnings
    assert not transport.requests
