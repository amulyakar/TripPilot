"""Application settings, bound to environment variables.

Every key here has a counterpart in `.env.example`. Secrets have no default:
the app refuses to start without them rather than running in a half-configured
state.
"""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from agentflow.db.layout import DEFAULT_PREFIX, check_prefix, database_names


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- application ---------------------------------------------------------
    app_name: str = "TripPilot"
    environment: str = "development"
    log_level: str = "INFO"

    # --- groq (required) -----------------------------------------------------
    groq_api_key: str = Field(min_length=1)

    # --- mongodb -------------------------------------------------------------
    mongodb_url: str = "mongodb://localhost:27017"
    # ONE prefix names all three databases: {prefix}_users, {prefix}_travel and
    # {prefix}_planner (agentflow/db/layout.py). `MONGODB_DB` is the legacy name of this
    # setting and is still read, so existing .env files and CI environments keep working;
    # `MONGODB_PREFIX` wins when both are set.
    mongodb_prefix: str = Field(
        default=DEFAULT_PREFIX,
        validation_alias=AliasChoices("mongodb_prefix", "mongodb_db"),
    )

    # --- auth ----------------------------------------------------------------
    jwt_secret: str = Field(min_length=32)
    access_token_minutes: int = Field(default=15, ge=1)
    refresh_token_days: int = Field(default=7, ge=1)
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    # --- api -----------------------------------------------------------------
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # --- orchestration -------------------------------------------------------
    max_parallel_tasks: int = Field(default=3, ge=1, le=8)
    approval_timeout_seconds: int = Field(default=300, ge=1)

    # --- travel --------------------------------------------------------------
    # With REVIEW_BEFORE_BOOKING off: True books straight after planning,
    # False asks for approval first.
    auto_book: bool = True
    # True (default): planning never books. The plan is shown first and booking
    # happens only when the traveller presses Book (POST /api/workflows/{id}/book).
    review_before_booking: bool = True
    # True: refuse to book unless every provider key is a sandbox/test key.
    travel_sandbox_only: bool = True
    # Every key is optional. A missing one skips that provider with a warning.
    serpapi_api_key: str = ""  # real Google Flights prices
    duffel_api_token: str = ""  # flight booking (test tokens: duffel_test_...)
    duffel_base_url: str = "https://api.duffel.com"
    liteapi_api_key: str = ""  # hotels (sandbox keys: sand_... / sandbox_...)
    liteapi_base_url: str = "https://api.liteapi.travel/v3.0"
    geoapify_api_key: str = ""  # restaurants and sights
    provider_cache_ttl_minutes: int = Field(default=720, ge=1)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Accept a comma-separated string as well as a real list.

        Environment variables cannot carry lists, and requiring JSON in a
        .env file is a trap for whoever edits it next.
        """
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("mongodb_prefix")
    @classmethod
    def _valid_prefix(cls, value: str) -> str:
        return check_prefix(value.strip())

    # --- the three databases, derived from the prefix (read-only) ---------------------
    @property
    def database_names(self) -> dict[str, str]:
        """`{"users": ..., "travel": ..., "planner": ...}` -> the database names."""
        return database_names(self.mongodb_prefix)

    @property
    def users_db_name(self) -> str:
        return f"{self.mongodb_prefix}_users"

    @property
    def travel_db_name(self) -> str:
        return f"{self.mongodb_prefix}_travel"

    @property
    def planner_db_name(self) -> str:
        return f"{self.mongodb_prefix}_planner"

    @property
    def test_prefix(self) -> str:
        """The prefix of the test databases: `{prefix}_test` -> `{prefix}_test_users`, ..."""
        return f"{self.mongodb_prefix}_test"


@lru_cache
def get_settings() -> Settings:
    return Settings()
