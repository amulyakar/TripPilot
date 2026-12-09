from datetime import UTC, datetime, timedelta

import pytest

from agentflow.db.repositories.audit import EVENTS, count_events, recent_audit, record_audit


@pytest.mark.parametrize("event", EVENTS)
async def test_every_vocabulary_event_is_accepted_by_the_validator(adb, event):
    await record_audit(adb, event, user_id="u1", detail="x", ip="1.1.1.1")
    assert await adb.audit_log.count_documents({"event": event}) == 1


async def test_the_stored_document_has_the_new_shape(adb):
    await record_audit(
        adb, "booking_confirmed", user_id="u1", session_id="s1", trip_id="t1",
        ip="9.9.9.9", user_agent="UA", detail="flight ok",
    )
    doc = await adb.audit_log.find_one({})
    assert {k: v for k, v in doc.items() if k not in ("_id", "created_at")} == {
        "schema_version": 2, "event": "booking_confirmed", "user_id": "u1",
        "session_id": "s1", "trip_id": "t1", "ip": "9.9.9.9", "user_agent": "UA",
        "detail": "flight ok",
    }
    assert doc["created_at"].tzinfo is not None


async def test_old_callers_keep_working_and_old_names_are_stored_as_new_ones(adb):
    await record_audit(adb, "injection_blocked", user_id="u", detail="score=0.9", ip="i")
    await record_audit(adb, "source_quarantined", detail="http://x")
    await record_audit(adb, "guard_degraded", user_id="u")
    stored = sorted(d["event"] for d in await adb.audit_log.find({}).to_list(10))
    assert stored == ["content_quarantined", "screening_degraded", "trip_blocked"]


async def test_an_unknown_event_is_still_written(adb):
    await record_audit(adb, "never_heard_of_it", user_id="u")
    assert await adb.audit_log.count_documents({"event": "never_heard_of_it"}) == 1


async def test_recent_audit_is_newest_first_and_ids_are_strings(adb):
    for event in ("register", "login_success", "logout"):
        await record_audit(adb, event)
    items = await recent_audit(adb, limit=10)
    assert [i["event"] for i in items] == ["logout", "login_success", "register"]
    assert all(isinstance(i["_id"], str) for i in items)


async def test_filtering_by_an_old_name_finds_entries_stored_under_either_spelling(adb):
    # One entry written by the previous layout, one by the new code.
    await adb.audit_log.insert_one(
        {"event": "injection_blocked", "created_at": datetime.now(UTC) - timedelta(days=1)}
    )
    await record_audit(adb, "trip_blocked", user_id="u")
    by_old = await recent_audit(adb, event="injection_blocked")
    by_new = await recent_audit(adb, event="trip_blocked")
    assert len(by_old) == len(by_new) == 2
    assert await count_events(adb, "injection_blocked") == 2


async def test_recent_audit_can_filter_by_user(adb):
    await record_audit(adb, "logout", user_id="a")
    await record_audit(adb, "logout", user_id="b")
    assert [i["user_id"] for i in await recent_audit(adb, user_id="a")] == ["a"]


async def test_audit_queries_use_their_indexes(adb):
    for i in range(30):
        await record_audit(adb, "login_failed", user_id=f"u{i % 3}")
    plan = await adb.audit_log.find({"event": "login_failed"}).sort("created_at", -1).explain()
    assert "audit_event_time" in str(plan["queryPlanner"]["winningPlan"])
    plan = await adb.audit_log.find({"user_id": "u1"}).sort("created_at", -1).explain()
    assert "audit_user_time" in str(plan["queryPlanner"]["winningPlan"])
