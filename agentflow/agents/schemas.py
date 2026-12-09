"""The plan the executor runs.

For a trip the plan is always the same eight tasks, built by code
(`agentflow.travel.plan.build_trip_plan`), so no model ever writes it. `Plan` still
validates what code could get wrong: unique ids, that dependencies exist and are acyclic,
and that exactly one response task closes the graph.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

AgentName = Literal[
    "intake_agent",
    "flight_agent",
    "hotel_agent",
    "places_agent",
    "itinerary_agent",
    "booking_agent",
    "verification_agent",
    "response_agent",
]

Criticality = Literal["critical", "optional"]

MAX_TASKS = 12


class PlanTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: int = Field(ge=1)
    description: str = Field(min_length=3, max_length=4000)
    assigned_agent: AgentName
    priority: int = Field(default=3, ge=1, le=5, description="1 is highest")
    depends_on: list[int] = Field(default_factory=list)
    criticality: Criticality = Field(
        default="critical",
        description="optional tasks may fail without failing the workflow",
    )
    calculation_expression: str | None = Field(default=None, max_length=200)
    timeout_seconds: int = Field(default=120, ge=1, le=600)
    max_retries: int = Field(default=1, ge=0, le=3)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal: str = Field(min_length=1, max_length=4000)
    tasks: list[PlanTask] = Field(min_length=1, max_length=MAX_TASKS)

    @model_validator(mode="after")
    def _validate_dag(self) -> "Plan":
        ids = [t.task_id for t in self.tasks]
        if len(ids) != len(set(ids)):
            raise ValueError("Task IDs must be unique")
        known = set(ids)

        for task in self.tasks:
            if task.task_id in task.depends_on:
                raise ValueError(f"Task {task.task_id} cannot depend on itself")
            if len(task.depends_on) != len(set(task.depends_on)):
                raise ValueError(f"Task {task.task_id} has duplicate dependencies")
            unknown = set(task.depends_on) - known
            if unknown:
                raise ValueError(
                    f"Task {task.task_id} depends on unknown tasks {sorted(unknown)}"
                )

        responses = [t for t in self.tasks if t.assigned_agent == "response_agent"]
        if len(responses) != 1:
            raise ValueError("A plan must contain exactly one response_agent task")

        final = responses[0]
        if final.task_id != self.tasks[-1].task_id:
            raise ValueError("The response_agent task must be last")

        if set(final.depends_on) != known - {final.task_id}:
            raise ValueError("The response_agent task must depend on every other task")

        self._assert_acyclic()
        return self

    def _assert_acyclic(self) -> None:
        """Kahn's algorithm. JSON order is not required to be topological."""
        pending = {t.task_id: set(t.depends_on) for t in self.tasks}
        ready = [tid for tid, deps in pending.items() if not deps]
        visited = 0
        while ready:
            current = ready.pop()
            visited += 1
            for tid, deps in pending.items():
                if current in deps:
                    deps.discard(current)
                    if not deps:
                        ready.append(tid)
        if visited != len(pending):
            raise ValueError("Task dependencies contain a cycle")
