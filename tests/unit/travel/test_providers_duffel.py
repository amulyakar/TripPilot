"""Duffel: airport lookup, offer search and the guarded order flow.

Real recorded responses (scrubbed) drive the happy paths; `httpx.MockTransport`
scripts the failures. The sandbox guard and the "never double-book" rules are the
properties that matter most, so they get the most scrutiny.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import httpx
import pytest

from agentflow.travel.models import Traveller
from agentflow.travel.providers.duffel import (
    DuffelFlights,
    normalise_offer,
    normalise_order,
    parse_duration_minutes,
)

FIXTURES = Path(__file__).parent.parent.parent / "fixtures" / "travel" / "providers"
TOKEN = "duffel_test_fixture_token_000"
BASE = "https://api.duffel.com"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class Recorder:
    """Routes by 'METHOD /path' and records every request."""

    def __init__(self, routes: dict) -> None:
        self.routes = routes  # value: Response | callable(request) | list of those (one per call)
        self.requests: list[httpx.Request] = []
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        route = self.routes[f"{request.method} {request.url.path}"]
        if isinstance(route, list):
            route = route.pop(0)
        if callable(route):
            route = route(request)
        return route

    def calls(self, key: str) -> list[httpx.Request]:
        method, path = key.split(" ", 1)
        return [r for r in self.requests if r.method == method and r.url.path == path]

    def body(self, request: httpx.Request) -> dict:
        return json.loads(request.content)


def j(body: dict, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=body)


def make(rec: Recorder, **kw) -> DuffelFlights:
    kw.setdefault("sandbox_only", True)
    kw.setdefault("backoff", 0)
    return DuffelFlights(token=kw.pop("token", TOKEN), base_url=BASE, client=rec.client, **kw)


def travellers(n: int = 1) -> list[Traveller]:
    people = [
        Traveller("Demo", "User", "demo@example.com", is_placeholder=True),
        Traveller("Traveller", "Two", "demo@example.com", title="ms", gender="f", born_on="1996-02-02"),
        Traveller("Third", "Person", "demo@example.com"),
    ]
    return people[:n]


@pytest.fixture
def offer_request() -> dict:
    return load("duffel_offer_request_del_goi.json")


@pytest.fixture
def offer(offer_request) -> dict:
    """The normalised cheapest nonstop offer, exactly as find_offers would return it."""
    return normalise_offer(offer_request["data"]["offers"][0])


# --- pure helpers --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,minutes",
    [("PT2H35M", 155), ("PT45M", 45), ("PT3H", 180), ("P1DT2H", 1560), ("PT1H5M30S", 65), ("", 0), ("junk", 0), (None, 0)],
)
def test_parse_duration_minutes(text, minutes):
    assert parse_duration_minutes(text) == minutes


def test_normalise_offer_matches_the_duffel_offer_shape_in_base_py(offer_request):
    raw = offer_request["data"]["offers"][0]
    offer = normalise_offer(raw)

    assert offer["offer_id"] == raw["id"] and offer["offer_id"].startswith("off_")
    assert offer["total_amount"] == float(raw["total_amount"])
    assert offer["currency"] == raw["total_currency"] == "EUR"
    assert offer["owner"] == raw["owner"]["name"]
    assert offer["passenger_ids"] == [p["id"] for p in raw["passengers"]]
    assert len(offer["slices"]) == 1
    leg = offer["slices"][0]
    assert {"origin", "destination", "departing_at", "arriving_at", "carrier", "flight_number", "duration_minutes"} <= set(leg)
    assert (leg["origin"], leg["destination"]) == ("DEL", "GOI")
    assert leg["departing_at"] == "2026-12-20T14:42" and leg["arriving_at"] == "2026-12-20T17:17"
    assert leg["flight_number"] == "BA 1516" and leg["carrier"] == "British Airways"
    assert leg["duration_minutes"] == 155 and leg["stops"] == 0
    # The exact string to echo back as the payment amount.
    assert offer["total_amount_raw"] == raw["total_amount"]


def test_a_connecting_slice_lists_every_flight_and_the_final_arrival(offer_request):
    raw = offer_request["data"]["offers"][1]  # Air India, two segments
    leg = normalise_offer(raw)["slices"][0]
    segments = raw["slices"][0]["segments"]
    assert leg["stops"] == 1
    assert leg["flight_number"].count(" + ") == 1
    assert leg["arriving_at"] == segments[-1]["arriving_at"][:16]
    assert leg["departing_at"] == segments[0]["departing_at"][:16]


def test_normalise_offer_rejects_junk():
    assert normalise_offer({}) is None
    assert normalise_offer({"id": "off_1", "slices": []}) is None


def test_normalise_order_matches_the_duffel_order_shape_in_base_py():
    raw = load("duffel_order_created.json")["data"]
    order = normalise_order(raw)
    assert order["order_id"].startswith("ord_") and order["booking_reference"] == raw["booking_reference"]
    assert order["live_mode"] is False
    assert order["total_amount"] == float(raw["total_amount"]) and order["currency"] == "EUR"
    assert order["passengers"] == [{"given_name": "Demo", "family_name": "User"}]
    assert order["slices"][0]["origin"] == "DEL"


# --- resolve_airport -----------------------------------------------------------------------


async def test_resolve_airport_prefers_the_city_name_over_a_lookalike_code():
    """'Goa' text-matches Genoa (GOA) first; the city name picks Goa's GOI."""
    rec = Recorder({"GET /places/suggestions": j(load("duffel_places_suggestions_goa.json"))})
    resp = await make(rec).resolve_airport("Goa")
    assert resp.ok
    assert resp.data == {"iata": "GOI", "name": "Goa Airport", "city": "Goa"}


async def test_resolve_airport_reads_capitals_as_an_iata_code():
    rec = Recorder({"GET /places/suggestions": j(load("duffel_places_suggestions_goa.json"))})
    resp = await make(rec).resolve_airport("GOA")
    assert resp.ok and resp.data["iata"] == "GOA" and resp.data["city"] == "Genoa"


async def test_resolve_airport_sends_the_auth_headers_and_query():
    rec = Recorder({"GET /places/suggestions": j(load("duffel_places_suggestions_goa.json"))})
    await make(rec).resolve_airport("Goa")
    request = rec.requests[0]
    assert request.headers["Authorization"] == f"Bearer {TOKEN}"
    assert request.headers["Duffel-Version"] == "v2"
    assert request.headers["Accept"] == "application/json"
    assert request.headers["Content-Type"] == "application/json"
    assert dict(request.url.params) == {"query": "Goa"}


async def test_resolve_airport_tries_the_alias_for_bengaluru_first():
    bangalore = {
        "data": [
            {"type": "airport", "iata_code": "BLR", "name": "Bangalore Kempegowda International Airport", "city_name": "Bangalore"}
        ]
    }

    def route(request):
        return j(bangalore if request.url.params["query"] == "bangalore" else {"data": []})

    rec = Recorder({"GET /places/suggestions": route})
    resp = await make(rec).resolve_airport("Bengaluru")
    assert resp.ok and resp.data["iata"] == "BLR"
    assert [r.url.params["query"] for r in rec.requests] == ["bangalore"]


async def test_resolve_airport_falls_back_to_the_query_as_typed():
    def route(request):
        if request.url.params["query"] == "cochin":
            return j({"data": []})
        return j({"data": [{"type": "airport", "iata_code": "COK", "name": "Cochin International", "city_name": "Kochi"}]})

    rec = Recorder({"GET /places/suggestions": route})
    resp = await make(rec).resolve_airport("Kochi")
    assert resp.ok and resp.data["iata"] == "COK"
    assert [r.url.params["query"] for r in rec.requests] == ["cochin", "Kochi"]


async def test_resolve_airport_with_no_match_is_a_warning():
    rec = Recorder({"GET /places/suggestions": j({"data": []})})
    resp = await make(rec).resolve_airport("Atlantis")
    assert not resp.ok and resp.data is None and "Atlantis" in resp.warnings[0]


async def test_resolve_airport_surfaces_the_error_envelope_without_the_token():
    rec = Recorder({"GET /places/suggestions": j(load("duffel_error_401.json"), 401)})
    resp = await make(rec).resolve_airport("Delhi")
    assert not resp.ok
    assert "not a valid API access token" in resp.warnings[0]
    assert TOKEN not in json.dumps(resp.warnings)


# --- find_offers -----------------------------------------------------------------------------


async def test_find_offers_posts_a_one_way_request_and_normalises_the_cheapest_first(offer_request):
    rec = Recorder({"POST /air/offer_requests": j(offer_request, 201)})
    resp = await make(rec).find_offers("DEL", "GOI", "2026-12-20", None, 1)

    assert resp.ok and resp.sandbox is True
    request = rec.requests[0]
    assert dict(request.url.params) == {"return_offers": "true"}
    assert request.headers["Authorization"] == f"Bearer {TOKEN}" and request.headers["Duffel-Version"] == "v2"
    body = rec.body(request)["data"]
    assert body["slices"] == [{"origin": "DEL", "destination": "GOI", "departure_date": "2026-12-20"}]
    assert body["passengers"] == [{"type": "adult"}]
    assert body["cabin_class"] == "economy"

    prices = [o["total_amount"] for o in resp.data]
    assert prices == sorted(prices) and len(prices) == 3
    assert resp.data[0]["owner"] == "British Airways"
    assert resp.raw["offers_returned"] == 3
    assert resp.source_url.startswith(f"{BASE}/air/offer_requests/orq_")


async def test_find_offers_builds_two_slices_and_n_adults_for_a_round_trip(offer_request):
    rec = Recorder({"POST /air/offer_requests": j(offer_request, 201)})
    await make(rec).find_offers("DEL", "GOI", "2026-12-20", "2026-12-24", 3)
    body = rec.body(rec.requests[0])["data"]
    assert body["slices"] == [
        {"origin": "DEL", "destination": "GOI", "departure_date": "2026-12-20"},
        {"origin": "GOI", "destination": "DEL", "departure_date": "2026-12-24"},
    ]
    assert body["passengers"] == [{"type": "adult"}] * 3


async def test_find_offers_returns_the_documented_number_of_offers_at_most(offer_request):
    many = copy.deepcopy(offer_request)
    template = many["data"]["offers"][0]
    many["data"]["offers"] = []
    for i in range(60):
        clone = copy.deepcopy(template)
        clone["id"] = f"off_{i:03d}"
        clone["total_amount"] = str(100 + i)
        many["data"]["offers"].append(clone)
    rec = Recorder({"POST /air/offer_requests": j(many, 201)})
    resp = await make(rec).find_offers("DEL", "GOI", "2026-12-20", None, 1)
    assert 1 < len(resp.data) <= 30 and resp.data[0]["offer_id"] == "off_000"


async def test_find_offers_surfaces_a_422_error_message():
    rec = Recorder(
        {
            "POST /air/offer_requests": j(
                {"errors": [{"message": "Field 'departure_date' must be after 2026-11-14", "code": "invalid_date"}]}, 422
            )
        }
    )
    resp = await make(rec).find_offers("DEL", "GOI", "2020-01-01", None, 1)
    assert not resp.ok
    assert "must be after 2026-11-14" in resp.warnings[0] and "422" in resp.warnings[0]


async def test_find_offers_with_no_offers_is_a_warning(offer_request):
    empty = copy.deepcopy(offer_request)
    empty["data"]["offers"] = []
    rec = Recorder({"POST /air/offer_requests": j(empty, 201)})
    resp = await make(rec).find_offers("DEL", "GOI", "2026-12-20", None, 1)
    assert not resp.ok and "no offers" in resp.warnings[0]


@pytest.mark.parametrize(
    "args",
    [
        ("DELHI", "GOI", "2026-12-20", None, 1),
        ("DEL", "GOI", "20/12/2026", None, 1),
        ("DEL", "GOI", "2026-12-20", "later", 1),
        ("DEL", "GOI", "2026-12-20", None, 0),
        ("DEL", "GOI", "2026-12-20", None, 10),
    ],
)
async def test_find_offers_rejects_bad_input_without_a_request(args):
    rec = Recorder({})
    resp = await make(rec).find_offers(*args)
    assert not resp.ok and not rec.requests


async def test_find_offers_timeout_is_a_warning_not_an_exception():
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    rec = Recorder({"POST /air/offer_requests": slow})
    resp = await make(rec).find_offers("DEL", "GOI", "2026-12-20", None, 1)
    assert not resp.ok and "timed out" in resp.warnings[0]


async def test_find_offers_retries_a_503_once(offer_request):
    rec = Recorder({"POST /air/offer_requests": [httpx.Response(503), j(offer_request, 201)]})
    resp = await make(rec).find_offers("DEL", "GOI", "2026-12-20", None, 1)
    assert resp.ok and len(rec.requests) == 2


async def test_an_unexpected_offer_response_is_contained():
    rec = Recorder({"POST /air/offer_requests": j({"data": "nonsense"}, 201)})
    resp = await make(rec).find_offers("DEL", "GOI", "2026-12-20", None, 1)
    assert not resp.ok


# --- availability -----------------------------------------------------------------------------


async def test_missing_token_means_unavailable_and_nothing_is_sent(offer):
    rec = Recorder({})
    provider = make(rec, token="")
    assert provider.available() is False
    assert not (await provider.resolve_airport("Delhi")).ok
    assert not (await provider.find_offers("DEL", "GOI", "2026-12-20", None, 1)).ok
    assert not (await provider.create_order(offer, travellers(1))).ok
    assert not rec.requests


# --- create_order: the happy path ----------------------------------------------------------------


async def test_create_order_books_with_balance_payment_of_the_exact_total(offer):
    rec = Recorder({"POST /air/orders": j(load("duffel_order_created.json"), 201)})
    resp = await make(rec).create_order(offer, travellers(1))

    assert resp.ok and resp.sandbox is True
    assert resp.data["order_id"].startswith("ord_") and resp.data["booking_reference"]
    assert resp.data["live_mode"] is False and resp.data["currency"] == "EUR"
    assert resp.source_url == f"{BASE}/air/orders/{resp.data['order_id']}"

    request = rec.calls("POST /air/orders")[0]
    assert request.headers["Authorization"] == f"Bearer {TOKEN}" and request.headers["Duffel-Version"] == "v2"
    data = rec.body(request)["data"]
    assert data["type"] == "instant"
    assert data["selected_offers"] == [offer["offer_id"]]
    assert data["payments"] == [{"type": "balance", "currency": offer["currency"], "amount": offer["total_amount_raw"]}]
    passenger = data["passengers"][0]
    assert passenger["id"] == offer["passenger_ids"][0]  # mapped to the offer's passenger id
    assert passenger == {
        "id": offer["passenger_ids"][0],
        "title": "mr",
        "gender": "m",
        "given_name": "Demo",
        "family_name": "User",
        "born_on": "1995-01-01",
        "email": "demo@example.com",
        "phone_number": "+919999999999",
    }


async def test_travellers_map_to_passenger_ids_in_order(offer_request):
    raw = copy.deepcopy(offer_request["data"]["offers"][0])
    raw["passengers"] = [{"id": "pas_a", "type": "adult"}, {"id": "pas_b", "type": "adult"}]
    two = normalise_offer(raw)
    rec = Recorder({"POST /air/orders": j(load("duffel_order_created.json"), 201)})
    await make(rec).create_order(two, travellers(2))
    sent = rec.body(rec.requests[0])["data"]["passengers"]
    assert [(p["id"], p["given_name"], p["title"], p["gender"]) for p in sent] == [
        ("pas_a", "Demo", "mr", "m"),
        ("pas_b", "Traveller", "ms", "f"),
    ]


async def test_the_payment_amount_is_the_offers_exact_string_even_when_a_float_would_differ(offer):
    offer = {**offer, "total_amount": 262.9, "total_amount_raw": "262.90"}
    rec = Recorder({"POST /air/orders": j(load("duffel_order_created.json"), 201)})
    await make(rec).create_order(offer, travellers(1))
    assert rec.body(rec.requests[0])["data"]["payments"][0]["amount"] == "262.90"

    no_raw = {k: v for k, v in offer.items() if k != "total_amount_raw"}
    no_raw["total_amount"] = 263.1
    rec = Recorder({"POST /air/orders": j(load("duffel_order_created.json"), 201)})
    await make(rec).create_order(no_raw, travellers(1))
    assert rec.body(rec.requests[0])["data"]["payments"][0]["amount"] == "263.10"


# --- create_order: the sandbox guard ----------------------------------------------------------------


@pytest.mark.parametrize("token", ["duffel_live_abcdef", "live_token", "sk_something", "DUFFEL_TEST_upper"])
async def test_a_live_looking_token_is_refused_while_sandbox_only_is_on(offer, token):
    rec = Recorder({})
    resp = await make(rec, token=token, sandbox_only=True).create_order(offer, travellers(1))

    assert resp.ok is False
    assert "Sandbox guard" in resp.warnings[0]
    assert "Nothing was booked" in resp.warnings[0]
    assert not rec.requests  # refused before any network call
    assert token not in json.dumps(resp.warnings)


async def test_a_live_token_is_allowed_only_when_sandbox_only_is_off(offer):
    live_order = load("duffel_order_created.json")
    live_order["data"]["live_mode"] = True
    rec = Recorder({"POST /air/orders": j(live_order, 201)})
    resp = await make(rec, token="duffel_live_abcdef", sandbox_only=False).create_order(offer, travellers(1))
    assert rec.requests  # not refused by the guard
    assert resp.sandbox is False  # and reported honestly as real money


async def test_an_order_created_in_live_mode_is_never_reported_as_a_sandbox_success(offer):
    live_order = load("duffel_order_created.json")
    live_order["data"]["live_mode"] = True
    rec = Recorder({"POST /air/orders": j(live_order, 201)})
    resp = await make(rec).create_order(offer, travellers(1))

    assert resp.ok is False and resp.sandbox is False
    assert resp.data["live_mode"] is True  # the order exists, so the caller can record it
    assert "LIVE mode" in resp.warnings[0] and resp.data["order_id"] in resp.warnings[0]


# --- create_order: failures ----------------------------------------------------------------------------


async def test_a_payment_mismatch_422_is_reported_with_duffels_message(offer):
    rec = Recorder({"POST /air/orders": j(load("duffel_error_payment_422.json"), 422)})
    resp = await make(rec).create_order(offer, travellers(1))
    assert not resp.ok
    assert "must match the order total amount" in resp.warnings[0]
    assert len(rec.requests) == 1  # a plain 422 is not retried or re-searched


async def test_an_incomplete_offer_is_refused_without_a_request():
    rec = Recorder({})
    resp = await make(rec).create_order({"offer_id": "off_1"}, travellers(1))
    assert not resp.ok and "incomplete" in resp.warnings[0] and not rec.requests


async def test_a_traveller_count_that_does_not_match_the_offer_is_refused(offer):
    rec = Recorder({})
    resp = await make(rec).create_order(offer, travellers(2))
    assert not resp.ok and "1 passenger(s)" in resp.warnings[0] and not rec.requests


async def test_a_timeout_on_the_order_is_never_retried_and_says_the_outcome_is_unknown(offer):
    """A retry could book twice: one POST, then an explicit warning."""

    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    rec = Recorder({"POST /air/orders": slow})
    resp = await make(rec).create_order(offer, travellers(1))

    assert not resp.ok
    assert len(rec.calls("POST /air/orders")) == 1
    assert "outcome is unknown" in resp.warnings[0]


async def test_a_server_error_on_the_order_is_never_retried_and_flagged_as_unknown(offer):
    rec = Recorder({"POST /air/orders": httpx.Response(500, json={"errors": [{"message": "internal"}]})})
    resp = await make(rec).create_order(offer, travellers(1))
    assert not resp.ok and len(rec.requests) == 1
    assert "outcome is unknown" in resp.warnings[0]


async def test_an_unreadable_2xx_order_response_is_flagged_as_unknown(offer):
    rec = Recorder({"POST /air/orders": httpx.Response(201, text="<html>proxy</html>")})
    resp = await make(rec).create_order(offer, travellers(1))
    assert not resp.ok and "outcome is unknown" in resp.warnings[0]


async def test_a_rejected_order_is_not_called_unknown(offer):
    """A 422 is a definite no: nothing was booked, so do not alarm the caller."""
    rec = Recorder({"POST /air/orders": j(load("duffel_error_payment_422.json"), 422)})
    resp = await make(rec).create_order(offer, travellers(1))
    assert "outcome is unknown" not in resp.warnings[0]


async def test_a_429_on_the_order_is_retried_because_nothing_was_booked(offer):
    rec = Recorder(
        {
            "POST /air/orders": [
                httpx.Response(429, headers={"Retry-After": "0"}, json={"errors": [{"message": "slow down"}]}),
                j(load("duffel_order_created.json"), 201),
            ]
        }
    )
    resp = await make(rec).create_order(offer, travellers(1))
    assert resp.ok and len(rec.requests) == 2


async def test_an_unexpected_order_body_is_flagged_for_a_manual_check(offer):
    rec = Recorder({"POST /air/orders": j({"data": {"no": "id"}}, 201)})
    resp = await make(rec).create_order(offer, travellers(1))
    assert not resp.ok and "check Duffel" in resp.warnings[0]


# --- create_order: an expired offer -------------------------------------------------------------------


def expired() -> httpx.Response:
    return j(
        {"errors": [{"code": "offer_no_longer_available", "message": "The offer is no longer available", "type": "validation_error"}]},
        422,
    )


async def test_an_expired_offer_is_searched_again_once_and_the_same_flight_is_booked(offer, offer_request):
    fresh_request = copy.deepcopy(offer_request)
    fresh = fresh_request["data"]["offers"][0]
    fresh["id"] = "off_FRESH_after_research"
    fresh["total_amount"] = str(round(float(offer["total_amount"]) * 1.02, 2))  # +2%: within tolerance

    rec = Recorder(
        {
            "POST /air/orders": [expired(), j(load("duffel_order_created.json"), 201)],
            "POST /air/offer_requests": j(fresh_request, 201),
        }
    )
    resp = await make(rec).create_order(offer, travellers(1))

    assert resp.ok and resp.sandbox is True
    assert [r.method + " " + r.url.path for r in rec.requests] == [
        "POST /air/orders",
        "POST /air/offer_requests",
        "POST /air/orders",
    ]
    retry = rec.body(rec.requests[2])["data"]
    assert retry["selected_offers"] == ["off_FRESH_after_research"]
    assert retry["payments"][0]["amount"] == fresh["total_amount"]  # pays the NEW exact price
    research = rec.body(rec.requests[1])["data"]
    assert research["slices"] == [{"origin": "DEL", "destination": "GOI", "departure_date": "2026-12-20"}]
    assert research["passengers"] == [{"type": "adult"}]


async def test_an_expired_offer_whose_price_jumped_is_not_booked_automatically(offer, offer_request):
    fresh_request = copy.deepcopy(offer_request)
    fresh_request["data"]["offers"][0]["id"] = "off_PRICEY"
    fresh_request["data"]["offers"][0]["total_amount"] = str(float(offer["total_amount"]) * 1.5)

    rec = Recorder(
        {"POST /air/orders": [expired()], "POST /air/offer_requests": j(fresh_request, 201)}
    )
    resp = await make(rec).create_order(offer, travellers(1))

    assert not resp.ok and "price rose" in resp.warnings[0]
    assert len(rec.calls("POST /air/orders")) == 1  # never booked at the higher price


async def test_an_expired_offer_with_no_matching_flight_left_is_not_booked(offer, offer_request):
    other = copy.deepcopy(offer_request)
    other["data"]["offers"] = [o for o in other["data"]["offers"] if o["owner"]["name"] != "British Airways"]
    rec = Recorder({"POST /air/orders": [expired()], "POST /air/offer_requests": j(other, 201)})
    resp = await make(rec).create_order(offer, travellers(1))
    assert not resp.ok and "no longer offered" in resp.warnings[0]
    assert len(rec.calls("POST /air/orders")) == 1


async def test_research_happens_only_once_even_if_the_second_order_also_fails_as_expired(offer, offer_request):
    fresh_request = copy.deepcopy(offer_request)
    fresh_request["data"]["offers"][0]["id"] = "off_FRESH"
    rec = Recorder(
        {
            "POST /air/orders": [expired(), expired()],
            "POST /air/offer_requests": j(fresh_request, 201),
        }
    )
    resp = await make(rec).create_order(offer, travellers(1))
    assert not resp.ok
    assert len(rec.calls("POST /air/offer_requests")) == 1
    assert len(rec.calls("POST /air/orders")) == 2


async def test_an_unknown_offer_id_422_triggers_the_same_research(offer, offer_request):
    """Duffel answers an offer id it no longer holds with code `not_found`."""
    fresh_request = copy.deepcopy(offer_request)
    fresh_request["data"]["offers"][0]["id"] = "off_FRESH"
    rec = Recorder(
        {
            "POST /air/orders": [j(load("duffel_error_offer_not_found_422.json"), 422), j(load("duffel_order_created.json"), 201)],
            "POST /air/offer_requests": j(fresh_request, 201),
        }
    )
    resp = await make(rec).create_order(offer, travellers(1))
    assert resp.ok and len(rec.calls("POST /air/offer_requests")) == 1
