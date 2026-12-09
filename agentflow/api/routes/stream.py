"""Server-sent events for live trip progress.

SSE rather than WebSockets: progress is one-directional, so the duplex channel
would be unused complexity.

The browser consumes this with `fetch` and a stream reader rather than
`EventSource`, because `EventSource` cannot set an `Authorization` header and
the access token is deliberately never put in a cookie.

Three cases, decided by the stored run state when the stream opens:

* **Finished trip.** The events are synthesised from `planning.steps`
  (`agentflow.api.views.events_view`), sent, and the stream closes.
* **Running or queued trip.** The bus subscription is registered **before** the
  buffered events are replayed, so an event published during the replay is
  queued rather than lost; then live events follow until `workflow_finished`.
* **A run that finished while we were attaching** (after the state was read but
  before the subscription existed, so the bus close was missed). The keep-alive
  tick re-reads the state, and if the run is over it sends a closing
  `workflow_finished` and ends, instead of idling forever.

A disconnect closes only the subscription, never the executor, so closing the
tab cannot abort a running trip.
"""

import asyncio
import inspect
import json
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from agentflow.api import views
from agentflow.api.deps import current_user, get_database, get_executor
from agentflow.api.queries import trips as trip_queries
from agentflow.logging import get_logger

router = APIRouter()
log = get_logger("agentflow.api.stream")

KEEPALIVE_SECONDS = 15.0
WORKFLOW_FINISHED = "workflow_finished"

_END = object()  # the bus closed the stream


def _frame(event: dict) -> str:
    return (
        f"id: {event['seq']}\n"
        f"event: {event['type']}\n"
        f"data: {json.dumps(event, default=str)}\n\n"
    )


def _as_dict(event: Any) -> dict:
    return event.to_dict() if hasattr(event, "to_dict") else dict(event)


class _Feed:
    """A live subscription to a trip's events."""

    def __init__(self, bus: Any, trip_id: str) -> None:
        self._pump: asyncio.Task | None = None
        if hasattr(bus, "subscribe_queue"):
            self._queue, self._unsubscribe = bus.subscribe_queue(trip_id)
            self._sentinel = bus.is_sentinel
        else:
            # A bus that only offers `subscribe`: pump its stream into a queue.
            self._queue: asyncio.Queue = asyncio.Queue()
            stream = bus.subscribe(trip_id)

            async def pump() -> None:
                try:
                    async for item in stream:
                        self._queue.put_nowait(item)
                finally:
                    self._queue.put_nowait(_END)

            self._pump = asyncio.create_task(pump())
            self._unsubscribe = lambda: None
            self._sentinel = lambda item: item is _END

    async def get(self, timeout: float) -> Any:
        """The next event, or `_END` when the bus closed; TimeoutError when idle."""
        item = await asyncio.wait_for(self._queue.get(), timeout=timeout)
        return _END if self._sentinel(item) else item

    def close(self) -> None:
        self._unsubscribe()
        if self._pump is not None:
            self._pump.cancel()


async def _buffered(bus: Any, trip_id: str) -> list[dict]:
    history = getattr(bus, "history", None)
    if history is None:
        return []
    events = history(trip_id)
    if inspect.isawaitable(events):
        events = await events
    return [_as_dict(e) for e in events or []]


def _closing_event(trip: dict, seq: int) -> dict:
    return {
        "workflow_id": str(trip["_id"]),
        "seq": seq,
        "type": WORKFLOW_FINISHED,
        "payload": {
            "status": views.workflow_status(trip),
            "totals": {},
            "warnings": [str(w) for w in (trip.get("warnings") or [])][:50],
        },
        "ts": datetime.now(UTC).isoformat(),
    }


async def _live(db: Any, bus: Any, trip_id: str, user_id: str):
    feed = _Feed(bus, trip_id)
    try:
        highest = 0
        for event in await _buffered(bus, trip_id):
            highest = max(highest, event["seq"])
            yield _frame(event)
            if event["type"] == WORKFLOW_FINISHED:
                return

        while True:
            try:
                item = await feed.get(KEEPALIVE_SECONDS)
            except (asyncio.TimeoutError, TimeoutError):
                trip = await trip_queries.get_trip(db, trip_id, user_id)
                if trip is None or not views.is_active(trip):
                    # The run ended while we were attaching, so no close ever
                    # reached this subscription. Say so and stop.
                    if trip is not None:
                        yield _frame(_closing_event(trip, highest + 1))
                    return
                # A comment line keeps intermediaries from closing an idle
                # connection, and tells the client we are still here.
                yield ": keepalive\n\n"
                continue

            if item is _END:
                return
            event = _as_dict(item)
            if event["seq"] <= highest:
                continue
            highest = event["seq"]
            yield _frame(event)
            if event["type"] == WORKFLOW_FINISHED:
                return
    except asyncio.CancelledError:
        # The client went away. Nothing else to do: the trip's run is a separate
        # task and must keep running.
        log.info("stream_disconnected", trip_id=trip_id)
        raise
    finally:
        feed.close()


async def _finished(bundle: trip_queries.TripBundle):
    for event in views.events_view(bundle.trip, bundle.itinerary, bundle.bookings):
        yield _frame(event)


@router.get("/{workflow_id}/stream")
async def stream(
    workflow_id: str,
    request: Request,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
    executor: Any = Depends(get_executor),
) -> StreamingResponse:
    bundle = await trip_queries.get_bundle(db, workflow_id, user["user_id"])
    if bundle is None:
        raise HTTPException(status_code=404, detail="Workflow not found")

    if views.is_active(bundle.trip):
        body = _live(db, executor.bus, str(bundle.trip["_id"]), user["user_id"])
    else:
        body = _finished(bundle)

    return StreamingResponse(
        body,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
