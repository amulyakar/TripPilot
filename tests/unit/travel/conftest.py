"""Fixtures and builders shared by the travel agent tests.

Dates are always relative to today, so these tests do not rot: a trip fixed at
2026-12-20 becomes a "departure in the past" failure the day after.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
import pytest_asyncio

from agentflow.agents.base import AgentContext, AgentResult, Claim, SourceRef
from agentflow.agents.schemas import PlanTask
from agentflow.llm.router import ModelRouter
from agentflow.travel.models import TripRequest
from tests.fakes.travel import make_fake_travel_providers


def future(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


#: A well-formed account id that is not in the database: the booking agent then uses a
#: placeholder account holder and says so. Tests that care about the holder pass a real one.
DEFAULT_USER_ID = "64b0000000000000000000aa"

DEPART = future(45)
RETURN = future(49)  # four nights


def request_text(
    *,
    origin: str = "Delhi",
    destination: str = "Goa",
    depart: str = DEPART,
    ret: str = RETURN,
    travellers: int = 2,
    budget: int = 60000,
    currency: str = "INR",
    interests: str = "beaches, seafood",
) -> str:
    return (
        f"Plan a trip from {origin} to {destination}, departing {depart} and returning "
        f"{ret}, for {travellers} traveller{'s' if travellers != 1 else ''} with a total "
        f"budget of {currency} {budget}. Interests: {interests}."
    )


def make_trip(**overrides) -> TripRequest:
    values = dict(
        origin_city="Delhi",
        origin_iata="DEL",
        destination_city="Goa",
        destination_iata="GOI",
        depart_date=DEPART,
        return_date=RETURN,
        travellers=2,
        budget=60000.0,
        currency="INR",
        interests=["beaches", "seafood"],
        destination_lat=15.4909,
        destination_lon=73.8278,
        destination_country_code="IN",
    )
    values.update(overrides)
    return TripRequest(**values)


def trip_result(trip: TripRequest | None = None) -> AgentResult:
    """What a successful intake task returns."""
    trip = trip or make_trip()
    return AgentResult(
        status="success",
        summary="trip",
        sources=[SourceRef(101, "Open-Meteo geocoding: Goa", "https://geocoding-api.open-meteo.com/v1/search?name=Goa")],
        data={"kind": "trip", "trip": trip.to_dict()},
    )


class ScriptedApprovals:
    """Stands in for the approval registry: records requests, answers as told."""

    def __init__(self, decision: bool = True) -> None:
        self.decision = decision
        self.requests: list[tuple[str, str, dict]] = []

    async def request(self, workflow_id: str, tool: str, args: dict) -> bool:
        self.requests.append((workflow_id, tool, args))
        return self.decision


@pytest.fixture
def travel():
    return make_fake_travel_providers()


@pytest_asyncio.fixture
async def indexed_db(pipeline_db):
    """The test database with the trip collections' schema applied: validators and every
    index, including the unique `(trip_id, kind)` one on bookings."""
    return pipeline_db


@pytest.fixture
def make_ctx(indexed_db, fake_groq, travel):
    """Build an `AgentContext` for one travel agent, wired to offline doubles."""

    def make(
        *,
        agent: str,
        task_id: int,
        deps: dict[int, AgentResult] | None = None,
        upstream: dict[int, AgentResult] | None = None,
        providers=None,
        approvals=None,
        user_id: str | None = None,
        workflow_id: str = "wf-travel-0001",
        user_request: str | None = None,
        cancelled=None,
    ) -> AgentContext:
        deps = deps or {}
        task = PlanTask(
            task_id=task_id,
            description=f"{agent} test task",
            assigned_agent=agent,
            depends_on=sorted(deps),
        )
        return AgentContext(
            task=task,
            user_request=user_request or request_text(),
            db=indexed_db,
            router=ModelRouter(transport=fake_groq),
            dependency_results=deps,
            approvals=approvals,
            workflow_id=workflow_id,
            travel=travel if providers is None else providers,
            user_id=user_id or DEFAULT_USER_ID,
            upstream_results=upstream or {},
            is_cancelled=cancelled,
        )

    return make


def assert_claims_have_evidence(result: AgentResult) -> None:
    """Every claim has a source number or a calculation, and any source it
    cites is one this same task lists."""
    own = {s.source_number for s in result.sources}
    for claim in result.claims:
        assert claim.source_number is not None or claim.calculation, claim.text
        if claim.source_number is not None:
            assert claim.source_number in own, (claim.text, claim.source_number)


async def run_upstream(make_ctx, trip: TripRequest | None = None, *, providers=None) -> dict[int, AgentResult]:
    """Run the real flights, hotels and places agents against the fakes.

    The itinerary and booking tests start from what those agents really produce,
    not from hand-written dicts, so a change to their output shape breaks here.
    """
    from agentflow.agents.flights import run_flights
    from agentflow.agents.hotels import run_hotels
    from agentflow.agents.places import run_places

    intake = trip_result(trip)
    results: dict[int, AgentResult] = {}
    for task_id, agent, runner in (
        (2, "flight_agent", run_flights),
        (3, "hotel_agent", run_hotels),
        (4, "places_agent", run_places),
    ):
        ctx = make_ctx(agent=agent, task_id=task_id, deps={1: intake}, providers=providers)
        results[task_id] = await runner(ctx)
    return results
