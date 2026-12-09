"""SerpApi Google Flights: real fares, one-way, per person.

    GET https://serpapi.com/search.json?engine=google_flights&type=2&adults=1
        &departure_id=DEL&arrival_id=GOI&outbound_date=YYYY-MM-DD&currency=INR

`type=2` is one-way and `adults=1`, so `price` is unambiguously what one person
pays for one direction; the caller multiplies by the party size. Round trips
are two searches (outbound and inbound), which keeps every price attributable
to a single leg.

The free plan allows 250 searches a month, so every successful response is
cached in Mongo (see `agentflow/travel/cache.py`) and a repeat of the same
query never touches the network. Even a "Google has no results" answer is
cached briefly, because the flights task retries once and a retry must not
spend a second metered search to learn the same thing.

What is cached is a trimmed copy of the response (prices, times, airlines,
the Google Flights link): the raw JSON also carries booking tokens, logos and
thumbnails that nothing here needs.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from agentflow.config import get_settings
from agentflow.logging import get_logger
from agentflow.travel.cache import cached_call
from agentflow.travel.models import FlightLeg, ProviderResponse
from agentflow.travel.providers._http import (
    DEFAULT_BACKOFF_S,
    OwnedClient,
    error_message,
    redact,
    send,
)

SEARCH_URL = "https://serpapi.com/search.json"
MAX_LEGS = 5
#: Google Flights takes 6-10 s per search through SerpApi.
SEARCH_TIMEOUT_S = 30.0
#: How long a "no results" answer is remembered.
NEGATIVE_TTL_MINUTES = 30
CACHE_VERSION = "v1"

log = get_logger("agentflow.travel.serpapi")

#: Google prices flights per market. The recorded response (and the one live search
#: this was verified with) used gl=in for INR; other currencies map to their home
#: market, and an unknown one omits `gl` and lets Google pick.
_MARKET_FOR_CURRENCY = {
    "INR": "in",
    "USD": "us",
    "GBP": "uk",
    "EUR": "de",
    "AED": "ae",
    "SGD": "sg",
    "AUD": "au",
    "CAD": "ca",
}

_IATA = re.compile(r"^[A-Za-z]{3}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _local_iso(value: Any) -> str:
    """'2026-12-20 17:10' -> '2026-12-20T17:10' (the contract's local ISO)."""
    return str(value or "").strip().replace(" ", "T")[:16]


def trim_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Keep only what normalisation needs; drops tokens, logos and thumbnails."""

    def trim_group(group: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {
            "price": group.get("price"),
            "total_duration": group.get("total_duration"),
            "type": group.get("type"),
            "flights": [],
        }
        for seg in group.get("flights") or []:
            dep, arr = seg.get("departure_airport") or {}, seg.get("arrival_airport") or {}
            out["flights"].append(
                {
                    "airline": seg.get("airline"),
                    "flight_number": seg.get("flight_number"),
                    "duration": seg.get("duration"),
                    "departure_airport": {"id": dep.get("id"), "time": dep.get("time")},
                    "arrival_airport": {"id": arr.get("id"), "time": arr.get("time")},
                }
            )
        if group.get("layovers"):
            out["layovers"] = [
                {"id": lay.get("id"), "duration": lay.get("duration")}
                for lay in group["layovers"]
            ]
        return out

    meta = raw.get("search_metadata") or {}
    insights = raw.get("price_insights") or {}
    return {
        "search_metadata": {
            "google_flights_url": meta.get("google_flights_url"),
            "status": meta.get("status"),
        },
        "best_flights": [trim_group(g) for g in raw.get("best_flights") or [] if isinstance(g, dict)],
        "other_flights": [trim_group(g) for g in raw.get("other_flights") or [] if isinstance(g, dict)],
        "price_insights": {
            k: insights.get(k) for k in ("lowest_price", "price_level", "typical_price_range")
        },
    }


def _leg_from_group(
    group: dict[str, Any], origin: str, destination: str, currency: str, url: str
) -> FlightLeg | None:
    price = group.get("price")
    segments = [s for s in group.get("flights") or [] if isinstance(s, dict)]
    if not isinstance(price, (int, float)) or price <= 0 or not segments:
        return None  # Google sometimes lists a flight with no price; unusable here

    first, last = segments[0], segments[-1]
    airlines: list[str] = []
    for seg in segments:
        name = str(seg.get("airline") or "").strip()
        if name and name not in airlines:
            airlines.append(name)

    duration = group.get("total_duration")
    if not isinstance(duration, (int, float)):
        duration = sum(
            int(s.get("duration") or 0) for s in segments
        ) + sum(int(lay.get("duration") or 0) for lay in group.get("layovers") or [])

    return FlightLeg(
        origin=str((first.get("departure_airport") or {}).get("id") or origin),
        destination=str((last.get("arrival_airport") or {}).get("id") or destination),
        departure_time=_local_iso((first.get("departure_airport") or {}).get("time")),
        arrival_time=_local_iso((last.get("arrival_airport") or {}).get("time")),
        airline=" + ".join(airlines) or "Unknown airline",
        flight_number=" + ".join(
            str(s.get("flight_number")) for s in segments if s.get("flight_number")
        ),
        duration_minutes=int(duration),
        stops=len(segments) - 1,
        price=float(price),
        currency=currency,
        source_url=url,
    )


def normalise_flights(
    payload: dict[str, Any], origin: str, destination: str, currency: str
) -> list[FlightLeg]:
    """Up to five legs: Google's own "best" picks first, topped up with the
    cheapest of the rest, then ordered cheapest-first for the caller."""
    url = str((payload.get("search_metadata") or {}).get("google_flights_url") or "")

    def legs(groups: Any) -> list[FlightLeg]:
        out: list[FlightLeg] = []
        for group in groups if isinstance(groups, list) else []:
            if not isinstance(group, dict):
                continue
            try:
                leg = _leg_from_group(group, origin, destination, currency, url)
            except (TypeError, ValueError, AttributeError):
                continue  # one odd entry must not cost the user every other flight
            if leg is not None:
                out.append(leg)
        return out

    best = legs(payload.get("best_flights") or [])
    other = sorted(legs(payload.get("other_flights") or []), key=lambda leg: leg.price)

    chosen: list[FlightLeg] = []
    seen: set[tuple[str, str]] = set()
    for leg in sorted(best, key=lambda leg: leg.price) + other:
        key = (leg.flight_number, leg.departure_time)
        if key in seen:
            continue
        seen.add(key)
        chosen.append(leg)
        if len(chosen) == MAX_LEGS:
            break
    return sorted(chosen, key=lambda leg: (leg.price, leg.stops, leg.departure_time))


class SerpApiFlights:
    name = "serpapi-google-flights"

    def __init__(
        self,
        api_key: str | None = None,
        client: httpx.AsyncClient | None = None,
        db: Any = None,
        *,
        ttl_minutes: float | None = None,
        timeout: float = SEARCH_TIMEOUT_S,
        backoff: float = DEFAULT_BACKOFF_S,
    ) -> None:
        settings = get_settings()
        self._key = api_key if api_key is not None else settings.serpapi_api_key
        self._http = OwnedClient(client)
        self._db = db
        self._ttl = (
            ttl_minutes if ttl_minutes is not None else settings.provider_cache_ttl_minutes
        )
        self._timeout = timeout
        self._backoff = backoff

    def available(self) -> bool:
        return bool(self._key)

    async def aclose(self) -> None:
        await self._http.aclose()

    @staticmethod
    def cache_key(origin: str, destination: str, date: str, currency: str) -> str:
        return f"serpapi:google_flights:{origin}:{destination}:{date}:{currency}:{CACHE_VERSION}"

    async def search(
        self, origin: str, destination: str, date: str, currency: str
    ) -> ProviderResponse:
        if not self.available():
            return ProviderResponse(
                ok=False, warnings=["SerpApi is not configured (SERPAPI_API_KEY is empty)."]
            )
        origin, destination = (origin or "").strip().upper(), (destination or "").strip().upper()
        currency = (currency or "INR").strip().upper()
        if not (_IATA.match(origin) and _IATA.match(destination)):
            return ProviderResponse(
                ok=False,
                warnings=[f"Flight search needs 3-letter airport codes, got '{origin}' and '{destination}'."],
            )
        if not _DATE.match(date or ""):
            return ProviderResponse(ok=False, warnings=[f"Flight search needs a YYYY-MM-DD date, got '{date}'."])

        failure: list[str] = []

        async def fetch() -> dict[str, Any] | None:
            params = {
                "engine": "google_flights",
                "departure_id": origin,
                "arrival_id": destination,
                "outbound_date": date,
                "type": "2",  # one-way
                "adults": "1",  # price is per person
                "currency": currency,
                "hl": "en",
                "api_key": self._key,
            }
            if currency in _MARKET_FOR_CURRENCY:
                params["gl"] = _MARKET_FOR_CURRENCY[currency]
            result = await send(
                self._http.get(),
                "GET",
                SEARCH_URL,
                provider=self.name,
                secrets=(self._key,),
                params=params,
                timeout=self._timeout,
                backoff=self._backoff,
            )
            if not result.ok:
                failure.append(error_message(result, self._key))
                return None
            data = result.data if isinstance(result.data, dict) else {}
            if data.get("error"):
                message = redact(str(data["error"]), self._key)
                if "hasn't returned any results" in message or "no results" in message.lower():
                    # A real, repeatable answer: remember it so a retry is free.
                    return {"error": message}
                failure.append(message)
                return None
            if not isinstance(data.get("best_flights"), list) and not isinstance(
                data.get("other_flights"), list
            ):
                failure.append("unexpected response shape (no flight lists)")
                return None
            return trim_payload(data)

        payload, from_cache = await cached_call(
            self._db,
            self.cache_key(origin, destination, date, currency),
            self._ttl,
            fetch,
            ttl_for=lambda p: NEGATIVE_TTL_MINUTES if p.get("error") else self._ttl,
        )

        if payload is not None and not isinstance(payload, dict):
            payload = None  # a damaged cache entry: treat as a failure, never crash
            failure.append("the cached entry is damaged")
        if payload is None:
            reason = failure[0] if failure else "unknown error"
            return ProviderResponse(ok=False, warnings=[f"Flight search failed: {reason}"])
        if payload.get("error"):
            return ProviderResponse(
                ok=False,
                warnings=[f"No flights found for {origin} to {destination} on {date}: {payload['error']}"],
                from_cache=from_cache,
            )

        try:
            flights = normalise_flights(payload, origin, destination, currency)
        except Exception as exc:  # a cached or vendor payload of an unforeseen shape
            log.warning("serpapi_normalise_failed", error=type(exc).__name__)
            return ProviderResponse(
                ok=False,
                warnings=["Flight search returned a response in an unexpected format."],
                from_cache=from_cache,
            )
        url = str((payload.get("search_metadata") or {}).get("google_flights_url") or "") or None
        if not flights:
            return ProviderResponse(
                ok=False,
                warnings=[f"Google Flights listed no priced flights for {origin} to {destination} on {date}."],
                source_url=url,
                raw=payload,
                from_cache=from_cache,
            )
        return ProviderResponse(
            ok=True,
            data=flights,
            source_url=url,
            raw=payload,
            from_cache=from_cache,
        )
