"""Pure helpers of the users repository (no database)."""

from datetime import UTC, datetime

from bson import ObjectId

from agentflow.db.repositories.users import (
    default_preferences,
    is_active,
    normalise_email,
    profile_view,
    public_user,
    status_of,
)

NOW = datetime(2026, 11, 15, tzinfo=UTC)


def _doc(**extra):
    return {
        "_id": ObjectId(),
        "name": "Demo User",
        "email": "demo@trippilot.app",
        "role": "user",
        "status": "active",
        "created_at": NOW,
        **extra,
    }


def test_public_user_keeps_todays_api_shape():
    doc = _doc(password_hash="secret", stats={"trips": 3})
    view = public_user(doc)
    assert set(view) == {"user_id", "name", "email", "role", "is_active", "created_at"}
    assert view["user_id"] == str(doc["_id"])
    assert view["is_active"] is True
    assert "password_hash" not in str(view)


def test_is_active_is_derived_from_status():
    assert public_user(_doc(status="active"))["is_active"] is True
    assert public_user(_doc(status="suspended"))["is_active"] is False


def test_a_document_in_the_previous_layout_is_read_correctly():
    legacy = _doc(is_active=False)
    del legacy["status"]
    assert status_of(legacy) == "suspended"
    assert public_user(legacy)["is_active"] is False
    legacy["is_active"] = True
    assert is_active(legacy) is True


def test_status_wins_over_a_stale_is_active_flag():
    assert status_of(_doc(status="suspended", is_active=True)) == "suspended"


def test_is_active_is_false_for_a_missing_user():
    assert is_active(None) is False


def test_profile_view_fills_defaults_for_a_document_without_them():
    view = profile_view(_doc())
    assert view["profile"] == {"home": None, "phone": None}
    assert view["preferences"] == default_preferences()
    assert view["preferences"]["currency"] == "INR"


def test_profile_view_keeps_stored_values_and_fills_the_gaps():
    view = profile_view(
        _doc(
            profile={"home": {"city": "Delhi", "iata": "DEL", "country_code": "IN"}},
            preferences={"currency": "USD"},
        )
    )
    assert view["profile"]["home"]["iata"] == "DEL"
    assert view["profile"]["phone"] is None
    assert view["preferences"]["currency"] == "USD"
    assert view["preferences"]["interests"] == []


def test_email_normalisation():
    assert normalise_email("  MiXeD@Test.COM ") == "mixed@test.com"
