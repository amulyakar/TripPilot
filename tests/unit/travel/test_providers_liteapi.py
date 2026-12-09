"""LiteAPI hotels: search normalisation and the prebook -> book flow.

Driven by scrubbed real sandbox responses. Facts these tests pin down were found
by experiment against the live sandbox: payment is ACC_CREDIT_CARD, "no
availability" is a 200 with error 2001, one guest entry per room, and the book
response carries `sandbox: true`.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import httpx
import pytest

from agentflow.travel.models import HotelOption, Traveller
from agentflow.travel.providers.liteapi import (
    LiteApiHotels,
    google_maps_url,
    normalise_hotel,
    split_rooms,
)

FIXTURES = Path(__file__).parent.parent.parent / "fixtures" / "travel" / "providers"
KEY = "sand_fixture_key_000"
BASE = "https://api.liteapi.travel/v3.0"
P = "/v3.0"  # path prefix of BASE


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class Recorder:
    def __init__(self, routes: dict) -> None:
        self.routes = routes
        self.requests: list[httpx.Request] = []
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        route = self.routes[f"{request.method} {request.url.path.removeprefix(P)}"]
        if isinstance(route, list):
            route = route.pop(0)
        if callable(route):
            route = route(request)
        return route

    def calls(self, key: str) -> list[httpx.Request]:
        method, path = key.split(" ", 1)
        return [r for r in self.requests if r.method == method and r.url.path == P + path]

    def body(self, request: httpx.Request) -> dict:
        return json.loads(request.content)


def j(body: dict, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=body)


def make(rec: Recorder, **kw) -> LiteApiHotels:
    kw.setdefault("sandbox_only", True)
    kw.setdefault("backoff", 0)
    kw.setdefault("min_interval", 0)
    return LiteApiHotels(api_key=kw.pop("api_key", KEY), base_url=BASE, client=rec.client, **kw)


CHECKIN, CHECKOUT = "2026-12-20", "2026-12-24"


def search_routes() -> dict:
    return {
        "GET /data/hotels": j(load("liteapi_hotels_goa.json")),
        "POST /hotels/rates": j(load("liteapi_rates_goa.json")),
    }


def guests(n: int = 2) -> list[Traveller]:
    people = [
        Traveller("Demo", "User", "demo@example.com", is_placeholder=True),
        Traveller("Traveller", "Two", "two@example.com"),
        Traveller("Third", "Person", "three@example.com"),
        Traveller("Fourth", "Person", "four@example.com"),
    ]
    return people[:n]


def fixture_hotel(rooms: int = 1) -> HotelOption:
    """The cheapest Goa hotel, normalised from the recorded responses."""
    details = {h["id"]: h for h in load("liteapi_hotels_goa.json")["data"]}
    options = [
        normalise_hotel(details.get(row["hotelId"], {}), row, city="Goa", rooms=rooms)
        for row in load("liteapi_rates_goa.json")["data"]
    ]
    return min((o for o in options if o), key=lambda o: o.total_price)


def book_routes(**overrides) -> dict:
    routes = {
        "POST /rates/prebook": j(load("liteapi_prebook.json")),
        "POST /rates/book": j(load("liteapi_book_confirmed.json")),
    }
    routes.update(overrides)
    return routes


# --- pure helpers --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "adults,rooms", [(1, [1]), (2, [2]), (3, [2, 1]), (4, [2, 2]), (5, [2, 2, 1]), (9, [2, 2, 2, 2, 1])]
)
def test_split_rooms_puts_two_adults_in_a_room(adults, rooms):
    assert split_rooms(adults) == rooms


def test_google_maps_url_is_a_search_link_with_name_and_city():
    assert (
        google_maps_url("Seaside Residency Candolim", "Goa")
        == "https://www.google.com/maps/search/?api=1&query=Seaside+Residency+Candolim+Goa"
    )
    assert "%26" in google_maps_url("A & B", "Goa")  # escaped, so it cannot end the query early


def test_normalise_hotel_fills_every_field_from_hotel_data_and_the_cheapest_offer():
    hotel = fixture_hotel()

    assert hotel.hotel_id == "lp657bb9cc"
    assert hotel.name == "Baga Beachway, GuestHouse"
    assert hotel.total_price == 7164.83 and hotel.currency == "INR"
    assert hotel.offer_id and len(hotel.offer_id) > 100
    assert hotel.room_name == "Budget Double Room" and hotel.board == "Room Only"
    assert hotel.refundable is True and hotel.rooms == 1
    assert hotel.rating == 6.0
    assert hotel.address and hotel.city == "Goa"
    assert hotel.lat and hotel.lon
    assert hotel.image_url.startswith("https://")
    assert hotel.map_url == google_maps_url(hotel.name, "Goa")


def test_normalise_hotel_picks_the_cheapest_of_several_room_types():
    row = copy.deepcopy(load("liteapi_rates_goa.json")["data"][0])
    cheap = copy.deepcopy(row["roomTypes"][0])
    cheap["offerId"] = "cheap-offer"
    cheap["offerRetailRate"] = {"amount": 1000.5, "currency": "INR"}
    row["roomTypes"].append(cheap)
    hotel = normalise_hotel({"id": row["hotelId"], "name": "H"}, row, city="Goa", rooms=1)
    assert hotel.offer_id == "cheap-offer" and hotel.total_price == 1000.5


def test_normalise_hotel_drops_rows_it_cannot_use():
    row = load("liteapi_rates_goa.json")["data"][0]
    assert normalise_hotel({}, row, city="Goa", rooms=1) is None  # no name: not citeable
    assert normalise_hotel({"id": "x", "name": "H"}, {"hotelId": "x", "roomTypes": []}, city="Goa", rooms=1) is None


# --- search ---------------------------------------------------------------------------------


async def test_search_returns_up_to_limit_cheapest_first_with_hotel_data_filled_in():
    rec = Recorder(search_routes())
    resp = await make(rec).search("Goa", "IN", CHECKIN, CHECKOUT, 2, "INR", limit=8)

    assert resp.ok and resp.sandbox is True
    assert len(resp.data) == 8  # nine hotels have rates, capped at the limit
    prices = [h.total_price for h in resp.data]
    assert prices == sorted(prices)
    assert all(isinstance(h, HotelOption) for h in resp.data)
    assert all(h.currency == "INR" and h.offer_id and h.name for h in resp.data)
    assert all(h.map_url.startswith("https://www.google.com/maps/search/?api=1&query=") for h in resp.data)
    assert resp.data[0].name == "Baga Beachway, GuestHouse"
    assert any(h.stars for h in resp.data) and any(h.rating for h in resp.data)
    assert resp.source_url == resp.data[0].map_url


async def test_search_sends_the_documented_requests():
    rec = Recorder(search_routes())
    await make(rec).search("Goa", "IN", CHECKIN, CHECKOUT, 2, "INR")

    listing = rec.calls("GET /data/hotels")[0]
    assert dict(listing.url.params)["countryCode"] == "IN" and dict(listing.url.params)["cityName"] == "Goa"
    assert listing.headers["X-API-Key"] == KEY

    rates = rec.calls("POST /hotels/rates")[0]
    assert rates.headers["X-API-Key"] == KEY
    body = rec.body(rates)
    assert body["occupancies"] == [{"adults": 2}]
    assert body["currency"] == "INR" and body["guestNationality"] == "IN"
    assert body["checkin"] == CHECKIN and body["checkout"] == CHECKOUT
    assert body["maxRatesPerHotel"] == 1  # without it a 50-hotel search is ~9 MB
    assert 0 < len(body["hotelIds"]) <= 50


async def test_search_limit_is_respected():
    rec = Recorder(search_routes())
    resp = await make(rec).search("Goa", "IN", CHECKIN, CHECKOUT, 2, "INR", limit=3)
    assert len(resp.data) == 3
    assert [h.total_price for h in resp.data] == sorted(h.total_price for h in resp.data)


async def test_three_adults_search_two_rooms_and_the_options_say_so():
    rec = Recorder(search_routes())
    resp = await make(rec).search("Goa", "IN", CHECKIN, CHECKOUT, 3, "INR")
    assert rec.body(rec.calls("POST /hotels/rates")[0])["occupancies"] == [{"adults": 2}, {"adults": 1}]
    assert all(h.rooms == 2 for h in resp.data)


def hotel_page(n: int, prefix: str, total: int) -> dict:
    return {
        "data": [{"id": f"{prefix}{i}", "name": f"Hotel {prefix}{i}", "city": "Goa"} for i in range(n)],
        "hotelIds": "",
        "total": total,
    }


async def test_hotel_ids_are_sent_to_rates_in_batches_of_fifty():
    no_availability = j(load("liteapi_error_no_availability.json"))
    rec = Recorder(
        {
            "GET /data/hotels": j(hotel_page(120, "h", 120)),
            "POST /hotels/rates": lambda request: no_availability,
        }
    )
    resp = await make(rec).search("Goa", "IN", CHECKIN, CHECKOUT, 2, "INR")

    sizes = sorted(len(rec.body(r)["hotelIds"]) for r in rec.calls("POST /hotels/rates"))
    assert sizes == [20, 50, 50]
    assert not resp.ok and "No hotel in Goa has availability" in resp.warnings[0]
    assert "120 hotels checked" in resp.warnings[0]


async def test_search_goes_to_the_next_page_when_the_first_has_too_little_availability():
    """Sandbox availability is patchy (Goa: 9 of 273), so one page is not enough."""
    template = load("liteapi_rates_goa.json")["data"][0]

    def rates(request):
        ids = rec.body(request)["hotelIds"]
        rows = []
        for hotel_id in ids:
            if hotel_id.startswith("p2_"):
                row = copy.deepcopy(template)
                row["hotelId"] = hotel_id
                rows.append(row)
        if not rows:
            return j(load("liteapi_error_no_availability.json"))
        return j({"data": rows, "sandbox": True})

    def hotels(request):
        offset = int(request.url.params["offset"])
        return j(hotel_page(200, "p1_", 273) if offset == 0 else hotel_page(73, "p2_", 273))

    rec = Recorder({"GET /data/hotels": hotels, "POST /hotels/rates": rates})
    resp = await make(rec).search("Goa", "IN", CHECKIN, CHECKOUT, 2, "INR")

    assert [r.url.params["offset"] for r in rec.calls("GET /data/hotels")] == ["0", "200"]
    assert resp.ok and len(resp.data) == 8
    assert all(h.hotel_id.startswith("p2_") for h in resp.data)


async def test_a_second_spelling_is_tried_when_the_city_has_no_hotels():
    def hotels(request):
        city = request.url.params["cityName"]
        listing = {**load("liteapi_hotels_goa.json"), "total": 11}  # the whole city fits one page
        return j(listing if city == "Goa" else {"data": [], "hotelIds": "", "total": 0})

    rec = Recorder({"GET /data/hotels": hotels, "POST /hotels/rates": j(load("liteapi_rates_goa.json"))})
    resp = await make(rec).search("Panaji", "IN", CHECKIN, CHECKOUT, 2, "INR")
    assert resp.ok
    assert [r.url.params["cityName"] for r in rec.calls("GET /data/hotels")] == ["Panaji", "Goa"]


async def test_a_sparse_first_spelling_is_topped_up_from_the_other_spelling():
    """'Delhi' lists 16 hotels (1 with a rate); 'New Delhi' lists thousands."""
    template = load("liteapi_rates_goa.json")["data"][0]

    def hotels(request):
        if request.url.params["cityName"] == "Delhi":
            return j(hotel_page(3, "d_", 3))
        return j(hotel_page(40, "nd_", 40))

    def rates(request):
        ids = rec.body(request)["hotelIds"]
        wanted = ids[:1] if ids[0].startswith("d_") else ids  # Delhi: one rated hotel only
        rows = []
        for n, hotel_id in enumerate(wanted):
            row = copy.deepcopy(template)
            row["hotelId"] = hotel_id
            row["roomTypes"][0]["offerRetailRate"]["amount"] = 1000.0 + n
            rows.append(row)
        return j({"data": rows, "sandbox": True})

    rec = Recorder({"GET /data/hotels": hotels, "POST /hotels/rates": rates})
    resp = await make(rec).search("Delhi", "IN", CHECKIN, CHECKOUT, 2, "INR")

    assert [r.url.params["cityName"] for r in rec.calls("GET /data/hotels")] == ["Delhi", "New Delhi"]
    assert resp.ok and len(resp.data) == 8
    assert any(h.hotel_id.startswith("d_") for h in resp.data)  # merged, not replaced


async def test_a_city_liteapi_does_not_list_is_a_warning():
    rec = Recorder({"GET /data/hotels": j({"data": [], "hotelIds": "", "total": 0})})
    resp = await make(rec).search("Atlantisville", "IN", CHECKIN, CHECKOUT, 2, "INR")
    assert not resp.ok and "lists no hotels" in resp.warnings[0]


async def test_availability_error_2001_arrives_as_http_200_and_is_not_a_crash():
    rec = Recorder(
        {
            "GET /data/hotels": j(load("liteapi_hotels_goa.json")),
            "POST /hotels/rates": j(load("liteapi_error_no_availability.json")),
        }
    )
    resp = await make(rec).search("Goa", "IN", "2020-01-01", "2020-01-03", 2, "INR")
    assert not resp.ok and "availability" in resp.warnings[0]


async def test_an_unauthorised_key_is_reported_without_the_key():
    rec = Recorder({"GET /data/hotels": j(load("liteapi_error_401.json"), 401)})
    resp = await make(rec).search("Goa", "IN", CHECKIN, CHECKOUT, 2, "INR")
    assert not resp.ok
    assert "unauthorized" in " ".join(resp.warnings)
    assert KEY not in json.dumps(resp.warnings)


async def test_a_rate_search_failure_is_a_warning_not_an_exception():
    rec = Recorder(
        {
            "GET /data/hotels": j(load("liteapi_hotels_goa.json")),
            "POST /hotels/rates": j({"error": {"code": 5000, "description": "supplier exploded"}}, 500),
        }
    )
    resp = await make(rec).search("Goa", "IN", CHECKIN, CHECKOUT, 2, "INR")
    assert not resp.ok and "supplier exploded" in " ".join(resp.warnings)


async def test_timeouts_are_warnings():
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    rec = Recorder({"GET /data/hotels": slow})
    resp = await make(rec).search("Goa", "IN", CHECKIN, CHECKOUT, 2, "INR")
    assert not resp.ok and "timed out" in " ".join(resp.warnings)


async def test_a_price_in_another_currency_is_flagged():
    rates = copy.deepcopy(load("liteapi_rates_goa.json"))
    for row in rates["data"]:
        for room in row["roomTypes"]:
            room["offerRetailRate"]["currency"] = "USD"
    rec = Recorder({"GET /data/hotels": j(load("liteapi_hotels_goa.json")), "POST /hotels/rates": j(rates)})
    resp = await make(rec).search("Goa", "IN", CHECKIN, CHECKOUT, 2, "INR")
    assert resp.ok and any("USD" in w and "INR" in w for w in resp.warnings)


@pytest.mark.parametrize(
    "args",
    [
        ("", "IN", CHECKIN, CHECKOUT, 2, "INR"),
        ("Goa", "India", CHECKIN, CHECKOUT, 2, "INR"),
        ("Goa", "IN", "soon", CHECKOUT, 2, "INR"),
        ("Goa", "IN", CHECKOUT, CHECKIN, 2, "INR"),
        ("Goa", "IN", CHECKIN, CHECKIN, 2, "INR"),
        ("Goa", "IN", CHECKIN, CHECKOUT, 0, "INR"),
        ("Goa", "IN", CHECKIN, CHECKOUT, 10, "INR"),
    ],
)
async def test_search_rejects_bad_input_without_a_request(args):
    rec = Recorder({})
    resp = await make(rec).search(*args)
    assert not resp.ok and resp.warnings and not rec.requests


async def test_missing_key_means_unavailable_and_nothing_is_sent():
    rec = Recorder({})
    provider = make(rec, api_key="")
    assert provider.available() is False
    assert not (await provider.search("Goa", "IN", CHECKIN, CHECKOUT, 2, "INR")).ok
    assert not (await provider.book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)).ok
    assert not rec.requests


# --- book: the happy path ---------------------------------------------------------------------


async def test_book_prebooks_then_books_with_the_sandbox_test_card():
    rec = Recorder(book_routes())
    hotel = fixture_hotel()
    resp = await make(rec).book(hotel, guests(2), CHECKIN, CHECKOUT)

    assert resp.ok and resp.sandbox is True
    assert resp.data == {
        "booking_id": "oOoJzQnKt",
        "confirmation_code": "test",
        "status": "CONFIRMED",
        "hotel_name": "Baga Beachway, GuestHouse",
        "checkin": CHECKIN,
        "checkout": CHECKOUT,
        "total_amount": 7164.83,
        "currency": "INR",
    }
    assert resp.source_url == hotel.map_url
    assert [r.url.path for r in rec.requests] == [P + "/rates/prebook", P + "/rates/book"]

    prebook = rec.body(rec.requests[0])
    assert prebook == {"offerId": hotel.offer_id, "usePaymentSdk": False}

    book = rec.body(rec.requests[1])
    prebook_id = load("liteapi_prebook.json")["data"]["prebookId"]
    assert book["prebookId"] == prebook_id
    assert book["payment"] == {"method": "ACC_CREDIT_CARD"}  # sandbox keys carry a hidden test card
    assert book["holder"] == {"firstName": "Demo", "lastName": "User", "email": "demo@example.com"}
    # One entry per room, not per person: two guests in one room are rejected (error 4002).
    assert book["guests"] == [
        {"occupancyNumber": 1, "firstName": "Demo", "lastName": "User", "email": "demo@example.com"}
    ]
    assert book["clientReference"] == f"trippilot-{prebook_id}"  # same prebook -> booked once
    assert all(r.headers["X-API-Key"] == KEY for r in rec.requests)


async def test_two_rooms_book_the_lead_guest_of_each_room():
    rec = Recorder(book_routes())
    await make(rec).book(fixture_hotel(rooms=2), guests(3), CHECKIN, CHECKOUT)
    sent = rec.body(rec.calls("POST /rates/book")[0])["guests"]
    assert [(g["occupancyNumber"], g["firstName"]) for g in sent] == [(1, "Demo"), (2, "Third")]


# --- book: the sandbox guard ------------------------------------------------------------------


@pytest.mark.parametrize("key", ["live_abcdef", "prod_123", "SAND_upper", "sk_live_x"])
async def test_a_live_looking_key_is_refused_while_sandbox_only_is_on(key):
    rec = Recorder({})
    resp = await make(rec, api_key=key, sandbox_only=True).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)

    assert resp.ok is False
    assert "Sandbox guard" in resp.warnings[0] and "Nothing was booked" in resp.warnings[0]
    assert not rec.requests
    assert key not in json.dumps(resp.warnings)


@pytest.mark.parametrize("key", ["sand_abc", "sandbox_abc"])
async def test_both_sandbox_key_prefixes_pass_the_guard(key):
    rec = Recorder(book_routes())
    resp = await make(rec, api_key=key).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert resp.ok


async def test_a_booking_the_vendor_says_is_not_sandbox_is_never_reported_as_one():
    live = load("liteapi_book_confirmed.json")
    live["sandbox"] = False
    rec = Recorder(book_routes(**{"POST /rates/book": j(live)}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)

    assert resp.ok is False and resp.sandbox is False
    assert resp.data["booking_id"] == "oOoJzQnKt"  # exists, so the caller can record it
    assert "outside the sandbox" in resp.warnings[0]


# --- book: failures ---------------------------------------------------------------------------


async def test_a_rejected_booking_surfaces_the_vendor_message():
    rec = Recorder(book_routes(**{"POST /rates/book": j(load("liteapi_error_invalid_occupancy.json"), 400)}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert not resp.ok and "invalid occupancy number" in resp.warnings[0]


async def test_a_timeout_on_the_booking_is_never_retried_and_says_the_outcome_is_unknown():
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    rec = Recorder(book_routes(**{"POST /rates/book": slow}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)

    assert not resp.ok and "outcome is unknown" in resp.warnings[0]
    assert len(rec.calls("POST /rates/book")) == 1


async def test_a_5xx_on_the_booking_is_never_retried():
    rec = Recorder(book_routes(**{"POST /rates/book": httpx.Response(502)}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert not resp.ok and len(rec.calls("POST /rates/book")) == 1


async def test_a_status_other_than_confirmed_is_not_a_success():
    pending = load("liteapi_book_confirmed.json")
    pending["data"]["status"] = "PENDING"
    rec = Recorder(book_routes(**{"POST /rates/book": j(pending)}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert not resp.ok and "PENDING" in resp.warnings[0]
    assert resp.data["booking_id"]  # it exists, so it is reported


async def test_an_unexpected_booking_body_is_flagged_for_a_manual_check():
    rec = Recorder(book_routes(**{"POST /rates/book": j({"data": {}})}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert not resp.ok and "check LiteAPI" in resp.warnings[0]


async def test_a_prebook_failure_stops_before_any_booking():
    bad = j({"error": {"code": 4002, "description": "invalid offerId", "message": "required request field is missing or wrong input"}}, 400)
    rec = Recorder(book_routes(**{"POST /rates/prebook": bad}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert not resp.ok and "invalid offerId" in resp.warnings[0]
    assert not rec.calls("POST /rates/book")


async def test_a_price_rise_beyond_tolerance_at_prebook_is_not_booked():
    pre = load("liteapi_prebook.json")
    pre["data"]["price"] = round(7164.83 * 1.20, 2)
    rec = Recorder(book_routes(**{"POST /rates/prebook": j(pre)}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert not resp.ok and "price rose" in resp.warnings[0]
    assert not rec.calls("POST /rates/book")


async def test_a_small_price_rise_at_prebook_is_accepted():
    pre = load("liteapi_prebook.json")
    pre["data"]["price"] = round(7164.83 * 1.03, 2)
    rec = Recorder(book_routes(**{"POST /rates/prebook": j(pre)}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert resp.ok and rec.calls("POST /rates/book")


async def test_a_currency_change_at_prebook_is_not_booked():
    pre = load("liteapi_prebook.json")
    pre["data"]["currency"] = "USD"
    rec = Recorder(book_routes(**{"POST /rates/prebook": j(pre)}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert not resp.ok and "USD" in resp.warnings[0]
    assert not rec.calls("POST /rates/book")


async def test_changed_board_or_cancellation_terms_are_flagged_but_do_not_block():
    pre = load("liteapi_prebook.json")
    pre["data"]["boardChanged"] = True
    pre["data"]["cancellationChanged"] = True
    rec = Recorder(book_routes(**{"POST /rates/prebook": j(pre)}))
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert resp.ok
    assert any("meal plan" in w for w in resp.warnings) and any("cancellation" in w for w in resp.warnings)


no_availability_at_prebook = {
    "error": {"code": 2001, "message": "no availability found"}
}


async def test_an_expired_rate_is_refreshed_once_and_the_current_rate_is_booked():
    rec = Recorder(
        {
            "POST /rates/prebook": [j(no_availability_at_prebook, 409), j(load("liteapi_prebook.json"))],
            "POST /hotels/rates": j(load("liteapi_rates_goa.json")),
            "POST /rates/book": j(load("liteapi_book_confirmed.json")),
        }
    )
    resp = await make(rec).book(fixture_hotel(), guests(2), CHECKIN, CHECKOUT)

    assert resp.ok
    assert [r.url.path for r in rec.requests] == [
        P + "/rates/prebook",
        P + "/hotels/rates",
        P + "/rates/prebook",
        P + "/rates/book",
    ]
    refresh = rec.body(rec.requests[1])
    assert refresh["hotelIds"] == ["lp657bb9cc"] and refresh["occupancies"] == [{"adults": 2}]
    assert any("expired" in w for w in resp.warnings)


async def test_an_expired_rate_that_cannot_be_refreshed_is_not_booked():
    rec = Recorder(
        {
            "POST /rates/prebook": [j(no_availability_at_prebook, 409)],
            "POST /hotels/rates": j(load("liteapi_error_no_availability.json")),
        }
    )
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert not resp.ok and "could not be refreshed" in resp.warnings[0]
    assert not rec.calls("POST /rates/book")


async def test_an_expired_rate_that_got_much_dearer_is_not_booked():
    dearer = copy.deepcopy(load("liteapi_rates_goa.json"))
    for row in dearer["data"]:
        for room in row["roomTypes"]:
            room["offerRetailRate"]["amount"] = 99999.0
    rec = Recorder(
        {"POST /rates/prebook": [j(no_availability_at_prebook, 409)], "POST /hotels/rates": j(dearer)}
    )
    resp = await make(rec).book(fixture_hotel(), guests(1), CHECKIN, CHECKOUT)
    assert not resp.ok and "above" in resp.warnings[0]
    assert len(rec.calls("POST /rates/prebook")) == 1 and not rec.calls("POST /rates/book")


async def test_booking_needs_a_guest_and_an_offer():
    rec = Recorder({})
    assert not (await make(rec).book(fixture_hotel(), [], CHECKIN, CHECKOUT)).ok
    no_offer = HotelOption("h", "H", "Goa", "", 100.0, "INR", offer_id="")
    assert not (await make(rec).book(no_offer, guests(1), CHECKIN, CHECKOUT)).ok
    assert not rec.requests
