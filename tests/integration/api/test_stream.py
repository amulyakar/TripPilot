"""Server-sent events: finished trips replay, live trips stream, nothing is lost or doubled.

httpx's ASGI transport hands back a response only when the app has finished it, so
every stream here ends by itself (a `workflow_finished` event, or the bus closing),
and a live stream is a background task that the test feeds through the executor's
bus while it is open.
"""

import asyncio
import json

import pytest
from bson import ObjectId

from agentflow.db.repositories import trips as trips_repo
from agentflow.api import views
from agentflow.api.routes import stream as stream_routes
from agentflow.orchestrator.events import Event, EventBus
from tests.support import trip_docs as docs
from tests.support.api import parse_sse, wait_until


def open_stream(stack, trip_id, headers):
    """Start reading a trip's stream in the background; returns the task (its result is the response)."""
    return asyncio.create_task(
        stack.http.get(f"/api/workflows/{trip_id}/stream", headers=headers)
    )


async def subscribed(stack, trip_id, count: int = 1):
    await wait_until(lambda: stack.bus.subscriber_count(trip_id) >= count)


def seqs(frames):
    return [f["seq"] for f in frames]


# --- a finished trip ------------------------------------------------------------------------


async def test_a_finished_trip_replays_its_events_and_closes(stack, alice):
    trip = await stack.add(docs.finished_trip(alice.user_id))
    response = await stack.http.get(f"/api/workflows/{trip.trip_id}/stream", headers=alice.headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    frames = parse_sse(response.text)
    expected = views.events_view(trip.trip, trip.itinerary, trip.bookings)
    assert frames == json.loads(json.dumps(expected))
    assert frames[0]["type"] == "workflow_started"
    assert frames[-1]["type"] == "workflow_finished"


async def test_the_frame_format_is_unchanged(stack, alice):
    trip = await stack.add(docs.finished_trip(alice.user_id))
    response = await stack.http.get(f"/api/workflows/{trip.trip_id}/stream", headers=alice.headers)
    first_frame = response.text.split("\n\n")[0].splitlines()
    assert first_frame[0] == "id: 1"
    assert first_frame[1] == "event: workflow_started"
    assert first_frame[2].startswith("data: {")
    payload = json.loads(first_frame[2][len("data: "):])
    assert set(payload) == {"workflow_id", "seq", "type", "payload", "ts"}
    assert response.text.endswith("\n\n")
    assert response.headers["cache-control"] == "no-cache"


async def test_a_finished_trip_streams_from_the_database_not_from_memory(stack, alice):
    trip = await stack.add(docs.finished_trip(alice.user_id))
    stack.executor.emit(trip.trip_id, 99, "task_started", {"task_id": 1})  # stale buffer
    frames = await stack.sse(trip.trip_id, alice.headers)
    assert 99 not in seqs(frames)
    assert seqs(frames) == list(range(1, len(frames) + 1))


@pytest.mark.parametrize("state", ["failed", "cancelled", "interrupted"])
async def test_a_stopped_or_failed_trip_ends_with_its_state(stack, alice, state):
    builder = docs.failed_trip if state == "failed" else lambda uid: docs.terminated_trip(uid, state)
    trip = await stack.add(builder(alice.user_id))
    frames = await stack.sse(trip.trip_id, alice.headers)
    assert frames[-1]["type"] == "workflow_finished"
    assert frames[-1]["payload"]["status"] == state


# --- a live trip ------------------------------------------------------------------------------


async def test_a_live_trip_streams_new_events_until_it_finishes(stack, alice):
    trip = await stack.add(docs.running_trip(alice.user_id))
    reader = open_stream(stack, trip.trip_id, alice.headers)
    await subscribed(stack, trip.trip_id)

    stack.executor.emit(trip.trip_id, 1, "workflow_started", {"request": "x"})
    stack.executor.emit(trip.trip_id, 2, "task_started", {"task_id": 1})
    stack.executor.emit(trip.trip_id, 3, "task_completed", {"task_id": 1})
    stack.executor.finish(trip.trip_id, 4)

    frames = parse_sse((await asyncio.wait_for(reader, 5)).text)
    assert [f["type"] for f in frames] == [
        "workflow_started", "task_started", "task_completed", "workflow_finished",
    ]  # fmt: skip
    assert seqs(frames) == [1, 2, 3, 4]


async def test_events_buffered_before_connecting_are_replayed_first(stack, alice):
    trip = await stack.add(docs.running_trip(alice.user_id))
    stack.executor.emit(trip.trip_id, 1, "workflow_started")
    stack.executor.emit(trip.trip_id, 2, "plan_ready", {"plan": {"tasks": []}})
    reader = open_stream(stack, trip.trip_id, alice.headers)
    await subscribed(stack, trip.trip_id)
    stack.executor.emit(trip.trip_id, 3, "task_started", {"task_id": 1})
    stack.executor.finish(trip.trip_id, 4)

    frames = parse_sse((await asyncio.wait_for(reader, 5)).text)
    assert seqs(frames) == [1, 2, 3, 4]
    assert frames[1]["payload"] == {"plan": {"tasks": []}}


async def test_a_queued_trip_streams_its_run_from_the_start(stack, alice):
    trip = await stack.add(docs.queued_trip(alice.user_id))
    reader = open_stream(stack, trip.trip_id, alice.headers)
    await subscribed(stack, trip.trip_id)
    stack.executor.emit(trip.trip_id, 1, "workflow_started")
    stack.executor.finish(trip.trip_id, 2, "failed")
    frames = parse_sse((await asyncio.wait_for(reader, 5)).text)
    assert [f["type"] for f in frames] == ["workflow_started", "workflow_finished"]


async def test_an_event_published_during_the_replay_is_not_lost(stack, alice):
    """The subscription is registered before the buffer is read, so this arrives from the queue."""

    class PublishesAfterTheSnapshot(EventBus):
        def history(self, workflow_id):
            snapshot = super().history(workflow_id)
            if not getattr(self, "fired", False):
                self.fired = True
                self.publish(Event(workflow_id=workflow_id, seq=3, type="task_started", payload={"task_id": 2}))
            return snapshot

    stack.executor.bus = PublishesAfterTheSnapshot()
    trip = await stack.add(docs.running_trip(alice.user_id))
    stack.executor.emit(trip.trip_id, 1, "workflow_started")
    stack.executor.emit(trip.trip_id, 2, "task_started", {"task_id": 1})
    reader = open_stream(stack, trip.trip_id, alice.headers)
    await wait_until(lambda: getattr(stack.executor.bus, "fired", False))
    stack.executor.finish(trip.trip_id, 4)
    frames = parse_sse((await asyncio.wait_for(reader, 5)).text)
    assert seqs(frames) == [1, 2, 3, 4]


async def test_an_event_in_both_the_buffer_and_the_queue_is_sent_once(stack, alice):
    class PublishesBeforeTheSnapshot(EventBus):
        def history(self, workflow_id):
            if not getattr(self, "fired", False):
                self.fired = True
                self.publish(Event(workflow_id=workflow_id, seq=2, type="task_started", payload={"task_id": 1}))
            return super().history(workflow_id)

    stack.executor.bus = PublishesBeforeTheSnapshot()
    trip = await stack.add(docs.running_trip(alice.user_id))
    stack.executor.emit(trip.trip_id, 1, "workflow_started")
    reader = open_stream(stack, trip.trip_id, alice.headers)
    await wait_until(lambda: getattr(stack.executor.bus, "fired", False))
    stack.executor.finish(trip.trip_id, 3)
    frames = parse_sse((await asyncio.wait_for(reader, 5)).text)
    assert seqs(frames) == [1, 2, 3]


async def test_a_run_that_already_finished_in_the_buffer_closes_straight_after_replay(stack, alice):
    """The state in the database lagged behind the bus: the buffer holds the finish."""
    trip = await stack.add(docs.running_trip(alice.user_id))
    stack.executor.emit(trip.trip_id, 1, "workflow_started")
    stack.executor.finish(trip.trip_id, 2)
    frames = await asyncio.wait_for(stack.sse(trip.trip_id, alice.headers), 5)
    assert [f["type"] for f in frames] == ["workflow_started", "workflow_finished"]


async def test_the_stream_ends_when_the_bus_closes_without_a_finish_event(stack, alice):
    trip = await stack.add(docs.running_trip(alice.user_id))
    reader = open_stream(stack, trip.trip_id, alice.headers)
    await subscribed(stack, trip.trip_id)
    stack.executor.emit(trip.trip_id, 1, "workflow_started")
    stack.bus.close(trip.trip_id)
    frames = parse_sse((await asyncio.wait_for(reader, 5)).text)
    assert seqs(frames) == [1]


async def test_two_subscribers_both_receive_every_event(stack, alice):
    trip = await stack.add(docs.running_trip(alice.user_id))
    first = open_stream(stack, trip.trip_id, alice.headers)
    second = open_stream(stack, trip.trip_id, alice.headers)
    await subscribed(stack, trip.trip_id, count=2)
    stack.executor.emit(trip.trip_id, 1, "workflow_started")
    stack.executor.finish(trip.trip_id, 2)
    a = parse_sse((await asyncio.wait_for(first, 5)).text)
    b = parse_sse((await asyncio.wait_for(second, 5)).text)
    assert seqs(a) == seqs(b) == [1, 2]


# --- keep-alive and recovery -----------------------------------------------------------------------


async def test_an_idle_stream_sends_keepalive_comments(stack, alice, monkeypatch):
    monkeypatch.setattr(stream_routes, "KEEPALIVE_SECONDS", 0.05)
    trip = await stack.add(docs.running_trip(alice.user_id))
    reader = open_stream(stack, trip.trip_id, alice.headers)
    await subscribed(stack, trip.trip_id)
    await asyncio.sleep(0.25)
    stack.executor.finish(trip.trip_id, 1)
    text = (await asyncio.wait_for(reader, 5)).text
    assert text.count(": keepalive\n\n") >= 2
    assert seqs(parse_sse(text)) == [1]


async def test_the_default_keepalive_is_fifteen_seconds():
    assert stream_routes.KEEPALIVE_SECONDS == 15.0


async def test_a_run_that_ended_before_we_attached_is_closed_on_the_next_tick(stack, alice, monkeypatch):
    """No bus close ever reaches a subscriber that attached after the run finished."""
    monkeypatch.setattr(stream_routes, "KEEPALIVE_SECONDS", 0.05)
    trip = await stack.add(docs.running_trip(alice.user_id))
    reader = open_stream(stack, trip.trip_id, alice.headers)
    await subscribed(stack, trip.trip_id)
    await stack.db.runs.update_one({"trip_id": trip.trip_id}, {"$set": {"state": "completed_with_warnings"}})
    await stack.db.trips.update_one(
        {"_id": ObjectId(trip.trip_id)},
        {"$set": {"planning_state": "completed_with_warnings", "status": "planned", "warnings": ["Heads up."]}},
    )
    frames = parse_sse((await asyncio.wait_for(reader, 5)).text)
    assert [f["type"] for f in frames] == ["workflow_finished"]
    assert frames[0]["payload"] == {"status": "completed_with_warnings", "totals": {}, "warnings": ["Heads up."]}
    assert frames[0]["seq"] == 1


async def test_the_closing_event_continues_the_numbering_of_what_was_sent(stack, alice, monkeypatch):
    monkeypatch.setattr(stream_routes, "KEEPALIVE_SECONDS", 0.05)
    trip = await stack.add(docs.running_trip(alice.user_id))
    stack.executor.emit(trip.trip_id, 1, "workflow_started")
    stack.executor.emit(trip.trip_id, 2, "plan_ready")
    reader = open_stream(stack, trip.trip_id, alice.headers)
    await subscribed(stack, trip.trip_id)
    await stack.db.runs.update_one({"trip_id": trip.trip_id}, {"$set": {"state": "failed"}})
    await stack.db.trips.update_one(
        {"_id": ObjectId(trip.trip_id)}, {"$set": {"planning_state": "failed", "status": "failed"}}
    )
    frames = parse_sse((await asyncio.wait_for(reader, 5)).text)
    assert seqs(frames) == [1, 2, 3]
    assert frames[-1]["type"] == "workflow_finished" and frames[-1]["payload"]["status"] == "failed"


# --- disconnecting, ownership --------------------------------------------------------------------------


async def test_a_disconnect_drops_the_subscription_but_never_the_run(stack, alice):
    trip = await stack.add(docs.running_trip(alice.user_id))
    reader = open_stream(stack, trip.trip_id, alice.headers)
    await subscribed(stack, trip.trip_id)
    reader.cancel()
    with pytest.raises(asyncio.CancelledError):
        await reader
    await wait_until(lambda: stack.bus.subscriber_count(trip.trip_id) == 0)
    assert stack.executor.cancelled == [], "closing the tab must not cancel the trip"
    assert stack.executor.finished == []
    state = (await trips_repo.get(stack.db, trip.trip_id))["planning"]["state"]
    assert state == "running"


async def test_the_stream_requires_ownership(stack, alice, bob):
    trip = await stack.add(docs.finished_trip(alice.user_id))
    response = await stack.http.get(f"/api/workflows/{trip.trip_id}/stream", headers=bob.headers)
    assert response.status_code == 404
    assert stack.bus.subscriber_count(trip.trip_id) == 0


async def test_a_live_stream_requires_ownership_too(stack, alice, bob):
    trip = await stack.add(docs.running_trip(alice.user_id))
    response = await stack.http.get(f"/api/workflows/{trip.trip_id}/stream", headers=bob.headers)
    assert response.status_code == 404
    assert stack.bus.subscriber_count(trip.trip_id) == 0


async def test_the_stream_requires_auth(stack, alice):
    trip = await stack.add(docs.finished_trip(alice.user_id))
    assert (await stack.http.get(f"/api/workflows/{trip.trip_id}/stream")).status_code == 401


async def test_an_unknown_trip_has_no_stream(stack, alice):
    response = await stack.http.get(f"/api/workflows/{ObjectId()}/stream", headers=alice.headers)
    assert response.status_code == 404
