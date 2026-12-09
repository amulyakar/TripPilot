"""The flights and hotels a plan already searched, as a list the traveller can choose from.

Everything here is pure: it reads the stored itinerary (the options the search found, a
snapshot with the prices seen at planning time) and the trip, and answers two questions.

* `build_alternatives`: for every option, a stable id, what it is, what it costs in the
  trip currency, how it compares with the one currently selected, and whether the whole
  trip would still fit the budget if it were chosen
  (docs/TRAVEL_CONTRACT.md section 14.3).
* `find_option`: which option an id names, for `POST /api/workflows/{id}/select`.

Totals come from `money.compute_budget`, the same arithmetic the plan used, so a figure
shown here is the figure the plan will carry once the option is chosen. No model and no
provider is involved.
"""

from __future__ import annotations

import hashlib
from typing import Any

from agentflow.agents.flights import as_legs
from agentflow.agents.hotels import as_hotels
from agentflow.travel import money
from agentflow.travel.models import FlightLeg, HotelOption, TripRequest
from agentflow.travel.text import number

OUTBOUND_PREFIX = "o"
INBOUND_PREFIX = "i"
HOTEL_PREFIX = "h"


# --- stable ids ------------------------------------------------------------------------


def _digest(*parts: Any) -> str:
    text = "|".join(str(p) for p in parts)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def flight_id(direction: str, leg: FlightLeg) -> str:
    """`o-3f9a1c2e` / `i-77ab01cd`: derived from the leg itself, so it survives a reload."""
    prefix = OUTBOUND_PREFIX if direction == "outbound" else INBOUND_PREFIX
    return f"{prefix}-" + _digest(
        leg.origin, leg.destination, leg.airline, leg.flight_number, leg.departure_time, float(leg.price)
    )


def hotel_id(hotel: HotelOption) -> str:
    return f"{HOTEL_PREFIX}-" + _digest(hotel.hotel_id, hotel.offer_id, hotel.name, float(hotel.total_price))


# --- reading the stored plan --------------------------------------------------------------


class Options:
    """The selectable options of a trip (priced in the trip currency, above zero), by id."""

    def __init__(self, trip: TripRequest, itinerary: dict) -> None:
        stored = (itinerary.get("options") or {}) if isinstance(itinerary, dict) else {}
        flights = stored.get("flights") or {}
        self.trip = trip
        self.outbound = self._unique(
            money.usable_legs(as_legs(flights.get("outbound")), trip.currency),
            lambda leg: flight_id("outbound", leg),
        )
        self.inbound = self._unique(
            money.usable_legs(as_legs(flights.get("inbound")), trip.currency),
            lambda leg: flight_id("inbound", leg),
        )
        self.hotels = self._unique(
            money.usable_hotels(as_hotels(stored.get("hotels")), trip.currency), hotel_id
        )

    @staticmethod
    def _unique(items: list, make_id) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for item in items:
            out.setdefault(make_id(item), item)
        return out


def selected(itinerary: dict) -> tuple[FlightLeg | None, FlightLeg | None, HotelOption | None]:
    """The flight pair and hotel the stored plan currently carries."""
    chosen = (itinerary.get("selection") or {}) if isinstance(itinerary, dict) else {}
    flight = chosen.get("flight") or {}
    out = as_legs([flight["outbound"]]) if flight.get("outbound") else []
    back = as_legs([flight["inbound"]]) if flight.get("inbound") else []
    stay = as_hotels([chosen["hotel"]]) if chosen.get("hotel") else []
    return (out[0] if out else None, back[0] if back else None, stay[0] if stay else None)


def find_option(options: Options, option_id: str, kind: str) -> Any | None:
    """The option an id names (`kind` is `outbound`, `inbound` or `hotel`), or None."""
    pool = {"outbound": options.outbound, "inbound": options.inbound, "hotel": options.hotels}[kind]
    return pool.get(option_id)


# --- the view ------------------------------------------------------------------------------------


def _total(trip: TripRequest, out: FlightLeg | None, back: FlightLeg | None, stay: HotelOption | None) -> dict:
    return money.compute_budget(trip, out, back, stay).block


def _compare(trip: TripRequest, block: dict) -> dict:
    return {
        "trip_total": block["spent"],
        "remaining": block["remaining"],
        "within_budget": bool(block["within_budget"]),
    }


def _badges(key_by_id: dict[str, tuple], names: dict[str, Any]) -> dict[str, list[str]]:
    """`{id: [badge, ...]}` for the best entry of each badge (ties share it)."""
    badges: dict[str, list[str]] = {option_id: [] for option_id in key_by_id}
    for name, pick in names.items():
        values = {option_id: pick(option_id) for option_id in key_by_id}
        values = {k: v for k, v in values.items() if v is not None}
        if not values:
            continue
        best = min(values.values())
        for option_id, value in values.items():
            if value == best:
                badges[option_id].append(name)
    return badges


def _flight_options(
    direction: str,
    legs: dict[str, FlightLeg],
    trip: TripRequest,
    current: tuple[FlightLeg | None, FlightLeg | None, HotelOption | None],
) -> tuple[str | None, list[dict]]:
    out, back, stay = current
    picked = out if direction == "outbound" else back
    picked_id = flight_id(direction, picked) if picked is not None else None
    picked_total = float(picked.price) * trip.travellers if picked is not None else None

    badges = _badges(
        {i: () for i in legs},
        {
            "cheapest": lambda i: float(legs[i].price),
            "fastest": lambda i: (legs[i].duration_minutes, legs[i].stops),
        },
    )
    rows: list[dict] = []
    for option_id, leg in legs.items():
        replaced = (leg, back, stay) if direction == "outbound" else (out, leg, stay)
        price_total = float(leg.price) * trip.travellers
        rows.append(
            {
                "id": option_id,
                "direction": direction,
                "airline": leg.airline,
                "flight_number": leg.flight_number,
                "origin": leg.origin,
                "destination": leg.destination,
                "departure_time": leg.departure_time,
                "arrival_time": leg.arrival_time,
                "duration_minutes": leg.duration_minutes,
                "stops": leg.stops,
                "price_per_person": number(leg.price),
                "price_total": number(price_total),
                "currency": leg.currency,
                "source_url": leg.source_url,
                "selected": option_id == picked_id,
                "price_difference": (
                    number(round(price_total - picked_total, 2)) if picked_total is not None else None
                ),
                **_compare(trip, _total(trip, *replaced)),
                "badges": badges[option_id],
            }
        )
    rows.sort(key=lambda r: (r["price_total"], r["duration_minutes"], r["id"]))
    return picked_id, rows


def _hotel_options(
    hotels: dict[str, HotelOption],
    trip: TripRequest,
    current: tuple[FlightLeg | None, FlightLeg | None, HotelOption | None],
) -> tuple[str | None, list[dict]]:
    out, back, picked = current
    picked_id = hotel_id(picked) if picked is not None else None
    picked_total = float(picked.total_price) if picked is not None else None

    badges = _badges(
        {i: () for i in hotels},
        {
            "cheapest": lambda i: float(hotels[i].total_price),
            "top_rated": lambda i: (-hotels[i].rating) if hotels[i].rating is not None else None,
        },
    )
    rows: list[dict] = []
    for option_id, hotel in hotels.items():
        price_total = float(hotel.total_price)
        rows.append(
            {
                "id": option_id,
                "name": hotel.name,
                "address": hotel.address,
                "city": hotel.city,
                "stars": hotel.stars,
                "rating": hotel.rating,
                "board": hotel.board,
                "room_name": hotel.room_name,
                "refundable": hotel.refundable,
                "image_url": hotel.image_url,
                "map_url": hotel.map_url,
                "price_total": number(price_total),
                "price_per_night": number(round(price_total / max(trip.nights, 1), 2)),
                "currency": hotel.currency,
                "selected": option_id == picked_id,
                "price_difference": (
                    number(round(price_total - picked_total, 2)) if picked_total is not None else None
                ),
                **_compare(trip, _total(trip, out, back, hotel)),
                "badges": badges[option_id],
            }
        )
    rows.sort(key=lambda r: (r["price_total"], -(r["rating"] or 0), r["name"]))
    return picked_id, rows


def build_alternatives(trip: TripRequest, itinerary: dict, *, editable: bool) -> dict | None:
    """The `alternatives` block of `GET /api/workflows/{id}`, or None without any option."""
    options = Options(trip, itinerary)
    if not (options.outbound or options.inbound or options.hotels):
        return None
    current = selected(itinerary)
    out_id, out_rows = _flight_options("outbound", options.outbound, trip, current)
    in_id, in_rows = _flight_options("inbound", options.inbound, trip, current)
    hotel_selected, hotel_rows = _hotel_options(options.hotels, trip, current)
    return {
        "currency": trip.currency,
        "budget": number(trip.budget),
        "travellers": trip.travellers,
        "nights": trip.nights,
        "editable": bool(editable),
        "flights": {
            "outbound": {"selected_id": out_id, "options": out_rows},
            "inbound": {"selected_id": in_id, "options": in_rows},
        },
        "hotels": {"selected_id": hotel_selected, "options": hotel_rows},
    }
