"""What a full run stores, field by field: `trips`, `itineraries` and `bookings`.

A real eight-step run (real executor, real agents) against the fake providers and the recorded
Groq responses, then the stored documents are read back and compared with what the agents
returned. Equally important is what must NOT be there: no tokens, model names, claims, raw
provider dumps or tool logs, in any document of any collection.
"""

from __future__ import annotations

import json
import re

import pytest
from bson import ObjectId

from agentflow.db.schema import collection_names
from tests.unit.travel.conftest import DEPART, RETURN, request_text

NEW_LAYOUT = {
    "users", "sessions", "login_attempts", "audit_log", "destinations", "provider_cache",
    "trips", "itineraries", "bookings", "runs", "run_steps",
}

#: Keys that would mean engine bookkeeping leaked into a travel document.
FORBIDDEN_KEYS = {
    "claims", "unverified_claims", "usage", "tokens", "total_tokens", "prompt_tokens", "completion_tokens",
    "reasoning_tokens", "model", "models", "model_tier", "latency_ms", "cost_usd", "fallback_reason",
    "tool", "tool_calls", "tools", "arguments", "raw", "raw_ref", "kept_sources", "calculation", "prompt",
    "messages", "events", "totals",
}
FORBIDDEN_TEXT = ("gpt-oss", "qwen", "prompt-guard", "llama", "groq", "reasoning_effort")


def walk(value, path=""):
    """Every (path, key, value) in a nested document."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield f"{path}.{key}", key, inner
            yield from walk(inner, f"{path}.{key}")
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            yield from walk(inner, f"{path}[{index}]")


async def everything(db) -> dict[str, list[dict]]:
    return {name: await db[name].find({}).to_list(1000) for name in await db.list_collection_names()}


def step(doc: dict, key: str) -> dict:
    return next(s for s in doc["planning"]["steps"] if s["key"] == key)


async def booking_rows(db, trip_id) -> dict[str, dict]:
    return {r["kind"]: r for r in await db.bookings.find({"trip_id": trip_id}).to_list(10)}


# --- a clean run ---------------------------------------------------------------------------------


async def test_the_trip_document_after_a_booked_run(stack):
    trip_id, outcome = await stack.run()
    assert outcome.status == "completed"
    doc = await stack.trip(trip_id)

    assert doc["schema_version"] == 2 and doc["user_id"] == stack.user_id and doc["rerun_of"] is None
    assert doc["title"] == "Delhi → Goa"
    assert doc["status"] == "booked"
    assert doc["warnings"] and all(isinstance(w, str) for w in doc["warnings"])
    assert doc["created_at"] <= doc["updated_at"]

    request = doc["request"]
    assert request["source_text"] == request_text()
    assert request["origin"] == {"city": "Delhi", "iata": "DEL", "country_code": None}
    assert request["destination"]["city"] == "Goa" and request["destination"]["iata"] == "GOI"
    assert request["destination"]["country_code"] == "IN"
    assert isinstance(request["destination"]["lat"], float) and isinstance(request["destination"]["lon"], float)
    assert request["destination"]["timezone"] is None  # no destinations table in this run
    assert (request["depart_date"], request["return_date"], request["nights"]) == (DEPART, RETURN, 4)
    assert request["travellers"] == 2
    assert request["budget"] == {"amount": 60000.0, "currency": "INR"}
    assert request["interests"] == ["beaches", "seafood"]


async def test_the_planning_block_is_the_compact_record_of_how_it_went(stack):
    trip_id, _ = await stack.run()
    planning = (await stack.trip(trip_id))["planning"]
    assert planning["state"] == "completed"
    assert planning["started_at"] <= planning["finished_at"]
    assert isinstance(planning["duration_ms"], int) and planning["duration_ms"] >= 0
    assert set(planning) == {"state", "started_at", "finished_at", "duration_ms", "steps"}

    assert [s["key"] for s in planning["steps"]] == [
        "understand", "flights", "hotels", "places", "itinerary", "booking", "verification", "answer",
    ]
    for s in planning["steps"]:
        assert set(s) == {"key", "label", "status", "attempts", "started_at", "finished_at", "duration_ms", "note", "warnings"}
        assert s["status"] == "done" and s["attempts"] == 1
        assert s["started_at"] <= s["finished_at"] and s["duration_ms"] >= 0
        assert s["note"] and len(s["note"]) <= 240 and "\n" not in s["note"]
        assert all(isinstance(w, str) for w in s["warnings"])
    by_key = {s["key"]: s for s in planning["steps"]}
    assert by_key["understand"]["note"].startswith("Delhi → Goa, ")
    assert re.match(r"Found \d outbound and \d return flights for DEL to GOI", by_key["flights"]["note"])
    assert by_key["booking"]["note"].startswith("Booked the flight")
    assert by_key["verification"]["note"] == "All checks passed."
    assert re.fullmatch(r"Wrote your trip summary, citing \d+ sources?\.", by_key["answer"]["note"])
    assert by_key["flights"]["label"] == "Search flights Delhi → Goa"


async def test_the_headline_is_the_summary_the_trip_list_reads(stack):
    trip_id, outcome = await stack.run()
    doc = await stack.trip(trip_id)
    itinerary = outcome.task_results[5].data
    outbound, inbound = itinerary["flight"]["outbound"], itinerary["flight"]["inbound"]
    assert doc["headline"] == {
        "flight": {
            "airline": outbound["airline"],
            "outbound_departure": outbound["departure_time"],
            "return_departure": inbound["departure_time"],
            "total": itinerary["budget"]["flights"],
            "currency": "INR",
        },
        "hotel": {
            "name": itinerary["hotel"]["name"],
            "stars": itinerary["hotel"]["stars"],
            "total": itinerary["hotel"]["total_price"],
            "currency": "INR",
        },
        "spent": itinerary["budget"]["spent"],
        "remaining": itinerary["budget"]["remaining"],
        "within_budget": True,
    }
    assert doc["headline"]["hotel"]["name"] == "Seaside Residency Candolim"
    assert doc["headline"]["spent"] == 41400 and doc["headline"]["remaining"] == 18600


async def test_the_booking_summary_points_at_the_reservations(stack):
    trip_id, outcome = await stack.run()
    doc = await stack.trip(trip_id)
    rows = await booking_rows(stack.db, trip_id)
    booking = doc["booking"]
    assert booking["status"] == "booked" and booking["sandbox"] is True
    assert booking["flight_booking_id"] == str(rows["flight"]["_id"])
    assert booking["hotel_booking_id"] == str(rows["hotel"]["_id"])
    assert booking["booked_at"] == max(rows["flight"]["booked_at"], rows["hotel"]["booked_at"])
    assert booking["notes"] == outcome.task_results[6].data["notes"]
    assert booking["legs"]["flight"] == {"status": "booked", "message": "Booked in the Duffel sandbox. No money moved."}
    assert booking["legs"]["hotel"]["status"] == "booked"


async def test_who_travels_comes_from_the_reservation(stack):
    trip_id, _ = await stack.run()
    assert (await stack.trip(trip_id))["travellers"] == [
        {"role": "lead", "given_name": "Asha", "family_name": "Rao", "email": "asha@test.com", "is_placeholder": False},
        {"role": "companion", "given_name": "Traveller", "family_name": "Two", "email": None, "is_placeholder": True},
    ]


async def test_the_verification_block_lists_every_check(stack):
    trip_id, outcome = await stack.run()
    verification = (await stack.trip(trip_id))["verification"]
    assert verification["passed"] is True and verification["issues"] == []
    assert [c["key"] for c in verification["checks"]] == [
        "has_material_to_verify", "sources_valid", "upstream_ok", "citations_resolve",
        "all_claims_cited", "calculations_consistent", "claimed_actions_have_tool_results",
    ]
    assert all(c["passed"] is True and c["label"] for c in verification["checks"])
    assert verification["review"] == outcome.task_results[7].data.review
    assert verification["checked_at"] is not None
    assert set(verification) == {"passed", "checks", "issues", "review", "checked_at"}


async def test_the_users_counters_follow_the_run(stack):
    await stack.run()
    stats = (await stack.db.users.find_one({"_id": ObjectId(stack.user_id)}))["stats"]
    assert stats["trips"] == 1 and stats["bookings"] == 2 and stats["last_trip_at"] is not None


# --- the itinerary ------------------------------------------------------------------------------


async def test_the_itinerary_document_holds_the_plan(stack):
    trip_id, outcome = await stack.run()
    docs = await stack.db.itineraries.find({}).to_list(10)
    assert len(docs) == 1
    doc = docs[0]
    plan = outcome.task_results[5].data

    assert set(doc) == {
        "_id", "schema_version", "trip_id", "user_id", "version", "currency", "options", "selection",
        "budget", "weather", "days", "notes", "sources", "summary_markdown", "created_at", "updated_at",
    }
    assert doc["trip_id"] == trip_id and doc["user_id"] == stack.user_id
    assert doc["schema_version"] == 2 and doc["version"] == 1 and doc["currency"] == "INR"
    assert doc["created_at"] <= doc["updated_at"]

    assert doc["selection"] == {"flight": plan["flight"], "hotel": plan["hotel"]}
    assert doc["budget"] == plan["budget"]
    assert doc["days"] == plan["days"] and len(doc["days"]) == 5
    assert doc["weather"] == plan["weather"]
    assert doc["notes"] == plan["notes"]
    assert doc["summary_markdown"] == outcome.final_answer and doc["summary_markdown"].startswith("# Delhi → Goa: 5-day trip")


async def test_the_options_snapshot_is_what_the_providers_returned(stack):
    trip_id, outcome = await stack.run()
    options = (await stack.db.itineraries.find_one({"trip_id": trip_id}))["options"]
    flights, hotels, places = (outcome.task_results[i].data for i in (2, 3, 4))
    assert set(options) == {"flights", "hotels", "places"}
    assert options["flights"] == {
        "outbound": flights["outbound"], "inbound": flights["inbound"], "bookable": flights["bookable"],
    }
    assert 1 <= len(options["flights"]["outbound"]) <= 5 and options["flights"]["bookable"] is True
    assert options["hotels"] == hotels["options"] and 1 <= len(options["hotels"]) <= 8
    assert options["places"] == {"food": places["food"], "sights": places["sights"]}
    assert set(options["flights"]["outbound"][0]) == {
        "origin", "destination", "departure_time", "arrival_time", "airline", "flight_number",
        "duration_minutes", "stops", "price", "currency", "source_url",
    }


async def test_the_sources_are_numbered_by_task_and_browsable(stack):
    trip_id, outcome = await stack.run()
    doc = await stack.db.itineraries.find_one({"trip_id": trip_id})
    numbers = [s["n"] for s in doc["sources"]]
    assert numbers == sorted(set(numbers))  # sorted, none twice
    assert {n // 100 for n in numbers} == {1, 2, 3, 4, 5, 6}
    for source in doc["sources"]:
        assert set(source) == {"n", "title", "url"}
        assert source["url"].startswith("https://") and source["title"]
    expected = {s.source_number for i in range(1, 8) for s in outcome.task_results[i].sources}
    assert set(numbers) == expected
    assert 601 in numbers and 602 in numbers  # the reservations are cited too


async def test_the_booking_documents_are_what_the_provider_confirmed(stack):
    trip_id, outcome = await stack.run()
    rows = await booking_rows(stack.db, trip_id)
    assert set(rows) == {"flight", "hotel"}
    flight, hotel = rows["flight"], rows["hotel"]
    payload = outcome.task_results[6].data
    assert flight["status"] == "confirmed" and hotel["status"] == "confirmed"
    assert flight["reference"]["code"] == payload["flight"]["reference"]
    assert flight["reference"]["provider_order_id"] == payload["flight"]["order_id"]
    assert hotel["reference"]["code"] == payload["hotel"]["booking_id"]
    assert hotel["reference"]["confirmation_code"] == payload["hotel"]["confirmation_code"]
    assert flight["price"] == {"amount": payload["flight"]["total_amount"], "currency": payload["flight"]["currency"]}
    assert flight["flight"]["slices"] == payload["flight"]["slices"]
    assert hotel["hotel"]["name"] == "Seaside Residency Candolim" and hotel["hotel"]["nights"] == 4
    for row in rows.values():
        assert row["trip_id"] == trip_id and row["user_id"] == stack.user_id and row["sandbox"] is True
        assert [a["outcome"] for a in row["attempts"]] == ["ok"]


# --- nothing engine-shaped is stored ---------------------------------------------------------------


async def test_no_document_contains_tokens_models_claims_or_tool_logs(stack):
    await stack.run()
    stored = await everything(stack.db)
    assert {"trips", "itineraries", "bookings"} <= set(stored)
    for collection, docs in stored.items():
        for doc in docs:
            for path, key, value in walk(doc):
                assert key not in FORBIDDEN_KEYS, f"{collection}{path}"
                if isinstance(value, str):
                    lowered = value.lower()
                    for text in FORBIDDEN_TEXT:
                        assert text not in lowered, f"{collection}{path} mentions {text!r}"


async def test_after_a_run_only_the_new_layout_exists(stack):
    await stack.run()
    names = set(await stack.db.list_collection_names())
    assert names <= NEW_LAYOUT
    assert {"trips", "itineraries", "bookings", "users"} <= names
    assert set(collection_names()) == NEW_LAYOUT
    for gone in ("workflows", "workflow_tasks", "agent_events", "llm_calls", "research_raw",
                 "search_cache", "tool_invocations", "refresh_tokens"):
        assert gone not in names


async def test_the_claims_stay_in_memory_where_verification_needs_them(stack):
    # Verification and the answer composer still receive claims and sources from the agents;
    # only what is persisted changed.
    _, outcome = await stack.run()
    assert outcome.task_results[2].claims and outcome.task_results[5].claims
    assert any(c.calculation for c in outcome.task_results[5].claims)
    assert outcome.task_results[8].sources
    assert outcome.task_results[7].data.checks["all_claims_cited"] is True


# --- runs that go differently ------------------------------------------------------------------------


async def test_provider_outages_leave_a_plan_without_those_options(stack):
    stack.providers.fail("hotels", message="LiteAPI returned 503")
    stack.providers.fail("flight_search", message="SerpApi quota exceeded")
    trip_id, outcome = await stack.run()
    doc = await stack.trip(trip_id)
    assert doc["planning"]["state"] == "completed_with_errors" == outcome.status
    assert doc["status"] == "planned"
    assert step(doc, "flights")["status"] == "failed" and "SerpApi quota exceeded" in step(doc, "flights")["note"]
    assert step(doc, "hotels")["status"] == "failed" and "LiteAPI returned 503" in step(doc, "hotels")["note"]
    assert step(doc, "itinerary")["status"] == "done" and step(doc, "answer")["status"] == "done"
    assert doc["headline"]["flight"] is None and doc["headline"]["hotel"] is None
    assert doc["booking"]["status"] == "skipped" and doc["booking"]["flight_booking_id"] is None
    assert doc["travellers"] == []
    assert await stack.db.bookings.count_documents({}) == 0
    itinerary = await stack.db.itineraries.find_one({"trip_id": trip_id})
    assert set(itinerary["options"]) == {"places"}
    assert itinerary["selection"] == {"flight": None, "hotel": None}
    assert "Flight search failed" in itinerary["summary_markdown"]
    assert (await stack.db.users.find_one({"_id": ObjectId(stack.user_id)}))["stats"]["bookings"] == 0


async def test_an_over_budget_plan_is_planned_and_never_booked(stack):
    trip_id, _ = await stack.run(request_text(budget=15000))
    doc = await stack.trip(trip_id)
    assert doc["status"] == "planned"
    assert doc["headline"]["within_budget"] is False and doc["headline"]["remaining"] < 0
    assert doc["booking"]["status"] == "skipped"
    assert "over budget" in doc["booking"]["notes"][0].lower()
    assert doc["booking"]["legs"]["flight"]["status"] == "skipped"
    assert await stack.db.bookings.count_documents({}) == 0


async def test_a_partial_booking_makes_a_partially_booked_trip(stack):
    stack.providers.fail("hotels.book", message="LiteAPI prebook expired")
    trip_id, _ = await stack.run()
    doc = await stack.trip(trip_id)
    rows = await booking_rows(stack.db, trip_id)
    assert doc["status"] == "partially_booked"
    assert doc["booking"]["status"] == "partial"
    assert doc["booking"]["flight_booking_id"] == str(rows["flight"]["_id"])
    assert doc["booking"]["hotel_booking_id"] is None
    assert doc["booking"]["legs"]["hotel"]["status"] == "failed"
    assert "prebook expired" in doc["booking"]["legs"]["hotel"]["message"]
    assert "prebook expired" in doc["booking"]["notes"][0]
    assert rows["hotel"]["status"] == "failed" and "prebook expired" in rows["hotel"]["attempts"][0]["message"]
    assert (await stack.db.users.find_one({"_id": ObjectId(stack.user_id)}))["stats"]["bookings"] == 1


async def test_a_denied_approval_leaves_a_planned_trip(stack, set_settings):
    import asyncio

    from agentflow.travel.plan import build_trip_plan

    set_settings(auto_book=False)
    text = request_text()
    trip_id = await stack.new_trip(text)
    run = asyncio.create_task(stack.executor.run(trip_id, build_trip_plan(text), text, stack.user_id))
    pending = []
    for _ in range(500):
        pending = stack.approvals.pending(trip_id)
        if pending or run.done():
            break
        await asyncio.sleep(0.02)
    assert pending
    # While the person decides, the trip says so.
    doc = await stack.trip(trip_id)
    assert doc["planning"]["state"] == "running" and step(doc, "booking")["status"] == "running"
    stack.approvals.decide(pending[0].request_id, False, workflow_id=trip_id)
    await asyncio.wait_for(run, timeout=30)
    doc = await stack.trip(trip_id)
    assert doc["status"] == "planned" and doc["booking"]["status"] == "skipped"
    assert "not approved" in doc["booking"]["notes"][0]
    assert await stack.db.bookings.count_documents({}) == 0


async def test_a_missing_budget_stops_at_intake_and_stores_only_the_request(stack):
    text = f"Plan a trip from Delhi to Goa, departing {DEPART} and returning {RETURN}, for 2 travellers."
    trip_id, outcome = await stack.run(text)
    doc = await stack.trip(trip_id)
    assert outcome.status == "failed"
    assert doc["planning"]["state"] == "failed" and doc["status"] == "failed"
    assert doc["request"] == {"source_text": text}
    assert doc["headline"] is None and doc["booking"] is None and doc["verification"] is None
    assert step(doc, "understand")["status"] == "failed" and "Missing: budget" in step(doc, "understand")["note"]
    assert {s["status"] for s in doc["planning"]["steps"] if s["key"] != "understand"} == {"skipped"}
    assert any("Missing: budget" in w for w in doc["warnings"])
    assert await stack.db.itineraries.count_documents({}) == 0 and await stack.db.bookings.count_documents({}) == 0


async def test_a_model_outage_is_recorded_as_a_note_on_the_plan(stack):
    for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
        stack.groq.fail_always(model, 500)
    trip_id, outcome = await stack.run()
    assert outcome.status.startswith("completed")
    itinerary = await stack.db.itineraries.find_one({"trip_id": trip_id})
    assert any("standard layout" in n for n in itinerary["notes"])
    assert (await stack.trip(trip_id))["status"] == "booked"
    # The outage itself is not recorded anywhere: no model name, no router state.
    for docs in (await everything(stack.db)).values():
        for doc in docs:
            assert "gpt-oss" not in json.dumps(doc, default=str)


async def test_running_the_same_trip_twice_books_once(stack):
    # A re-delivered run: the unique (trip_id, kind) claim means nothing is booked twice.
    from agentflow.travel.plan import build_trip_plan

    text = request_text()
    trip_id = await stack.new_trip(text)
    await stack.executor.run(trip_id, build_trip_plan(text), text, stack.user_id)
    stack.providers.reset_counts()
    outcome = await stack.executor.run(trip_id, build_trip_plan(text), text, stack.user_id)
    assert stack.providers.count("flight_booking.create_order") == 0 and stack.providers.count("hotels.book") == 0
    assert outcome.task_results[6].data["flight"]["message"].startswith("Already booked")
    assert await stack.db.bookings.count_documents({}) == 2
    assert await stack.db.itineraries.count_documents({}) == 1
    assert (await stack.trip(trip_id))["status"] == "booked"
    sources = (await stack.db.itineraries.find_one({"trip_id": trip_id}))["sources"]
    assert len({s["n"] for s in sources}) == len(sources)  # merged by number, not doubled


async def test_a_rerun_is_a_new_trip_with_its_own_plan(stack):
    first, _ = await stack.run()
    again = await stack.new_trip(rerun_of=first)
    from agentflow.travel.plan import build_trip_plan

    await stack.executor.run(again, build_trip_plan(request_text()), request_text(), stack.user_id)
    assert (await stack.trip(again))["rerun_of"] == first
    assert await stack.db.itineraries.count_documents({}) == 2
    assert await stack.db.trips.count_documents({"rerun_of": first}) == 1


async def test_the_destinations_table_fills_in_what_the_geocoder_used_to(stack):
    from agentflow.db.repositories.destinations import seed_curated

    await seed_curated(stack.db)
    text = request_text(origin="New Delhi", destination="Panjim")  # aliases, not the curated names
    trip_id, outcome = await stack.run(text)
    assert outcome.status.startswith("completed"), outcome.warnings
    doc = await stack.trip(trip_id)
    assert doc["title"] == "Delhi → Goa"
    assert doc["request"]["origin"] == {"city": "Delhi", "iata": "DEL", "country_code": "IN"}
    destination = doc["request"]["destination"]
    assert destination["city"] == "Goa" and destination["iata"] == "GOI" and destination["country_code"] == "IN"
    assert destination["timezone"] == "Asia/Kolkata"
    assert destination["lat"] == pytest.approx(15.4957) and destination["lon"] == pytest.approx(73.8262)
    # No airport lookup, no geocoding: the table answered.
    assert stack.providers.count("geo.geocode") == 0
    assert stack.providers.count("flight_booking.resolve_airport") == 0
    sources = (await stack.db.itineraries.find_one({"trip_id": trip_id}))["sources"]
    assert 101 not in {s["n"] for s in sources}  # the geocoding page was never cited
