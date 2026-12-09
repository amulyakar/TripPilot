"""Pure helpers of the sessions code (no database)."""

from datetime import UTC, datetime, timedelta

from bson import ObjectId

from agentflow.auth.sessions import seconds_left
from agentflow.auth.tokens import refresh_expiry
from agentflow.db.repositories.sessions import hash_token, is_live, public_session


def test_hash_token_is_a_deterministic_sha256_hex_digest():
    assert hash_token("abc") == hash_token("abc")
    assert hash_token("abc") != hash_token("abd")
    assert hash_token("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_seconds_left_counts_down_and_never_goes_negative():
    assert 3590 <= seconds_left(datetime.now(UTC) + timedelta(hours=1)) <= 3600
    assert seconds_left(datetime.now(UTC) - timedelta(hours=1)) == 0


def test_seconds_left_accepts_a_naive_utc_datetime():
    naive = (datetime.now(UTC) + timedelta(minutes=10)).replace(tzinfo=None)
    assert 590 <= seconds_left(naive) <= 600


def test_refresh_expiry_is_the_configured_number_of_days_in_whole_milliseconds():
    end = refresh_expiry()
    assert end.tzinfo is not None
    assert end.microsecond % 1000 == 0
    assert timedelta(days=6, hours=23) < end - datetime.now(UTC) <= timedelta(days=7)


def test_is_live_needs_no_revocation_and_a_future_expiry():
    future = datetime.now(UTC) + timedelta(days=1)
    past = datetime.now(UTC) - timedelta(days=1)
    assert is_live({"revoked_at": None, "expires_at": future}) is True
    assert is_live({"revoked_at": None, "expires_at": past}) is False
    assert is_live({"revoked_at": datetime.now(UTC), "expires_at": future}) is False
    assert is_live({"expires_at": future.replace(tzinfo=None)}) is True
    assert is_live(None) is False
    assert is_live({"revoked_at": None}) is False


def test_public_session_copies_only_the_safe_fields():
    now = datetime.now(UTC)
    doc = {
        "_id": ObjectId(),
        "user_id": "u1",
        "token_hash": "SECRET-HASH",
        "previous_token_hashes": ["OLD-SECRET"],
        "device": {"user_agent": "UA", "browser": "Chrome 140", "os": "Linux", "ip": "1.1.1.1", "extra": "x"},
        "created_at": now, "last_seen_at": now, "expires_at": now, "revoked_at": None,
    }
    view = public_session(doc, current_id=str(doc["_id"]))
    assert set(view) == {"session_id", "current", "device", "created_at", "last_seen_at", "expires_at"}
    assert set(view["device"]) == {"user_agent", "browser", "os", "ip"}
    assert view["current"] is True
    assert "SECRET" not in str(view)
    assert "u1" not in str(view)


def test_public_session_tolerates_a_session_without_device_info():
    view = public_session({"_id": ObjectId()})
    assert view["device"] == {"user_agent": None, "browser": None, "os": None, "ip": None}
    assert view["current"] is False
