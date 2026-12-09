from agentflow.agents.schemas import Plan
from agentflow.orchestrator.dag import ready_tasks, remaining_task_ids


def ok(task_id: int, agent: str = "flight_agent", deps: list[int] | None = None) -> dict:
    return {
        "task_id": task_id,
        "description": f"do task {task_id}",
        "assigned_agent": agent,
        "depends_on": deps or [],
    }


def plan(tasks: list[dict]) -> Plan:
    return Plan.model_validate({"goal": "a goal", "tasks": tasks})


def test_ready_set_respects_dependencies():
    p = plan([ok(1), ok(2), ok(3, "response_agent", [1, 2])])
    assert {t.task_id for t in ready_tasks(p, set(), set())} == {1, 2}
    assert [t.task_id for t in ready_tasks(p, {1, 2}, set())] == [3]


def test_completed_tasks_are_not_ready_again():
    p = plan([ok(1), ok(2, "response_agent", [1])])
    assert [t.task_id for t in ready_tasks(p, {1}, set())] == [2]


def test_dependent_task_not_ready_when_a_dependency_failed():
    p = plan([ok(1), ok(2, "flight_agent", [1]), ok(3, "response_agent", [1, 2])])
    assert ready_tasks(p, set(), {1}) == []


def test_independent_task_still_ready_when_another_failed():
    p = plan([ok(1), ok(2), ok(3, "response_agent", [1, 2])])
    assert [t.task_id for t in ready_tasks(p, set(), {1})] == [2]


def test_ready_set_ordered_by_priority_then_id():
    tasks = [
        ok(1) | {"priority": 5},
        ok(2) | {"priority": 1},
        ok(3) | {"priority": 1},
        ok(4, "response_agent", [1, 2, 3]),
    ]
    p = plan(tasks)
    assert [t.task_id for t in ready_tasks(p, set(), set())] == [2, 3, 1]


def test_remaining_reports_whatever_has_not_finished():
    p = plan([ok(1), ok(2), ok(3, "response_agent", [1, 2])])
    assert remaining_task_ids(p, {1}, {2}) == [3]


def test_nothing_remaining_when_all_accounted_for():
    p = plan([ok(1), ok(2, "response_agent", [1])])
    assert remaining_task_ids(p, {1, 2}, set()) == []
