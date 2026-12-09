"""Booking approvals.

With `AUTO_BOOK=false` the booking step parks until the traveller decides. The
UI discovers a pending request by polling the list below every couple of
seconds, then answers it with the decision route.

Both routes check that the caller owns the trip first, and the decision route
passes the trip id on to the registry so the request must belong to *this* trip.
Checking only that the caller owns the trip in the path is the wrong object: a
request id is handed out in the list and appears in events, so it is not a
secret, and it identifies someone else's pending booking.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from agentflow.api.deps import current_user, get_database, get_executor
from agentflow.api.queries import trips as trip_queries

router = APIRouter()


class ApprovalBody(BaseModel):
    approved: bool


async def _require_owner(db: Any, workflow_id: str, user: dict) -> None:
    if await trip_queries.get_trip(db, workflow_id, user["user_id"]) is None:
        raise HTTPException(status_code=404, detail="Workflow not found")


@router.get("/{workflow_id}/approvals")
async def pending_approvals(
    workflow_id: str,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
    executor: Any = Depends(get_executor),
) -> dict:
    await _require_owner(db, workflow_id, user)
    registry = executor.approvals
    items = registry.pending(workflow_id) if registry else []
    return {"items": [r.to_dict() for r in items]}


@router.post("/{workflow_id}/approvals/{request_id}")
async def decide_approval(
    workflow_id: str,
    request_id: str,
    body: ApprovalBody,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
    executor: Any = Depends(get_executor),
) -> dict:
    await _require_owner(db, workflow_id, user)
    registry = executor.approvals
    if registry is None or not registry.decide(
        request_id, body.approved, workflow_id=workflow_id
    ):
        raise HTTPException(
            status_code=404, detail="That approval request is no longer pending"
        )
    return {"request_id": request_id, "approved": body.approved}
