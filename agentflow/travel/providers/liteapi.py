"""LiteAPI (Nuitee): hotel search and booking. Sandbox keys start with `sand_`.

    GET  /data/hotels?countryCode=IN&cityName=Goa     hotel ids + static details
    POST /hotels/rates                                prices for those ids
    POST /rates/prebook   {offerId}                   lock the rate, get a prebookId
    POST /rates/book      {prebookId, holder, payment, guests}

Facts established against the live sandbox (details in docs/PROVIDERS.md):

* Sandbox payment is `{"method": "ACC_CREDIT_CARD"}`: every sandbox key carries a
  hidden test card, so no card data is ever sent. Booking returns
  status CONFIRMED and `hotelConfirmationCode: "test"`; responses carry
  `"sandbox": true`.
* INR works as the search currency.
* "No availability" is HTTP 200 with `{"error": {"code": 2001, ...}}`, not a 4xx.
* Without `maxRatesPerHotel=1` a 50-hotel search returns ~9 MB (every room x board
  combination); with it, ~150 KB and three times faster, and the single rate
  returned is the cheapest.
* `guests` takes one entry per room (its lead guest); two entries sharing an
  occupancyNumber is rejected with error 4002.
* The sandbox only has availability for a subset of hotels per city, so search
  samples ids in batches until enough hotels have a rate.
"""

from __future__ import annotations

import asyncio
import time
from datetime import date
from typing import Any
from urllib.parse import quote_plus

import httpx

from agentflow.config import get_settings
from agentflow.logging import get_logger
from agentflow.travel.guards import is_sandbox_liteapi_key
from agentflow.travel.models import HotelOption, ProviderResponse, Traveller
from agentflow.travel.providers._http import (
    DEFAULT_BACKOFF_S,
    HttpResult,
    OwnedClient,
    Spacer,
    error_message,
    send,
)

HOTEL_PAGE_SIZE = 200
RATE_BATCH_SIZE = 50
#: Stop launching new rate batches once a search has run this long.
SEARCH_BUDGET_S = 45.0
MAX_HOTEL_PAGES = 2
MAX_PRICE_DRIFT = 0.05
MIN_INTERVAL_S = 0.22  # the sandbox allows 5 requests per second
RATES_TIMEOUT_S = 40.0  # request-side `timeout` below is 12 s of vendor time
BOOK_TIMEOUT_S = 90.0

log = get_logger("agentflow.travel.liteapi")

# LiteAPI indexes both spellings for some cities; try the other on an empty list.
_CITY_ALIASES = {
    "bengaluru": "Bangalore",
    "bangalore": "Bengaluru",
    "new delhi": "Delhi",
    "delhi": "New Delhi",
    "bombay": "Mumbai",
    "calcutta": "Kolkata",
    "madras": "Chennai",
    "panaji": "Goa",
    "panjim": "Goa",
}


def split_rooms(adults: int) -> list[int]:
    """Adults per room, two to a room: 3 adults -> [2, 1]."""
    return [2] * (adults // 2) + ([1] if adults % 2 else [])


def google_maps_url(name: str, city: str) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(f'{name} {city}'.strip())}"


def _amount(value: Any) -> float | None:
    if isinstance(value, dict):
        value = value.get("amount")
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _vendor_error(data: Any) -> tuple[str, str] | None:
    """(code, message) when the body is an error envelope. LiteAPI sends some of
    them with HTTP 200."""
    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        err = data["error"]
        return str(err.get("code") or ""), str(err.get("description") or err.get("message") or "")
    return None


def _is_no_availability(result: HttpResult) -> bool:
    """Error 2001: the offer is gone (HTTP 200, 400 or 409 depending on the endpoint)."""
    vendor = _vendor_error(result.data)
    return bool(vendor and vendor[0] == "2001")


def normalise_hotel(
    details: dict[str, Any],
    rate: dict[str, Any],
    *,
    city: str,
    rooms: int,
) -> HotelOption | None:
    """Cheapest offer of one hotel + its static details -> HotelOption."""
    room_types = [r for r in rate.get("roomTypes") or [] if isinstance(r, dict) and r.get("offerId")]
    priced = [(r, _amount(r.get("offerRetailRate"))) for r in room_types]
    priced = [(r, p) for r, p in priced if p is not None and p > 0]
    name = str(details.get("name") or "").strip()
    if not priced or not name:
        return None
    room, price = min(priced, key=lambda rp: rp[1])
    first_rate = (room.get("rates") or [{}])[0]
    retail = room.get("offerRetailRate") or {}
    tag = ((first_rate.get("cancellationPolicies") or {}).get("refundableTag") or "").upper()

    address = str(details.get("address") or "").strip()
    zip_code = str(details.get("zip") or "").strip()
    stars = details.get("stars")
    rating = details.get("rating")
    hotel_city = str(details.get("city") or city)
    return HotelOption(
        hotel_id=str(rate.get("hotelId") or details.get("id")),
        name=name,
        city=hotel_city,
        address=", ".join(p for p in (address, zip_code) if p),
        total_price=round(price, 2),
        currency=str(retail.get("currency") or ""),
        offer_id=str(room["offerId"]),
        stars=float(stars) if isinstance(stars, (int, float)) and stars else None,
        rating=float(rating) if isinstance(rating, (int, float)) and rating else None,
        room_name=str(first_rate.get("name") or ""),
        board=str(first_rate.get("boardName") or ""),
        refundable=True if tag == "RFN" else False if tag == "NRFN" else None,
        rooms=rooms,
        lat=details.get("latitude"),
        lon=details.get("longitude"),
        image_url=str(details.get("main_photo") or details.get("thumbnail") or ""),
        map_url=google_maps_url(name, hotel_city),
    )


class LiteApiHotels:
    name = "liteapi"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        client: httpx.AsyncClient | None = None,
        *,
        sandbox_only: bool | None = None,
        guest_nationality: str = "IN",
        backoff: float = DEFAULT_BACKOFF_S,
        min_interval: float = MIN_INTERVAL_S,
        search_budget: float = SEARCH_BUDGET_S,
    ) -> None:
        settings = get_settings()
        self._key = api_key if api_key is not None else settings.liteapi_api_key
        self._base = (base_url or settings.liteapi_base_url).rstrip("/")
        self._sandbox_only = (
            sandbox_only if sandbox_only is not None else settings.travel_sandbox_only
        )
        self._nationality = guest_nationality
        self._http = OwnedClient(client)
        self._backoff = backoff
        self._spacer = Spacer(min_interval)
        self._budget = search_budget

    def available(self) -> bool:
        return bool(self._key)

    async def aclose(self) -> None:
        await self._http.aclose()

    # -- plumbing -------------------------------------------------------------

    async def _call(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: Any = None,
        timeout: float,
        idempotent: bool = True,
    ) -> HttpResult:
        await self._spacer.wait()
        return await send(
            self._http.get(),
            method,
            f"{self._base}{path}",
            provider=self.name,
            secrets=(self._key,),
            params=params,
            json_body=body,
            headers={
                "X-API-Key": self._key,
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=timeout,
            backoff=self._backoff,
            idempotent=idempotent,
        )

    def _failure(self, what: str, result: HttpResult) -> str:
        vendor = _vendor_error(result.data)
        if result.ok and vendor:
            return f"{what}: {vendor[1] or 'error'} (code {vendor[0]})"
        return f"{what}: {error_message(result, self._key)}"

    # -- search ---------------------------------------------------------------

    async def _hotel_page(
        self, country_code: str, city: str, offset: int
    ) -> tuple[list[dict[str, Any]], int, str | None]:
        result = await self._call(
            "GET",
            "/data/hotels",
            params={
                "countryCode": country_code,
                "cityName": city,
                "limit": HOTEL_PAGE_SIZE,
                "offset": offset,
            },
            timeout=20.0,
        )
        if not result.ok or not isinstance(result.data, dict):
            return [], 0, self._failure("Hotel list failed", result)
        rows = [h for h in result.data.get("data") or [] if isinstance(h, dict) and h.get("id")]
        total = result.data.get("total")
        return rows, int(total) if isinstance(total, int) else len(rows), None

    async def _rates_batch(
        self,
        ids: list[str],
        occupancies: list[dict[str, int]],
        currency: str,
        checkin: str,
        checkout: str,
    ) -> tuple[list[dict[str, Any]], str | None, bool | None]:
        """(hotel rate rows, failure message, sandbox flag). No availability is
        an empty list, not a failure."""
        result = await self._call(
            "POST",
            "/hotels/rates",
            body={
                "hotelIds": ids,
                "occupancies": occupancies,
                "currency": currency,
                "guestNationality": self._nationality,
                "checkin": checkin,
                "checkout": checkout,
                "timeout": 12,
                "maxRatesPerHotel": 1,
            },
            timeout=RATES_TIMEOUT_S,
        )
        if not result.ok:
            return [], self._failure("Rate search failed", result), None
        vendor = _vendor_error(result.data)
        if vendor:
            if vendor[0] == "2001":  # "no availability found"
                return [], None, None
            return [], self._failure("Rate search failed", result), None
        data = result.data if isinstance(result.data, dict) else {}
        rows = [r for r in data.get("data") or [] if isinstance(r, dict)]
        sandbox = data.get("sandbox") if isinstance(data.get("sandbox"), bool) else None
        return rows, None, sandbox

    async def search(
        self,
        city: str,
        country_code: str,
        checkin: str,
        checkout: str,
        adults: int,
        currency: str,
        limit: int = 8,
    ) -> ProviderResponse:
        if not self.available():
            return ProviderResponse(
                ok=False, warnings=["LiteAPI is not configured (LITEAPI_API_KEY is empty)."]
            )
        city, country_code = (city or "").strip(), (country_code or "").strip().upper()
        currency = (currency or "INR").strip().upper()
        if not city or len(country_code) != 2:
            return ProviderResponse(
                ok=False, warnings=["Hotel search needs a city and a 2-letter country code."]
            )
        try:
            d_in, d_out = date.fromisoformat(checkin), date.fromisoformat(checkout)
        except (TypeError, ValueError):
            return ProviderResponse(
                ok=False, warnings=[f"Hotel search needs YYYY-MM-DD dates, got '{checkin}' / '{checkout}'."]
            )
        if d_out <= d_in:
            return ProviderResponse(ok=False, warnings=["Check-out must be after check-in."])
        if not isinstance(adults, int) or not 1 <= adults <= 9:
            return ProviderResponse(ok=False, warnings=["Hotel search handles 1 to 9 guests."])

        counts = split_rooms(adults)
        occupancies = [{"adults": n} for n in counts]
        target = max(limit * 2, 12)  # enough variety that "cheapest 8" means something
        deadline = time.monotonic() + self._budget

        details: dict[str, dict[str, Any]] = {}
        offers: dict[str, HotelOption] = {}
        warnings: list[str] = []
        sandbox: bool | None = None
        considered = 0

        queries = [city] + ([_CITY_ALIASES[city.lower()]] if city.lower() in _CITY_ALIASES else [])
        for query_city in queries:
            offset, total = 0, 0
            for _page in range(MAX_HOTEL_PAGES):
                rows, total, failure = await self._hotel_page(country_code, query_city, offset)
                if failure:
                    warnings.append(failure)
                    break
                if not rows:
                    break
                for row in rows:
                    details[str(row["id"])] = row
                ids = [str(r["id"]) for r in rows]
                considered += len(ids)
                batches = [ids[i : i + RATE_BATCH_SIZE] for i in range(0, len(ids), RATE_BATCH_SIZE)]
                for i in range(0, len(batches), 2):
                    if time.monotonic() > deadline or len(offers) >= target:
                        break
                    results = await asyncio.gather(
                        *(
                            self._rates_batch(b, occupancies, currency, checkin, checkout)
                            for b in batches[i : i + 2]
                        )
                    )
                    for rate_rows, failure, sb in results:
                        if failure:
                            warnings.append(failure)
                        sandbox = sb if sb is not None else sandbox
                        for rate in rate_rows:
                            option = normalise_hotel(
                                details.get(str(rate.get("hotelId")), {}),
                                rate,
                                city=query_city,
                                rooms=len(counts),
                            )
                            if option:
                                offers[option.hotel_id] = option
                offset += HOTEL_PAGE_SIZE
                if len(offers) >= target or offset >= total or time.monotonic() > deadline:
                    break
            if len(offers) >= limit:
                break  # enough; otherwise the other spelling may add more

        if not offers:
            if not details:
                warnings.append(f"LiteAPI lists no hotels for {city}, {country_code}.")
            else:
                warnings.append(
                    f"No hotel in {city} has availability for {checkin} to {checkout} "
                    f"({considered} hotels checked)."
                )
            return ProviderResponse(ok=False, warnings=_dedupe(warnings), sandbox=sandbox)

        ranked = sorted(offers.values(), key=lambda h: h.total_price)[: max(limit, 1)]
        mismatched = {h.currency for h in ranked if h.currency and h.currency != currency}
        if mismatched:
            warnings.append(
                f"Prices came back in {', '.join(sorted(mismatched))}, not the requested {currency}."
            )
        return ProviderResponse(
            ok=True,
            data=ranked,
            warnings=_dedupe(warnings),
            source_url=ranked[0].map_url,
            raw={"hotels_considered": considered, "hotels_with_rates": len(offers)},
            sandbox=sandbox,
        )

    # -- booking --------------------------------------------------------------

    def _guard(self) -> ProviderResponse | None:
        if self._sandbox_only and not is_sandbox_liteapi_key(self._key):
            return ProviderResponse(
                ok=False,
                warnings=[
                    "Sandbox guard: refusing to book. TRAVEL_SANDBOX_ONLY is on and the "
                    "LiteAPI key is not a sandbox key (sand_...). Nothing was booked."
                ],
            )
        return None

    async def _prebook(self, offer_id: str) -> HttpResult:
        return await self._call(
            "POST",
            "/rates/prebook",
            body={"offerId": offer_id, "usePaymentSdk": False},
            timeout=BOOK_TIMEOUT_S,
        )

    async def _refreshed_offer(
        self, hotel: HotelOption, adults: int, checkin: str, checkout: str
    ) -> HotelOption | str:
        """The same hotel's cheapest current offer, or a reason string."""
        counts = split_rooms(adults)
        rows, failure, _sb = await self._rates_batch(
            [hotel.hotel_id],
            [{"adults": n} for n in counts],
            hotel.currency or "INR",
            checkin,
            checkout,
        )
        if failure:
            return failure
        for row in rows:
            if str(row.get("hotelId")) != hotel.hotel_id:
                continue  # only this hotel's rate: never swap in a different property
            option = normalise_hotel(
                {"id": hotel.hotel_id, "name": hotel.name, "city": hotel.city,
                 "address": hotel.address, "stars": hotel.stars, "rating": hotel.rating,
                 "latitude": hotel.lat, "longitude": hotel.lon, "main_photo": hotel.image_url},
                row,
                city=hotel.city,
                rooms=len(counts),
            )
            if option:
                return option
        return "the room is no longer available for these dates"

    async def book(
        self,
        hotel: HotelOption,
        guests: list[Traveller],
        checkin: str,
        checkout: str,
    ) -> ProviderResponse:
        if not self.available():
            return ProviderResponse(
                ok=False, warnings=["LiteAPI is not configured (LITEAPI_API_KEY is empty)."]
            )
        refusal = self._guard()
        if refusal:
            return refusal
        if not guests:
            return ProviderResponse(ok=False, warnings=["Booking a hotel needs at least one guest."])
        if not hotel.offer_id:
            return ProviderResponse(ok=False, warnings=["The hotel option has no offer id; search again."])

        warnings: list[str] = []
        offer = hotel
        prebook = await self._prebook(offer.offer_id)
        if _is_no_availability(prebook):
            # The rate expired between search and booking: look once for a twin.
            fresh = await self._refreshed_offer(hotel, len(guests), checkin, checkout)
            if isinstance(fresh, str):
                return ProviderResponse(
                    ok=False, warnings=[f"The hotel rate expired and could not be refreshed: {fresh}"]
                )
            if fresh.total_price > hotel.total_price * (1 + MAX_PRICE_DRIFT):
                return ProviderResponse(
                    ok=False,
                    warnings=[
                        f"The hotel rate expired and the new price {fresh.total_price:.2f} "
                        f"{fresh.currency} is above the {hotel.total_price:.2f} {hotel.currency} quoted."
                    ],
                )
            warnings.append("The original hotel rate expired; booked the current rate for the same hotel.")
            offer = fresh
            prebook = await self._prebook(offer.offer_id)

        if not prebook.ok or _vendor_error(prebook.data):
            return ProviderResponse(ok=False, warnings=warnings + [self._failure("Hotel prebook failed", prebook)])

        pre = (prebook.data or {}).get("data") if isinstance(prebook.data, dict) else None
        if not isinstance(pre, dict) or not pre.get("prebookId"):
            return ProviderResponse(ok=False, warnings=warnings + ["Hotel prebook returned an unexpected response."])

        price, pre_currency = _amount(pre.get("price")), str(pre.get("currency") or "")
        if price is not None:
            if offer.currency and pre_currency and pre_currency != offer.currency:
                return ProviderResponse(
                    ok=False,
                    warnings=warnings + [f"Prebook price is in {pre_currency}, not {offer.currency}; not booking."],
                )
            if price > hotel.total_price * (1 + MAX_PRICE_DRIFT):
                return ProviderResponse(
                    ok=False,
                    warnings=warnings
                    + [
                        f"The hotel price rose from {hotel.total_price:.2f} to {price:.2f} "
                        f"{pre_currency}; not booking."
                    ],
                )
        if pre.get("boardChanged"):
            warnings.append("The meal plan changed at prebook; check the booking.")
        if pre.get("cancellationChanged"):
            warnings.append("The cancellation policy changed at prebook; check the booking.")

        return await self._book_prebooked(
            hotel, offer, guests, str(pre["prebookId"]), checkin, checkout, warnings
        )

    async def _book_prebooked(
        self,
        hotel: HotelOption,
        offer: HotelOption,
        guests: list[Traveller],
        prebook_id: str,
        checkin: str,
        checkout: str,
        warnings: list[str],
    ) -> ProviderResponse:
        rooms = max(offer.rooms, 1)
        lead = guests[0]
        # One entry per room: its lead guest (two entries for one room are
        # rejected with error 4002).
        room_guests = [
            guests[min(i * 2, len(guests) - 1)] for i in range(rooms)
        ]
        body = {
            "holder": {"firstName": lead.given_name, "lastName": lead.family_name, "email": lead.email},
            # Sandbox keys carry a hidden test card, so no card data is sent.
            "payment": {"method": "ACC_CREDIT_CARD"},
            "prebookId": prebook_id,
            "guests": [
                {
                    "occupancyNumber": i + 1,
                    "firstName": g.given_name,
                    "lastName": g.family_name,
                    "email": g.email,
                }
                for i, g in enumerate(room_guests)
            ],
            # Same prebook, same reference: LiteAPI books it once however often it is sent.
            "clientReference": f"trippilot-{prebook_id}",
        }
        result = await self._call(
            "POST", "/rates/book", body=body, timeout=BOOK_TIMEOUT_S, idempotent=False
        )
        vendor = _vendor_error(result.data)
        if not result.ok or vendor:
            message = self._failure("Hotel booking failed", result)
            if result.outcome_unknown:
                message += (
                    ". The outcome is unknown: the booking may exist, so check LiteAPI "
                    "before trying again."
                )
            return ProviderResponse(ok=False, warnings=warnings + [message])

        top = result.data if isinstance(result.data, dict) else {}
        data = top.get("data") if isinstance(top.get("data"), dict) else None
        if not data or not data.get("bookingId"):
            return ProviderResponse(
                ok=False,
                warnings=warnings + ["LiteAPI returned an unexpected booking response; check LiteAPI before retrying."],
            )

        sandbox = top.get("sandbox") if isinstance(top.get("sandbox"), bool) else is_sandbox_liteapi_key(self._key)
        status = str(data.get("status") or "")
        booking = {
            "booking_id": str(data["bookingId"]),
            "confirmation_code": str(data.get("hotelConfirmationCode") or ""),
            "status": status,
            "hotel_name": str((data.get("hotel") or {}).get("name") or hotel.name),
            "checkin": str(data.get("checkin") or checkin),
            "checkout": str(data.get("checkout") or checkout),
            "total_amount": _amount(data.get("price")) or offer.total_price,
            "currency": str(data.get("currency") or offer.currency),
        }
        raw = {"booking_id": booking["booking_id"], "status": status, "sandbox": sandbox}

        if not sandbox and self._sandbox_only:
            return ProviderResponse(
                ok=False,
                data=booking,
                warnings=warnings
                + [
                    "WARNING: LiteAPI created this booking outside the sandbox (real money). "
                    f"Booking {booking['booking_id']}. This contradicts TRAVEL_SANDBOX_ONLY; investigate immediately."
                ],
                source_url=hotel.map_url,
                raw=raw,
                sandbox=False,
            )
        if status.upper() not in ("CONFIRMED", "COMPLETED"):
            return ProviderResponse(
                ok=False,
                data=booking,
                warnings=warnings
                + [f"LiteAPI booking {booking['booking_id']} has status '{status}', not CONFIRMED."],
                source_url=hotel.map_url,
                raw=raw,
                sandbox=sandbox,
            )
        return ProviderResponse(
            ok=True,
            data=booking,
            warnings=warnings,
            source_url=hotel.map_url,
            raw=raw,
            sandbox=sandbox,
        )


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out
