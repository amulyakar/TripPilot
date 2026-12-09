"""Assemble the day-by-day itinerary, from a model's arrangement or without one.

The model's whole job is to decide which listed place goes in which slot of
which day, and to write a short title and note. Everything else is built here:
the flights and hotel items, the arrival and departure constraints, venue names,
dates and weather. The model refers to a place only by its index in the list it
was given, and an index that does not exist is rejected, so it cannot invent a
venue. Notes that quote a price are blanked: the model never states money.

`build_days` accepts the model's raw output, or None. When the output is junk
or missing for some days, a deterministic round-robin of sights and food fills
the gap, so a model outage degrades the plan instead of stopping it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from agentflow.travel.models import FlightLeg, HotelOption, Place, TripRequest, WeatherDay
from agentflow.travel.text import PRICE_IN_TEXT, clean, hhmm, parse_stamp

#: Said once on a plan whose days were arranged by rule instead of by the model's suggestion.
STANDARD_LAYOUT_NOTE = (
    "The day plan uses our standard layout (sights and meals spread evenly across the days)."
)

SLOTS = ("morning", "afternoon", "evening")
_SLOT_HOURS = {"morning": (6.0, 12.0), "afternoon": (12.0, 17.0), "evening": (17.0, 23.0)}
_SLOT_RANK = {"morning": 0, "afternoon": 1, "evening": 2, "transit": -1}

#: Time to reach the hotel after landing, and to reach the airport before departing.
ARRIVAL_BUFFER_HOURS = 1.5
DEPARTURE_BUFFER_HOURS = 3.5

MAX_ITEMS_PER_DAY = 4
MAX_TITLE = 80
MAX_NOTE = 160


@dataclass
class Arranged:
    """One activity placed in a day, before it is rendered into the payload."""

    slot: str
    kind: str  # "sight" | "food" | "free"
    title: str = ""
    note: str = ""
    place_index: int | None = None


@dataclass
class BuiltDays:
    days: list[dict]
    warnings: list[str] = field(default_factory=list)
    used_model: bool = False
    #: Indices (into the places list) of every place that made it into the plan.
    used_places: list[int] = field(default_factory=list)


# --- which slots exist on which day -------------------------------------------------


def _hours_between(stamp: Any, day: date) -> float | None:
    parsed = parse_stamp(stamp)
    if parsed is None:
        return None
    return (parsed.date() - day).days * 24 + parsed.hour + parsed.minute / 60


def available_slots(
    trip: TripRequest, outbound: FlightLeg | None, inbound: FlightLeg | None
) -> dict[int, list[str]]:
    """Slots a traveller can actually use, by day number.

    Day 1 starts after landing (plus a buffer); the last day ends before the
    trip to the airport. Without a flight there is nothing to constrain.
    """
    start = date.fromisoformat(trip.depart_date)
    slots: dict[int, list[str]] = {}
    for day in range(1, trip.days + 1):
        current = start + timedelta(days=day - 1)
        usable = list(SLOTS)
        if day == 1 and outbound is not None:
            landed = _hours_between(outbound.arrival_time, current)
            if landed is not None:
                usable = [s for s in usable if _SLOT_HOURS[s][1] > landed + ARRIVAL_BUFFER_HOURS]
        if day == trip.days and inbound is not None:
            leaves = _hours_between(inbound.departure_time, current)
            if leaves is not None:
                usable = [s for s in usable if _SLOT_HOURS[s][0] <= leaves - DEPARTURE_BUFFER_HOURS]
        slots[day] = usable
    return slots


# --- validating what the model returned ----------------------------------------------


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def validate_model_days(
    raw: Any,
    places: list[Place],
    n_days: int,
    slots_by_day: dict[int, list[str]],
) -> tuple[dict[int, list[Arranged]], dict[int, str], list[str]]:
    """Keep what is valid in the model's arrangement and count what is not.

    Returns `(arranged_by_day, titles_by_day, issues)`. A day with no valid
    item is absent from the first two, so the caller fills it deterministically.
    """
    arranged: dict[int, list[Arranged]] = {}
    titles: dict[int, str] = {}
    issues: list[str] = []
    used: set[int] = set()
    rejected = {"index": 0, "slot": 0, "duplicate": 0, "other": 0, "price": 0}

    days = raw.get("days") if isinstance(raw, dict) else None
    if not isinstance(days, list):
        return arranged, titles, []  # nothing usable: the caller says so, once

    for entry in days:
        if not isinstance(entry, dict):
            rejected["other"] += 1
            continue
        day = _int_or_none(entry.get("day"))
        if day is None or not 1 <= day <= n_days or day in arranged:
            rejected["other"] += 1
            continue

        items: list[Arranged] = []
        for item in entry.get("items") if isinstance(entry.get("items"), list) else []:
            if not isinstance(item, dict) or len(items) >= MAX_ITEMS_PER_DAY:
                rejected["other"] += 1
                continue
            slot, kind = item.get("slot"), item.get("kind")
            if slot not in slots_by_day.get(day, []):
                rejected["slot"] += 1
                continue
            if kind not in {"sight", "food", "free"}:
                rejected["other"] += 1
                continue

            note = clean(item.get("note"), MAX_NOTE)
            if note and PRICE_IN_TEXT.search(note):
                rejected["price"] += 1
                note = ""

            if kind == "free":
                title = clean(item.get("title"), MAX_TITLE)
                if not title or PRICE_IN_TEXT.search(title):
                    title = "Free time"
                items.append(Arranged(slot, "free", title, note, None))
                continue

            index = _int_or_none(item.get("place_index"))
            wanted = "food" if kind == "food" else "sight"
            if index is None or not 0 <= index < len(places):
                rejected["index"] += 1
                continue
            if (places[index].kind == "food") != (wanted == "food"):
                rejected["index"] += 1
                continue
            if index in used:
                rejected["duplicate"] += 1
                continue
            used.add(index)
            items.append(Arranged(slot, kind, "", note, index))

        if items:
            arranged[day] = items
            title = clean(entry.get("title"), MAX_TITLE)
            if title and not PRICE_IN_TEXT.search(title):
                titles[day] = title

    if rejected["index"]:
        issues.append(
            f"{rejected['index']} suggested stop(s) could not be matched to a real place "
            "and were left out."
        )
    if rejected["duplicate"]:
        issues.append(f"{rejected['duplicate']} repeated stop(s) were left out.")
    if rejected["slot"]:
        issues.append(
            f"{rejected['slot']} suggested stop(s) did not fit around the flight times "
            "and were left out."
        )
    if rejected["price"]:
        issues.append(f"{rejected['price']} note(s) that quoted a price were removed.")
    return arranged, titles, issues


# --- the deterministic arrangement ---------------------------------------------------


def fallback_day(
    slots: list[str],
    places: list[Place],
    used: set[int],
    cursors: dict[str, int],
) -> list[Arranged]:
    """Round-robin sights and food into the slots of one day.

    Morning and afternoon take a sight, evening takes a meal. A place is reused
    only once every place of that kind has been used.
    """
    sights = [i for i, p in enumerate(places) if p.kind != "food"]
    meals = [i for i, p in enumerate(places) if p.kind == "food"]
    taken_today: set[int] = set()
    items: list[Arranged] = []

    def take(pool: list[int], key: str) -> int | None:
        if not pool:
            return None
        for offset in range(len(pool)):
            candidate = pool[(cursors[key] + offset) % len(pool)]
            if candidate not in used and candidate not in taken_today:
                cursors[key] = (cursors[key] + offset + 1) % len(pool)
                return candidate
        for offset in range(len(pool)):  # everything used once: allow a repeat
            candidate = pool[(cursors[key] + offset) % len(pool)]
            if candidate not in taken_today:
                cursors[key] = (cursors[key] + offset + 1) % len(pool)
                return candidate
        return None

    for slot in slots:
        kind = "food" if slot == "evening" else "sight"
        index = take(meals if kind == "food" else sights, kind)
        if index is None:
            continue
        taken_today.add(index)
        items.append(Arranged(slot, kind, "", "", index))
    return items


def _place_note(place: Place) -> str:
    bits = [clean(place.cuisine, 30), clean(place.category, 30)]
    text = " ".join(b for b in bits if b).strip()
    return text[:1].upper() + text[1:] + "." if text else ""


def _item_title(arranged: Arranged, place: Place | None) -> str:
    if place is None:
        return arranged.title or "Free time"
    name = clean(place.name, 70)
    if arranged.kind == "food":
        meal = {"morning": "Breakfast", "afternoon": "Lunch"}.get(arranged.slot, "Dinner")
        return f"{meal} at {name}"
    return f"Visit {name}"


# --- fixed items ---------------------------------------------------------------------


def flight_item(leg: FlightLeg) -> dict:
    return {
        "slot": "transit",
        "kind": "flight",
        "title": f"Fly {leg.origin} to {leg.destination}, {clean(leg.airline, 40)} {clean(leg.flight_number, 12)}",
        "note": f"Departs {hhmm(leg.departure_time)}, arrives {hhmm(leg.arrival_time)}.",
        "place": None,
    }


def hotel_item(hotel: HotelOption, *, check_in: bool, late: bool = False) -> dict:
    board = clean(hotel.board, 60)
    if check_in and board:
        note = (
            "Breakfast is included in the rate."
            if "breakfast" in board.lower()
            else f"Rate basis: {board}."
        )
    else:
        note = ""
    return {
        "slot": ("evening" if late else "afternoon") if check_in else "morning",
        "kind": "hotel",
        "title": f"{'Check in at' if check_in else 'Check out of'} {clean(hotel.name, 70)}",
        "note": note,
        "place": None,
    }


# --- assembling the payload ------------------------------------------------------------


def build_days(
    trip: TripRequest,
    outbound: FlightLeg | None,
    inbound: FlightLeg | None,
    hotel: HotelOption | None,
    places: list[Place],
    weather: list[WeatherDay],
    model_raw: Any = None,
) -> BuiltDays:
    """The `days` array of the itinerary payload."""
    n_days = trip.days
    start = date.fromisoformat(trip.depart_date)
    slots_by_day = available_slots(trip, outbound, inbound)
    warnings: list[str] = []

    arranged: dict[int, list[Arranged]] = {}
    titles: dict[int, str] = {}
    used_model = False
    if model_raw is not None:
        arranged, titles, issues = validate_model_days(model_raw, places, n_days, slots_by_day)
        warnings.extend(issues)
        used_model = bool(arranged)

    used: set[int] = {a.place_index for items in arranged.values() for a in items if a.place_index is not None}
    cursors = {"food": 0, "sight": 0}
    filled = [d for d in range(1, n_days + 1) if d not in arranged]
    if places:
        for day in filled:
            items = fallback_day(slots_by_day[day], places, used, cursors)
            if items:
                arranged[day] = items
                used.update(a.place_index for a in items if a.place_index is not None)
    if model_raw is not None and used_model and filled:
        warnings.append(
            f"Day(s) {', '.join(map(str, filled))} use our standard layout "
            "(sights and meals spread evenly across the day)."
        )

    weather_by_date = {w.date: w.to_dict() for w in weather}
    days: list[dict] = []
    used_places: list[int] = []
    city = clean(trip.destination_city, 60)

    for day in range(1, n_days + 1):
        current = (start + timedelta(days=day - 1)).isoformat()
        items: list[dict] = []
        if day == 1 and outbound is not None:
            items.append(flight_item(outbound))

        body: list[tuple[int, int, dict]] = []  # (slot rank, order, item)
        if hotel is not None and day == 1:
            landed = _hours_between(outbound.arrival_time, start) if outbound else None
            body.append((_SLOT_RANK["afternoon"], 0, hotel_item(hotel, check_in=True, late=landed is not None and landed >= 16.5)))
        if hotel is not None and day == n_days:
            body.append((_SLOT_RANK["morning"], 0, hotel_item(hotel, check_in=False)))

        day_items = arranged.get(day, [])
        for order, arr in enumerate(day_items, start=1):
            place = places[arr.place_index] if arr.place_index is not None else None
            if place is not None:
                used_places.append(arr.place_index)  # type: ignore[arg-type]
            body.append(
                (
                    _SLOT_RANK[arr.slot],
                    order,
                    {
                        "slot": arr.slot,
                        "kind": arr.kind,
                        "title": _item_title(arr, place),
                        "note": arr.note or (_place_note(place) if place is not None else ""),
                        "place": place.to_dict() if place is not None else None,
                    },
                )
            )

        if not day_items and not places and slots_by_day[day]:
            body.append(
                (
                    _SLOT_RANK[slots_by_day[day][0]],
                    1,
                    {
                        "slot": slots_by_day[day][0],
                        "kind": "free",
                        "title": "Free time",
                        "note": "No restaurants or sights were available for this destination.",
                        "place": None,
                    },
                )
            )

        items.extend(item for _rank, _order, item in sorted(body, key=lambda b: (b[0], b[1])))
        if day == n_days and inbound is not None:
            items.append(flight_item(inbound))

        sight = next((a for a in day_items if a.kind == "sight" and a.place_index is not None), None)
        if day in titles:
            title = titles[day]
        elif day == 1:
            title = f"Arrive in {city}"
        elif day == n_days:
            title = f"Last day in {city}"
        elif sight is not None:
            title = f"Explore {clean(places[sight.place_index].name, 60)}"  # type: ignore[index]
        else:
            title = f"Day {day} in {city}"

        days.append(
            {
                "day": day,
                "date": current,
                "title": title,
                "weather": weather_by_date.get(current),
                "items": items,
            }
        )

    return BuiltDays(days=days, warnings=warnings, used_model=used_model, used_places=used_places)
