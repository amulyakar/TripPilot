import pytest

from agentflow.agents.verification import _check_calculation
from agentflow.travel import money
from agentflow.travel.models import FlightLeg, HotelOption
from tests.unit.travel.conftest import DEPART, make_trip


def leg(price, *, currency="INR", stops=0, minutes=160, departs="06:15", origin="DEL", dest="GOI"):
    return FlightLeg(
        origin=origin, destination=dest, departure_time=f"{DEPART}T{departs}",
        arrival_time=f"{DEPART}T09:00", airline="IndiGo", flight_number="6E 1",
        duration_minutes=minutes, stops=stops, price=float(price), currency=currency,
        source_url="https://www.google.com/travel/flights",
    )


def hotel(name, total, rating=None, stars=None, currency="INR"):
    return HotelOption(
        hotel_id=name, name=name, city="Goa", address="x", total_price=float(total),
        currency=currency, offer_id=f"off_{name}", rating=rating, stars=stars,
        map_url="https://www.google.com/maps/search/?api=1&query=x",
    )


# --- selection ---------------------------------------------------------------------


def test_cheapest_flight_is_chosen_per_direction():
    assert money.pick_flight([leg(7200), leg(5400), leg(6100)], "INR").price == 5400


def test_a_fare_tie_prefers_fewer_stops_then_the_shorter_flight():
    a, b = leg(5000, stops=1, minutes=200), leg(5000, stops=0, minutes=300)
    assert money.pick_flight([a, b], "INR") is b


def test_flights_in_another_currency_are_not_used():
    assert money.pick_flight([leg(100, currency="USD")], "INR") is None


def test_near_ties_prefer_the_earliest_outbound_and_the_latest_return():
    # A real run picked a 19:20 arrival and an 08:10 return over fares a few
    # rupees dearer, which threw away two days of a four-night trip.
    outbound = [leg(9765, departs="19:20"), leg(9765, departs="17:10"), leg(10200, departs="07:00")]
    assert money.pick_flight(outbound, "INR", prefer="early").departure_time.endswith("07:00")
    returns = [leg(10037, departs="08:10"), leg(10037, departs="22:30"), leg(10352, departs="14:00")]
    assert money.pick_flight(returns, "INR", prefer="late").departure_time.endswith("22:30")


def test_a_red_eye_is_not_a_better_time():
    # A real run picked a 00:45 outbound because it was the "earliest" in the band.
    outbound = [leg(6430, departs="00:45"), leg(6430, departs="06:10"), leg(6500, departs="19:00")]
    assert money.pick_flight(outbound, "INR", prefer="early").departure_time.endswith("06:10")
    returns = [leg(4738, departs="23:50"), leg(4738, departs="21:40"), leg(4800, departs="08:00")]
    assert money.pick_flight(returns, "INR", prefer="late").departure_time.endswith("21:40")


def test_when_every_fare_in_the_band_is_a_red_eye_the_band_is_still_used():
    legs = [leg(5000, departs="00:30"), leg(5000, departs="02:15")]
    assert money.pick_flight(legs, "INR", prefer="early").departure_time.endswith("00:30")


def test_a_fare_outside_the_ten_percent_band_is_not_worth_the_better_time():
    legs = [leg(5000, departs="19:00"), leg(5600, departs="06:00")]  # 12% dearer
    assert money.pick_flight(legs, "INR", prefer="early").departure_time.endswith("19:00")


def test_without_a_preference_the_cheapest_still_wins():
    legs = [leg(5000, departs="19:00"), leg(5100, departs="06:00")]
    assert money.pick_flight(legs, "INR").price == 5000


def test_best_rated_hotel_that_fits_is_chosen():
    hotels = [
        hotel("Palace", 46000, rating=9.1),
        hotel("Seaside", 18400, rating=8.4),
        hotel("Budget", 8600, rating=6.8),
    ]
    # 60000 - 23000 - 25% of 60000 = 22000
    chosen, notes = money.pick_hotel(hotels, budget=60000, flights_total=23000, currency="INR")
    assert chosen.name == "Seaside"
    assert notes == []


def test_the_daily_reserve_is_a_quarter_of_the_budget():
    hotels = [hotel("Fits", 22000, rating=7.0), hotel("Just over", 22001, rating=9.0)]
    chosen, _ = money.pick_hotel(hotels, budget=60000, flights_total=23000, currency="INR")
    assert chosen.name == "Fits"


def test_unrated_hotels_rank_below_rated_ones():
    hotels = [hotel("Unrated", 5000), hotel("Rated", 9000, rating=5.0)]
    chosen, _ = money.pick_hotel(hotels, budget=60000, flights_total=0, currency="INR")
    assert chosen.name == "Rated"


def test_stars_break_a_rating_tie_then_price():
    hotels = [
        hotel("Cheap three", 5000, rating=8.0, stars=3),
        hotel("Four star", 9000, rating=8.0, stars=4),
    ]
    assert money.pick_hotel(hotels, budget=60000, flights_total=0, currency="INR")[0].name == "Four star"


def test_nothing_fits_falls_back_to_the_cheapest_and_says_so():
    hotels = [hotel("Pricey", 40000, rating=9.0), hotel("Cheapest", 30000, rating=6.0)]
    chosen, notes = money.pick_hotel(hotels, budget=60000, flights_total=23000, currency="INR")
    assert chosen.name == "Cheapest"
    assert any("cheapest" in n.lower() for n in notes)


def test_a_hotel_in_another_currency_is_left_out_and_reported():
    chosen, notes = money.pick_hotel(
        [hotel("Dollar", 100, currency="USD")], budget=60000, flights_total=0, currency="INR"
    )
    assert chosen is None
    assert any("another currency" in n for n in notes)


def test_no_hotels_means_no_choice():
    assert money.pick_hotel([], budget=60000, flights_total=0, currency="INR")[0] is None


# --- the budget block ------------------------------------------------------------------


def test_budget_block_matches_the_contract_example():
    trip = make_trip()
    result = money.compute_budget(trip, leg(5400), leg(6100, origin="GOI", dest="DEL"), hotel("Seaside", 18400, rating=8.4))
    assert result.block == {
        "currency": "INR",
        "total_budget": 60000,
        "flights": 23000,
        "hotel": 18400,
        "spent": 41400,
        "remaining": 18600,
        "nights": 4,
        "daily_allowance": 3720,
        "within_budget": True,
    }


def test_flights_count_both_directions_for_every_traveller():
    trip = make_trip(travellers=3)
    result = money.compute_budget(trip, leg(1000), leg(2000), None)
    assert result.block["flights"] == 9000
    assert result.block["hotel"] == 0


def test_every_figure_has_a_calculation_claim_that_verification_accepts():
    trip = make_trip()
    result = money.compute_budget(trip, leg(5400), leg(6100), hotel("Seaside", 18400))
    assert set(result.figures) == {"flights", "spent", "remaining", "daily_allowance"}
    for claim in result.claims:
        assert claim.calculation and claim.source_number is None
        issues: list[str] = []
        assert _check_calculation(claim, issues), (claim.text, claim.calculation, issues)
        assert issues == []


def test_claim_text_quotes_the_calculated_result_without_separators():
    trip = make_trip()
    result = money.compute_budget(trip, leg(5400), leg(6100), hotel("Seaside", 18400))
    flights_claim = result.claims[0]
    assert "23000" in flights_claim.text and "23,000" not in flights_claim.text
    assert flights_claim.calculation == "(5400 + 6100) * 2 = 23000"


def test_fractional_prices_round_to_cents_and_still_verify():
    trip = make_trip(budget=50000.0)
    result = money.compute_budget(trip, leg(5400.55), leg(6100.1), hotel("Seaside", 18400.25))
    assert result.block["flights"] == 23001.3
    assert result.block["spent"] == 41401.55
    for claim in result.claims:
        issues: list[str] = []
        assert _check_calculation(claim, issues), (claim.calculation, issues)


def test_an_overrun_is_reported_not_hidden():
    trip = make_trip(budget=30000.0)
    result = money.compute_budget(trip, leg(5400), leg(6100), hotel("Seaside", 18400))
    assert result.block["within_budget"] is False
    assert result.block["remaining"] == -11400
    for claim in result.claims:
        issues: list[str] = []
        assert _check_calculation(claim, issues), (claim.calculation, issues)


def test_missing_flights_and_hotel_leave_the_whole_budget():
    result = money.compute_budget(make_trip(), None, None, None)
    assert result.block["spent"] == 0
    assert result.block["remaining"] == 60000
    assert result.block["daily_allowance"] == 12000
    assert "flights" not in result.figures


def test_select_applies_the_rules_together():
    trip = make_trip()
    selection = money.select(
        trip,
        [leg(7200), leg(5400)],
        [leg(6100, origin="GOI", dest="DEL"), leg(6800, origin="GOI", dest="DEL")],
        [hotel("Palace", 46000, rating=9.1), hotel("Seaside", 18400, rating=8.4)],
    )
    assert selection.outbound.price == 5400
    assert selection.inbound.price == 6100
    assert selection.hotel.name == "Seaside"


def test_calculator_errors_are_surfaced():
    with pytest.raises(money.CalculationError):
        money.calc("__import__('os')")
