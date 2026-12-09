from datetime import UTC, datetime

import pytest

from agentflow.orchestrator.events import Event, EventBus


def _event(seq: int, event_type: str = "task_started", workflow_id: str = "w1") -> Event:
    return Event(
        workflow_id=workflow_id,
        seq=seq,
        type=event_type,
        payload={"task_id": seq},
        ts=datetime.now(UTC),
    )


class Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# --- live delivery -----------------------------------------------------------

async def test_subscriber_receives_a_published_event():
    bus = EventBus()
    stream = bus.subscribe("w1")
    bus.publish(_event(1))
    received = await anext(stream)
    assert received.type == "task_started"
    assert received.payload["task_id"] == 1


async def test_events_arrive_in_order():
    bus = EventBus()
    stream = bus.subscribe("w1")
    for seq in (1, 2, 3):
        bus.publish(_event(seq))
    assert [(await anext(stream)).seq for _ in range(3)] == [1, 2, 3]


async def test_publish_with_no_subscriber_does_not_raise():
    EventBus().publish(_event(1))


async def test_subscriber_only_sees_its_own_workflow():
    bus = EventBus()
    stream = bus.subscribe("w1")
    bus.publish(_event(1, workflow_id="w2"))
    bus.publish(_event(2, workflow_id="w1"))
    received = await anext(stream)
    assert received.seq == 2


async def test_slow_subscriber_does_not_block_the_publisher():
    # A dead browser must never stall the executor, so a full queue drops
    # rather than waiting.
    bus = EventBus(max_queue=16)
    bus.subscribe("w1")
    for seq in range(500):
        bus.publish(_event(seq))
    assert bus.dropped > 0


async def test_close_ends_the_stream():
    bus = EventBus()
    stream = bus.subscribe("w1")
    bus.publish(_event(1))
    bus.close("w1")
    assert (await anext(stream)).seq == 1
    with pytest.raises(StopAsyncIteration):
        await anext(stream)


async def test_unsubscribing_removes_the_subscriber():
    bus = EventBus()
    queue, unsubscribe = bus.subscribe_queue("w1")
    assert bus.subscriber_count("w1") == 1
    unsubscribe()
    assert bus.subscriber_count("w1") == 0


# --- the history buffer, for a browser that reconnects -------------------------

def test_history_returns_what_was_published_in_order():
    bus = EventBus()
    for seq in (1, 2, 3):
        bus.publish(_event(seq))
    assert [e.seq for e in bus.history("w1")] == [1, 2, 3]
    assert [e.type for e in bus.history("w1")] == ["task_started"] * 3


def test_history_is_scoped_to_one_workflow():
    bus = EventBus()
    bus.publish(_event(1, workflow_id="w1"))
    bus.publish(_event(1, workflow_id="w2"))
    bus.publish(_event(2, workflow_id="w2"))
    assert len(bus.history("w1")) == 1
    assert len(bus.history("w2")) == 2


def test_history_of_an_unknown_workflow_is_empty():
    assert EventBus().history("nope") == []


def test_history_is_a_copy():
    bus = EventBus()
    bus.publish(_event(1))
    bus.history("w1").clear()
    assert len(bus.history("w1")) == 1


def test_history_is_kept_without_any_subscriber():
    # The events of a run nobody was watching are still there for the first browser to arrive.
    bus = EventBus()
    bus.publish(_event(1))
    assert bus.subscriber_count("w1") == 0
    assert [e.seq for e in bus.history("w1")] == [1]


def test_history_is_bounded_per_workflow_and_keeps_the_newest():
    bus = EventBus(max_history=5)
    for seq in range(1, 21):
        bus.publish(_event(seq))
    assert [e.seq for e in bus.history("w1")] == [16, 17, 18, 19, 20]


def test_the_number_of_workflows_kept_is_bounded():
    bus = EventBus(max_workflows=3)
    for n in range(6):
        bus.publish(_event(1, workflow_id=f"w{n}"))
    assert bus.history("w0") == [] and bus.history("w2") == []
    assert [len(bus.history(f"w{n}")) for n in (3, 4, 5)] == [1, 1, 1]


def test_history_survives_the_close_and_expires_after_a_few_minutes():
    clock = Clock()
    bus = EventBus(history_seconds=300, clock=clock)
    bus.publish(_event(1))
    bus.close("w1")
    clock.now += 299
    assert len(bus.history("w1")) == 1  # a reconnecting browser still gets the finished run
    clock.now += 2
    assert bus.history("w1") == []


def test_a_run_that_is_still_open_never_expires():
    clock = Clock()
    bus = EventBus(history_seconds=300, clock=clock)
    bus.publish(_event(1))
    clock.now += 10_000
    assert len(bus.history("w1")) == 1


def test_expired_history_of_one_workflow_does_not_touch_another():
    clock = Clock()
    bus = EventBus(history_seconds=60, clock=clock)
    bus.publish(_event(1, workflow_id="done"))
    bus.close("done")
    bus.publish(_event(1, workflow_id="live"))
    clock.now += 120
    assert bus.history("done") == []
    assert len(bus.history("live")) == 1


def test_a_workflow_that_publishes_after_closing_is_live_again():
    clock = Clock()
    bus = EventBus(history_seconds=60, clock=clock)
    bus.publish(_event(1))
    bus.close("w1")
    bus.publish(_event(2))
    clock.now += 600
    assert [e.seq for e in bus.history("w1")] == [1, 2]


async def test_a_late_subscriber_can_replay_history_then_follow_live_without_a_gap():
    bus = EventBus()
    bus.publish(_event(1))
    bus.publish(_event(2))
    queue, unsubscribe = bus.subscribe_queue("w1")  # subscribe first, then read history
    replayed = bus.history("w1")
    bus.publish(_event(3))
    live = [queue.get_nowait()]
    unsubscribe()
    seen = {e.seq for e in replayed}
    assert [e.seq for e in replayed] == [1, 2]
    assert [e.seq for e in live if e.seq not in seen] == [3]


def test_event_round_trips_through_a_dict():
    event = _event(7, "plan_ready")
    again = Event.from_dict(event.to_dict())
    assert (again.workflow_id, again.seq, again.type, again.payload) == ("w1", 7, "plan_ready", {"task_id": 7})
