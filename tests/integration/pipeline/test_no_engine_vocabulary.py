"""No text the pipeline stores or emits may use engine vocabulary.

The product is a plain travel product: a traveller never reads about models, tokens, prompts,
fallbacks, agents or tasks. Real runs showed backend warnings leaking exactly that, so this scans
every stored string (trips, itineraries, bookings and the planner's runs and run_steps) and every emitted event text from runs that
go well, runs where a model is down, where providers fail, where the plan is over budget, where
booking half works, and where intake stops. A word on the list fails the test, with its path.
"""

from __future__ import annotations

import re

import pytest

from tests.unit.travel.conftest import DEPART, RETURN, request_text

#: What must never appear in text a traveller can read.
FORBIDDEN = re.compile(
    r"\b(tokens?|models?|fall(?:ing)?[ -]?backs?|llms?|prompts?|agents?|deterministic|junk|"
    r"language model|artificial|tasks?|workflows?|tool calls?|api keys?)\b|\bAI\b(?!\s?\d)",
    re.IGNORECASE,
)

#: Fields that are not our text: what the traveller typed, and the legacy event keys.
SKIP_KEYS = {"source_text", "assigned_agent", "agent"}

MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b")


def strings(value, path=""):
    """Every `(path, text)` in a nested document, except what is not ours to police."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in SKIP_KEYS:
                continue
            yield from strings(inner, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, inner in enumerate(value):
            yield from strings(inner, f"{path}[{index}]")
    elif isinstance(value, str):
        yield path, value


async def stored_text(db):
    for collection in ("trips", "itineraries", "bookings", "runs", "run_steps"):
        for doc in await db[collection].find({}).to_list(100):
            doc.pop("_id", None)
            for path, text in strings(doc, collection):
                yield path, text


def emitted_text(stack, trip_id):
    for event in stack.bus.history(trip_id):
        for path, text in strings(event.payload, f"event:{event.type}"):
            yield path, text


# --- the scenarios --------------------------------------------------------------------------------


async def clean_run(stack):
    return await stack.run()


async def model_down(stack):
    for model in MODELS:
        stack.groq.fail_always(model, 500)
    return await stack.run()


async def itinerary_model_returns_nothing_usable(stack):
    stack.groq.respond_structured("itinerary_days", "this is not json")
    return await stack.run()


async def itinerary_model_arranges_only_some_days(stack):
    import json

    stack.groq.respond_structured(
        "itinerary_days",
        json.dumps({
            "days": [{"day": 2, "title": "Beach day", "items": [
                {"slot": "morning", "kind": "sight", "title": "", "note": "Costs INR 500", "place_index": 0},
                {"slot": "afternoon", "kind": "sight", "title": "", "note": "", "place_index": 0},
                {"slot": "evening", "kind": "sight", "title": "", "note": "", "place_index": 999},
            ]}],
            "notes": [],
        }),
    )
    return await stack.run()


async def providers_down(stack):
    stack.providers.fail("hotels", message="LiteAPI returned 503")
    stack.providers.fail("flight_search", message="SerpApi quota exceeded")
    stack.providers.make_unavailable("weather")
    return await stack.run()


async def every_provider_unavailable(stack):
    stack.providers.make_unavailable("flight_search", "hotels", "places", "weather", "flight_booking", "geo")
    return await stack.run()


async def over_budget(stack):
    return await stack.run(request_text(budget=15000))


async def half_booked(stack):
    stack.providers.fail("hotels.book", message="LiteAPI prebook expired")
    return await stack.run()


async def flight_booking_fails(stack):
    stack.providers.fail("flight_booking.create_order", message="sold out")
    return await stack.run()


async def booking_refused_by_the_sandbox_guard(stack):
    stack.set_settings(duffel_api_token="duffel_live_abc123")
    return await stack.run()


async def intake_stops(stack):
    return await stack.run(f"Plan a trip from Delhi to Goa, departing {DEPART} and returning {RETURN}, for 2 travellers.")


async def a_step_times_out(stack):
    from agentflow.travel.plan import build_trip_plan

    async def slow(ctx):
        import asyncio

        await asyncio.sleep(5)

    stack.executor.runners["hotel_agent"] = slow
    text = request_text()
    trip_id = await stack.new_trip(text)
    plan = build_trip_plan(text)
    plan.tasks[2].timeout_seconds = 1
    plan.tasks[2].max_retries = 0
    outcome = await stack.executor.run(trip_id, plan, text, stack.user_id)
    return trip_id, outcome


async def a_step_crashes(stack):
    async def explode(ctx):
        raise RuntimeError("kaboom: internal detail with a Traceback")

    stack.executor.runners["places_agent"] = explode
    from agentflow.travel.plan import build_trip_plan

    text = request_text()
    trip_id = await stack.new_trip(text)
    plan = build_trip_plan(text)
    plan.tasks[3].max_retries = 0
    return trip_id, await stack.executor.run(trip_id, plan, text, stack.user_id)


async def cancelled_before_it_began(stack):
    from agentflow.travel.plan import build_trip_plan

    text = request_text()
    trip_id = await stack.new_trip(text)
    await stack.executor.cancel(trip_id)
    return trip_id, await stack.executor.run(trip_id, build_trip_plan(text), text, stack.user_id)


async def planning_failed(stack):
    trip_id = await stack.new_trip()
    await stack.executor.finish_without_running(trip_id, "failed", "Planning failed: the request could not be read.")
    return trip_id, None


async def review_pending(stack):
    stack.set_settings(review_before_booking=True)
    return await stack.run(request_text() + " Style: luxury.")


async def _review_flow(stack, *, budget=60000, hotel="Baga Beach Rooms", book=True):
    from agentflow.orchestrator import review
    from agentflow.travel import alternatives
    from agentflow.travel.evidence import trip_from_request

    stack.set_settings(review_before_booking=True)
    trip_id, outcome = await stack.run(request_text(budget=budget))
    trip = await stack.trip(trip_id)
    itinerary = await stack.db.itineraries.find_one({"trip_id": trip_id})
    options = alternatives.Options(trip_from_request(trip["request"]), itinerary)
    hotel_id = next(i for i, h in options.hotels.items() if h.name == hotel)
    await review.change_selection(stack.db, trip, stack.user_id, hotel_id=hotel_id)
    if book:
        trip = await stack.trip(trip_id)
        itinerary = await stack.db.itineraries.find_one({"trip_id": trip_id})
        await review.begin_booking(stack.db, trip, itinerary, stack.user_id)
        await review.run_booking_job(stack.db, stack.providers, stack.executor.recorder, trip_id, stack.user_id)
    return trip_id, outcome


async def review_changed_then_booked(stack):
    return await _review_flow(stack)


async def review_changed_to_an_over_budget_hotel(stack):
    return await _review_flow(stack, budget=40000, hotel="The Leela Goa Resort", book=False)


async def review_booking_half_works(stack):
    stack.providers.fail("hotels.book", message="LiteAPI prebook expired")
    return await _review_flow(stack)


SCENARIOS = [
    clean_run,
    model_down,
    itinerary_model_returns_nothing_usable,
    itinerary_model_arranges_only_some_days,
    providers_down,
    every_provider_unavailable,
    over_budget,
    half_booked,
    flight_booking_fails,
    booking_refused_by_the_sandbox_guard,
    intake_stops,
    a_step_times_out,
    a_step_crashes,
    cancelled_before_it_began,
    planning_failed,
    review_pending,
    review_changed_then_booked,
    review_changed_to_an_over_budget_hotel,
    review_booking_half_works,
]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.__name__)
async def test_nothing_stored_or_emitted_uses_engine_vocabulary(stack, set_settings, scenario):
    stack.set_settings = set_settings
    trip_id, _outcome = await scenario(stack)

    leaks = []
    async for path, text in stored_text(stack.db):
        if FORBIDDEN.search(text):
            leaks.append((path, text[:160]))
    for path, text in emitted_text(stack, trip_id):
        if FORBIDDEN.search(text):
            leaks.append((path, text[:160]))
    assert not leaks, leaks


# --- the wording itself -------------------------------------------------------------------------------


async def test_the_verification_review_reads_like_a_travel_product(stack):
    trip_id, _ = await stack.run()
    review = (await stack.trip(trip_id))["verification"]["review"]
    assert review == "Checked by code: every price has a source, every total adds up, and every booking has a confirmation."


async def test_a_model_outage_reads_calmly_in_travel_terms(stack):
    trip_id, _ = await model_down(stack)
    doc = await stack.trip(trip_id)
    itinerary = await stack.db.itineraries.find_one({"trip_id": trip_id})
    layout = "The day plan uses our standard layout (sights and meals spread evenly across the days)."
    assert layout in itinerary["notes"]
    assert layout in next(s for s in doc["planning"]["steps"] if s["key"] == "itinerary")["warnings"]
    assert any(w.endswith(layout) for w in doc["warnings"])
    understand = next(s for s in doc["planning"]["steps"] if s["key"] == "understand")
    assert any("read from its text directly" in w for w in understand["warnings"])


async def test_step_notes_are_short_sentences_and_the_answer_note_is_short(stack):
    trip_id, _ = await stack.run()
    doc = await stack.trip(trip_id)
    for step in doc["planning"]["steps"]:
        assert step["note"] and len(step["note"]) <= 240 and "\n" not in step["note"] and "#" not in step["note"]
    answer = next(s for s in doc["planning"]["steps"] if s["key"] == "answer")
    assert re.fullmatch(r"Wrote your trip summary, citing \d+ sources?\.", answer["note"])
    itinerary = await stack.db.itineraries.find_one({"trip_id": trip_id})
    assert itinerary["summary_markdown"].startswith("# ") and itinerary["summary_markdown"] not in answer["note"]


async def test_trip_warnings_name_the_step_not_a_task_number(stack):
    trip_id, _ = await providers_down(stack)
    warnings = (await stack.trip(trip_id))["warnings"]
    assert "Some parts could not be completed: Flights, Hotels." in warnings
    assert any(w.startswith("Flights: ") for w in warnings)
    assert not any(re.match(r"Task \d", w) for w in warnings)


async def test_a_crashed_step_never_shows_its_internal_error(stack):
    trip_id, _ = await a_step_crashes(stack)
    doc = await stack.trip(trip_id)
    text = " ".join(doc["warnings"]) + " ".join(w for s in doc["planning"]["steps"] for w in s["warnings"])
    assert "kaboom" not in text and "Traceback" not in text
    assert "something unexpected went wrong" in text.lower()


def test_the_scan_itself_catches_the_words_it_is_for():
    for sentence in (
        "The language model was unavailable",
        "Used the deterministic builder",
        "fallback arrangement",
        "Task 2 failed",
        "returned junk",
        "token limit",
        "the agent said so",
        "Powered by AI",
        "workflow cancelled",
    ):
        assert FORBIDDEN.search(sentence), sentence
    for sentence in (
        "Fly DEL to GOI, IndiGo 6E 6093",
        "Air India AI 882 departs 09:30",
        "Sandbox flight prices are not real fares; the flight in the plan used Google Flights prices.",
        "The day plan uses our standard layout (sights and meals spread evenly across the days).",
        "Booked in the Duffel sandbox. No money moved.",
    ):
        assert not FORBIDDEN.search(sentence), sentence
