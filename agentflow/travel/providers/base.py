"""Provider interfaces. Agents depend on these Protocols, never on a vendor.

Rules every implementation follows (and every fake in tests/fakes/travel.py):

* Methods are `async`, take only plain arguments, and return a `ProviderResponse`.
* They NEVER raise. A network error, a 4xx, a missing key, an empty result all
  come back as `ok=False` with a human-readable entry in `warnings`.
* `available()` is False when the API key is missing; callers then skip the
  provider and surface a warning instead of failing the workflow.
* Booking methods refuse to run against a live key while
  `settings.travel_sandbox_only` is true (see `guards.py`).

Return shapes (`ProviderResponse.data`):

    GeoProvider.geocode            -> {"name","lat","lon","country_code","timezone"} | None
    WeatherProvider.daily          -> list[WeatherDay]
    PlacesProvider.nearby          -> list[Place]
    FlightSearchProvider.search    -> list[FlightLeg]   (<= 5, cheapest-first mix of Google's "best")
    FlightBookingProvider.resolve_airport -> {"iata","name","city"} | None
    FlightBookingProvider.find_offers     -> list[dict]  see `DuffelOffer` below
    FlightBookingProvider.create_order    -> dict        see `DuffelOrder` below
    HotelProvider.search           -> list[HotelOption]  (<= 8, cheapest-first)
    HotelProvider.book             -> dict               see `HotelBooking` below

DuffelOffer (normalised):
    {"offer_id": str, "total_amount": float, "currency": str, "owner": str,
     "passenger_ids": [str, ...],
     "slices": [{"origin","destination","departing_at","arriving_at",
                 "carrier","flight_number","duration_minutes"}, ...]}   # 1 or 2 slices

DuffelOrder:
    {"order_id": str, "booking_reference": str, "total_amount": float,
     "currency": str, "live_mode": bool, "slices": [...same as above...],
     "passengers": [{"given_name","family_name"}, ...]}

HotelBooking:
    {"booking_id": str, "confirmation_code": str, "status": str,
     "hotel_name": str, "checkin": str, "checkout": str,
     "total_amount": float, "currency": str}
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from agentflow.travel.models import HotelOption, ProviderResponse, Traveller


@runtime_checkable
class GeoProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    async def geocode(
        self, query: str, country_code: str | None = None
    ) -> ProviderResponse: ...


@runtime_checkable
class WeatherProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    async def daily(
        self, lat: float, lon: float, start_date: str, end_date: str
    ) -> ProviderResponse:
        """Forecast when the dates are within ~16 days, otherwise last year's
        weather for the same dates (WeatherDay.is_forecast=False)."""
        ...


@runtime_checkable
class PlacesProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    async def nearby(
        self,
        lat: float,
        lon: float,
        interests: list[str],
        limit_food: int = 8,
        limit_sights: int = 12,
        radius_m: int = 15000,
    ) -> ProviderResponse: ...


@runtime_checkable
class FlightSearchProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    async def search(
        self, origin: str, destination: str, date: str, currency: str
    ) -> ProviderResponse:
        """One-way search, one adult, price per person. Cached in Mongo."""
        ...


@runtime_checkable
class FlightBookingProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    async def resolve_airport(self, query: str) -> ProviderResponse: ...

    async def find_offers(
        self,
        origin: str,
        destination: str,
        depart_date: str,
        return_date: str | None,
        passengers: int,
    ) -> ProviderResponse: ...

    async def create_order(
        self, offer: dict[str, Any], travellers: list[Traveller]
    ) -> ProviderResponse: ...


@runtime_checkable
class HotelProvider(Protocol):
    name: str

    def available(self) -> bool: ...

    async def search(
        self,
        city: str,
        country_code: str,
        checkin: str,
        checkout: str,
        adults: int,
        currency: str,
        limit: int = 8,
    ) -> ProviderResponse: ...

    async def book(
        self,
        hotel: HotelOption,
        guests: list[Traveller],
        checkin: str,
        checkout: str,
    ) -> ProviderResponse:
        """Prebook then book. Sandbox only unless travel_sandbox_only is off."""
        ...


@dataclass
class TravelProviders:
    """The set of providers one workflow run may use. Injected, never global."""

    geo: GeoProvider | None = None
    weather: WeatherProvider | None = None
    places: PlacesProvider | None = None
    flight_search: FlightSearchProvider | None = None
    flight_booking: FlightBookingProvider | None = None
    hotels: HotelProvider | None = None
