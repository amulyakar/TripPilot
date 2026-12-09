"""Intake and the curated destinations table.

A city the table knows is answered from it: coordinates, country, timezone and primary airport,
with no airport lookup and no geocoder call. Only a city it does not know falls back to the
providers, as before.
"""

import pytest

from agentflow.agents.intake import run_intake
from tests.unit.travel.conftest import request_text

FAST_MODELS = ("openai/gpt-oss-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b")


@pytest.fixture
async def seeded(indexed_db):
    from agentflow.db.repositories.destinations import seed_curated

    await seed_curated(indexed_db)
    return indexed_db


async def test_a_known_city_needs_no_airport_lookup_and_no_geocoder(make_ctx, travel, seeded):
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    trip = result.data["trip"]
    assert (trip["origin_city"], trip["origin_iata"]) == ("Delhi", "DEL")
    assert (trip["destination_city"], trip["destination_iata"]) == ("Goa", "GOI")
    assert trip["destination_country_code"] == "IN"
    assert (trip["destination_lat"], trip["destination_lon"]) == pytest.approx((15.4957, 73.8262))
    assert travel.count("flight_booking.resolve_airport") == 0
    assert travel.count("geo.geocode") == 0
    assert result.sources == [] and result.claims == []  # nothing was fetched, so nothing is cited


async def test_what_the_table_knows_beyond_the_trip_travels_beside_it(make_ctx, seeded):
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.data["places"] == {
        "origin": {"country_code": "IN"},
        "destination": {"timezone": "Asia/Kolkata"},
    }
    # The trip itself keeps the shape of tests/fixtures/travel/sample_itinerary.json.
    assert "destination_timezone" not in result.data["trip"]
    assert "origin_country_code" not in result.data["trip"]


async def test_an_alias_is_read_as_the_curated_city(make_ctx, seeded):
    ctx = make_ctx(
        agent="intake_agent", task_id=1, user_request=request_text(origin="New Delhi", destination="Panjim")
    )
    trip = (await run_intake(ctx)).data["trip"]
    assert (trip["origin_city"], trip["destination_city"]) == ("Delhi", "Goa")


async def test_two_aliases_of_one_city_are_the_same_place(make_ctx, seeded):
    ctx = make_ctx(agent="intake_agent", task_id=1, user_request=request_text(origin="Goa", destination="Panjim"))
    result = await run_intake(ctx)
    assert result.status == "failed"
    assert any("same place" in w for w in result.warnings)


async def test_a_city_outside_the_table_falls_back_to_the_providers(make_ctx, travel, seeded):
    await seeded.destinations.delete_many({"slug": "jaipur"})  # the fake providers know it; the table no longer does
    ctx = make_ctx(agent="intake_agent", task_id=1, user_request=request_text(origin="Delhi", destination="Jaipur"))
    result = await run_intake(ctx)
    trip = result.data["trip"]
    assert result.status == "success", result.warnings
    assert trip["destination_city"] == "Jaipur"
    assert travel.count("geo.geocode") == 1  # only the unknown city is geocoded
    assert travel.count("flight_booking.resolve_airport") == 1  # the origin came from the table
    assert [s.source_number for s in result.sources] == [101]
    assert "destination" not in result.data.get("places", {})


async def test_an_empty_table_changes_nothing(make_ctx, travel, indexed_db):
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.status == "success" and "places" not in result.data
    assert travel.count("geo.geocode") == 1 and travel.count("flight_booking.resolve_airport") == 2


async def test_a_broken_table_lookup_never_fails_the_trip(make_ctx, travel, indexed_db, monkeypatch):
    async def boom(db, name):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr("agentflow.agents.intake.resolve_destination", boom)
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.status == "success"
    assert travel.count("geo.geocode") == 1


async def test_a_model_outage_warning_names_no_model(make_ctx, fake_groq):
    # The warning is stored on the trip; it must not carry the router's error text, which
    # lists the models it tried.
    for model in FAST_MODELS:
        fake_groq.fail_always(model, 500)
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.status == "success"
    warning = next(w for w in result.warnings if "read from its text directly" in w)
    for word in ("model", "gpt-oss", "qwen", "chain", "fallback", "llm"):
        assert word not in warning.lower()
