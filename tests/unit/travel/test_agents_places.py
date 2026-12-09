from agentflow.agents.places import run_places
from agentflow.travel.models import ProviderResponse
from tests.unit.travel.conftest import DEPART, RETURN, assert_claims_have_evidence, make_trip, trip_result


def ctx_for(make_ctx, trip=None, **kwargs):
    return make_ctx(agent="places_agent", task_id=4, deps={1: trip_result(trip)}, **kwargs)


async def test_finds_food_sights_and_weather(make_ctx):
    result = await run_places(ctx_for(make_ctx))
    assert result.status == "success"
    data = result.data
    assert data["kind"] == "places"
    assert len(data["sights"]) == 12 and len(data["food"]) == 8
    assert all(p["kind"] == "food" for p in data["food"])
    assert all(p["kind"] == "sight" for p in data["sights"])
    assert [w["date"] for w in data["weather"]][0] == DEPART
    assert len(data["weather"]) == 5  # five days, four nights
    assert data["weather"][-1]["date"] == RETURN


async def test_interests_are_passed_to_the_provider(make_ctx, travel):
    await run_places(ctx_for(make_ctx))
    args, kwargs = travel.calls_to("places.nearby")[0]
    assert args[2] == ["beaches", "seafood"]
    assert kwargs["limit_food"] == 8 and kwargs["limit_sights"] == 12


async def test_weather_uses_the_trips_dates_and_location(make_ctx, travel):
    await run_places(ctx_for(make_ctx))
    args, _ = travel.calls_to("weather.daily")[0]
    assert args == (15.4909, 73.8278, DEPART, RETURN)


async def test_every_place_and_the_weather_are_cited(make_ctx):
    result = await run_places(ctx_for(make_ctx))
    assert_claims_have_evidence(result)
    assert len(result.claims) == 12 + 8 + 1
    numbers = [s.source_number for s in result.sources]
    assert numbers == list(range(401, 401 + len(numbers)))
    weather_source = result.sources[-1]
    assert "open-meteo.com" in weather_source.url


async def test_place_claims_describe_the_venue(make_ctx):
    result = await run_places(ctx_for(make_ctx))
    texts = [c.text for c in result.claims]
    assert any("Fisherman's Wharf is a seafood restaurant at Cavelossim, Goa" in t for t in texts)


async def test_weather_says_when_it_is_not_a_forecast(make_ctx):
    result = await run_places(ctx_for(make_ctx))  # 45 days out: beyond the forecast
    weather_claim = result.claims[-1].text
    assert "typical conditions from last year" in weather_claim
    assert all(w["is_forecast"] is False for w in result.data["weather"])


async def test_no_raw_provider_dump_is_stored(make_ctx, indexed_db):
    result = await run_places(ctx_for(make_ctx))
    assert result.status == "success"
    assert not hasattr(result, "raw_ref")
    assert "research_raw" not in await indexed_db.list_collection_names()


async def test_weather_failure_keeps_the_places(make_ctx, travel):
    travel.fail("weather", message="Open-Meteo timed out")
    result = await run_places(ctx_for(make_ctx))
    assert result.status == "success"
    assert result.data["weather"] == [] and result.data["sights"]
    assert any("timed out" in w for w in result.warnings)
    assert_claims_have_evidence(result)


async def test_places_failure_keeps_the_weather(make_ctx, travel):
    travel.fail("places", message="Geoapify returned 401")
    result = await run_places(ctx_for(make_ctx))
    assert result.status == "success"
    assert result.data["food"] == [] and result.data["sights"] == []
    assert result.data["weather"]
    assert any("401" in w for w in result.warnings)


async def test_nothing_at_all_fails(make_ctx, travel):
    travel.fail("places", "weather")
    result = await run_places(ctx_for(make_ctx))
    assert result.status == "failed"
    assert len(result.warnings) == 2


async def test_both_providers_unavailable_fails_without_calling_them(make_ctx, travel):
    travel.make_unavailable("places", "weather")
    result = await run_places(ctx_for(make_ctx))
    assert result.status == "failed"
    assert travel.count("places.nearby") == 0 and travel.count("weather.daily") == 0


async def test_unknown_location_fails_with_a_reason(make_ctx):
    result = await run_places(ctx_for(make_ctx, make_trip(destination_lat=None, destination_lon=None)))
    assert result.status == "failed"
    assert any("location" in w for w in result.warnings)


async def test_source_numbers_follow_the_task_id(make_ctx):
    ctx = make_ctx(agent="places_agent", task_id=9, deps={1: trip_result()})
    result = await run_places(ctx)
    assert result.sources[0].source_number == 901
