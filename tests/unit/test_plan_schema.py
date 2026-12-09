import pytest
from pydantic import ValidationError

from agentflow.agents.schemas import Plan, PlanTask


def ok(task_id: int, agent: str = "flight_agent", deps: list[int] | None = None) -> dict:
    return {
        "task_id": task_id,
        "description": f"do task {task_id}",
        "assigned_agent": agent,
        "depends_on": deps or [],
    }


def plan(tasks: list[dict]) -> Plan:
    return Plan.model_validate({"goal": "a goal", "tasks": tasks})


# --- acceptance --------------------------------------------------------------

def test_valid_plan_accepted():
    p = plan([ok(1), ok(2), ok(3, "response_agent", [1, 2])])
    assert len(p.tasks) == 3
    assert p.tasks[-1].assigned_agent == "response_agent"


def test_single_response_task_plan_is_valid():
    # Spec: "For a simple explanation, use response_agent alone."
    assert len(plan([ok(1, "response_agent", [])]).tasks) == 1


def test_defaults_applied():
    task = plan([ok(1, "response_agent", [])]).tasks[0]
    assert task.priority == 3
    assert task.criticality == "critical"
    assert task.timeout_seconds == 120
    assert task.max_retries == 1
    assert task.calculation_expression is None


def test_optional_criticality_accepted():
    tasks = [ok(1) | {"criticality": "optional"}, ok(2, "response_agent", [1])]
    assert plan(tasks).tasks[0].criticality == "optional"


# --- structural rejection ----------------------------------------------------

@pytest.mark.parametrize(
    "tasks,reason",
    [
        (
            [ok(1, "flight_agent", [2]), ok(2, "flight_agent", [1]), ok(3, "response_agent", [1, 2])],
            "dependency cycle",
        ),
        ([ok(1, "flight_agent", [99]), ok(2, "response_agent", [1])], "unknown dependency"),
        ([ok(1), ok(2, "response_agent", [])], "response must depend on all"),
        ([ok(1), ok(2)], "no response task"),
        ([ok(1, "response_agent", []), ok(2, "response_agent", [1])], "two response tasks"),
        ([ok(1, "response_agent", [2]), ok(2)], "response task not last"),
        ([ok(1, "flight_agent", [1, 1]), ok(2, "response_agent", [1])], "duplicate dependencies"),
        ([ok(1, "flight_agent", [1]), ok(2, "response_agent", [1])], "self dependency"),
    ],
)
def test_invalid_plans_rejected(tasks, reason):
    with pytest.raises(ValidationError):
        plan(tasks)


def test_duplicate_task_ids_rejected():
    with pytest.raises(ValidationError):
        plan([ok(1), ok(1), ok(2, "response_agent", [1])])


def test_unknown_agent_rejected():
    with pytest.raises(ValidationError):
        plan([ok(1, "research_agent"), ok(2, "response_agent", [1])])


def test_extra_fields_rejected():
    tasks = [ok(1, "response_agent", []) | {"sneaky": "value"}]
    with pytest.raises(ValidationError):
        plan(tasks)


def test_plan_capped_at_twelve_tasks():
    tasks = [ok(i) for i in range(1, 13)]
    tasks.append(ok(13, "response_agent", list(range(1, 13))))
    with pytest.raises(ValidationError):
        plan(tasks)


def test_twelve_tasks_accepted():
    tasks = [ok(i) for i in range(1, 12)]
    tasks.append(ok(12, "response_agent", list(range(1, 12))))
    assert len(plan(tasks).tasks) == 12


def test_empty_task_list_rejected():
    with pytest.raises(ValidationError):
        plan([])


@pytest.mark.parametrize("bad_timeout", [0, 601])
def test_timeout_bounds_enforced(bad_timeout):
    tasks = [ok(1, "response_agent", []) | {"timeout_seconds": bad_timeout}]
    with pytest.raises(ValidationError):
        plan(tasks)


@pytest.mark.parametrize("bad_retries", [-1, 4])
def test_retry_bounds_enforced(bad_retries):
    tasks = [ok(1, "response_agent", []) | {"max_retries": bad_retries}]
    with pytest.raises(ValidationError):
        plan(tasks)


# --- the generic pipeline is gone ---------------------------------------------

@pytest.mark.parametrize("agent", ["research_agent", "analysis_agent", "execution_agent"])
def test_the_generic_agents_no_longer_exist(agent):
    with pytest.raises(ValidationError):
        plan([ok(1, agent), ok(2, "response_agent", [1])])


def test_the_whole_trip_pipeline_validates():
    from agentflow.travel.plan import build_trip_plan

    assert len(build_trip_plan("Plan a trip").tasks) == 8
