"""Human-in-the-loop approval for tools that reach outside the process.

A pending request is a coroutine parked on a Future. That is in-process by
design (spec 5.6): a restart loses it, and the workflow is marked
`interrupted` rather than silently resumed.

Timeout **denies**. An approval prompt nobody answers must not hold a workflow
open forever, and defaulting to "allow" would make the gate theatre.
"""

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from agentflow.config import get_settings


@dataclass
class ApprovalRequest:
    request_id: str
    workflow_id: str
    tool: str
    args: dict
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id,
            "workflow_id": self.workflow_id,
            "tool": self.tool,
            "args": self.args,
            "created_at": self.created_at.isoformat(),
        }


class ApprovalRegistry:
    def __init__(self, timeout_seconds: float | None = None) -> None:
        self._timeout = (
            timeout_seconds
            if timeout_seconds is not None
            else get_settings().approval_timeout_seconds
        )
        self._pending: dict[str, tuple[ApprovalRequest, asyncio.Future]] = {}

    async def request(self, workflow_id: str, tool: str, args: dict) -> bool:
        """Block until a decision arrives. Returns False on timeout."""
        request_id = uuid.uuid4().hex
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        entry = ApprovalRequest(
            request_id=request_id,
            workflow_id=str(workflow_id),
            tool=tool,
            args=args,
        )
        self._pending[request_id] = (entry, future)
        try:
            return bool(await asyncio.wait_for(future, timeout=self._timeout))
        except (asyncio.TimeoutError, TimeoutError):
            return False
        finally:
            self._pending.pop(request_id, None)

    def decide(
        self, request_id: str, approved: bool, workflow_id: str | None = None
    ) -> bool:
        """Resolve a pending request. Returns False if it was already gone.

        `workflow_id` is required in practice: a request id is handed out by
        the approvals endpoint and appears in events, so it is not a secret.
        Without scoping, any authenticated user who learned one could approve
        someone else's outbound network call by posting it under a workflow of
        their own — the route would check *their* workflow's ownership and then
        resolve a stranger's request. This is the one gate whose entire purpose
        is that the owner of the run decides.
        """
        entry = self._pending.get(request_id)
        if entry is None:
            return False
        request, future = entry
        if workflow_id is not None and request.workflow_id != str(workflow_id):
            return False
        if not future.done():
            future.set_result(bool(approved))
        return True

    def pending(self, workflow_id: str) -> list[ApprovalRequest]:
        return [
            request
            for request, _future in self._pending.values()
            if request.workflow_id == str(workflow_id)
        ]

    def cancel_all(self, workflow_id: str) -> None:
        """Deny everything pending for a workflow, e.g. on cancellation."""
        for request, future in list(self._pending.values()):
            if request.workflow_id == str(workflow_id) and not future.done():
                future.set_result(False)


#: One registry per process, shared by the executor and the approval route.
approvals = ApprovalRegistry()
