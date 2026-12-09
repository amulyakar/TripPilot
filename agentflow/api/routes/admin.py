"""Administrator routes.

Every route here depends on `require_admin`, so the check is structural rather
than a conditional inside each handler that someone can forget.

The audit view is the point of this screen: blocked requests, quarantined
content, lockouts, token reuse and refused bookings all surface here, which is
what makes those defences demonstrable rather than merely claimed.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from agentflow.api.deps import get_database, require_admin
from agentflow.db.repositories.audit import count_events, record_audit, recent_audit
from agentflow.db.repositories.sessions import count_live
from agentflow.db.repositories.users import list_users, public_user, update_user

router = APIRouter()


class UpdateUserBody(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    name: str | None = None


@router.get("/users")
async def users(
    _admin: dict = Depends(require_admin),
    db: Any = Depends(get_database),
    limit: int = Query(100, ge=1, le=500),
) -> dict:
    return {"items": await list_users(db, limit=limit)}


@router.patch("/users/{user_id}")
async def patch_user(
    user_id: str,
    body: UpdateUserBody,
    admin: dict = Depends(require_admin),
    db: Any = Depends(get_database),
) -> dict:
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    if changes.get("role") not in (None, "user", "admin"):
        raise HTTPException(status_code=400, detail="role must be 'user' or 'admin'")

    doc = await update_user(db, user_id, changes)
    if doc is None:
        raise HTTPException(status_code=404, detail="User not found")

    await record_audit(
        db,
        "admin_user_updated",
        user_id=admin["user_id"],
        detail=f"{user_id}: {changes}",
    )
    return public_user(doc)


@router.get("/audit")
async def audit(
    _admin: dict = Depends(require_admin),
    db: Any = Depends(get_database),
    limit: int = Query(100, ge=1, le=500),
    event: str | None = None,
) -> dict:
    return {"items": await recent_audit(db, limit=limit, event=event)}


@router.get("/health")
async def health(
    _admin: dict = Depends(require_admin), db: Any = Depends(get_database)
) -> dict:
    """Counts an operator checks first: is the database up, and is anything happening."""
    try:
        await db.command("ping")
        mongodb = True
    except Exception:
        mongodb = False
    return {
        "mongodb": mongodb,
        # The three databases (users, travel, planner): name, readiness and document counts.
        "databases": await db.status(counts=True),
        "users": await db.users.count_documents({}),
        "active_sessions": await count_live(db),
        "trips": await db.trips.count_documents({}),
        "bookings": await db.bookings.count_documents({}),
        "audit_entries": await db.audit_log.count_documents({}),
        "blocked_requests": await count_events(db, "trip_blocked"),
    }
