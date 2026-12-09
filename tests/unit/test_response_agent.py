"""The response agent's own contract. The trip answer itself (headings, budget table, day plan,
bookings, citations) is covered in `tests/unit/travel/test_agents_travel_response.py`; this file
covers what is common to any answer: the Sources list, the unverified section, and that there is
no model and no generic path."""

from agentflow.agents.base import AgentResult, Claim, SourceRef
from agentflow.agents.response import run_response
from agentflow.agents.travel_response import _compose
from tests.conftest import good_trip_result


async def test_without_an_itinerary_the_answer_fails_plainly_and_asks_no_model(ctx_factory, fake_groq):
    # The research pipeline's "answer from general knowledge" path is gone: a trip answer needs a plan.
    result = await run_response(
        ctx_factory(deps={1: good_trip_result()}, assigned_agent="response_agent", task_id=8)
    )
    assert result.status == "failed"
    assert any("no itinerary" in w.lower() for w in result.warnings)
    assert fake_groq.call_count_total() == 0


async def test_a_failed_dependency_alone_does_not_produce_a_confident_answer(ctx_factory):
    dependency = AgentResult(status="failed", warnings=["search died"])
    result = await run_response(ctx_factory(deps={1: dependency}, assigned_agent="response_agent", task_id=8))
    assert result.status == "failed"
    assert result.summary == ""


def test_the_answer_lists_its_sources_with_real_links():
    sources = [SourceRef(201, "Google Flights: DEL to GOI", "https://www.google.com/travel/flights?q=DEL-GOI")]
    answer = _compose("# Trip\n\nBody.", sources, [], [])
    assert "## Sources" in answer
    assert "- [201] Google Flights: DEL to GOI — https://www.google.com/travel/flights?q=DEL-GOI" in answer


def test_unverified_claims_get_their_own_section():
    answer = _compose("# Trip", [], [Claim(text="Prices fell 40%")], [])
    assert "## Unverified claims" in answer
    assert "- Prices fell 40%" in answer
    assert "could not be traced to a source or a calculation" in answer


def test_what_was_not_established_is_stated():
    answer = _compose("# Trip", [], [], ["Hotel search failed: LiteAPI returned 503"])
    assert "## Not established" in answer
    assert "- Hotel search failed: LiteAPI returned 503" in answer


def test_a_clean_answer_has_no_empty_sections():
    answer = _compose("# Trip\n\nBody.", [], [], [])
    assert answer == "# Trip\n\nBody."
    assert "## Unverified" not in answer and "## Not established" not in answer
