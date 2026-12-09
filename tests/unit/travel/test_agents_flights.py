from agentflow.agents.flights import run_flights
from agentflow.travel.models import ProviderResponse
from tests.unit.travel.conftest import (
    DEPART,
    RETURN,
    assert_claims_have_evidence,
    make_trip,
    trip_result,
)


def ctx_for(make_ctx, trip=None, **kwargs):
    return make_ctx(agent="flight_agent", task_id=2, deps={1: trip_result(trip)}, **kwargs)


async def test_finds_both_directions(make_ctx):
    result = await run_flights(ctx_for(make_ctx))
    assert result.status == "success"
    assert result.data["kind"] == "flights"
    assert len(result.data["outbound"]) == 4
    assert len(result.data["inbound"]) == 4
    first = result.data["outbound"][0]
    assert (first["origin"], first["destination"]) == ("DEL", "GOI")
    assert first["airline"] == "IndiGo" and first["price"] == 5400
    assert result.data["inbound"][0]["departure_time"].startswith(RETURN)


async def test_at_most_five_per_direction(make_ctx, travel):
    from tests.fakes.travel import _leg

    many = [_leg("DEL", "GOI", DEPART, "IndiGo", f"6E {i}", "06:00", 160, 0, 5000 + i, "INR") for i in range(9)]
    travel.script("flight_search.search", ProviderResponse(ok=True, data=many, source_url="https://www.google.com/travel/flights"))
    result = await run_flights(ctx_for(make_ctx))
    assert len(result.data["outbound"]) == 5
    assert len(result.data["inbound"]) == 5


async def test_claim_text_follows_the_contract_example(make_ctx):
    result = await run_flights(ctx_for(make_ctx))
    texts = [c.text for c in result.claims]
    assert any("IndiGo 6E 6093" in t and "departs 06:15 and costs INR 5,400 per person" in t for t in texts)


async def test_every_claim_cites_this_tasks_own_source(make_ctx):
    result = await run_flights(ctx_for(make_ctx))
    assert result.claims
    assert_claims_have_evidence(result)


async def test_source_numbers_are_task_id_times_100_plus_i(make_ctx):
    result = await run_flights(ctx_for(make_ctx))
    numbers = [s.source_number for s in result.sources]
    assert numbers == [201, 202]  # one Google Flights page per direction
    assert all(s.url.startswith("https://") for s in result.sources)


async def test_source_numbers_follow_the_task_id(make_ctx):
    ctx = make_ctx(agent="flight_agent", task_id=7, deps={1: trip_result()})
    result = await run_flights(ctx)
    assert [s.source_number for s in result.sources] == [701, 702]


async def test_a_leg_with_no_url_still_gets_a_browsable_source(make_ctx, travel):
    from tests.fakes.travel import _leg

    leg = _leg("DEL", "GOI", DEPART, "IndiGo", "6E 1", "06:00", 160, 0, 5000, "INR")
    bare = leg.__class__(**{**leg.to_dict(), "source_url": ""})
    travel.script("flight_search.search", ProviderResponse(ok=True, data=[bare]))
    result = await run_flights(ctx_for(make_ctx))
    assert result.status == "success"
    assert result.sources and all(s.url.startswith("https://www.google.com/travel/flights") for s in result.sources)


async def test_no_raw_provider_dump_is_stored(make_ctx, indexed_db):
    # The options snapshot reaches the itinerary through the recorder; the provider's own
    # payload is not kept anywhere.
    result = await run_flights(ctx_for(make_ctx))
    assert result.status == "success"
    assert not hasattr(result, "raw_ref")
    assert "research_raw" not in await indexed_db.list_collection_names()


async def test_bookable_is_true_when_sandbox_offers_exist(make_ctx):
    assert (await run_flights(ctx_for(make_ctx))).data["bookable"] is True


async def test_bookable_is_false_when_the_route_has_no_offers(make_ctx, travel):
    travel.script("flight_booking.find_offers", ProviderResponse(ok=True, data=[]))
    result = await run_flights(ctx_for(make_ctx))
    assert result.data["bookable"] is False
    assert any("no sandbox offers" in w for w in result.warnings)


async def test_bookable_is_null_when_the_check_cannot_run(make_ctx, travel):
    travel.make_unavailable("flight_booking")
    result = await run_flights(ctx_for(make_ctx))
    assert result.status == "success"
    assert result.data["bookable"] is None
    assert travel.count("flight_booking.find_offers") == 0


async def test_bookable_is_null_when_the_check_fails(make_ctx, travel):
    travel.fail("flight_booking.find_offers")
    result = await run_flights(ctx_for(make_ctx))
    assert result.status == "success"
    assert result.data["bookable"] is None
    assert any("availability check" in w for w in result.warnings)


async def test_provider_down_fails_the_optional_task_with_a_reason(make_ctx, travel):
    travel.fail("flight_search", message="SerpApi returned 429")
    result = await run_flights(ctx_for(make_ctx))
    assert result.status == "failed"
    # Both directions fail for the same reason; it is said once.
    assert result.warnings == ["Flight search failed: SerpApi returned 429"]


async def test_unavailable_provider_fails_with_a_reason(make_ctx, travel):
    travel.make_unavailable("flight_search")
    result = await run_flights(ctx_for(make_ctx))
    assert result.status == "failed"
    assert any("not available" in w for w in result.warnings)
    assert travel.count("flight_search.search") == 0


async def test_no_provider_object_fails_with_a_reason(make_ctx):
    from agentflow.travel.providers.base import TravelProviders

    result = await run_flights(ctx_for(make_ctx, providers=TravelProviders()))
    assert result.status == "failed"
    assert any("not available" in w for w in result.warnings)


async def test_one_direction_missing_is_a_partial_success(make_ctx, travel):
    travel.script(
        "flight_search.search",
        [
            ProviderResponse(ok=False, warnings=["return search timed out"]),
        ],
    )
    # First call (outbound) fails, so script it the other way round.
    from tests.fakes.travel import _flights

    travel.script(
        "flight_search.search",
        lambda origin, destination, date, currency: (
            ProviderResponse(ok=False, warnings=["return search timed out"])
            if origin == "GOI"
            else _flights(origin, destination, date, currency)
        ),
    )
    result = await run_flights(ctx_for(make_ctx))
    assert result.status == "success"
    assert len(result.data["outbound"]) == 4
    assert result.data["inbound"] == []
    assert any("timed out" in w for w in result.warnings)
    assert_claims_have_evidence(result)


async def test_missing_airport_code_fails(make_ctx):
    result = await run_flights(ctx_for(make_ctx, make_trip(destination_iata="")))
    assert result.status == "failed"
    assert any("airport code" in w for w in result.warnings)


async def test_missing_trip_fails(make_ctx):
    result = await run_flights(make_ctx(agent="flight_agent", task_id=2))
    assert result.status == "failed"
    assert any("trip details" in w for w in result.warnings)


async def test_trip_is_found_through_upstream_results(make_ctx):
    # The itinerary task is not a direct dependent of intake; same mechanism.
    ctx = make_ctx(agent="flight_agent", task_id=2, upstream={1: trip_result()})
    assert (await run_flights(ctx)).status == "success"


async def test_searches_use_the_trips_dates_and_currency(make_ctx, travel):
    await run_flights(ctx_for(make_ctx, make_trip(currency="EUR")))
    calls = travel.calls_to("flight_search.search")
    assert {args for args, _ in calls} == {
        ("DEL", "GOI", DEPART, "EUR"),
        ("GOI", "DEL", RETURN, "EUR"),
    }
    assert travel.calls_to("flight_booking.find_offers")[0][0] == ("DEL", "GOI", DEPART, RETURN, 2)


async def test_summary_makes_no_booking_claims(make_ctx):
    import re

    from agentflow.agents.verification import _ACTION_PATTERNS

    result = await run_flights(ctx_for(make_ctx))
    haystack = " ".join([result.summary] + [c.text for c in result.claims])
    assert not any(p.search(haystack) for p in _ACTION_PATTERNS)
