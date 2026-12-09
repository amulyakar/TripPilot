"""The real executor and real agents on faked services, built in one place.

Used wherever the whole pipeline has to run offline: the seed script's demo trips,
the Playwright backend (`scripts/e2e_server.py`) and the seed tests. The model
router answers from recorded Groq fixtures and the six travel providers are the
scriptable fakes of `tests/fakes/travel.py`, so a run is deterministic, takes
seconds and spends no quota of any provider.

Keeping the construction here means a change to how `WorkflowExecutor` is built
is a change in one file.
"""

from __future__ import annotations

from typing import Any

from agentflow.llm.router import ModelRouter
from agentflow.orchestrator.approvals import ApprovalRegistry
from agentflow.orchestrator.events import EventBus
from agentflow.orchestrator.executor import WorkflowExecutor
from tests.fakes.groq import FakeGroqTransport
from tests.fakes.travel import make_fake_travel_providers


def make_fake_stack(
    db: Any,
    *,
    bus: EventBus | None = None,
    approval_timeout_seconds: float = 5,
    transport: FakeGroqTransport | None = None,
    travel: Any = None,
) -> tuple[ModelRouter, WorkflowExecutor]:
    """`(router, executor)` for `db`, with every external service replaced by a fake."""
    router = ModelRouter(db, transport=transport or FakeGroqTransport())
    executor = WorkflowExecutor(
        db=db,
        router=router,
        bus=bus if bus is not None else EventBus(),
        approvals=ApprovalRegistry(timeout_seconds=approval_timeout_seconds),
        travel=travel if travel is not None else make_fake_travel_providers(),
    )
    return router, executor
