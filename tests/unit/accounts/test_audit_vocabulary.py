"""The audit vocabulary and the guarantees of `record_audit`, without a database."""

import pytest

from agentflow.db.repositories import audit
from agentflow.db.repositories.audit import (
    ALIASES,
    EVENTS,
    canonical_event,
    event_names,
    record_audit,
)

# docs/DATABASE.md 4.4
DOC_EVENTS = {
    "register", "login_success", "login_failed", "login_locked", "logout", "session_revoked",
    "token_reuse_detected", "password_changed", "profile_updated", "trip_requested",
    "trip_blocked", "booking_confirmed", "booking_failed", "booking_refused",
    "booking_denied", "content_quarantined", "admin_user_updated",
}


class _Collection:
    def __init__(self, fail: Exception | None = None):
        self.docs: list[dict] = []
        self.fail = fail

    async def insert_one(self, doc):
        if self.fail:
            raise self.fail
        self.docs.append(doc)


class _Db:
    def __init__(self, fail: Exception | None = None):
        self.audit_log = _Collection(fail)


def test_vocabulary_contains_every_documented_event_and_screening_degraded():
    assert DOC_EVENTS <= set(EVENTS)
    assert "screening_degraded" in EVENTS


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("injection_blocked", "trip_blocked"),
        ("source_quarantined", "content_quarantined"),
        ("guard_degraded", "screening_degraded"),
    ],
)
def test_promised_aliases(old, new):
    assert ALIASES[old] == new
    assert canonical_event(old) == new


def test_every_alias_points_at_a_current_event():
    assert set(ALIASES.values()) <= set(EVENTS)


def test_current_and_unknown_names_are_unchanged():
    assert canonical_event("logout") == "logout"
    assert canonical_event("something_new") == "something_new"


def test_event_names_lists_the_current_name_and_its_old_spellings():
    names = event_names("injection_blocked")
    assert names[0] == "trip_blocked"
    assert "injection_blocked" in names
    assert event_names("trip_blocked") == names
    assert event_names("logout") == ["logout"]


async def test_writes_the_new_document_shape():
    db = _Db()
    await record_audit(
        db, "booking_confirmed", user_id="u1", detail="ok", ip="1.2.3.4",
        session_id="s1", trip_id="t1", user_agent="UA",
    )
    (doc,) = db.audit_log.docs
    assert set(doc) == {
        "schema_version", "event", "user_id", "session_id", "trip_id",
        "ip", "user_agent", "detail", "created_at",
    }
    assert doc["schema_version"] == 2
    assert doc["event"] == "booking_confirmed"
    assert doc["trip_id"] == "t1"
    assert doc["created_at"].tzinfo is not None


async def test_old_call_signature_still_works():
    db = _Db()
    await record_audit(db, "logout", user_id="u", detail="d", ip="i")
    assert db.audit_log.docs[0]["user_id"] == "u"
    assert db.audit_log.docs[0]["session_id"] is None


async def test_old_names_are_stored_under_the_new_name():
    db = _Db()
    await record_audit(db, "injection_blocked", user_id="u")
    await record_audit(db, "source_quarantined")
    await record_audit(db, "guard_degraded")
    assert [d["event"] for d in db.audit_log.docs] == [
        "trip_blocked", "content_quarantined", "screening_degraded",
    ]


async def test_an_unknown_event_is_warned_about_and_still_written(monkeypatch):
    warnings = []

    class _Log:
        def warning(self, event, **kw):
            warnings.append((event, kw))

    monkeypatch.setattr(audit, "log", _Log())
    db = _Db()
    await record_audit(db, "totally_new_event")
    assert db.audit_log.docs[0]["event"] == "totally_new_event"
    assert warnings and warnings[0][0] == "audit_unknown_event"


async def test_a_known_event_does_not_warn(monkeypatch):
    warnings = []

    class _Log:
        def warning(self, event, **kw):
            warnings.append(event)

    monkeypatch.setattr(audit, "log", _Log())
    await record_audit(_Db(), "login_success")
    assert warnings == []


async def test_never_raises_when_the_write_fails():
    # An audit failure must not turn a login or a booking into an error.
    await record_audit(_Db(fail=RuntimeError("database is down")), "login_success", user_id="u")


async def test_object_ids_and_long_text_are_normalised():
    from bson import ObjectId

    oid = ObjectId()
    db = _Db()
    await record_audit(db, "logout", user_id=oid, detail="x" * 5000, user_agent="u" * 5000)
    doc = db.audit_log.docs[0]
    assert doc["user_id"] == str(oid)
    assert len(doc["detail"]) <= 1000
    assert len(doc["user_agent"]) <= 300
