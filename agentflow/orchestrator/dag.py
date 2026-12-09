"""Which tasks can run now.

Structural validation already happened on `Plan` — unique ids, no cycles, no
dangling dependencies — so this module only answers readiness. Keeping the two
apart means an invalid plan fails at the planner, not mid-run.

A task whose dependency failed is never ready: it would run without the input
it was written to consume. That is how a failed `optional` task stops its
branch without stopping the workflow.
"""

from agentflow.agents.schemas import Plan, PlanTask


def ready_tasks(
    plan: Plan, completed: set[int], failed: set[int]
) -> list[PlanTask]:
    """Tasks whose dependencies are all complete, highest priority first."""
    finished = completed | failed
    ready = [
        task
        for task in plan.tasks
        if task.task_id not in finished
        and set(task.depends_on).issubset(completed)
    ]
    return sorted(ready, key=lambda t: (t.priority, t.task_id))


def remaining_task_ids(
    plan: Plan, completed: set[int], failed: set[int]
) -> list[int]:
    finished = completed | failed
    return [t.task_id for t in plan.tasks if t.task_id not in finished]


def blocked_task_ids(
    plan: Plan, completed: set[int], failed: set[int]
) -> list[int]:
    """Unfinished tasks that can never become ready, because something they
    depend on failed."""
    blocked: list[int] = []
    for task in plan.tasks:
        if task.task_id in completed or task.task_id in failed:
            continue
        if set(task.depends_on) & failed:
            blocked.append(task.task_id)
    return blocked
