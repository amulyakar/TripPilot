"""Per-user travel analytics.

The aggregation itself is `agentflow.api.queries.analytics`: it starts with a
`$match` on the caller's id, so there is no code path that could total another
traveller's trips. The response is about travel (trips, how far each got, what
was budgeted and planned, where to and with what interests) and carries no
tokens, models or costs: none are recorded (docs/DATABASE.md sections 2 and 6).
"""

from typing import Any

from fastapi import APIRouter, Depends

from agentflow.api.deps import current_user, get_database
from agentflow.api.queries.analytics import travel_summary

router = APIRouter()


@router.get("/summary")
async def summary(
    user: dict = Depends(current_user), db: Any = Depends(get_database)
) -> dict:
    return await travel_summary(db, user["user_id"])
