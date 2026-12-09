"""The alternatives list, and the deterministic rewrite of a plan when the choice changes.

Pure code: options in, comparison out; days in, days out. No database, no provider, no model.
"""

from __future__ import annotations

import pytest

from agentflow.orchestrator.review import STOPS_REMOVED_NOTE, patch_days
from agentflow.travel import alternatives, builder, money
from agentflow.travel.models import Place, WeatherDay
from tests.unit.travel.conftest import DEPART, RETURN, make_trip
from tests.unit.travel.test_styles import HOTELS, INBOUND, OUTBOUND, back, hotel, leg


def plan_doc(*, outbound=OUTBOUND, inbound=INBOUND, hotels=HOTELS, chosen=None) -> dict:
    """An itinerary document with the options searched and the pick the plan carries."""
    out, ret, stay = chosen or (outbound[0], inbound[0], hotels[1])
    return {
        "options": {
            "flights": {"outbound": [l.to_dict() for l in outbound], "inbound": [l.to_dict() for l in inbound]},
            "hotels": [h.to_dict() for h in hotels],
        },
        "selection": {
            "flight": {"outbound": out.to_dict(), "inbound": ret.to_dict()},
            "hotel": stay.to_dict(),
        },
    }


def build(doc=None, trip=None, editable=True):
    return alternatives.build_alternatives(trip or make_trip(), doc or plan_doc(), editable=editable)


def by(options: list[dict], **match) -> dict:
    return next(o for o in options if all(o[k] == v for k, v in match.items()))


# --- ids ----------------------------------------------------------------------------------------------


def test_ids_come_from_the_option_itself_so_they_survive_a_re_read():
    assert build() == build()
    first, second = leg(5400), leg(5400)
    assert alternatives.flight_id("outbound", first) == alternatives.flight_id("outbound", second)


def test_ids_differ_by_direction_content_and_kind():
    one = leg(5400)
    assert alternatives.flight_id("outbound", one).startswith("o-")
    assert alternatives.flight_id("inbound", one).startswith("i-")
    assert alternatives.flight_id("outbound", one) != alternatives.flight_id("outbound", leg(5401))
    assert alternatives.hotel_id(hotel("A", 1000)).startswith("h-")
    assert alternatives.hotel_id(hotel("A", 1000)) != alternatives.hotel_id(hotel("A", 1001))
    assert len(alternatives.hotel_id(hotel("A", 1000))) == 2 + 8


def test_a_repeated_option_is_listed_once():
    doc = plan_doc(outbound=[leg(5400), leg(5400), leg(6000)])
    assert len(build(doc)["flights"]["outbound"]["options"]) == 2


# --- what is listed ------------------------------------------------------------------------------------


def test_only_priced_offers_in_the_trip_currency_are_listed():
    doc = plan_doc(
        outbound=[leg(0), leg(100, currency="USD"), leg(5400)],
        hotels=[hotel("Free", 0), hotel("Dollar", 50, currency="USD"), hotel("Real", 7200)],
        chosen=(leg(5400), back(6100), hotel("Real", 7200)),
    )
    alt = build(doc)
    assert [o["price_per_person"] for o in alt["flights"]["outbound"]["options"]] == [5400]
    assert [o["name"] for o in alt["hotels"]["options"]] == ["Real"]


def test_no_options_at_all_is_none():
    assert alternatives.build_alternatives(make_trip(), {"options": {}}, editable=True) is None
    assert alternatives.build_alternatives(make_trip(), {}, editable=True) is None


def test_the_header_describes_the_trip():
    alt = build()
    assert (alt["currency"], alt["budget"], alt["travellers"], alt["nights"]) == ("INR", 60000, 2, 4)
    assert build(editable=False)["editable"] is False


def test_options_are_cheapest_first():
    alt = build()
    for options in (alt["flights"]["outbound"]["options"], alt["flights"]["inbound"]["options"], alt["hotels"]["options"]):
        prices = [o["price_total"] for o in options]
        assert prices == sorted(prices)


# --- the comparison ---------------------------------------------------------------------------------------


def test_a_flight_is_compared_with_the_selected_one_on_its_own_side_only():
    alt = build()
    options = alt["flights"]["outbound"]["options"]
    chosen = by(options, selected=True)
    assert chosen["flight_number"] == "6E 5400" and chosen["price_difference"] == 0
    dearer = by(options, price_per_person=7200)
    assert dearer["price_total"] == 14400 and dearer["price_difference"] == (7200 - 5400) * 2
    # only the outbound changes: return flights and hotel stay as selected
    assert dearer["trip_total"] == (7200 + 6100) * 2 + 18400
    assert dearer["remaining"] == 60000 - dearer["trip_total"]
    assert dearer["within_budget"] is True


def test_a_hotel_is_compared_with_the_selected_hotel():
    alt = build()
    options = alt["hotels"]["options"]
    leela = by(options, name="Leela")
    assert leela["price_difference"] == 46000 - 18400
    assert leela["trip_total"] == 23000 + 46000
    assert leela["within_budget"] is False and leela["remaining"] == -9000
    cheap = by(options, name="Baga Rooms")
    assert cheap["price_difference"] == 7200 - 18400 and cheap["trip_total"] == 30200
    assert cheap["price_per_night"] == 1800


def test_the_totals_are_the_budget_blocks_own_arithmetic():
    trip = make_trip()
    alt = build(trip=trip)
    for option in alt["hotels"]["options"]:
        stay = next(h for h in HOTELS if h.name == option["name"])
        block = money.compute_budget(trip, OUTBOUND[0], INBOUND[0], stay).block
        assert (option["trip_total"], option["remaining"]) == (block["spent"], block["remaining"])


def test_badges_mark_the_cheapest_the_fastest_and_the_top_rated():
    alt = build()
    out = alt["flights"]["outbound"]["options"]
    assert by(out, price_per_person=5400)["badges"] == ["cheapest"]
    assert by(out, price_per_person=7200)["badges"] == ["fastest"]
    hotels = alt["hotels"]["options"]
    assert by(hotels, name="Baga Rooms")["badges"] == ["cheapest"]
    assert by(hotels, name="Leela")["badges"] == ["top_rated"]


def test_tied_options_share_a_badge():
    doc = plan_doc(outbound=[leg(5000, minutes=150), leg(5000, minutes=150, departs="09:00")],
                   chosen=(leg(5000, minutes=150), back(6100), hotel("H", 9000)), hotels=[hotel("H", 9000)])
    out = build(doc)["flights"]["outbound"]["options"]
    assert all({"cheapest", "fastest"} <= set(o["badges"]) for o in out)


def test_an_unrated_hotel_never_gets_the_top_rated_badge():
    alt = build(plan_doc(hotels=[hotel("Unrated", 9000), hotel("Rated", 12000, rating=7.0)],
                         chosen=(OUTBOUND[0], INBOUND[0], hotel("Rated", 12000, rating=7.0))))
    assert by(alt["hotels"]["options"], name="Unrated")["badges"] == ["cheapest"]
    assert "top_rated" in by(alt["hotels"]["options"], name="Rated")["badges"]


def test_without_a_selection_nothing_is_marked_selected_and_nothing_is_compared():
    doc = plan_doc()
    doc["selection"] = {"flight": None, "hotel": None}
    alt = build(doc)
    assert alt["hotels"]["selected_id"] is None and alt["flights"]["outbound"]["selected_id"] is None
    assert all(o["selected"] is False and o["price_difference"] is None for o in alt["hotels"]["options"])
    # with nothing selected, an option's total is just itself
    assert by(alt["hotels"]["options"], name="Baga Rooms")["trip_total"] == 7200


def test_find_option_by_id_and_kind():
    options = alternatives.Options(make_trip(), plan_doc())
    out_id = alternatives.flight_id("outbound", OUTBOUND[1])
    assert alternatives.find_option(options, out_id, "outbound").price == OUTBOUND[1].price
    assert alternatives.find_option(options, out_id, "inbound") is None  # a return id is not an outbound
    assert alternatives.find_option(options, "h-00000000", "hotel") is None
    assert alternatives.find_option(options, alternatives.hotel_id(HOTELS[0]), "hotel").name == "Leela"


# --- patching the day plan --------------------------------------------------------------------------------------------


def lands_at(flight, clock):
    """`flight`, landing at `clock` on its day (the test helper always lands at 09:00)."""
    from dataclasses import replace

    return replace(flight, arrival_time=f"{flight.departure_time[:10]}T{clock}")


def place(name, kind="sight"):
    return Place(place_id=name, name=name, kind=kind, category="beach" if kind == "sight" else "restaurant")


PLACES = [place("Calangute Beach"), place("Baga Beach"), place("Fort Aguada"), place("Gunpowder", "food"), place("Britto's", "food")]


def weather():
    from datetime import date, timedelta

    start = date.fromisoformat(DEPART)
    return [WeatherDay(date=(start + timedelta(days=i)).isoformat(), temp_max_c=30, temp_min_c=22) for i in range(5)]


def days_for(trip, out, ret, stay):
    return builder.build_days(trip, out, ret, stay, PLACES, weather()).days


def test_swapping_to_equally_timed_flights_and_another_hotel_equals_planning_that_choice_from_scratch():
    trip = make_trip()
    old = (OUTBOUND[0], INBOUND[0], HOTELS[1])
    new_out, new_back = leg(5800, departs="06:15"), back(6200, departs="19:30")
    new_stay = HOTELS[2]
    original = days_for(trip, *old)

    patched, removed = patch_days(trip, original, old_hotel=old[2], out=new_out, back=new_back, hotel=new_stay)
    assert removed == 0
    assert patched == days_for(trip, new_out, new_back, new_stay)


def test_the_hotel_name_is_replaced_wherever_the_plan_text_names_it():
    trip = make_trip()
    old_stay, new_stay = HOTELS[1], HOTELS[2]
    original = days_for(trip, OUTBOUND[0], INBOUND[0], old_stay)
    original[1]["items"][0]["note"] = f"A short walk from {old_stay.name}."
    original[1]["title"] = f"Near {old_stay.name}"

    patched, _ = patch_days(trip, original, old_hotel=old_stay, out=OUTBOUND[0], back=INBOUND[0], hotel=new_stay)
    text = str(patched)
    assert old_stay.name not in text and new_stay.name in text
    assert patched[1]["title"] == f"Near {new_stay.name}"
    assert patched[1]["items"][0]["note"] == f"A short walk from {new_stay.name}."
    assert original[1]["title"] == f"Near {old_stay.name}"  # the input is untouched


def test_a_later_arrival_removes_the_stops_it_rules_out_and_counts_them():
    trip = make_trip()
    original = days_for(trip, OUTBOUND[0], INBOUND[0], HOTELS[1])
    day_one_before = [i["slot"] for i in original[0]["items"]]
    assert "morning" in day_one_before  # 06:15 plus 160 minutes leaves the morning free

    late = lands_at(leg(7200, departs="14:00"), "16:40")  # only the evening remains
    patched, removed = patch_days(trip, original, old_hotel=HOTELS[1], out=late, back=INBOUND[0], hotel=HOTELS[1])
    assert removed >= 1
    slots = [i["slot"] for i in patched[0]["items"] if i["kind"] in ("sight", "food", "free")]
    assert slots == [s for s in slots if s == "evening"]
    assert patched[0]["items"][0]["title"].startswith("Fly DEL to GOI")
    assert "14:00" in patched[0]["items"][0]["note"]
    assert STOPS_REMOVED_NOTE.startswith("Some stops were removed because")


def test_a_hotel_check_in_moves_to_the_evening_after_a_late_landing():
    trip = make_trip()
    original = days_for(trip, OUTBOUND[0], INBOUND[0], HOTELS[1])
    late = lands_at(leg(7200, departs="15:00"), "17:45")
    patched, _ = patch_days(trip, original, old_hotel=HOTELS[1], out=late, back=INBOUND[0], hotel=HOTELS[1])
    check_in = next(i for i in patched[0]["items"] if i["kind"] == "hotel")
    assert check_in["slot"] == "evening"


def test_the_return_flight_and_check_out_stay_on_the_last_day():
    trip = make_trip()
    original = days_for(trip, OUTBOUND[0], INBOUND[0], HOTELS[1])
    new_back = back(7600, departs="20:45")
    patched, _ = patch_days(trip, original, old_hotel=HOTELS[1], out=OUTBOUND[0], back=new_back, hotel=HOTELS[2])
    last = patched[-1]["items"]
    assert last[-1]["kind"] == "flight" and "20:45" in last[-1]["note"]
    assert any(i["kind"] == "hotel" and i["title"].startswith("Check out of") for i in last)
    assert patched[-1]["date"] == RETURN


def test_no_hotel_and_no_flights_leaves_only_the_stops():
    trip = make_trip()
    original = days_for(trip, OUTBOUND[0], INBOUND[0], HOTELS[1])
    patched, _ = patch_days(trip, original, old_hotel=HOTELS[1], out=None, back=None, hotel=None)
    kinds = {i["kind"] for day in patched for i in day["items"]}
    assert not kinds & {"flight", "hotel"}
