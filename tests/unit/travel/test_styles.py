"""The three travel styles: what each one picks, and how the sentence carries it.

`cheapest` takes the cheapest of everything. `luxury` spends as much of the budget as it
allows (best hotel, then the most comfortable flights, within the budget) and falls back to the
cheapest when nothing fits. `balanced` is the behaviour that existed before styles.
"""

from __future__ import annotations

import pytest

from agentflow.agents.intake import _choose_style, run_intake
from agentflow.travel import money
from agentflow.travel.models import FlightLeg, HotelOption
from agentflow.travel.text import parse_style, quick_parse
from tests.unit.travel.conftest import DEPART, RETURN, make_trip, request_text


def leg(price, *, stops=0, minutes=160, departs="06:15", origin="DEL", dest="GOI", currency="INR", day=DEPART):
    return FlightLeg(
        origin=origin, destination=dest, departure_time=f"{day}T{departs}",
        arrival_time=f"{day}T09:00", airline="IndiGo", flight_number=f"6E {int(price)}",
        duration_minutes=minutes, stops=stops, price=float(price), currency=currency,
        source_url="https://www.google.com/travel/flights",
    )


def back(price, **kwargs):
    return leg(price, origin="GOI", dest="DEL", day=RETURN, **kwargs)


def hotel(name, total, rating=None, stars=None, currency="INR"):
    return HotelOption(
        hotel_id=name, name=name, city="Goa", address="x", total_price=float(total),
        currency=currency, offer_id=f"off_{name}", rating=rating, stars=stars,
        map_url="https://www.google.com/maps/search/?api=1&query=x",
    )


# The numbers of tests/fakes/travel.py: two travellers, a 60,000 budget.
OUTBOUND = [
    leg(5400, minutes=160, departs="06:15"),
    leg(6350, minutes=165, departs="09:40"),
    leg(7200, minutes=155, departs="13:05"),
    leg(5900, minutes=280, stops=1, departs="16:50"),
]
INBOUND = [
    back(6100, minutes=160, departs="19:30"),
    back(6450, minutes=165, departs="11:10"),
    back(6800, minutes=165, departs="15:20"),
    back(7600, minutes=155, departs="20:45"),
]
HOTELS = [
    hotel("Leela", 46000, rating=9.1, stars=5),
    hotel("Seaside", 18400, rating=8.4, stars=4),
    hotel("Palm Grove", 12000, rating=7.9, stars=3),
    hotel("Calangute Inn", 8600, rating=6.8, stars=2),
    hotel("Baga Rooms", 7200, rating=6.1, stars=2),
    hotel("Anjuna Villa", 22400, rating=8.8, stars=4),
    hotel("Mapusa Lodge", 10400, rating=None, stars=3),
]


def choose(style, *, budget=60000.0, outbound=OUTBOUND, inbound=INBOUND, hotels=HOTELS, **trip):
    return money.select(make_trip(style=style, budget=budget, **trip), outbound, inbound, hotels)


def spent(selection, travellers=2):
    legs = [l for l in (selection.outbound, selection.inbound) if l is not None]
    flights = sum(l.price for l in legs) * travellers
    return flights + (selection.hotel.total_price if selection.hotel else 0)


# --- cheapest ---------------------------------------------------------------------------


def test_cheapest_picks_the_cheapest_flight_each_way_and_the_cheapest_hotel():
    picked = choose("cheapest")
    assert picked.outbound.price == 5400
    assert picked.inbound.price == 6100
    assert picked.hotel.name == "Baga Rooms"
    assert spent(picked) == 30200


def test_cheapest_has_no_departure_time_preference():
    """Balanced prefers the earliest of the near-ties; cheapest takes the plain minimum."""
    outbound = [leg(5000, departs="14:00"), leg(5200, departs="07:00")]
    inbound = [back(6000, departs="12:00"), back(6200, departs="21:00")]
    cheapest = choose("cheapest", outbound=outbound, inbound=inbound)
    balanced = choose("balanced", outbound=outbound, inbound=inbound)
    assert (cheapest.outbound.price, cheapest.inbound.price) == (5000, 6000)
    assert (balanced.outbound.price, balanced.inbound.price) == (5200, 6200)


def test_cheapest_never_picks_a_zero_priced_or_foreign_currency_offer():
    outbound = [leg(0), leg(100, currency="USD"), leg(5400)]
    hotels = [hotel("Free", 0), hotel("Dollar", 50, currency="USD"), hotel("Real", 7200)]
    picked = choose("cheapest", outbound=outbound, hotels=hotels)
    assert picked.outbound.price == 5400
    assert picked.hotel.name == "Real"


def test_cheapest_over_budget_is_reported_not_hidden():
    picked = choose("cheapest", budget=10000.0)
    assert spent(picked) == 30200
    block = money.compute_budget(make_trip(budget=10000.0), picked.outbound, picked.inbound, picked.hotel).block
    assert block["within_budget"] is False


# --- balanced (unchanged) ------------------------------------------------------------------


def test_balanced_is_what_it_always_was():
    picked = choose("balanced")
    assert picked.outbound.price == 5400
    assert picked.inbound.price == 6100
    assert picked.hotel.name == "Seaside"


def test_a_trip_with_no_style_is_balanced():
    assert make_trip().style == "balanced"
    picked = money.select(make_trip(), OUTBOUND, INBOUND, HOTELS)
    assert picked.hotel.name == "Seaside"


# --- luxury -----------------------------------------------------------------------------------


def test_luxury_takes_the_best_hotel_that_fits_and_the_most_comfortable_flights():
    picked = choose("luxury")
    # Leela (46,000) cannot fit with any flights; the best hotel that can is the 4-star 8.8.
    assert picked.hotel.name == "Anjuna Villa"
    # Non-stop and shortest both ways, even though the fares are the highest.
    assert (picked.outbound.price, picked.inbound.price) == (7200, 7600)
    assert spent(picked) == 52000 <= 60000


def test_luxury_is_the_most_expensive_combination_that_fits_here():
    """With the fakes' prices the best hotel is also the dearest that fits, so the choice is
    also the most expensive affordable combination."""
    picked = choose("luxury")
    best = max(
        (
            (o.price + i.price) * 2 + h.total_price
            for o in OUTBOUND
            for i in INBOUND
            for h in HOTELS
            if (o.price + i.price) * 2 + h.total_price <= 60000
        )
    )
    assert spent(picked) == best


def test_luxury_with_a_big_budget_takes_the_top_hotel():
    picked = choose("luxury", budget=200000.0)
    assert picked.hotel.name == "Leela"
    assert (picked.outbound.price, picked.inbound.price) == (7200, 7600)


def test_luxury_prefers_fewer_stops_then_shorter_then_dearer():
    outbound = [leg(9000, stops=1, minutes=200), leg(5000, stops=0, minutes=170), leg(6000, stops=0, minutes=170)]
    inbound = [back(6100)]
    picked = choose("luxury", outbound=outbound, inbound=inbound, hotels=[hotel("Only", 10000)])
    assert picked.outbound.price == 6000  # non-stop, equally short, and the dearer of the two


def test_luxury_budget_limit_is_respected_exactly():
    # 23,000 for the cheapest flights; the hotel gets exactly what is left.
    hotels = [hotel("Fits exactly", 37000, stars=4), hotel("One rupee over", 37001, stars=5)]
    picked = choose("luxury", outbound=[leg(5400)], inbound=[back(6100)], hotels=hotels)
    assert picked.hotel.name == "Fits exactly"
    assert spent(picked) == 60000


def test_luxury_falls_back_to_the_cheapest_when_nothing_fits_and_says_so():
    picked = choose("luxury", budget=20000.0)
    assert picked.outbound.price == 5400
    assert picked.inbound.price == 6100
    assert picked.hotel.name == "Baga Rooms"
    assert money.LUXURY_FALLBACK_NOTE in picked.notes


def test_luxury_without_hotels_still_picks_flights():
    picked = choose("luxury", hotels=[])
    assert picked.hotel is None
    assert (picked.outbound.price, picked.inbound.price) == (7200, 7600)


def test_luxury_ignores_unusable_offers():
    hotels = [hotel("Free", 0, stars=5), hotel("Dollar", 100, stars=5, currency="USD"), hotel("Real", 9000, stars=3)]
    picked = choose("luxury", hotels=hotels)
    assert picked.hotel.name == "Real"


# --- a style is always one of the three ----------------------------------------------------------


@pytest.mark.parametrize("style", ["cheapest", "balanced", "luxury"])
def test_every_style_gives_a_consistent_budget(style):
    picked = choose(style)
    block = money.compute_budget(make_trip(style=style), picked.outbound, picked.inbound, picked.hotel).block
    assert block["spent"] == spent(picked)
    assert block["remaining"] == 60000 - spent(picked)


def test_an_unknown_style_is_treated_as_balanced():
    picked = money.select(make_trip(style="platinum"), OUTBOUND, INBOUND, HOTELS)
    assert picked.hotel.name == "Seaside"


# --- the sentence -------------------------------------------------------------------------------------


def with_style(clause: str) -> str:
    return request_text() + clause


@pytest.mark.parametrize(
    "clause, expected",
    [
        (" Style: cheapest.", "cheapest"),
        (" Style: budget-friendly.", "balanced"),
        (" Style: luxury.", "luxury"),
        (" style: LUXURY.", "luxury"),
    ],
)
def test_the_style_clause_is_read(clause, expected):
    assert quick_parse(with_style(clause))["style"] == expected
    assert parse_style(with_style(clause)) == (expected, True)


def test_a_sentence_without_the_clause_has_no_style_and_so_means_balanced():
    assert "style" not in quick_parse(request_text())
    assert parse_style(request_text()) == (None, False)


def test_the_style_clause_does_not_leak_into_the_interests():
    parsed = quick_parse(with_style(" Style: luxury."))
    assert parsed["interests"] == ["beaches", "seafood"]
    assert parsed["budget"] == 60000.0


def test_an_interest_called_luxury_does_not_set_the_style():
    text = request_text(interests="luxury, food")
    assert quick_parse(text)["interests"] == ["luxury", "food"]
    assert "style" not in quick_parse(text)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Plan the cheapest possible trip from Delhi to Goa", "cheapest"),
        ("I want a cheap holiday", "cheapest"),
        ("a luxury trip to Goa", "luxury"),
        ("somewhere five-star please", "luxury"),
        ("a budget-friendly week away", "balanced"),
    ],
)
def test_free_text_is_understood(text, expected):
    assert parse_style(text) == (expected, False)


def test_the_explicit_clause_beats_free_wording_and_the_model():
    text = request_text() + " Make it the cheapest possible. Style: luxury."
    assert _choose_style(text, "cheapest", "cheapest") == "luxury"


def test_the_model_reading_beats_the_code_fallback_but_not_the_clause():
    assert _choose_style("a trip", "luxury", None) == "luxury"
    assert _choose_style("a cheap trip", "balanced", "cheapest") == "balanced"
    assert _choose_style("a cheap trip", None, "cheapest") == "cheapest"
    assert _choose_style("a trip", "platinum", None) == "balanced"


@pytest.mark.parametrize(
    "clause, expected",
    [
        ("", "balanced"),
        (" Style: cheapest.", "cheapest"),
        (" Style: budget-friendly.", "balanced"),
        (" Style: luxury.", "luxury"),
        (" Make it the cheapest possible.", "cheapest"),
        (" We want a luxury trip.", "luxury"),
    ],
)
async def test_intake_puts_the_style_on_the_trip(make_ctx, clause, expected):
    ctx = make_ctx(agent="intake_agent", task_id=1, user_request=request_text() + clause)
    result = await run_intake(ctx)
    assert result.status == "success", result.warnings
    assert result.data["trip"]["style"] == expected


async def test_the_intake_schema_asks_for_the_style(make_ctx, fake_groq):
    await run_intake(make_ctx(agent="intake_agent", task_id=1))
    schema = fake_groq.structured_calls("trip_intake")[0]["response_format"]["json_schema"]["schema"]
    assert "style" in schema["properties"] and "style" in schema["required"]
