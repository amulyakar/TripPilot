"""Scriptable fake travel providers, with realistic canned data for Delhi to Goa.

`make_fake_travel_providers()` returns a `TravelProviders` whose six members
implement the Protocols in `agentflow/travel/providers/base.py`. Nothing here
touches the network, so the agents, the executor and the end-to-end server can
run the whole pipeline offline and deterministically.

The default data is shaped so the pipeline's decisions are visible:

* flights DEL -> GOI: the cheapest outbound (IndiGo 6E 6093, 5,400) and the
  cheapest return (Air India AI 882, 6,100) cost 23,000 for two travellers;
* hotels: the best-rated one (9.1) is far over a 60,000 budget, the next best
  that fits is Seaside Residency Candolim (8.4, 18,400 for four nights), which
  is therefore the chosen one, matching tests/fixtures/travel/sample_itinerary.json;
* booking offers: the sandbox's first departure nearest IndiGo's 06:15 is the
  06:10 one, which is not the cheapest, so choosing "closest" is observable.

Scripting:

    providers = make_fake_travel_providers()
    providers.fail("hotels")                         # every hotels call: ok=False
    providers.fail("flight_booking.create_order")    # one method only
    providers.make_unavailable("flight_search")      # available() is False
    providers.script("hotels.book", ProviderResponse(ok=False, warnings=["boom"]))
    providers.script("flight_booking.create_order", [resp1, resp2])  # one per call
    providers.script("geo.geocode", lambda query, country_code=None: ProviderResponse(...))
    providers.count("hotels.book")                   # how many times it was called
    providers.calls_to("hotels.book")                # [(args, kwargs), ...]

Provider keys: geo, weather, places, flight_search, flight_booking, hotels.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any, Callable

from agentflow.travel.models import (
    FlightLeg,
    HotelOption,
    Place,
    ProviderResponse,
    Traveller,
    WeatherDay,
)
from agentflow.travel.providers.base import TravelProviders
from agentflow.travel.text import google_flights_url, maps_search_url

PROVIDER_KEYS = ("geo", "weather", "places", "flight_search", "flight_booking", "hotels")


# --- the scripting core -----------------------------------------------------------------


class _Control:
    """Shared state for all six fakes: failures, scripts and call records."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []
        self.counts: Counter[str] = Counter()
        self.failing: dict[str, str] = {}
        self.unavailable: set[str] = set()
        self.scripts: dict[str, Any] = {}

    def record(self, name: str, args: tuple, kwargs: dict) -> None:
        self.calls.append((name, args, kwargs))
        self.counts[name] += 1


class _Fake:
    key = ""
    name = ""

    def __init__(self, control: _Control) -> None:
        self._control = control

    def available(self) -> bool:
        return self.key not in self._control.unavailable

    async def _serve(
        self,
        method: str,
        args: tuple,
        kwargs: dict,
        default: Callable[[], ProviderResponse],
    ) -> ProviderResponse:
        control = self._control
        full = f"{self.key}.{method}"
        control.record(full, args, kwargs)

        script = control.scripts.get(full)
        if script is not None:
            if isinstance(script, list):
                item = script.pop(0) if len(script) > 1 else script[0]
            else:
                item = script
            if callable(item):
                item = item(*args, **kwargs)
            if isinstance(item, ProviderResponse):
                return item
            raise TypeError(f"script for {full} must produce a ProviderResponse")

        for failing in (full, self.key):
            if failing in control.failing:
                return ProviderResponse(ok=False, warnings=[control.failing[failing]])
        return default()


def _ok(data: Any, *, source_url: str | None = None, raw: Any = None, sandbox: bool | None = None) -> ProviderResponse:
    return ProviderResponse(
        ok=True, data=data, source_url=source_url, raw=raw if raw is not None else {"fake": True}, sandbox=sandbox
    )


def _err(message: str) -> ProviderResponse:
    return ProviderResponse(ok=False, warnings=[message])


# --- canned data ---------------------------------------------------------------------------

_CITIES = {
    # name: (lat, lon, country, timezone, iata, airport)
    "goa": (15.4909, 73.8278, "IN", "Asia/Kolkata", "GOI", "Dabolim Airport"),
    "delhi": (28.6139, 77.2090, "IN", "Asia/Kolkata", "DEL", "Indira Gandhi International Airport"),
    "mumbai": (19.0760, 72.8777, "IN", "Asia/Kolkata", "BOM", "Chhatrapati Shivaji Maharaj International Airport"),
    "bengaluru": (12.9716, 77.5946, "IN", "Asia/Kolkata", "BLR", "Kempegowda International Airport"),
    "chennai": (13.0827, 80.2707, "IN", "Asia/Kolkata", "MAA", "Chennai International Airport"),
    "kolkata": (22.5726, 88.3639, "IN", "Asia/Kolkata", "CCU", "Netaji Subhas Chandra Bose International Airport"),
    "hyderabad": (17.3850, 78.4867, "IN", "Asia/Kolkata", "HYD", "Rajiv Gandhi International Airport"),
    "jaipur": (26.9124, 75.7873, "IN", "Asia/Kolkata", "JAI", "Jaipur International Airport"),
    "paris": (48.8566, 2.3522, "FR", "Europe/Paris", "CDG", "Charles de Gaulle Airport"),
    "london": (51.5074, -0.1278, "GB", "Europe/London", "LHR", "Heathrow Airport"),
    "dubai": (25.2048, 55.2708, "AE", "Asia/Dubai", "DXB", "Dubai International Airport"),
}
_ALIASES = {"new delhi": "delhi", "bangalore": "bengaluru", "bombay": "mumbai", "madras": "chennai", "calcutta": "kolkata"}
_BY_IATA = {v[4]: k for k, v in _CITIES.items()}


def _city_key(query: str) -> str | None:
    text = (query or "").strip().lower()
    text = _ALIASES.get(text, text)
    if text in _CITIES:
        return text
    return _BY_IATA.get(text.upper())


# name, category, cuisine, lat/lon offset from the city centre, address
_GOA_SIGHTS = [
    ("Calangute Beach", "beach", "", (0.00, -0.07), "Calangute, Goa"),
    ("Baga Beach", "beach", "", (0.01, -0.07), "Baga, Goa"),
    ("Fort Aguada", "fort", "", (0.03, -0.09), "Candolim, Goa"),
    ("Basilica of Bom Jesus", "church", "", (0.01, 0.07), "Old Goa"),
    ("Anjuna Flea Market", "market", "", (0.07, -0.08), "Anjuna, Goa"),
    ("Dudhsagar Falls", "waterfall", "", (-0.14, 0.50), "Mollem, Goa"),
    ("Palolem Beach", "beach", "", (-0.30, 0.10), "Canacona, Goa"),
    ("Chapora Fort", "fort", "", (0.10, -0.06), "Chapora, Goa"),
    ("Fontainhas Latin Quarter", "heritage", "", (0.01, 0.05), "Panaji, Goa"),
    ("Sinquerim Beach", "beach", "", (0.03, -0.10), "Sinquerim, Goa"),
    ("Spice Plantation Tour", "farm", "", (0.05, 0.20), "Ponda, Goa"),
    ("Mangueshi Temple", "temple", "", (0.01, 0.13), "Ponda, Goa"),
]
_GOA_FOOD = [
    ("Fisherman's Wharf", "restaurant", "seafood", (-0.38, 0.07), "Cavelossim, Goa"),
    ("Gunpowder", "restaurant", "south indian", (0.07, -0.09), "Assagao, Goa"),
    ("Britto's", "restaurant", "goan", (0.012, -0.072), "Baga, Goa"),
    ("Vinayak Family Restaurant", "restaurant", "goan seafood", (0.022, -0.071), "Assagao, Goa"),
    ("Infantaria Pastry Shop", "cafe", "bakery", (-0.004, -0.068), "Calangute, Goa"),
    ("Thalassa", "restaurant", "greek", (0.104, -0.058), "Vagator, Goa"),
    ("Pousada by the Beach", "restaurant", "seafood", (0.028, -0.093), "Candolim, Goa"),
    ("Café Chocolatti", "cafe", "dessert", (0.01, 0.00), "Panaji, Goa"),
]
_GENERIC_SIGHTS = [
    ("Old Town Walk", "heritage"), ("City Museum", "museum"), ("Riverside Promenade", "park"),
    ("Central Park", "park"), ("Heritage Fort", "fort"), ("Sunset Viewpoint", "viewpoint"),
    ("Botanical Garden", "garden"), ("Art Gallery", "gallery"), ("Local Market", "market"),
    ("Grand Cathedral", "church"), ("Lake View", "lake"), ("Hilltop Temple", "temple"),
]
_GENERIC_FOOD = [
    ("Spice Kitchen", "restaurant", "indian"), ("Cafe Aroma", "cafe", "coffee"),
    ("The Local Table", "restaurant", "regional"), ("Street Food Lane", "restaurant", "street food"),
    ("Harbour Grill", "restaurant", "seafood"), ("Green Leaf", "restaurant", "vegetarian"),
    ("Biryani House", "restaurant", "biryani"), ("Sweet Corner", "cafe", "dessert"),
]

# airline, number, departs, minutes, stops, price
_FARES: dict[tuple[str, str], list[tuple[str, str, str, int, int, int]]] = {
    ("DEL", "GOI"): [
        ("IndiGo", "6E 6093", "06:15", 160, 0, 5400),
        ("Air India", "AI 887", "09:40", 165, 0, 6350),
        ("Vistara", "UK 881", "13:05", 155, 0, 7200),
        ("IndiGo", "6E 6141", "16:50", 280, 1, 5900),
    ],
    ("GOI", "DEL"): [
        ("Air India", "AI 882", "19:30", 160, 0, 6100),
        ("IndiGo", "6E 6094", "11:10", 165, 0, 6450),
        ("SpiceJet", "SG 8153", "15:20", 165, 0, 6800),
        ("Vistara", "UK 882", "20:45", 155, 0, 7600),
    ],
}
_GENERIC_AIRLINES = [("IndiGo", "6E"), ("Air India", "AI"), ("Vistara", "UK"), ("SpiceJet", "SG")]
_GENERIC_TIMES = ["06:30", "10:05", "14:20", "18:45"]

# id suffix, name, per night, rating, stars, board, refundable, (lat, lon) offset
_GOA_HOTELS = [
    ("a1", "The Leela Goa Resort", 11500, 9.1, 5.0, "Breakfast included", True, (-0.38, 0.07)),
    ("b2", "Seaside Residency Candolim", 4600, 8.4, 4.0, "Breakfast included", True, (0.03, -0.06)),
    ("c3", "Palm Grove Boutique Hotel", 3000, 7.9, 3.0, "Room only", False, (0.02, -0.05)),
    ("d4", "Calangute Budget Inn", 2150, 6.8, 2.0, "Room only", False, (0.00, -0.07)),
    ("e5", "Baga Beach Rooms", 1800, 6.1, 2.0, "Room only", True, (0.01, -0.07)),
    ("f6", "Anjuna Heritage Villa", 5600, 8.8, 4.0, "Breakfast included", True, (0.07, -0.08)),
    ("g7", "Mapusa Transit Lodge", 2600, None, 3.0, "Room only", None, (0.10, 0.00)),
]


def _geo(query: str) -> ProviderResponse:
    key = _city_key(query)
    if key is None:
        return _err(f"No location found for '{query}'.")
    lat, lon, country, tz, _iata, _airport = _CITIES[key]
    name = key.title()
    return _ok(
        {"name": name, "lat": lat, "lon": lon, "country_code": country, "timezone": tz},
        source_url=f"https://geocoding-api.open-meteo.com/v1/search?name={name}&count=1",
    )


def _weather(lat: float, lon: float, start: str, end: str) -> ProviderResponse:
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    today = date.today()
    days = []
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        wobble = (day.toordinal() * 7) % 5
        days.append(
            WeatherDay(
                date=day.isoformat(),
                temp_max_c=round(30.0 + wobble * 0.6, 1),
                temp_min_c=round(22.0 + wobble * 0.4, 1),
                precipitation_probability=(5 + wobble * 3) % 40,
                is_forecast=(day - today).days <= 16,
            )
        )
    return _ok(
        days,
        source_url=f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&daily=temperature_2m_max",
    )


def _places(lat: float, lon: float, interests: list[str], limit_food: int, limit_sights: int) -> ProviderResponse:
    near_goa = abs(lat - 15.4909) < 2 and abs(lon - 73.8278) < 2
    sights: list[Place] = []
    food: list[Place] = []
    if near_goa:
        for index, (name, category, _c, (dlat, dlon), address) in enumerate(_GOA_SIGHTS):
            sights.append(_place(f"pl_s{index}", name, "sight", category, "", address, lat + dlat, lon + dlon))
        for index, (name, category, cuisine, (dlat, dlon), address) in enumerate(_GOA_FOOD):
            food.append(_place(f"pl_f{index}", name, "food", category, cuisine, address, lat + dlat, lon + dlon))
    else:
        for index, (name, category) in enumerate(_GENERIC_SIGHTS):
            sights.append(_place(f"pl_s{index}", name, "sight", category, "", "City centre", lat + index * 0.004, lon))
        for index, (name, category, cuisine) in enumerate(_GENERIC_FOOD):
            food.append(_place(f"pl_f{index}", name, "food", category, cuisine, "City centre", lat, lon + index * 0.004))

    # Interests nudge the order, the way a real provider's categories would.
    words = [w.lower().rstrip("s") for w in interests]
    sights.sort(key=lambda p: not any(w and (w in p.category or w in p.name.lower()) for w in words))
    return _ok(sights[:limit_sights] + food[:limit_food], source_url="https://www.geoapify.com/")


def _place(place_id, name, kind, category, cuisine, address, lat, lon) -> Place:
    return Place(
        place_id=place_id,
        name=name,
        kind=kind,
        category=category,
        address=address,
        lat=round(lat, 5),
        lon=round(lon, 5),
        cuisine=cuisine,
        map_url=f"https://www.openstreetmap.org/?mlat={round(lat, 5)}&mlon={round(lon, 5)}#map=17/{round(lat, 5)}/{round(lon, 5)}",
        distance_m=1200,
    )


def _leg(origin: str, destination: str, day: str, airline: str, number: str, departs: str,
         minutes: int, stops: int, price: float, currency: str) -> FlightLeg:
    departure = datetime.fromisoformat(f"{day}T{departs}")
    arrival = departure + timedelta(minutes=minutes)
    return FlightLeg(
        origin=origin,
        destination=destination,
        departure_time=departure.strftime("%Y-%m-%dT%H:%M"),
        arrival_time=arrival.strftime("%Y-%m-%dT%H:%M"),
        airline=airline,
        flight_number=number,
        duration_minutes=minutes,
        stops=stops,
        price=float(price),
        currency=currency,
        source_url=google_flights_url(origin, destination, day),
    )


def _flights(origin: str, destination: str, day: str, currency: str) -> ProviderResponse:
    table = _FARES.get((origin, destination))
    if table is None:
        seed = sum(ord(c) for c in origin + destination)
        base = 3500 + (seed % 20) * 137
        table = [
            (airline, f"{code} {1000 + (seed + i * 37) % 8000}", _GENERIC_TIMES[i], 120 + (seed % 5) * 20,
             0 if i != 3 else 1, base + i * 480)
            for i, (airline, code) in enumerate(_GENERIC_AIRLINES)
        ]
    legs = [
        _leg(origin, destination, day, airline, number, departs, minutes, stops, price, currency)
        for airline, number, departs, minutes, stops, price in table
    ]
    return _ok(legs, source_url=google_flights_url(origin, destination, day))


def _offers(origin: str, destination: str, depart: str, ret: str | None, passengers: int) -> ProviderResponse:
    options = [("ZZ 1001", "06:10", 206.4), ("ZZ 1003", "09:45", 197.5), ("ZZ 1005", "18:00", 190.0)]
    offers = []
    for index, (number, departs, per_person) in enumerate(options, start=1):
        outbound_dep = datetime.fromisoformat(f"{depart}T{departs}")
        slices = [
            {
                "origin": origin,
                "destination": destination,
                "departing_at": outbound_dep.strftime("%Y-%m-%dT%H:%M:%S"),
                "arriving_at": (outbound_dep + timedelta(minutes=160)).strftime("%Y-%m-%dT%H:%M:%S"),
                "carrier": "Duffel Airways",
                "flight_number": number,
                "duration_minutes": 160,
            }
        ]
        if ret:
            back_dep = datetime.fromisoformat(f"{ret}T19:25")
            slices.append(
                {
                    "origin": destination,
                    "destination": origin,
                    "departing_at": back_dep.strftime("%Y-%m-%dT%H:%M:%S"),
                    "arriving_at": (back_dep + timedelta(minutes=160)).strftime("%Y-%m-%dT%H:%M:%S"),
                    "carrier": "Duffel Airways",
                    "flight_number": f"ZZ {1002 + index * 2}",
                    "duration_minutes": 160,
                }
            )
        offers.append(
            {
                "offer_id": f"off_{origin}{destination}_{index}",
                "total_amount": round(per_person * passengers, 2),
                "currency": "GBP",
                "owner": "Duffel Airways",
                "passenger_ids": [f"pas_{i}" for i in range(passengers)],
                "slices": slices,
            }
        )
    return _ok(offers)


def _hotels(city: str, country_code: str, checkin: str, checkout: str, adults: int, currency: str, limit: int) -> ProviderResponse:
    nights = (date.fromisoformat(checkout) - date.fromisoformat(checkin)).days
    key = _city_key(city)
    lat, lon = (_CITIES[key][0], _CITIES[key][1]) if key else (0.0, 0.0)
    rows = _GOA_HOTELS
    if key != "goa":
        rows = [
            (sid, name.replace("Goa", city).replace("Candolim", city).replace("Calangute", city)
             .replace("Baga", city).replace("Anjuna", city).replace("Mapusa", city), price, rating, stars, board, refundable, off)
            for sid, name, price, rating, stars, board, refundable, off in _GOA_HOTELS
        ]
    options = []
    for suffix, name, per_night, rating, stars, board, refundable, (dlat, dlon) in rows:
        options.append(
            HotelOption(
                hotel_id=f"lp{suffix}",
                name=name,
                city=city,
                address=f"{name.split(' ')[-1]} Road, {city}",
                total_price=float(per_night * nights),
                currency=currency,
                offer_id=f"off_{suffix}_{checkin}",
                stars=stars,
                rating=rating,
                room_name="Deluxe Double Room",
                board=board,
                refundable=refundable,
                rooms=max(1, (adults + 1) // 2),
                lat=round(lat + dlat, 5),
                lon=round(lon + dlon, 5),
                map_url=maps_search_url(name, city),
            )
        )
    options.sort(key=lambda h: h.total_price)
    return _ok(options[:limit], source_url="https://www.liteapi.travel/")


# --- the six fakes ---------------------------------------------------------------------------


class FakeGeo(_Fake):
    key, name = "geo", "fake-geo"

    async def geocode(self, query: str, country_code: str | None = None) -> ProviderResponse:
        return await self._serve("geocode", (query,), {"country_code": country_code}, lambda: _geo(query))


class FakeWeather(_Fake):
    key, name = "weather", "fake-weather"

    async def daily(self, lat: float, lon: float, start_date: str, end_date: str) -> ProviderResponse:
        return await self._serve("daily", (lat, lon, start_date, end_date), {}, lambda: _weather(lat, lon, start_date, end_date))


class FakePlaces(_Fake):
    key, name = "places", "fake-places"

    async def nearby(
        self, lat: float, lon: float, interests: list[str], limit_food: int = 8,
        limit_sights: int = 12, radius_m: int = 15000,
    ) -> ProviderResponse:
        return await self._serve(
            "nearby", (lat, lon, interests), {"limit_food": limit_food, "limit_sights": limit_sights, "radius_m": radius_m},
            lambda: _places(lat, lon, interests, limit_food, limit_sights),
        )


class FakeFlightSearch(_Fake):
    key, name = "flight_search", "fake-flights"

    async def search(self, origin: str, destination: str, date: str, currency: str) -> ProviderResponse:
        return await self._serve("search", (origin, destination, date, currency), {}, lambda: _flights(origin, destination, date, currency))


class FakeFlightBooking(_Fake):
    key, name = "flight_booking", "fake-duffel"

    def __init__(self, control: _Control) -> None:
        super().__init__(control)
        self._orders = 0

    async def resolve_airport(self, query: str) -> ProviderResponse:
        def default() -> ProviderResponse:
            key = _city_key(query)
            if key is None:
                return _err(f"No airport found for '{query}'.")
            _lat, _lon, _cc, _tz, iata, airport = _CITIES[key]
            return _ok({"iata": iata, "name": airport, "city": key.title()})

        return await self._serve("resolve_airport", (query,), {}, default)

    async def find_offers(
        self, origin: str, destination: str, depart_date: str, return_date: str | None, passengers: int
    ) -> ProviderResponse:
        return await self._serve(
            "find_offers", (origin, destination, depart_date, return_date, passengers), {},
            lambda: _offers(origin, destination, depart_date, return_date, passengers),
        )

    async def create_order(self, offer: dict[str, Any], travellers: list[Traveller]) -> ProviderResponse:
        def default() -> ProviderResponse:
            self._orders += 1
            order_id = f"ord_0000fake{self._orders:04d}"
            return _ok(
                {
                    "order_id": order_id,
                    "booking_reference": f"SBX{6 + self._orders}QK",
                    "total_amount": offer.get("total_amount"),
                    "currency": offer.get("currency"),
                    "live_mode": False,
                    "slices": offer.get("slices", []),
                    "passengers": [{"given_name": t.given_name, "family_name": t.family_name} for t in travellers],
                },
                source_url=f"https://api.duffel.com/air/orders/{order_id}",
                sandbox=True,
            )

        return await self._serve("create_order", (offer, travellers), {}, default)


class FakeHotels(_Fake):
    key, name = "hotels", "fake-liteapi"

    def __init__(self, control: _Control) -> None:
        super().__init__(control)
        self._bookings = 0

    async def search(
        self, city: str, country_code: str, checkin: str, checkout: str, adults: int,
        currency: str, limit: int = 8,
    ) -> ProviderResponse:
        return await self._serve(
            "search", (city, country_code, checkin, checkout, adults, currency), {"limit": limit},
            lambda: _hotels(city, country_code, checkin, checkout, adults, currency, limit),
        )

    async def book(
        self, hotel: HotelOption, guests: list[Traveller], checkin: str, checkout: str
    ) -> ProviderResponse:
        def default() -> ProviderResponse:
            self._bookings += 1
            return _ok(
                {
                    "booking_id": f"lp_book_fake_{9000 + self._bookings}",
                    "confirmation_code": f"HCN-{48212 + self._bookings}",
                    "status": "CONFIRMED",
                    "hotel_name": hotel.name,
                    "checkin": checkin,
                    "checkout": checkout,
                    "total_amount": hotel.total_price,
                    "currency": hotel.currency,
                },
                source_url=hotel.map_url or None,
                sandbox=True,
            )

        return await self._serve("book", (hotel, guests, checkin, checkout), {}, default)


# --- the bundle -----------------------------------------------------------------------------------


class FakeTravelProviders(TravelProviders):
    """`TravelProviders` plus the scripting controls described in the module docstring."""

    def __init__(self) -> None:
        control = _Control()
        super().__init__(
            geo=FakeGeo(control),
            weather=FakeWeather(control),
            places=FakePlaces(control),
            flight_search=FakeFlightSearch(control),
            flight_booking=FakeFlightBooking(control),
            hotels=FakeHotels(control),
        )
        self._control = control

    # failures ---------------------------------------------------------------
    def fail(self, *names: str, message: str = "simulated provider failure") -> "FakeTravelProviders":
        """Make calls return `ok=False`. A provider key fails all its methods;
        `provider.method` fails one. No names fails every provider."""
        for name in names or PROVIDER_KEYS:
            self._control.failing[name] = message
        return self

    def heal(self, *names: str) -> "FakeTravelProviders":
        for name in names or list(self._control.failing):
            self._control.failing.pop(name, None)
        return self

    def make_unavailable(self, *names: str) -> "FakeTravelProviders":
        """`available()` returns False, as if the API key were missing."""
        self._control.unavailable.update(names or PROVIDER_KEYS)
        return self

    def make_available(self, *names: str) -> "FakeTravelProviders":
        for name in names or list(self._control.unavailable):
            self._control.unavailable.discard(name)
        return self

    def script(self, name: str, response: Any) -> "FakeTravelProviders":
        """Override one method (`provider.method`): a `ProviderResponse`, a
        callable taking the call's arguments, or a list consumed one per call
        (the last item repeats)."""
        self._control.scripts[name] = list(response) if isinstance(response, (list, tuple)) else response
        return self

    # inspection -------------------------------------------------------------
    def count(self, name: str) -> int:
        return self._control.counts[name]

    def calls_to(self, name: str) -> list[tuple[tuple, dict]]:
        return [(args, kwargs) for call, args, kwargs in self._control.calls if call == name]

    def reset_counts(self) -> None:
        self._control.calls.clear()
        self._control.counts.clear()


def make_fake_travel_providers() -> TravelProviders:
    """A fresh, fully working set of fakes. See the module docstring to script it."""
    return FakeTravelProviders()
