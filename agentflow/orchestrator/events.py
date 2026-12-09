"""The in-process event bus behind SSE.

Queues are bounded and `publish` never awaits. A browser that stopped reading
must not be able to stall the executor, so a full queue drops the event rather
than applying backpressure to the workflow.

Events live in memory only. They are not written to the database: what a trip
page needs afterwards is the compact `planning` block on the trip. To let a browser that
reconnects mid-run (or opens a run that has just finished) catch up, the bus keeps a bounded
per-workflow history: `history(workflow_id)` returns the events published so far. The history
is kept while the run lives and for `history_seconds` after it ends, then dropped.

In-process by design: a second worker would need Redis here, and the limitation is
documented rather than discovered.
"""

import asyncio
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, AsyncIterator, Callable

DEFAULT_MAX_QUEUE = 256
#: Events kept per workflow. A trip emits about 30, so this is generous, and it bounds memory.
DEFAULT_MAX_HISTORY = 500
#: How long a finished workflow's events stay replayable.
DEFAULT_HISTORY_SECONDS = 300.0
#: Workflows whose history is kept at once, finished or not (oldest dropped first).
DEFAULT_MAX_WORKFLOWS = 200

# Event types the frontend knows about.
WORKFLOW_STARTED = "workflow_started"
PLAN_READY = "plan_ready"
TASK_STARTED = "task_started"
TASK_COMPLETED = "task_completed"
TASK_FAILED = "task_failed"
TASK_RETRYING = "task_retrying"
APPROVAL_REQUESTED = "approval_requested"
APPROVAL_RESOLVED = "approval_resolved"
WORKFLOW_FINISHED = "workflow_finished"


@dataclass(frozen=True)
class Event:
    workflow_id: str
    seq: int
    type: str
    payload: dict = field(default_factory=dict)
    ts: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict:
        return {
            "workflow_id": self.workflow_id,
            "seq": self.seq,
            "type": self.type,
            "payload": self.payload,
            "ts": self.ts.isoformat() if self.ts else None,
        }

    @staticmethod
    def from_dict(raw: dict) -> "Event":
        ts = raw.get("ts")
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts)
        return Event(
            workflow_id=raw["workflow_id"],
            seq=int(raw["seq"]),
            type=raw["type"],
            payload=raw.get("payload") or {},
            ts=ts or datetime.now(UTC),
        )


_SENTINEL = object()


class EventBus:
    def __init__(
        self,
        max_queue: int = DEFAULT_MAX_QUEUE,
        *,
        max_history: int = DEFAULT_MAX_HISTORY,
        history_seconds: float = DEFAULT_HISTORY_SECONDS,
        max_workflows: int = DEFAULT_MAX_WORKFLOWS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_queue = max_queue
        self._max_history = max_history
        self._history_seconds = history_seconds
        self._max_workflows = max_workflows
        self._clock = clock
        self._subscribers: dict[str, list[asyncio.Queue]] = {}
        #: workflow_id -> events, oldest workflow first.
        self._history: OrderedDict[str, deque[Event]] = OrderedDict()
        #: workflow_id -> clock reading when it was closed (finished).
        self._closed_at: dict[str, float] = {}
        self.dropped = 0

    def subscribe_queue(self, workflow_id: str):
        """Register a queue and return it with its unsubscribe callable.

        The SSE route uses this rather than the generator below so it can wrap
        `queue.get()` in a timeout for keep-alives. Cancelling a queue read is
        safe; cancelling an async generator's `__anext__` is not.
        """
        queue: asyncio.Queue = asyncio.Queue(maxsize=self._max_queue)
        self._subscribers.setdefault(workflow_id, []).append(queue)

        def unsubscribe() -> None:
            self._unsubscribe(workflow_id, queue)

        return queue, unsubscribe

    @staticmethod
    def is_sentinel(item: Any) -> bool:
        return item is _SENTINEL

    def subscribe(self, workflow_id: str) -> AsyncIterator[Event]:
        """Register immediately and return a stream.

        The queue is created here rather than on first iteration, so an event
        published between subscribing and reading is not lost.
        """
        queue, unsubscribe = self.subscribe_queue(workflow_id)

        async def _stream() -> AsyncIterator[Event]:
            try:
                while True:
                    item: Any = await queue.get()
                    if item is _SENTINEL:
                        return
                    yield item
            finally:
                unsubscribe()

        return _stream()

    def publish(self, event: Event) -> None:
        self._remember(event)
        for queue in list(self._subscribers.get(event.workflow_id, [])):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                self.dropped += 1

    def close(self, workflow_id: str) -> None:
        """End every stream of this workflow. Its history stays replayable for a while."""
        for queue in list(self._subscribers.get(workflow_id, [])):
            try:
                queue.put_nowait(_SENTINEL)
            except asyncio.QueueFull:
                pass
        if workflow_id in self._history:
            self._closed_at[workflow_id] = self._clock()
        self._purge()

    def history(self, workflow_id: str) -> list[Event]:
        """Events published for this workflow so far, oldest first (a copy).

        A reconnecting browser subscribes first, then replays this, then skips any live
        event whose `seq` it has already seen. Empty for an unknown workflow, and for one that
        finished longer than `history_seconds` ago.
        """
        self._purge()
        return list(self._history.get(workflow_id, ()))

    def subscriber_count(self, workflow_id: str) -> int:
        return len(self._subscribers.get(workflow_id, []))

    # --- history ------------------------------------------------------------

    def _remember(self, event: Event) -> None:
        events = self._history.get(event.workflow_id)
        if events is None:
            events = deque(maxlen=self._max_history)
            self._history[event.workflow_id] = events
        events.append(event)
        # A workflow that publishes again after being closed is live again.
        self._closed_at.pop(event.workflow_id, None)
        self._purge()

    def _purge(self) -> None:
        now = self._clock()
        for workflow_id, closed in list(self._closed_at.items()):
            if now - closed >= self._history_seconds:
                self._history.pop(workflow_id, None)
                self._closed_at.pop(workflow_id, None)
        while len(self._history) > self._max_workflows:
            oldest, _ = self._history.popitem(last=False)
            self._closed_at.pop(oldest, None)

    def _unsubscribe(self, workflow_id: str, queue: asyncio.Queue) -> None:
        queues = self._subscribers.get(workflow_id)
        if not queues:
            return
        if queue in queues:
            queues.remove(queue)
        if not queues:
            self._subscribers.pop(workflow_id, None)


#: One bus per process, shared by the executor and the SSE route.
bus = EventBus()
