"""Canonical travel data shapes — the contract between providers, agents and UI.

Everything an agent passes along in `AgentResult.data` is built from these and
serialised with `to_dict()`. The frontend reads exactly those dicts, so a field
added or renamed here is a cross-team change: see docs/TRAVEL_CONTRACT.md and
the sample payloads in tests/fixtures/travel/.

Money is `float` in the trip's own currency unless a field says otherwise.
Dates are ISO `YYYY-MM-DD`; timestamps are local ISO `YYYY-MM-DDTHH:MM`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any


#: How the traveller wants money spent (docs/TRAVEL_CONTRACT.md section 14.1).
STYLES: tuple[str, ...] = ("cheapest", "balanced", "luxury")
DEFAULT_STYLE = "balanced"

#: What a traveller sees for each style.
STYLE_LABELS: dict[str, str] = {
    "cheapest": "Cheapest",
    "balanced": "Budget-friendly",
    "luxury": "Luxury",
}


def clean_style(value: Any) -> str:
    """`value` when it is a known style, else the default."""
    text = str(value or "").strip().lower()
    return text if text in STYLES else DEFAULT_STYLE


@dataclass(frozen=True)
class TripRequest:
    """What the user wants, after intake has validated it."""

    origin_city: str
    origin_iata: str
    destination_city: str
    destination_iata: str
    depart_date: str
    return_date: str
    travellers: int
    budget: float
    currency: str = "INR"
    interests: list[str] = field(default_factory=list)
    destination_lat: float | None = None
    destination_lon: float | None = None
    destination_country_code: str | None = None  # ISO 3166-1 alpha-2, e.g. "IN"
    style: str = DEFAULT_STYLE  # one of STYLES

    @property
    def nights(self) -> int:
        return (
            date.fromisoformat(self.return_date) - date.fromisoformat(self.depart_date)
        ).days

    @property
    def days(self) -> int:
        return self.nights + 1

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["nights"] = self.nights
        return out


@dataclass(frozen=True)
class FlightLeg:
    """One direction of a flight, priced per person (Google Flights via SerpApi)."""

    origin: str  # IATA
    destination: str  # IATA
    departure_time: str
    arrival_time: str
    airline: str
    flight_number: str
    duration_minutes: int
    stops: int
    price: float  # per person, in `currency`
    currency: str
    source_url: str = ""  # the Google Flights page this price came from

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class HotelOption:
    """One bookable room rate for the whole stay (LiteAPI)."""

    hotel_id: str
    name: str
    city: str
    address: str
    total_price: float  # whole stay, all rooms, in `currency`
    currency: str
    offer_id: str  # LiteAPI offerId, needed to prebook
    stars: float | None = None
    rating: float | None = None  # guest rating out of 10
    room_name: str = ""
    board: str = ""  # e.g. "Room only", "Breakfast included"
    refundable: bool | None = None
    rooms: int = 1
    lat: float | None = None
    lon: float | None = None
    image_url: str = ""
    map_url: str = ""  # browsable link used as the citation

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Place:
    """A restaurant or sight (Geoapify)."""

    place_id: str
    name: str
    kind: str  # "food" | "sight"
    category: str  # e.g. "restaurant", "cafe", "beach", "museum"
    address: str = ""
    lat: float | None = None
    lon: float | None = None
    cuisine: str = ""
    website: str = ""
    map_url: str = ""  # OpenStreetMap link, used as the citation
    distance_m: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class WeatherDay:
    date: str
    temp_max_c: float
    temp_min_c: float
    precipitation_probability: int | None = None  # percent
    is_forecast: bool = True  # False = typical weather, taken from last year

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Traveller:
    """Passenger / guest details. Duffel and LiteAPI both need these."""

    given_name: str
    family_name: str
    email: str
    title: str = "mr"  # mr | ms | mrs | miss | mx
    gender: str = "m"  # m | f
    born_on: str = "1995-01-01"
    phone_number: str = "+919999999999"  # E.164
    is_placeholder: bool = False  # True when we invented DOB/phone for the sandbox
    # True when the person's *name* is invented too (a companion, or an unknown
    # account holder). This is what the stored booking calls `is_placeholder`.
    name_is_placeholder: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProviderResponse:
    """What every provider call returns. Providers never raise."""

    ok: bool
    data: Any = None
    warnings: list[str] = field(default_factory=list)
    source_url: str | None = None  # browsable URL to cite for this data
    raw: Any = None  # raw provider payload: for debugging in memory, never stored
    sandbox: bool | None = None  # booking calls: True when no real money moved
    from_cache: bool = False
