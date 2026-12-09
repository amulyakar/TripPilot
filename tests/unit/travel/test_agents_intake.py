import pytest

from agentflow.agents.intake import run_intake
from tests.unit.travel.conftest import DEPART, RETURN, assert_claims_have_evidence, future, request_text

FAST_MODELS = ("openai/gpt-oss-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b")


async def test_extracts_and_validates_a_trip(make_ctx):
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.status == "success"
    trip = result.data["trip"]
    assert result.data["kind"] == "trip"
    assert (trip["origin_city"], trip["destination_city"]) == ("Delhi", "Goa")
    assert (trip["depart_date"], trip["return_date"]) == (DEPART, RETURN)
    assert trip["travellers"] == 2
    assert trip["budget"] == 60000
    assert trip["currency"] == "INR"
    assert trip["interests"] == ["beaches", "seafood"]
    assert trip["nights"] == 4


async def test_airports_come_from_the_provider(make_ctx, travel):
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    trip = result.data["trip"]
    assert (trip["origin_iata"], trip["destination_iata"]) == ("DEL", "GOI")
    assert travel.count("flight_booking.resolve_airport") == 2


async def test_destination_is_geocoded_and_cited(make_ctx):
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    trip = result.data["trip"]
    assert trip["destination_lat"] == pytest.approx(15.4909)
    assert trip["destination_country_code"] == "IN"
    assert [s.source_number for s in result.sources] == [101]
    assert result.sources[0].url.startswith("https://")
    assert result.claims and result.claims[0].source_number == 101
    assert_claims_have_evidence(result)


async def test_the_user_request_is_never_turned_into_a_claim(make_ctx, travel):
    # What the person typed is input, not a fact. With no geocoder there is
    # nothing to cite, so there must be no claims at all.
    travel.fail("geo")
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.status == "success"
    assert result.claims == []


async def test_uses_one_fast_structured_call(make_ctx, fake_groq):
    await run_intake(make_ctx(agent="intake_agent", task_id=1))
    calls = fake_groq.structured_calls("trip_intake")
    assert len(calls) == 1
    assert calls[0]["model"] == "openai/gpt-oss-20b"
    schema = calls[0]["response_format"]["json_schema"]
    assert schema["strict"] is True
    assert schema["schema"]["additionalProperties"] is False
    assert set(schema["schema"]["required"]) == set(schema["schema"]["properties"])


async def test_geocoding_failure_is_a_warning_not_a_failure(make_ctx, travel):
    travel.fail("geo")
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.status == "success"
    assert result.data["trip"]["destination_lat"] is None
    assert any("hotels and places need" in w for w in result.warnings)


async def test_no_providers_at_all_still_validates(make_ctx):
    from agentflow.travel.providers.base import TravelProviders

    result = await run_intake(make_ctx(agent="intake_agent", task_id=1, providers=TravelProviders()))
    assert result.status == "success"
    # No resolver, so the model's guess stands.
    assert result.data["trip"]["origin_iata"] == "DEL"
    assert any("Geocoding" in w for w in result.warnings)


async def test_airport_falls_back_to_the_models_guess(make_ctx, travel):
    travel.fail("flight_booking.resolve_airport")
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.data["trip"]["destination_iata"] == "GOI"


async def test_no_airport_at_all_is_a_warning(make_ctx, travel, fake_groq):
    travel.fail("flight_booking.resolve_airport")
    fake_groq.respond_structured(
        "trip_intake",
        {
            "origin_city": "Delhi", "origin_iata": None, "destination_city": "Goa",
            "destination_iata": None, "depart_date": DEPART, "return_date": RETURN,
            "travellers": 2, "budget": 60000, "currency": "INR", "interests": [],
        },
    )
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.status == "success"
    assert result.data["trip"]["destination_iata"] == ""
    assert any("airport code" in w for w in result.warnings)


# --- validation ----------------------------------------------------------------------


def _intake_json(**overrides):
    values = {
        "origin_city": "Delhi", "origin_iata": "DEL", "destination_city": "Goa",
        "destination_iata": "GOI", "depart_date": DEPART, "return_date": RETURN,
        "travellers": 2, "budget": 50000, "currency": "INR", "interests": [],
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({"depart_date": None, "return_date": None, "budget": None}, "Missing: departure date, return date, budget"),
        ({"destination_city": None, "destination_iata": None}, "Missing: destination"),
        ({"origin_city": None, "origin_iata": None}, "Missing: origin"),
        ({"budget": None}, "Missing: budget"),
        ({"destination_city": None, "budget": None, "return_date": None}, "Missing: destination, return date, budget"),
    ],
)
async def test_missing_essentials_fail_with_a_readable_reason(make_ctx, fake_groq, overrides, expected):
    # The request text is deliberately empty of the fields the "model" left null,
    # so the deterministic parser cannot fill them in either.
    fake_groq.respond_structured("trip_intake", _intake_json(**overrides))
    ctx = make_ctx(agent="intake_agent", task_id=1, user_request="a trip please")
    result = await run_intake(ctx)
    assert result.status == "failed"
    assert result.warnings[0] == expected


async def test_the_parser_fills_what_the_model_left_null(make_ctx, fake_groq):
    fake_groq.respond_structured("trip_intake", _intake_json(budget=None, travellers=None))
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.status == "success"
    assert result.data["trip"]["budget"] == 60000
    assert result.data["trip"]["travellers"] == 2


async def test_a_date_in_the_past_is_rejected(make_ctx):
    text = request_text(depart=future(-3), ret=future(2))
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1, user_request=text))
    assert result.status == "failed"
    assert any("in the past" in w for w in result.warnings)


async def test_return_before_departure_is_rejected(make_ctx):
    text = request_text(depart=future(50), ret=future(45))
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1, user_request=text))
    assert result.status == "failed"
    assert any("must be after the departure" in w for w in result.warnings)


async def test_same_day_return_is_rejected(make_ctx):
    text = request_text(depart=future(50), ret=future(50))
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1, user_request=text))
    assert result.status == "failed"


@pytest.mark.parametrize("travellers", [0, 10, 25])
async def test_traveller_count_must_be_one_to_nine(make_ctx, travellers):
    text = request_text(travellers=travellers)
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1, user_request=text))
    assert result.status == "failed"
    assert any("between 1 and 9" in w for w in result.warnings)


async def test_nine_travellers_is_allowed(make_ctx):
    result = await run_intake(
        make_ctx(agent="intake_agent", task_id=1, user_request=request_text(travellers=9))
    )
    assert result.status == "success"
    assert result.data["trip"]["travellers"] == 9


@pytest.mark.parametrize("budget", [0, -500])
async def test_budget_must_be_positive(make_ctx, budget):
    text = request_text(budget=budget)
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1, user_request=text))
    assert result.status == "failed"
    assert any("budget" in w.lower() for w in result.warnings)


async def test_trip_is_limited_to_21_nights(make_ctx):
    text = request_text(depart=future(40), ret=future(40 + 22))
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1, user_request=text))
    assert result.status == "failed"
    assert any("21 nights" in w for w in result.warnings)


async def test_21_nights_is_allowed(make_ctx):
    text = request_text(depart=future(40), ret=future(40 + 21))
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1, user_request=text))
    assert result.status == "success"


async def test_origin_and_destination_must_differ(make_ctx):
    text = request_text(origin="Goa", destination="Goa")
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1, user_request=text))
    assert result.status == "failed"
    assert any("same place" in w for w in result.warnings)


async def test_a_garbled_date_is_reported_specifically(make_ctx, fake_groq):
    fake_groq.respond_structured(
        "trip_intake",
        {
            "origin_city": "Delhi", "origin_iata": "DEL", "destination_city": "Goa",
            "destination_iata": "GOI", "depart_date": "next friday", "return_date": RETURN,
            "travellers": 2, "budget": 60000, "currency": "INR", "interests": [],
        },
    )
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.status == "failed"
    assert any("next friday" in w for w in result.warnings)


async def test_currency_defaults_to_inr_and_says_so(make_ctx, fake_groq):
    fake_groq.respond_structured(
        "trip_intake",
        {
            "origin_city": "Delhi", "origin_iata": "DEL", "destination_city": "Goa",
            "destination_iata": "GOI", "depart_date": DEPART, "return_date": RETURN,
            "travellers": None, "budget": 40000, "currency": None, "interests": ["Beaches", "beaches"],
        },
    )
    ctx = make_ctx(agent="intake_agent", task_id=1, user_request="a trip please")
    result = await run_intake(ctx)
    assert result.status == "success"
    trip = result.data["trip"]
    assert trip["currency"] == "INR"
    assert trip["travellers"] == 1
    assert trip["interests"] == ["beaches"]
    assert any("currency" in w.lower() for w in result.warnings)
    assert any("travellers" in w.lower() for w in result.warnings)


async def test_a_non_default_currency_is_kept(make_ctx):
    result = await run_intake(
        make_ctx(agent="intake_agent", task_id=1, user_request=request_text(currency="EUR", budget=900))
    )
    assert result.data["trip"]["currency"] == "EUR"


# --- the model is down -----------------------------------------------------------------


async def test_model_outage_falls_back_to_the_standard_sentence(make_ctx, fake_groq):
    for model in FAST_MODELS:
        fake_groq.fail_always(model, 500)
    result = await run_intake(make_ctx(agent="intake_agent", task_id=1))
    assert result.status == "success"
    assert result.data["trip"]["destination_city"] == "Goa"
    assert any("read from its text directly" in w for w in result.warnings)


async def test_model_outage_with_free_text_fails_readably(make_ctx, fake_groq):
    for model in FAST_MODELS:
        fake_groq.fail_always(model, 500)
    ctx = make_ctx(
        agent="intake_agent", task_id=1, user_request="somewhere warm next month, not too pricey"
    )
    result = await run_intake(ctx)
    assert result.status == "failed"
    assert result.warnings[0].startswith("Missing:")


async def test_model_output_fills_gaps_the_parser_cannot(make_ctx, fake_groq):
    # Free text the regex cannot read; the model can.
    fake_groq.respond_structured(
        "trip_intake",
        {
            "origin_city": "Mumbai", "origin_iata": "BOM", "destination_city": "Jaipur",
            "destination_iata": "JAI", "depart_date": DEPART, "return_date": RETURN,
            "travellers": 3, "budget": 90000, "currency": "INR", "interests": ["forts"],
        },
    )
    ctx = make_ctx(agent="intake_agent", task_id=1, user_request="three of us fancy Jaipur from Mumbai")
    result = await run_intake(ctx)
    assert result.status == "success"
    assert result.data["trip"]["travellers"] == 3
    assert result.data["trip"]["destination_iata"] == "JAI"
