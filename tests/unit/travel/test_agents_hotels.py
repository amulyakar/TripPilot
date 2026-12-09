import re

from agentflow.agents.hotels import run_hotels
from agentflow.agents.verification import _ACTION_PATTERNS
from agentflow.travel.models import ProviderResponse
from tests.unit.travel.conftest import DEPART, RETURN, assert_claims_have_evidence, make_trip, trip_result


def ctx_for(make_ctx, trip=None, **kwargs):
    return make_ctx(agent="hotel_agent", task_id=3, deps={1: trip_result(trip)}, **kwargs)


async def test_finds_hotels(make_ctx):
    result = await run_hotels(ctx_for(make_ctx))
    assert result.status == "success"
    assert result.data["kind"] == "hotels"
    options = result.data["options"]
    assert 1 <= len(options) <= 8
    assert {"hotel_id", "name", "total_price", "offer_id", "map_url", "rating"} <= set(options[0])


async def test_search_uses_the_trips_stay(make_ctx, travel):
    await run_hotels(ctx_for(make_ctx))
    args, kwargs = travel.calls_to("hotels.search")[0]
    assert args == ("Goa", "IN", DEPART, RETURN, 2, "INR")


async def test_at_most_eight_hotels(make_ctx, travel):
    from tests.fakes.travel import _hotels

    big = _hotels("Goa", "IN", DEPART, RETURN, 2, "INR", 8).data * 3
    travel.script("hotels.search", ProviderResponse(ok=True, data=big))
    result = await run_hotels(ctx_for(make_ctx))
    assert len(result.data["options"]) == 8


async def test_each_hotel_is_cited_to_its_own_map_page(make_ctx):
    result = await run_hotels(ctx_for(make_ctx))
    assert_claims_have_evidence(result)
    assert len(result.claims) == len(result.data["options"])
    assert [s.source_number for s in result.sources] == list(range(301, 301 + len(result.sources)))
    assert all(s.url.startswith("https://") for s in result.sources)


async def test_claim_states_the_whole_stay_price_and_nights(make_ctx):
    result = await run_hotels(ctx_for(make_ctx))
    claim = next(c for c in result.claims if "Seaside Residency Candolim" in c.text)
    assert "INR 18,400 for 4 nights" in claim.text
    assert "guest rating 8.4/10" in claim.text


async def test_a_hotel_without_a_map_url_still_gets_a_browsable_source(make_ctx, travel):
    from tests.fakes.travel import _hotels

    hotels = _hotels("Goa", "IN", DEPART, RETURN, 2, "INR", 8).data
    hotels[0] = hotels[0].__class__(**{**hotels[0].to_dict(), "map_url": ""})
    travel.script("hotels.search", ProviderResponse(ok=True, data=hotels))
    result = await run_hotels(ctx_for(make_ctx))
    assert all(s.url.startswith("https://") for s in result.sources)


async def test_no_raw_provider_dump_is_stored(make_ctx, indexed_db):
    result = await run_hotels(ctx_for(make_ctx))
    assert result.status == "success"
    assert not hasattr(result, "raw_ref")
    assert "research_raw" not in await indexed_db.list_collection_names()


async def test_provider_down_fails_with_a_reason(make_ctx, travel):
    travel.fail("hotels", message="LiteAPI returned 503")
    result = await run_hotels(ctx_for(make_ctx))
    assert result.status == "failed"
    assert any("503" in w for w in result.warnings)


async def test_unavailable_provider_is_skipped_not_called(make_ctx, travel):
    travel.make_unavailable("hotels")
    result = await run_hotels(ctx_for(make_ctx))
    assert result.status == "failed"
    assert travel.count("hotels.search") == 0
    assert any("not available" in w for w in result.warnings)


async def test_unknown_country_fails_with_a_reason(make_ctx):
    result = await run_hotels(ctx_for(make_ctx, make_trip(destination_country_code=None)))
    assert result.status == "failed"
    assert any("country" in w for w in result.warnings)


async def test_no_hotels_found_fails(make_ctx, travel):
    travel.script("hotels.search", ProviderResponse(ok=True, data=[]))
    result = await run_hotels(ctx_for(make_ctx))
    assert result.status == "failed"
    assert any("no bookable hotels" in w for w in result.warnings)


async def test_summary_makes_no_booking_claims(make_ctx):
    result = await run_hotels(ctx_for(make_ctx))
    haystack = " ".join([result.summary] + [c.text for c in result.claims])
    assert not any(p.search(haystack) for p in _ACTION_PATTERNS)
