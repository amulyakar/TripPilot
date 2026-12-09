import re

import pytest

from agentflow.agents.base import AgentResult, Claim
from agentflow.agents.booking import run_booking
from agentflow.agents.intake import run_intake
from agentflow.agents.itinerary import run_itinerary
from agentflow.agents.response import run_response
from agentflow.agents.verification import run_verification
from tests.unit.travel.conftest import make_trip, run_upstream, trip_result

HEADINGS = ["## Summary", "## Flights", "## Hotel", "## Budget", "## Day-by-day plan", "## Weather", "## Bookings", "## Sources"]


async def pipeline(make_ctx, trip=None, providers=None, *, user_id=None) -> dict[int, AgentResult]:
    """Tasks 1 to 7 as the executor would hand them to the response agent."""
    results: dict[int, AgentResult] = {1: trip_result(trip)}
    results.update(await run_upstream(make_ctx, trip, providers=providers))
    ctx = make_ctx(
        agent="itinerary_agent", task_id=5,
        deps={k: results[k] for k in (2, 3, 4)}, upstream={1: results[1]}, providers=providers,
    )
    results[5] = await run_itinerary(ctx)
    results[6] = await run_booking(
        make_ctx(agent="booking_agent", task_id=6, deps={5: results[5]}, providers=providers, user_id=user_id)
    )
    results[7] = await run_verification(
        make_ctx(agent="verification_agent", task_id=7, deps={k: results[k] for k in (2, 3, 4, 5, 6)}, providers=providers)
    )
    return results


async def respond(make_ctx, results, providers=None) -> AgentResult:
    ctx = make_ctx(agent="response_agent", task_id=8, deps=results, providers=providers)
    return await run_response(ctx)


async def test_composes_the_contract_headings_in_order(make_ctx):
    answer = (await respond(make_ctx, await pipeline(make_ctx))).summary
    assert answer.startswith("# Delhi → Goa: 5-day trip")
    positions = [answer.index(h) for h in HEADINGS]
    assert positions == sorted(positions)


async def test_no_model_is_called_to_write_the_answer(make_ctx, fake_groq):
    results = await pipeline(make_ctx)
    before = fake_groq.call_count_total()
    await respond(make_ctx, results)
    assert fake_groq.call_count_total() == before


async def test_the_budget_is_a_pipe_table_with_the_calculated_figures(make_ctx):
    answer = (await respond(make_ctx, await pipeline(make_ctx))).summary
    table = answer.split("## Budget")[1].split("## Day-by-day plan")[0]
    assert "| Item | Amount |" in table and "| --- | --- |" in table
    for row in (
        "| Total budget | INR 60,000 |",
        "| Flights (2 travellers) | INR 23,000 |",
        "| Hotel (4 nights) | INR 18,400 |",
        "| Spent | INR 41,400 |",
        "| Remaining | INR 18,600 |",
        "| Daily allowance (5 days) | INR 3,720 |",
    ):
        assert row in table


async def test_days_have_the_contract_heading_shape(make_ctx):
    answer = (await respond(make_ctx, await pipeline(make_ctx))).summary
    headings = re.findall(r"^### Day (\d+) — (\d{4}-\d{2}-\d{2}) — (.+)$", answer, re.M)
    assert [h[0] for h in headings] == ["1", "2", "3", "4", "5"]


async def test_citations_are_the_retrieving_tasks_numbers(make_ctx):
    results = await pipeline(make_ctx)
    answer = (await respond(make_ctx, results)).summary
    flights = answer.split("## Flights")[1].split("## Hotel")[0]
    hotel = answer.split("## Hotel")[1].split("## Budget")[0]
    assert re.search(r"IndiGo 6E 6093.*\[201\]", flights)
    assert re.search(r"Air India AI 882.*\[202\]", flights)
    assert re.search(r"Seaside Residency Candolim.*\[30\d\]", hotel)
    assert "[5" not in answer.split("## Sources")[0]  # not the itinerary's re-listed copies


async def test_sources_section_lists_exactly_what_the_text_cites(make_ctx):
    result = await respond(make_ctx, await pipeline(make_ctx))
    body, _, listed = result.summary.partition("## Sources")
    cited = {int(n) for n in re.findall(r"\[(\d{3})\]", body)}
    assert cited == {int(n) for n in re.findall(r"- \[(\d{3})\]", listed)}
    assert cited == {s.source_number for s in result.sources}
    assert result.data["used_sources"] == sorted(cited)


async def test_the_booking_section_says_sandbox(make_ctx, user_id=None):
    answer = (await respond(make_ctx, await pipeline(make_ctx))).summary
    bookings = answer.split("## Bookings")[1].split("## Sources")[0]
    assert "**SANDBOX**" in bookings and "no real money moved" in bookings
    assert "**Flight: booked.** Reference SBX" in bookings
    assert "**Hotel: booked.**" in bookings and "confirmation code HCN-" in bookings
    assert re.search(r"\[601\]", bookings) and re.search(r"\[602\]", bookings)


async def test_a_live_booking_does_not_wear_the_sandbox_badge(make_ctx):
    results = await pipeline(make_ctx)
    results[6].data["sandbox"] = False
    answer = (await respond(make_ctx, results)).summary
    assert "SANDBOX" not in answer


async def test_a_booking_without_a_confirmed_record_is_not_called_booked(make_ctx, indexed_db):
    results = await pipeline(make_ctx)
    await indexed_db.bookings.delete_many({})
    answer = (await respond(make_ctx, results)).summary
    assert "**Flight: unconfirmed.**" in answer and "**Hotel: unconfirmed.**" in answer
    assert "**Flight: booked.**" not in answer


async def test_a_partial_booking_is_stated_as_partial(make_ctx, travel):
    travel.fail("hotels.book", message="prebook expired")
    answer = (await respond(make_ctx, await pipeline(make_ctx))).summary
    assert "**Flight: booked.**" in answer
    assert "**Hotel: failed.** " in answer and "prebook expired" in answer
    assert "Only part of the trip was booked" in answer
    assert "only part of the trip is booked" in answer  # in the summary too


async def test_an_over_budget_plan_says_so_and_books_nothing(make_ctx):
    answer = (await respond(make_ctx, await pipeline(make_ctx, make_trip(budget=15000.0)))).summary
    assert "**Over budget** by INR" in answer
    assert "Nothing is booked for a plan over budget" in answer
    assert "**Flight: skipped.**" in answer and "over budget" in answer


async def test_failed_providers_are_named_in_place_and_in_not_established(make_ctx, travel):
    travel.fail("flight_search", message="SerpApi quota exceeded")
    travel.fail("hotels", message="LiteAPI returned 503")
    results = await pipeline(make_ctx, providers=travel)
    # What the executor stores for a task that failed after its retries.
    results[2].warnings = ["failed after 2 attempt(s): " + "; ".join(results[2].warnings)]
    answer = (await respond(make_ctx, results, providers=travel)).summary
    assert "Flight search failed: SerpApi quota exceeded" in answer
    assert "failed after" not in answer
    assert "Hotel search failed: LiteAPI returned 503" in answer
    # Each statement is made once in place and once under Not established, with
    # no "Hotel search failed: Hotel search failed:" stutter.
    assert "failed: Flight search failed" not in answer and "failed: Hotel search failed" not in answer
    not_established = answer.split("## Not established")[1]
    assert "- Flight search failed: SerpApi quota exceeded" in not_established
    assert "- Hotel search failed: LiteAPI returned 503" in not_established


async def test_places_failure_is_stated_in_the_weather_section(make_ctx, travel):
    travel.fail("places", "weather")
    answer = (await respond(make_ctx, await pipeline(make_ctx, providers=travel), providers=travel)).summary
    assert "Place search failed" in answer.split("## Weather")[1]
    assert "Weather failed" in answer.split("## Weather")[1]


async def test_provider_warnings_are_surfaced_plainly(make_ctx, travel):
    from agentflow.travel.models import ProviderResponse

    travel.script("flight_booking.find_offers", ProviderResponse(ok=True, data=[]))
    answer = (await respond(make_ctx, await pipeline(make_ctx, providers=travel), providers=travel)).summary
    assert "_Note: The booking provider has no sandbox offers for this route" in answer
    assert "no offers exist for this route" in answer


async def test_a_claim_with_no_evidence_lands_under_unverified(make_ctx):
    results = await pipeline(make_ctx)
    results[2].claims.append(Claim(text="The airline guarantees a window seat."))
    result = await respond(make_ctx, results)
    assert "## Unverified claims" in result.summary
    assert "The airline guarantees a window seat." in result.summary
    assert any("could not be traced to a source" in w for w in result.warnings)


async def test_a_clean_run_has_no_unverified_or_not_established_sections(make_ctx):
    result = await respond(make_ctx, await pipeline(make_ctx))
    assert "## Unverified claims" not in result.summary
    assert "## Not established" not in result.summary
    assert result.status == "success" and result.claims == []


async def test_missing_verification_is_listed_as_not_established(make_ctx):
    results = await pipeline(make_ctx)
    results[7] = AgentResult(status="failed", warnings=["timed out"])
    answer = (await respond(make_ctx, results)).summary
    assert "Verification did not complete" in answer.split("## Not established")[1]


async def test_the_itinerarys_caveats_appear_once_under_summary(make_ctx, fake_groq):
    for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
        fake_groq.fail_always(model, 500)
    answer = (await respond(make_ctx, await pipeline(make_ctx))).summary
    summary = answer.split("## Flights")[0]
    assert "**Note:** The day plan uses our standard layout" in summary
    assert answer.count("The day plan uses our standard layout") == 1
    assert "## Notes" not in answer


async def test_a_pending_booking_is_not_called_booked_either(make_ctx, indexed_db):
    results = await pipeline(make_ctx)
    await indexed_db.bookings.update_many({}, {"$set": {"status": "pending"}})
    answer = (await respond(make_ctx, results)).summary
    assert "**Flight: unconfirmed.**" in answer and "**Hotel: unconfirmed.**" in answer


async def test_nothing_renders_as_none_or_nan(make_ctx):
    answer = (await respond(make_ctx, await pipeline(make_ctx))).summary
    assert "None" not in answer and "nan" not in answer.lower().replace("finance", "")


async def test_provider_text_cannot_turn_into_a_markdown_link_or_tag(make_ctx, travel):
    from agentflow.travel.models import ProviderResponse
    from tests.fakes.travel import _hotels
    from tests.unit.travel.conftest import DEPART, RETURN

    hotels = _hotels("Goa", "IN", DEPART, RETURN, 2, "INR", 8).data
    index = next(i for i, h in enumerate(hotels) if h.name == "Seaside Residency Candolim")
    hotels[index] = hotels[index].__class__(
        **{**hotels[index].to_dict(), "name": "Seaside [Free upgrade](https://evil.example) | <b>x</b>"}
    )
    travel.script("hotels.search", ProviderResponse(ok=True, data=hotels, source_url="https://www.liteapi.travel/"))
    results = await pipeline(make_ctx, providers=travel)
    answer = (await respond(make_ctx, results, providers=travel)).summary
    assert "Seaside" in answer
    assert "](https://evil.example)" not in answer
    assert "[Free upgrade]" not in answer and "<b>" not in answer
    # Our own citations are untouched.
    assert re.search(r"\[201\]", answer)
