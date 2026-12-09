"""Budget arithmetic and the choices that follow from it. Code only, never a model.

Which flight, which hotel, and every total are decided here. A model that is
usually right about subtraction is wrong often enough to put a plan over
someone's budget without anyone noticing, so the model never sees a price and
never writes one.

Every figure in the budget block is computed by the engine's calculator and is
also emitted as a `Claim` carrying the expression, e.g. `(5400 + 6100) * 2 =
23000`. Verification re-evaluates each one and checks that the claim text
quotes the same number, which is why calculated figures are written plainly
(no thousands separators) in claim text.

Selection rules by the trip style (docs/TRAVEL_CONTRACT.md section 14.1). Only offers
priced in the trip currency and above zero are ever considered. `balanced` (the default):
  * flights: the cheapest outbound and the cheapest return, per person; when
    several fares are within 10% of the cheapest, the outbound that leaves
    earliest and the return that leaves latest win, so the trip is not
    shortened by a day for the sake of a few rupees;
  * hotel: the best-rated one whose total fits `budget - flights - 25% of the
    budget` (that quarter is held back for food, transport and activities),
    else the cheapest hotel;
  * an overrun is reported (`within_budget = false`), never hidden by dropping
    the item or quietly choosing something else.

`cheapest`: the cheapest flight offer in each direction (no departure-time
preference) and the cheapest hotel.

`luxury`: spend as much of the budget as it allows, with no daily reserve. Among all
flight-and-hotel combinations that fit the budget: the best hotel (stars, rating,
price), then the most comfortable flights (fewest stops, shortest, then the most
expensive). If nothing fits, the cheapest flights and hotel, with a note.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agentflow.agents.base import Claim
from agentflow.travel.calculator import calculate
from agentflow.travel.models import FlightLeg, HotelOption, TripRequest, clean_style
from agentflow.travel.text import amount, number, plain_number

#: Share of the total budget held back for daily spending when choosing a hotel.
DAILY_RESERVE_PERCENT = 25

#: Fares within this share of the cheapest count as "about the same price", and
#: the better departure time then decides.
FLIGHT_TIME_BAND_PERCENT = 10


class CalculationError(RuntimeError):
    """The calculator could not evaluate an expression it was given."""


def calc(expression: str) -> float | int:
    """Evaluate through the engine's calculator (never `eval`)."""
    outcome = calculate(expression)
    if outcome["status"] != "success":
        raise CalculationError(f"{expression}: {outcome.get('error')}")
    return outcome["result"]


def _operand(value: float | int) -> str:
    return plain_number(value)


def _wrap(expression: str, operands: list[float | int]) -> str:
    """Round to cents when any operand has a fractional part."""
    if all(float(v).is_integer() for v in operands):
        return expression
    return f"round({expression}, 2)"


@dataclass(frozen=True)
class Figure:
    """One calculated number, with the expression that produced it."""

    expression: str
    value: float | int

    @property
    def calculation(self) -> str:
        return f"{self.expression} = {plain_number(self.value)}"


def _figure(expression: str) -> Figure:
    return Figure(expression, calc(expression))


# --- selection --------------------------------------------------------------------


def _same_currency(value: str, currency: str) -> bool:
    return str(value or "").strip().upper() == currency.strip().upper()


def _leg_key(leg: FlightLeg) -> tuple:
    # Price first; then fewer stops, shorter flight, earlier departure, so the
    # choice is stable when two fares tie.
    return (float(leg.price), leg.stops, leg.duration_minutes, leg.departure_time)


#: Departures between these local times count as sensible; a 00:45 flight does not.
SOCIABLE_FROM = "05:30"
SOCIABLE_TO = "23:00"


def _sociable(leg: FlightLeg) -> bool:
    """True when the flight leaves at a sensible hour (departure_time is local ISO)."""
    clock = str(leg.departure_time)[11:16]
    return SOCIABLE_FROM <= clock <= SOCIABLE_TO


def pick_flight(
    legs: list[FlightLeg], currency: str, *, prefer: str | None = None
) -> FlightLeg | None:
    """The cheapest per-person leg priced in the trip's currency.

    `prefer="early"` / `"late"` breaks near-ties on departure time: among legs
    within `FLIGHT_TIME_BAND_PERCENT` of the cheapest that leave between
    `SOCIABLE_FROM` and `SOCIABLE_TO`, take the earliest (for an outbound) or the
    latest (for a return) departure.
    """
    usable = [l for l in legs if _same_currency(l.currency, currency) and float(l.price) > 0]
    if not usable:
        return None
    cheapest = min(usable, key=_leg_key)
    if prefer not in ("early", "late"):
        return cheapest

    ceiling = float(cheapest.price) * (100 + FLIGHT_TIME_BAND_PERCENT) / 100
    band = [l for l in usable if float(l.price) <= ceiling]
    # A red-eye is not a better time. If nothing in the band leaves at a sensible
    # hour, fall back to the whole band rather than to nothing.
    pool = [l for l in band if _sociable(l)] or band
    if prefer == "early":
        return min(pool, key=lambda l: (l.departure_time, _leg_key(l)))
    latest = max(l.departure_time for l in pool)
    return min((l for l in pool if l.departure_time == latest), key=_leg_key)


def _hotel_rank(hotel: HotelOption) -> tuple:
    # Best rating first (unrated last), then stars, then the lower price.
    return (
        -(hotel.rating if hotel.rating is not None else -1.0),
        -(hotel.stars if hotel.stars is not None else -1.0),
        float(hotel.total_price),
        hotel.name,
    )


def pick_hotel(
    hotels: list[HotelOption],
    *,
    budget: float,
    flights_total: float | int,
    currency: str,
) -> tuple[HotelOption | None, list[str]]:
    """The best-rated hotel that fits, else the cheapest; plus notes on why."""
    usable = [
        h for h in hotels if _same_currency(h.currency, currency) and float(h.total_price) > 0
    ]
    notes: list[str] = []
    if len(usable) < len(hotels):
        notes.append(
            f"{len(hotels) - len(usable)} hotel(s) priced in another currency than "
            f"{currency} were left out of the budget."
        )
    if not usable:
        return None, notes

    ceiling = calc(
        f"{_operand(budget)} - {_operand(flights_total)} - "
        f"({_operand(budget)} * {DAILY_RESERVE_PERCENT} / 100)"
    )
    fitting = [h for h in usable if float(h.total_price) <= float(ceiling)]
    if fitting:
        return min(fitting, key=_hotel_rank), notes

    cheapest = min(usable, key=lambda h: (float(h.total_price), -(h.rating or 0.0), h.name))
    notes.append(
        f"No hotel fits the budget after flights and the {DAILY_RESERVE_PERCENT}% held back "
        f"for daily spending; the cheapest ({cheapest.name}) was chosen."
    )
    return cheapest, notes


# --- the budget block ---------------------------------------------------------------


@dataclass
class BudgetResult:
    block: dict
    claims: list[Claim] = field(default_factory=list)
    figures: dict[str, Figure] = field(default_factory=dict)


def compute_budget(
    trip: TripRequest,
    outbound: FlightLeg | None,
    inbound: FlightLeg | None,
    hotel: HotelOption | None,
) -> BudgetResult:
    """The section-3 budget block, with a calculation claim for each figure.

    `flights = (outbound.price + inbound.price) x travellers`, counting only
    the directions that exist. `daily_allowance = remaining / days` for food,
    local transport and activities. It is what is left, not a price estimate.
    """
    cur = trip.currency
    figures: dict[str, Figure] = {}
    claims: list[Claim] = []

    def record(key: str, figure: Figure, text: str) -> None:
        figures[key] = figure
        claims.append(Claim(text=text, calculation=figure.calculation, verified=True))

    prices = [float(l.price) for l in (outbound, inbound) if l is not None]
    if prices:
        inner = " + ".join(_operand(p) for p in prices)
        multiplied = f"({inner}) * {trip.travellers}" if len(prices) > 1 else f"{inner} * {trip.travellers}"
        flights = _figure(_wrap(multiplied, prices))
        record(
            "flights",
            flights,
            f"Flights for {trip.travellers} traveller{'s' if trip.travellers != 1 else ''} cost "
            f"{cur} {plain_number(flights.value)} in total",
        )
        flights_value = flights.value
    else:
        flights_value = 0

    hotel_value = float(hotel.total_price) if hotel is not None else 0

    parts = [flights_value, hotel_value]
    spent = _figure(_wrap(f"{_operand(flights_value)} + {_operand(hotel_value)}", parts))
    record("spent", spent, f"Flights and hotel together cost {cur} {plain_number(spent.value)}")

    remaining = _figure(
        _wrap(f"{_operand(trip.budget)} - {_operand(spent.value)}", [trip.budget, spent.value])
    )
    record(
        "remaining",
        remaining,
        f"The budget of {cur} {plain_number(trip.budget)} leaves {cur} "
        f"{plain_number(remaining.value)} after flights and hotel",
    )

    allowance = _figure(f"round({_operand(remaining.value)} / {trip.days}, 2)")
    record(
        "daily_allowance",
        allowance,
        f"That leaves {cur} {plain_number(allowance.value)} a day over {trip.days} days "
        "for food, local transport and activities",
    )

    block = {
        "currency": cur,
        "total_budget": number(trip.budget),
        "flights": number(flights_value),
        "hotel": number(hotel_value),
        "spent": number(spent.value),
        "remaining": number(remaining.value),
        "nights": trip.nights,
        "daily_allowance": number(allowance.value),
        "within_budget": float(remaining.value) >= 0,
    }
    return BudgetResult(block=block, claims=claims, figures=figures)


@dataclass(frozen=True)
class Selection:
    outbound: FlightLeg | None
    inbound: FlightLeg | None
    hotel: HotelOption | None
    notes: list[str]


def usable_legs(legs: list[FlightLeg], currency: str) -> list[FlightLeg]:
    """Legs priced in the trip currency and above zero: the only ones ever chosen."""
    return [l for l in legs if _same_currency(l.currency, currency) and float(l.price) > 0]


def usable_hotels(hotels: list[HotelOption], currency: str) -> list[HotelOption]:
    return [
        h for h in hotels if _same_currency(h.currency, currency) and float(h.total_price) > 0
    ]


def _currency_notes(
    trip: TripRequest,
    outbound_legs: list[FlightLeg],
    inbound_legs: list[FlightLeg],
    outbound: FlightLeg | None,
    inbound: FlightLeg | None,
) -> list[str]:
    notes: list[str] = []
    for legs, picked, label in (
        (outbound_legs, outbound, "outbound"),
        (inbound_legs, inbound, "return"),
    ):
        if legs and picked is None:
            notes.append(
                f"No {label} flight was priced in {trip.currency}, so none was used in the budget."
            )
    return notes


def _flights_total(
    trip: TripRequest, outbound: FlightLeg | None, inbound: FlightLeg | None
) -> float | int:
    prices = [float(l.price) for l in (outbound, inbound) if l is not None]
    if not prices:
        return 0
    return calc(f"({' + '.join(_operand(p) for p in prices)}) * {trip.travellers}")


def _hotel_currency_note(hotels: list[HotelOption], currency: str) -> list[str]:
    left_out = len(hotels) - len(usable_hotels(hotels, currency))
    if left_out <= 0:
        return []
    return [
        f"{left_out} hotel(s) priced in another currency than {currency} were left out of the budget."
    ]


def _select_balanced(
    trip: TripRequest,
    outbound_legs: list[FlightLeg],
    inbound_legs: list[FlightLeg],
    hotels: list[HotelOption],
) -> Selection:
    """The default: cheapest fares (with the departure-time preference), best-rated hotel that fits."""
    outbound = pick_flight(outbound_legs, trip.currency, prefer="early")
    inbound = pick_flight(inbound_legs, trip.currency, prefer="late")
    notes = _currency_notes(trip, outbound_legs, inbound_legs, outbound, inbound)
    hotel, hotel_notes = pick_hotel(
        hotels,
        budget=trip.budget,
        flights_total=_flights_total(trip, outbound, inbound),
        currency=trip.currency,
    )
    return Selection(outbound, inbound, hotel, notes + hotel_notes)


def _cheapest_hotel(hotels: list[HotelOption]) -> HotelOption | None:
    if not hotels:
        return None
    return min(hotels, key=lambda h: (float(h.total_price), -(h.rating or 0.0), h.name))


def _select_cheapest(
    trip: TripRequest,
    outbound_legs: list[FlightLeg],
    inbound_legs: list[FlightLeg],
    hotels: list[HotelOption],
) -> Selection:
    """The cheapest flight offer in each direction and the cheapest hotel. No time preference."""
    outbound = pick_flight(outbound_legs, trip.currency)
    inbound = pick_flight(inbound_legs, trip.currency)
    notes = _currency_notes(trip, outbound_legs, inbound_legs, outbound, inbound)
    notes += _hotel_currency_note(hotels, trip.currency)
    return Selection(outbound, inbound, _cheapest_hotel(usable_hotels(hotels, trip.currency)), notes)


def _hotel_luxury_key(hotel: HotelOption | None) -> tuple:
    if hotel is None:
        return ()
    # Best first: stars, then guest rating (unrated last), then the higher price.
    return (
        -(hotel.stars if hotel.stars is not None else -1.0),
        -(hotel.rating if hotel.rating is not None else -1.0),
        -float(hotel.total_price),
        hotel.name,
    )


#: Said once when the luxury style cannot be afforded at all.
LUXURY_FALLBACK_NOTE = (
    "Even the cheapest flights and hotel are over the budget; the cheapest were chosen."
)


def _select_luxury(
    trip: TripRequest,
    outbound_legs: list[FlightLeg],
    inbound_legs: list[FlightLeg],
    hotels: list[HotelOption],
) -> Selection:
    """Spend as much of the budget as it allows (no daily reserve).

    Among every flight-and-hotel combination whose total is within the budget: the best
    hotel (stars, then rating, then price), then for that hotel the most comfortable
    flights (fewest stops, shortest total duration, then the most expensive, then the
    earliest departure). If even the cheapest combination does not fit, the cheapest
    flights and hotel are chosen and a note says so.
    """
    outs = usable_legs(outbound_legs, trip.currency)
    ins = usable_legs(inbound_legs, trip.currency)
    stays = usable_hotels(hotels, trip.currency)
    notes = _currency_notes(
        trip, outbound_legs, inbound_legs, outs[0] if outs else None, ins[0] if ins else None
    )
    notes += _hotel_currency_note(hotels, trip.currency)

    budget = round(float(trip.budget), 2)

    def flights_cost(out: FlightLeg | None, back: FlightLeg | None) -> float:
        paid = sum(float(l.price) for l in (out, back) if l is not None)
        return round(paid * trip.travellers, 2)

    # Every combination that stays within the budget, with what its flights cost.
    feasible: list[tuple[FlightLeg | None, FlightLeg | None, HotelOption | None, float]] = []
    for stay in stays or [None]:
        stay_cost = float(stay.total_price) if stay is not None else 0.0
        for out in outs or [None]:
            for back in ins or [None]:
                cost = flights_cost(out, back)
                if round(cost + stay_cost, 2) <= budget:
                    feasible.append((out, back, stay, cost))

    if not feasible:
        cheapest = _select_cheapest(trip, outbound_legs, inbound_legs, hotels)
        return Selection(
            cheapest.outbound, cheapest.inbound, cheapest.hotel, notes + [LUXURY_FALLBACK_NOTE]
        )

    stays_that_fit = {id(c[2]): c[2] for c in feasible}.values()
    best_stay = min(stays_that_fit, key=_hotel_luxury_key)
    candidates = [c for c in feasible if c[2] is best_stay]
    out, back, stay, _cost = min(
        candidates,
        key=lambda c: (
            sum(l.stops for l in (c[0], c[1]) if l is not None),
            sum(l.duration_minutes for l in (c[0], c[1]) if l is not None),
            -c[3],
            c[0].departure_time if c[0] is not None else "",
            c[1].departure_time if c[1] is not None else "",
        ),
    )
    return Selection(out, back, stay, notes)


def select(
    trip: TripRequest,
    outbound_legs: list[FlightLeg],
    inbound_legs: list[FlightLeg],
    hotels: list[HotelOption],
) -> Selection:
    """Choose the flight pair and the hotel under the trip style (see the module docstring)."""
    style = clean_style(getattr(trip, "style", None))
    if style == "cheapest":
        return _select_cheapest(trip, outbound_legs, inbound_legs, hotels)
    if style == "luxury":
        return _select_luxury(trip, outbound_legs, inbound_legs, hotels)
    return _select_balanced(trip, outbound_legs, inbound_legs, hotels)


def over_budget_text(trip: TripRequest, remaining: float | int) -> str:
    return f"The plan is over budget by {amount(trip.currency, abs(float(remaining)))}."
