import pytest
from pydantic import ValidationError

from agentflow.config import Settings


def _base_env(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setenv("JWT_SECRET", "y" * 32)


def test_settings_require_secrets(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("JWT_SECRET", "y" * 32)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_settings_parse_cors_list(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test")
    assert Settings(_env_file=None).cors_origins == ["http://a.test", "http://b.test"]


def test_jwt_secret_minimum_length(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_defaults_match_env_example(monkeypatch):
    _base_env(monkeypatch)
    s = Settings(_env_file=None)
    assert s.access_token_minutes == 15
    assert s.refresh_token_days == 7
    assert s.max_parallel_tasks == 3
    assert s.approval_timeout_seconds == 300
    assert s.cookie_secure is False
    assert s.cookie_samesite == "lax"
    # Booking defaults: sandbox-only, auto-book.
    assert s.travel_sandbox_only is True
    assert s.auto_book is True


def _no_prefix_env(monkeypatch):
    monkeypatch.delenv("MONGODB_PREFIX", raising=False)
    monkeypatch.delenv("MONGODB_DB", raising=False)


def test_the_database_prefix_defaults_to_tp(monkeypatch):
    _base_env(monkeypatch)
    _no_prefix_env(monkeypatch)
    assert Settings(_env_file=None).mongodb_prefix == "tp"


def test_three_database_names_are_derived_from_the_prefix(monkeypatch):
    _base_env(monkeypatch)
    _no_prefix_env(monkeypatch)
    monkeypatch.setenv("MONGODB_PREFIX", "tp_pipeline")
    s = Settings(_env_file=None)
    assert (s.users_db_name, s.travel_db_name, s.planner_db_name) == (
        "tp_pipeline_users", "tp_pipeline_travel", "tp_pipeline_planner",
    )
    assert s.database_names == {
        "users": "tp_pipeline_users", "travel": "tp_pipeline_travel", "planner": "tp_pipeline_planner",
    }


def test_the_legacy_mongodb_db_name_is_the_same_setting(monkeypatch):
    _base_env(monkeypatch)
    _no_prefix_env(monkeypatch)
    monkeypatch.setenv("MONGODB_DB", "travel_planner")
    s = Settings(_env_file=None)
    assert s.mongodb_prefix == "travel_planner"
    assert s.users_db_name == "travel_planner_users"


def test_mongodb_prefix_wins_over_the_legacy_name(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("MONGODB_DB", "old")
    monkeypatch.setenv("MONGODB_PREFIX", "new")
    assert Settings(_env_file=None).mongodb_prefix == "new"


def test_mongodb_db_is_no_longer_a_setting_of_its_own():
    assert "mongodb_db" not in Settings.model_fields
    assert not hasattr(Settings, "test_db_name")


def test_the_test_databases_never_share_a_name_with_the_real_ones(monkeypatch):
    _base_env(monkeypatch)
    _no_prefix_env(monkeypatch)
    monkeypatch.setenv("MONGODB_PREFIX", "tp_pipeline")
    s = Settings(_env_file=None)
    assert s.test_prefix == "tp_pipeline_test"
    from agentflow.db.layout import database_names

    test_names = set(database_names(s.test_prefix).values())
    assert test_names == {"tp_pipeline_test_users", "tp_pipeline_test_travel", "tp_pipeline_test_planner"}
    assert not test_names & set(s.database_names.values())


@pytest.mark.parametrize("bad", ["", "has space", "dot.ted", "slash/y", "$money", "-leading", "x" * 41])
def test_an_unusable_prefix_is_refused(monkeypatch, bad):
    _base_env(monkeypatch)
    monkeypatch.setenv("MONGODB_PREFIX", bad)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    "removed",
    ["workflow_mode", "tavily_api_key", "search_cache_ttl_hours", "http_get_allowed_hosts"],
)
def test_the_generic_pipeline_settings_are_gone(removed):
    assert removed not in Settings.model_fields
