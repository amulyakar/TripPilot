"""Duffel: flight offers and orders (sandbox with a `duffel_test_...` token).

    GET  /places/suggestions?query=...          resolve an airport
    POST /air/offer_requests?return_offers=true search (1 or 2 slices)
    POST /air/orders                            book (type "instant", balance payment)

Headers on every call: `Authorization: Bearer <token>`, `Duffel-Version: v2`,
`Content-Type: application/json`, `Accept: application/json`.

Observed against the sandbox (see docs/PROVIDERS.md): offers come back in EUR for
every route tried, mostly from real carriers with fake inventory, and a search
returns 40-180 offers, so only the cheapest few are normalised.

Booking is the one place this module can spend real money, so `create_order`
refuses unless the token is a test token while `travel_sandbox_only` is on, and
checks that the order Duffel returns has `live_mode == false`.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

import httpx

from agentflow.config import get_settings
from agentflow.logging import get_logger
from agentflow.travel.guards import is_sandbox_duffel_token
from agentflow.travel.models import ProviderResponse, Traveller
from agentflow.travel.providers._http import (
    DEFAULT_BACKOFF_S,
    HttpResult,
    OwnedClient,
    error_message,
    first_error_code,
    send,
)

DUFFEL_VERSION = "v2"
OFFER_REQUEST_TIMEOUT_S = 60.0
ORDER_TIMEOUT_S = 60.0
SUGGEST_TIMEOUT_S = 15.0
#: Cheapest-first. Generous on purpose: the booking agent picks the offer whose
#: departure is closest to the fare the user was shown, which is rarely the cheapest.
MAX_OFFERS = 30
#: A re-searched offer may cost this much more than the one the user saw and
#: still be booked automatically; beyond it the caller must decide.
MAX_PRICE_DRIFT = 0.05

#: Error codes meaning "this offer can no longer be booked as it was".
_STALE_OFFER_CODES = {
    "offer_no_longer_available",
    "offer_expired",
    "price_changed",
    "not_found",  # on `selected_offers`: the offer id is gone
}

log = get_logger("agentflow.travel.duffel")

_IATA = re.compile(r"^[A-Za-z]{3}$")
_DURATION = re.compile(
    r"^P(?:(?P<d>\d+)D)?(?:T(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:\d+S)?)?$"
)
# Duffel indexes "Bangalore", not "Bengaluru", and "Kochi" alone finds Japan's
# Kochi airport before Cochin's; people type either spelling. The alias is
# tried first, then the query as typed.
_QUERY_ALIASES = {
    "bengaluru": "bangalore",
    "kochi": "cochin",
    "bombay": "mumbai",
    "calcutta": "kolkata",
    "madras": "chennai",
    "panaji": "goa",
    "panjim": "goa",
}
_TITLES = {"mr", "ms", "mrs", "miss", "dr"}


def parse_duration_minutes(value: Any) -> int:
    """ISO-8601 duration ('PT2H35M', 'P1DT1H') -> minutes. 0 when unparseable."""
    match = _DURATION.match(str(value or ""))
    if not match:
        return 0
    days, hours, minutes = (int(match.group(k) or 0) for k in ("d", "h", "m"))
    return days * 1440 + hours * 60 + minutes


def _local_iso(value: Any) -> str:
    """'2026-12-20T17:17:00' -> '2026-12-20T17:17'."""
    return str(value or "")[:16]


def _money(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _amount_string(value: Any) -> str:
    """The exact decimal string Duffel expects in `payments[].amount`."""
    try:
        return str(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        return str(value)


def normalise_slice(raw: dict[str, Any]) -> dict[str, Any]:
    segments = [s for s in raw.get("segments") or [] if isinstance(s, dict)]
    first = segments[0] if segments else {}
    last = segments[-1] if segments else {}

    def carrier(seg: dict[str, Any]) -> dict[str, Any]:
        return seg.get("marketing_carrier") or seg.get("operating_carrier") or {}

    names: list[str] = []
    for seg in segments:
        name = str(carrier(seg).get("name") or "").strip()
        if name and name not in names:
            names.append(name)

    numbers = []
    for seg in segments:
        code = carrier(seg).get("iata_code") or ""
        number = seg.get("marketing_carrier_flight_number") or seg.get("operating_carrier_flight_number") or ""
        if number:
            numbers.append(f"{code} {number}".strip())

    duration = parse_duration_minutes(raw.get("duration"))
    if not duration:
        duration = sum(parse_duration_minutes(s.get("duration")) for s in segments)

    origin = (raw.get("origin") or {}).get("iata_code") or ""
    destination = (raw.get("destination") or {}).get("iata_code") or ""
    return {
        "origin": origin,
        "destination": destination,
        "departing_at": _local_iso(first.get("departing_at")),
        "arriving_at": _local_iso(last.get("arriving_at")),
        "carrier": " + ".join(names),
        "flight_number": " + ".join(numbers),
        "duration_minutes": duration,
        "stops": max(len(segments) - 1, 0),  # additive: not in the base.py shape
    }


def normalise_offer(raw: dict[str, Any]) -> dict[str, Any] | None:
    """A Duffel offer -> the `DuffelOffer` dict documented in base.py."""
    offer_id = raw.get("id")
    slices = raw.get("slices")
    if not offer_id or not isinstance(slices, list) or not slices:
        return None
    return {
        "offer_id": offer_id,
        "total_amount": _money(raw.get("total_amount")),
        "currency": raw.get("total_currency") or "",
        "owner": (raw.get("owner") or {}).get("name") or "",
        "passenger_ids": [p.get("id") for p in raw.get("passengers") or [] if p.get("id")],
        "slices": [normalise_slice(s) for s in slices if isinstance(s, dict)],
        # Additive fields. `total_amount_raw` is the exact string Duffel wants
        # echoed back as the payment amount; the rest help the caller judge it.
        "total_amount_raw": str(raw.get("total_amount") or ""),
        "expires_at": raw.get("expires_at") or "",
        "live_mode": bool(raw.get("live_mode")),
    }


def normalise_order(raw: dict[str, Any]) -> dict[str, Any]:
    """A Duffel order -> the `DuffelOrder` dict documented in base.py."""
    return {
        "order_id": raw.get("id") or "",
        "booking_reference": raw.get("booking_reference") or "",
        "total_amount": _money(raw.get("total_amount")),
        "currency": raw.get("total_currency") or "",
        "live_mode": bool(raw.get("live_mode")),
        "slices": [normalise_slice(s) for s in raw.get("slices") or [] if isinstance(s, dict)],
        "passengers": [
            {"given_name": p.get("given_name") or "", "family_name": p.get("family_name") or ""}
            for p in raw.get("passengers") or []
        ],
    }


def _signature(offer: dict[str, Any]) -> tuple:
    """Identity of an itinerary independent of the offer id."""
    return (
        offer.get("owner"),
        tuple(
            (s.get("origin"), s.get("destination"), s.get("departing_at"), s.get("flight_number"))
            for s in offer.get("slices") or []
        ),
    )


class DuffelFlights:
    name = "duffel"

    def __init__(
        self,
        token: str | None = None,
        base_url: str | None = None,
        client: httpx.AsyncClient | None = None,
        *,
        sandbox_only: bool | None = None,
        backoff: float = DEFAULT_BACKOFF_S,
    ) -> None:
        settings = get_settings()
        self._token = token if token is not None else settings.duffel_api_token
        self._base = (base_url or settings.duffel_base_url).rstrip("/")
        self._sandbox_only = (
            sandbox_only if sandbox_only is not None else settings.travel_sandbox_only
        )
        self._http = OwnedClient(client)
        self._backoff = backoff

    def available(self) -> bool:
        return bool(self._token)

    async def aclose(self) -> None:
        await self._http.aclose()

    # -- plumbing -------------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Duffel-Version": DUFFEL_VERSION,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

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
        return await send(
            self._http.get(),
            method,
            f"{self._base}{path}",
            provider=self.name,
            secrets=(self._token,),
            params=params,
            json_body=body,
            headers=self._headers(),
            timeout=timeout,
            backoff=self._backoff,
            idempotent=idempotent,
        )

    def _not_configured(self) -> ProviderResponse:
        return ProviderResponse(
            ok=False, warnings=["Duffel is not configured (DUFFEL_API_TOKEN is empty)."]
        )

    # -- airports -------------------------------------------------------------

    async def resolve_airport(self, query: str) -> ProviderResponse:
        if not self.available():
            return self._not_configured()
        term = (query or "").strip()
        if not term:
            return ProviderResponse(ok=False, warnings=["Airport lookup needs a place name or code."])

        alias = _QUERY_ALIASES.get(term.lower())
        tried = [alias, term] if alias else [term]

        for attempt in tried:
            result = await self._call(
                "GET",
                "/places/suggestions",
                params={"query": attempt},
                timeout=SUGGEST_TIMEOUT_S,
            )
            if not result.ok:
                return ProviderResponse(
                    ok=False,
                    warnings=[f"Airport lookup failed: {error_message(result, self._token)}"],
                )
            places = (result.data or {}).get("data") if isinstance(result.data, dict) else None
            best = self._pick_airport(places or [], attempt)
            if best:
                return ProviderResponse(ok=True, data=best, raw={"suggestions": len(places or [])})
        return ProviderResponse(ok=False, warnings=[f"No airport found for '{term}'."])

    @staticmethod
    def _pick_airport(places: list[dict[str, Any]], query: str) -> dict[str, str] | None:
        """Prefer an exact IATA code, then an exact city name, then the first.

        The API ranks by text relevance, so "Goa" returns Genoa's airport (GOA)
        before Goa's (GOI); the city name is the reliable discriminator.
        """
        airports = [
            p for p in places if isinstance(p, dict) and p.get("type") == "airport" and p.get("iata_code")
        ]
        if not airports:
            return None
        text = query.strip()
        q = text.lower()

        def by_code() -> dict[str, Any] | None:
            if len(q) != 3:
                return None
            return next((p for p in airports if str(p["iata_code"]).lower() == q), None)

        def by_city() -> dict[str, Any] | None:
            return next((p for p in airports if str(p.get("city_name") or "").lower() == q), None)

        # "GOA" is Genoa's code, "Goa" is the Indian state: a code is only read
        # as a code when it is typed in capitals.
        order = (by_code, by_city) if text.isupper() else (by_city, by_code)
        chosen = None
        for finder in order:
            chosen = finder()
            if chosen:
                break
        if chosen is None:
            chosen = next((p for p in airports if q in str(p.get("name") or "").lower()), None)
        chosen = chosen or airports[0]
        return {
            "iata": str(chosen["iata_code"]).upper(),
            "name": str(chosen.get("name") or ""),
            "city": str(chosen.get("city_name") or ""),
        }

    # -- search ---------------------------------------------------------------

    async def find_offers(
        self,
        origin: str,
        destination: str,
        depart_date: str,
        return_date: str | None,
        passengers: int,
        *,
        limit: int | None = MAX_OFFERS,
    ) -> ProviderResponse:
        """Cheapest-first offers. `limit=None` keeps all of them (used internally
        to find an expired offer's twin among the full result)."""
        if not self.available():
            return self._not_configured()
        origin, destination = (origin or "").strip().upper(), (destination or "").strip().upper()
        if not (_IATA.match(origin) and _IATA.match(destination)):
            return ProviderResponse(
                ok=False,
                warnings=[f"Flight offers need 3-letter airport codes, got '{origin}' and '{destination}'."],
            )
        try:
            date.fromisoformat(depart_date)
            if return_date:
                date.fromisoformat(return_date)
        except (TypeError, ValueError):
            return ProviderResponse(
                ok=False, warnings=[f"Flight offers need YYYY-MM-DD dates, got '{depart_date}' / '{return_date}'."]
            )
        if not isinstance(passengers, int) or not 1 <= passengers <= 9:
            return ProviderResponse(ok=False, warnings=["Duffel books 1 to 9 passengers per order."])

        slices = [{"origin": origin, "destination": destination, "departure_date": depart_date}]
        if return_date:
            slices.append({"origin": destination, "destination": origin, "departure_date": return_date})
        body = {
            "data": {
                "slices": slices,
                "passengers": [{"type": "adult"} for _ in range(passengers)],
                "cabin_class": "economy",
            }
        }
        result = await self._call(
            "POST",
            "/air/offer_requests",
            params={"return_offers": "true"},
            body=body,
            timeout=OFFER_REQUEST_TIMEOUT_S,
        )
        if not result.ok:
            return ProviderResponse(
                ok=False,
                warnings=[f"Flight offer search failed: {error_message(result, self._token)}"],
            )

        data = (result.data or {}).get("data") if isinstance(result.data, dict) else None
        if not isinstance(data, dict):
            return ProviderResponse(ok=False, warnings=["Duffel returned an unexpected offer response."])

        offers = [o for raw in data.get("offers") or [] if (o := normalise_offer(raw))]
        offers.sort(key=lambda o: (o["total_amount"], len(o["slices"])))
        request_id = data.get("id") or ""
        raw_summary = {
            "offer_request_id": request_id,
            "live_mode": data.get("live_mode"),
            "offers_returned": len(data.get("offers") or []),
        }
        if not offers:
            return ProviderResponse(
                ok=False,
                warnings=[f"Duffel has no offers for {origin} to {destination} on {depart_date}."],
                raw=raw_summary,
            )
        return ProviderResponse(
            ok=True,
            data=offers[:limit] if limit else offers,
            source_url=f"{self._base}/air/offer_requests/{request_id}" if request_id else None,
            raw=raw_summary,
            sandbox=data.get("live_mode") is False,
        )

    # -- booking --------------------------------------------------------------

    def _guard(self) -> ProviderResponse | None:
        """Refuse to book with a live-looking token while sandbox-only is on."""
        if self._sandbox_only and not is_sandbox_duffel_token(self._token):
            return ProviderResponse(
                ok=False,
                warnings=[
                    "Sandbox guard: refusing to book. TRAVEL_SANDBOX_ONLY is on and the "
                    "Duffel key is not a test key (duffel_test_...). Nothing was booked."
                ],
            )
        return None

    @staticmethod
    def _passenger_payload(passenger_id: str, t: Traveller) -> dict[str, Any]:
        title = t.title.lower() if t.title.lower() in _TITLES else "ms"  # Duffel has no "mx"
        return {
            "id": passenger_id,
            "title": title,
            "gender": t.gender.lower() if t.gender.lower() in ("m", "f") else "m",
            "given_name": t.given_name,
            "family_name": t.family_name,
            "born_on": t.born_on,
            "email": t.email,
            "phone_number": t.phone_number,
        }

    async def create_order(
        self, offer: dict[str, Any], travellers: list[Traveller]
    ) -> ProviderResponse:
        if not self.available():
            return self._not_configured()
        refusal = self._guard()
        if refusal:
            return refusal
        return await self._create_order(offer, travellers, may_research=True)

    async def _create_order(
        self, offer: dict[str, Any], travellers: list[Traveller], *, may_research: bool
    ) -> ProviderResponse:
        offer_id = offer.get("offer_id")
        passenger_ids = list(offer.get("passenger_ids") or [])
        currency = offer.get("currency")
        raw_amount = offer.get("total_amount_raw") or offer.get("total_amount")
        if not (offer_id and passenger_ids and currency and raw_amount):
            return ProviderResponse(ok=False, warnings=["The flight offer is incomplete; cannot book it."])
        if len(travellers) != len(passenger_ids):
            return ProviderResponse(
                ok=False,
                warnings=[
                    f"The offer is for {len(passenger_ids)} passenger(s) but "
                    f"{len(travellers)} traveller(s) were supplied."
                ],
            )

        body = {
            "data": {
                "type": "instant",
                "selected_offers": [offer_id],
                "passengers": [
                    self._passenger_payload(pid, t) for pid, t in zip(passenger_ids, travellers)
                ],
                "payments": [
                    {
                        "type": "balance",
                        "currency": currency,
                        "amount": _amount_string(raw_amount),
                    }
                ],
            }
        }
        # idempotent=False: a timeout or 5xx after sending must not be retried,
        # because the order may exist and a second POST would book it twice.
        result = await self._call(
            "POST", "/air/orders", body=body, timeout=ORDER_TIMEOUT_S, idempotent=False
        )

        if result.ok:
            return self._order_response(result)

        code = first_error_code(result)
        stale = code in _STALE_OFFER_CODES and result.status in (404, 409, 410, 422)
        if stale and may_research:
            fresh = await self._research_equivalent(offer)
            if isinstance(fresh, dict):
                log.info("duffel_offer_refreshed", old=offer_id, new=fresh["offer_id"])
                return await self._create_order(fresh, travellers, may_research=False)
            return ProviderResponse(
                ok=False,
                warnings=[
                    "The flight offer expired and a fresh matching offer could not be booked: "
                    f"{fresh}"
                ],
            )

        message = error_message(result, self._token)
        if result.outcome_unknown:
            message += (
                ". The outcome is unknown: the order may have been created, so check "
                "Duffel before trying again."
            )
        return ProviderResponse(ok=False, warnings=[f"Flight booking failed: {message}"])

    def _order_response(self, result: HttpResult) -> ProviderResponse:
        raw = (result.data or {}).get("data") if isinstance(result.data, dict) else None
        if not isinstance(raw, dict) or not raw.get("id"):
            return ProviderResponse(
                ok=False,
                warnings=["Duffel accepted the request but returned an unexpected order; check Duffel before retrying."],
            )
        order = normalise_order(raw)
        url = f"{self._base}/air/orders/{order['order_id']}"
        if order["live_mode"]:
            # Never report a real booking as a sandbox one.
            warning = (
                "WARNING: Duffel created this order in LIVE mode (real money). "
                f"Order {order['order_id']}, reference {order['booking_reference']}."
            )
            if self._sandbox_only:
                warning += " This contradicts TRAVEL_SANDBOX_ONLY; investigate immediately."
            return ProviderResponse(
                ok=False, data=order, warnings=[warning], source_url=url, sandbox=False
            )
        return ProviderResponse(
            ok=True,
            data=order,
            source_url=url,
            raw={"order_id": order["order_id"], "live_mode": False},
            sandbox=True,
        )

    async def _research_equivalent(self, offer: dict[str, Any]) -> dict[str, Any] | str:
        """Search again and return the same itinerary as a fresh offer.

        Returns the new offer, or a short reason string. A fresh offer is only
        accepted when it costs at most MAX_PRICE_DRIFT more than the old one.
        """
        slices = offer.get("slices") or []
        if not slices:
            return "the original offer has no itinerary to search again"
        origin, destination = slices[0].get("origin"), slices[0].get("destination")
        depart = str(slices[0].get("departing_at") or "")[:10]
        back = str(slices[1].get("departing_at") or "")[:10] if len(slices) > 1 else None

        found = await self.find_offers(
            origin or "",
            destination or "",
            depart,
            back,
            len(offer.get("passenger_ids") or []),
            limit=None,
        )
        if not found.ok:
            return "; ".join(found.warnings) or "the new search failed"
        wanted = _signature(offer)
        for candidate in found.data:
            if _signature(candidate) != wanted:
                continue
            old, new = _money(offer.get("total_amount")), _money(candidate.get("total_amount"))
            if candidate.get("currency") != offer.get("currency"):
                return "the currency changed since the original offer"
            if old > 0 and new > old * (1 + MAX_PRICE_DRIFT):
                return f"the price rose from {old:.2f} to {new:.2f} {candidate.get('currency')}"
            return candidate
        return "the same flights are no longer offered"


__all__ = ["DuffelFlights", "normalise_offer", "normalise_order", "parse_duration_minutes"]
