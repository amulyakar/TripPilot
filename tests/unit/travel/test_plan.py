import pytest

from agentflow.agents.schemas import Plan
from agentflow.orchestrator.executor import default_runners
from agentflow.travel.plan import build_trip_plan
from agentflow.travel.text import quick_parse
from tests.unit.travel.conftest import DEPART, RETURN, request_text

TABLE = {
    # id: (agent, depends_on, criticality, timeout, retries, priority)
    1: ("intake_agent", [], "critical", 60, 1, 1),
    2: ("flight_agent", [1], "optional", 90, 1, 2),
    3: ("hotel_agent", [1], "optional", 90, 1, 2),
    4: ("places_agent", [1], "optional", 90, 1, 2),
    5: ("itinerary_agent", [2, 3, 4], "critical", 120, 1, 3),
    6: ("booking_agent", [5], "optional", 360, 0, 3),
    7: ("verification_agent", [2, 3, 4, 5, 6], "optional", 120, 1, 4),
    8: ("response_agent", [1, 2, 3, 4, 5, 6, 7], "critical", 60, 1, 5),
}


def test_the_dag_matches_the_contract_table():
    plan = build_trip_plan(request_text())
    assert [t.task_id for t in plan.tasks] == list(TABLE)
    for task in plan.tasks:
        agent, deps, criticality, timeout, retries, priority = TABLE[task.task_id]
        assert (task.assigned_agent, task.depends_on, task.criticality) == (agent, deps, criticality)
        assert (task.timeout_seconds, task.max_retries, task.priority) == (timeout, retries, priority)


def test_plan_passes_plan_validation():
    Plan.model_validate(build_trip_plan(request_text()).model_dump())


def test_booking_can_never_retry_and_outlasts_the_approval_wait():
    from agentflow.config import get_settings

    booking = next(t for t in build_trip_plan(request_text()).tasks if t.assigned_agent == "booking_agent")
    assert booking.max_retries == 0
    assert booking.timeout_seconds > get_settings().approval_timeout_seconds


def test_a_longer_approval_wait_lengthens_the_booking_timeout(set_settings):
    set_settings(approval_timeout_seconds=500)
    booking = next(t for t in build_trip_plan(request_text()).tasks if t.assigned_agent == "booking_agent")
    assert booking.timeout_seconds == 560 and booking.max_retries == 0
    set_settings(approval_timeout_seconds=590)
    booking = next(t for t in build_trip_plan(request_text()).tasks if t.assigned_agent == "booking_agent")
    assert booking.timeout_seconds == 600  # the most a task may have


def test_every_agent_in_the_plan_has_a_runner():
    runners = default_runners()
    for task in build_trip_plan(request_text()).tasks:
        assert task.assigned_agent in runners


def test_labels_and_goal_come_from_the_request():
    plan = build_trip_plan(request_text())
    assert "Delhi" in plan.goal and "Goa" in plan.goal and DEPART in plan.goal
    assert plan.tasks[1].description == "Search flights Delhi → Goa"
    assert "Goa" in plan.tasks[2].description


def test_free_text_still_plans():
    plan = build_trip_plan("somewhere warm please")
    assert plan.goal.startswith("Trip plan: somewhere warm")
    assert len(plan.tasks) == 8


def test_an_empty_request_is_refused():
    with pytest.raises(ValueError):
        build_trip_plan("   ")


def test_only_the_eight_trip_agents_exist():
    from typing import get_args

    from agentflow.agents.schemas import AgentName

    assert set(get_args(AgentName)) == {t.assigned_agent for t in build_trip_plan("x").tasks}
    assert not {"research_agent", "analysis_agent", "execution_agent"} & set(get_args(AgentName))


# --- the sentence parser ---------------------------------------------------------------


def test_quick_parse_reads_the_contract_sentence():
    parsed = quick_parse(request_text(currency="INR", budget=60000))
    assert parsed == {
        "origin_city": "Delhi",
        "destination_city": "Goa",
        "depart_date": DEPART,
        "return_date": RETURN,
        "travellers": 2,
        "budget": 60000.0,
        "currency": "INR",
        "interests": ["beaches", "seafood"],
    }


def test_quick_parse_handles_separators_symbols_and_number_words():
    parsed = quick_parse(
        f"Plan a trip from New Delhi to Goa, departing {DEPART} and returning {RETURN}, "
        "for one traveller with a total budget of ₹ 1,25,000."
    )
    assert parsed["origin_city"] == "New Delhi"
    assert parsed["travellers"] == 1
    assert parsed["budget"] == 125000.0
    assert parsed["currency"] == "INR"


def test_quick_parse_returns_only_what_it_finds():
    assert quick_parse("hello") == {}
    assert quick_parse("") == {}
