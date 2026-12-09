"""Workflow routes: create, read, cancel, re-run and the PDF report.

"Workflow" is the HTTP name for a trip request and its planning run; the
database stores a trip (`trips`, `itineraries`, `bookings`). Reads go through
`agentflow.api.queries.trips` and are turned into the existing JSON by
`agentflow.api.views`, so the frontend's contract has not moved.

Two things here are load-bearing.

`user_id` comes from the verified access token, never from the request body.
v2 read it from the body and the UI hardcoded `1`, which meant any caller
could act as any user and read anyone's history.

Reads filter on `{_id, user_id}` together, so another user's trip is a 404
rather than a 403. A 403 would confirm the id exists, which is itself a leak.
"""

import asyncio
import inspect
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from agentflow.api import views
from agentflow.api.deps import current_user, get_database, get_executor, get_router
from agentflow.api.queries import trips as trip_queries
from agentflow.db.repositories import trips as trips_repo
from agentflow.db.repositories.audit import record_audit
from agentflow.errors import GuardBlockedError
from agentflow.guard.injection import classify_injection
from agentflow.logging import get_logger
from agentflow.orchestrator import review
from agentflow.orchestrator.recorder import TripRecorder

router = APIRouter()
log = get_logger("agentflow.api.workflows")

#: A request longer than this is rejected before any model call. A megabyte of
#: prose is a mistake or an attack, and chunk-classifying it would spend the
#: daily request cap.
MAX_REQUEST_CHARS = 8000


class CreateWorkflowBody(BaseModel):
    user_request: str = Field(min_length=0, max_length=200_000)


class SelectBody(BaseModel):
    """The new flight and/or hotel, by the ids `alternatives` lists (docs/TRAVEL_CONTRACT.md 14.4)."""

    model_config = ConfigDict(extra="forbid")

    outbound_id: str | None = Field(default=None, min_length=1, max_length=100)
    inbound_id: str | None = Field(default=None, min_length=1, max_length=100)
    hotel_id: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def _something_to_change(self) -> "SelectBody":
        if self.outbound_id is None and self.inbound_id is None and self.hotel_id is None:
            raise ValueError("name at least one of outbound_id, inbound_id and hotel_id")
        return self


def _background(coro) -> None:
    """Run a trip's planning without blocking the response.

    The task is referenced until it finishes so it cannot be garbage collected
    mid-run, which is a real asyncio footgun.
    """
    task = asyncio.create_task(coro)
    _RUNNING.add(task)
    task.add_done_callback(_RUNNING.discard)


_RUNNING: set[asyncio.Task] = set()


async def _start(
    db: Any,
    executor: Any,
    model_router: Any,
    user: dict,
    user_request: str,
    *,
    rerun_of: str | None = None,
) -> str:
    """Validate, screen, create the trip, and launch the run."""
    text = (user_request or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="The request cannot be empty.")
    if len(text) > MAX_REQUEST_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"The request must be under {MAX_REQUEST_CHARS} characters.",
        )

    verdict = await classify_injection(model_router, text)
    if verdict.blocked:
        await record_audit(
            db,
            "trip_blocked",
            user_id=user["user_id"],
            detail=f"score={verdict.score:.4f} chunk={verdict.chunk_index}",
        )
        log.warning("trip_blocked", user_id=user["user_id"], score=verdict.score)
        raise GuardBlockedError(
            "This request was blocked because it looks like a prompt-injection "
            "attempt. Rephrase it as a plain goal."
        )
    if verdict.error:
        # The decision to fail open is defensible only if it is visible. The
        # audit screen is where that evidence lives, so a guard outage has to
        # reach it: a log line nobody is watching is not an audit trail.
        log.warning("guard_degraded", error=verdict.error)
        await record_audit(
            db,
            "screening_degraded",
            user_id=user["user_id"],
            detail=f"request allowed without screening: {verdict.error}",
        )

    trip_id = await trips_repo.create_trip(db, user["user_id"], text, rerun_of=rerun_of)
    await record_audit(
        db,
        "trip_requested",
        user_id=user["user_id"],
        trip_id=trip_id,
        detail=f"rerun_of={rerun_of}" if rerun_of else None,
    )
    _background(_plan_and_run(db, executor, trip_id, text, user))
    return trip_id


async def _plan_and_run(db: Any, executor: Any, trip_id: str, text: str, user: dict) -> None:
    """Plan, then execute. A planning failure is a failed trip, not a crash.

    The plan is the fixed eight-step trip graph, so planning is code rather than
    a model call and cannot produce a cycle or a booking step that retries.
    """
    try:
        from agentflow.travel.plan import build_trip_plan

        plan = build_trip_plan(text)
    except Exception as exc:
        log.warning("planning_failed", trip_id=trip_id, error=str(exc))
        # Must go through the executor so the event stream is terminated too;
        # writing the state alone leaves the page spinning forever.
        await executor.finish_without_running(trip_id, "failed", f"Planning failed: {exc}")
        return

    try:
        await executor.run(trip_id, plan, text, user["user_id"])
    except Exception as exc:
        log.warning("execution_crashed", trip_id=trip_id, error=str(exc))
        await executor.finish_without_running(trip_id, "failed", f"Execution error: {exc}")


async def _live_events(bus: Any, trip_id: str) -> list[dict]:
    """A running trip's events: the in-memory buffer, which owns their numbering."""
    history = getattr(bus, "history", None)
    if history is None:
        return []
    events = history(trip_id)
    if inspect.isawaitable(events):
        events = await events
    return [e.to_dict() if hasattr(e, "to_dict") else dict(e) for e in events or []]


async def _owned(db: Any, workflow_id: str, user: dict) -> trip_queries.TripBundle:
    bundle = await trip_queries.get_bundle(db, workflow_id, user["user_id"])
    if bundle is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return bundle


@router.post("", status_code=201)
async def create(
    body: CreateWorkflowBody,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
    executor: Any = Depends(get_executor),
    model_router: Any = Depends(get_router),
) -> dict:
    workflow_id = await _start(db, executor, model_router, user, body.user_request)
    return {"workflow_id": workflow_id, "status": "pending"}


@router.get("")
async def index(
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
    limit: int = Query(25, ge=1, le=100),
    skip: int = Query(0, ge=0),
    status: str | None = None,
) -> dict:
    trips, total = await trip_queries.list_trips(
        db, user["user_id"], limit=limit, skip=skip, status=status
    )
    itineraries = await trip_queries.summary_itineraries(
        db, [str(t["_id"]) for t in trips], user["user_id"]
    )
    return {
        "items": [views.workflow_view(t, itineraries.get(str(t["_id"]))) for t in trips],
        "total": total,
        "limit": limit,
        "skip": skip,
    }


async def _payload(executor: Any, bundle: trip_queries.TripBundle) -> dict:
    """What `GET /api/workflows/{id}` returns: workflow, tasks, events and the alternatives."""
    trip, itinerary, bookings = bundle.trip, bundle.itinerary, bundle.bookings
    if views.is_active(trip):
        events = await _live_events(getattr(executor, "bus", None), str(trip["_id"]))
    else:
        events = views.events_view(trip, itinerary, bookings)
    return {
        "workflow": views.workflow_view(trip, itinerary, bookings, detail=True),
        "tasks": views.tasks_view(trip, itinerary, bookings),
        "events": events,
        "alternatives": views.alternatives_view(trip, itinerary),
    }


@router.get("/{workflow_id}")
async def show(
    workflow_id: str,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
    executor: Any = Depends(get_executor),
) -> dict:
    return await _payload(executor, await _owned(db, workflow_id, user))


@router.post("/{workflow_id}/select")
async def select(
    workflow_id: str,
    body: SelectBody,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
    executor: Any = Depends(get_executor),
) -> dict:
    """Change the flight and/or the hotel of a plan that is not booked yet.

    Instant: the money is recomputed in code and the plan re-checked, with no model and no
    provider call. Returns the refreshed trip, as `GET /api/workflows/{id}` does.
    """
    bundle = await _owned(db, workflow_id, user)
    try:
        await review.change_selection(
            db,
            bundle.trip,
            user["user_id"],
            outbound_id=body.outbound_id,
            inbound_id=body.inbound_id,
            hotel_id=body.hotel_id,
        )
    except review.ReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return await _payload(executor, await _owned(db, workflow_id, user))


@router.post("/{workflow_id}/book", status_code=202)
async def book(
    workflow_id: str,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
    executor: Any = Depends(get_executor),
) -> dict:
    """Book the reviewed plan now (the sandbox bookings), in the background.

    Valid only for a finished trip whose booking is `pending`. The state is claimed
    atomically, so a second press is a 409, never a second booking.
    """
    bundle = await _owned(db, workflow_id, user)
    try:
        await review.begin_booking(db, bundle.trip, bundle.itinerary, user["user_id"])
    except review.ReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    recorder = getattr(executor, "recorder", None) or TripRecorder(db)
    _background(
        review.run_booking_job(
            db, getattr(executor, "travel", None), recorder, str(bundle.trip["_id"]), user["user_id"]
        )
    )
    return {"workflow_id": str(bundle.trip["_id"]), "status": "booking"}


@router.get("/{workflow_id}/report.pdf")
async def report(
    workflow_id: str,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
) -> Response:
    """Render the report on demand.

    Available for every trip, because it is produced from the stored record
    rather than by an agent deciding to make one. It is built in memory and
    returned, so nothing accumulates on disk.
    """
    from agentflow.reports.pdf import render_trip_pdf_bytes

    bundle = await _owned(db, workflow_id, user)
    # reportlab is CPU-bound, so keep it off the event loop.
    content = await asyncio.to_thread(
        render_trip_pdf_bytes, bundle.trip, bundle.itinerary, bundle.bookings
    )
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="trippilot-report-{workflow_id}.pdf"'
        },
    )


@router.post("/{workflow_id}/cancel")
async def cancel(
    workflow_id: str,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
    executor: Any = Depends(get_executor),
) -> dict:
    await _owned(db, workflow_id, user)
    await executor.cancel(workflow_id)
    return {"status": "cancelling", "workflow_id": workflow_id}


@router.post("/{workflow_id}/rerun", status_code=201)
async def rerun(
    workflow_id: str,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
    executor: Any = Depends(get_executor),
    model_router: Any = Depends(get_router),
) -> dict:
    """Plan the same request again as a new trip (`rerun_of` points at this one)."""
    bundle = await _owned(db, workflow_id, user)
    new_id = await _start(
        db,
        executor,
        model_router,
        user,
        views.source_text(bundle.trip),
        rerun_of=str(bundle.trip["_id"]),
    )
    return {"workflow_id": new_id, "status": "pending", "rerun_of": workflow_id}
