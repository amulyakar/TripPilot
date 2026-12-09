"""Validation for the traveller's own profile and preferences (`PATCH /api/auth/me`).

Email and role are not here on purpose: they cannot be changed through this body, and
the models forbid unknown fields, so a request that tries gets a 422 rather than a
silently ignored field.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

#: The interest chips of the trip form (docs/FRONTEND_DESIGN.md 6.1).
KNOWN_INTERESTS: tuple[str, ...] = (
    "Beaches",
    "Food",
    "History",
    "Museums",
    "Nature",
    "Adventure",
    "Shopping",
    "Nightlife",
    "Temples",
    "Family",
)

CURRENCIES: tuple[str, ...] = ("INR", "USD", "EUR", "GBP")

MAX_TRAVELLERS = 9

_INTEREST_BY_LOWER = {name.lower(): name for name in KNOWN_INTERESTS}
_PHONE = re.compile(r"^\+?[0-9][0-9 ()\-]{4,30}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class HomeIn(_Strict):
    city: str = Field(min_length=1, max_length=80)
    iata: str
    country_code: str | None = None

    @field_validator("iata")
    @classmethod
    def _iata(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z]{3}", value):
            raise ValueError("iata must be exactly 3 letters")
        return value.upper()

    @field_validator("country_code")
    @classmethod
    def _country(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not re.fullmatch(r"[A-Za-z]{2}", value):
            raise ValueError("country_code must be exactly 2 letters")
        return value.upper()


class ProfileIn(_Strict):
    home: HomeIn | None = None
    phone: str | None = None

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not _PHONE.fullmatch(value):
            raise ValueError("phone must be digits with an optional leading + (5 to 31 characters)")
        return value


class PreferencesIn(_Strict):
    currency: Literal["INR", "USD", "EUR", "GBP"] = "INR"
    interests: list[str] = Field(default_factory=list, max_length=len(KNOWN_INTERESTS))
    default_travellers: Annotated[int, Field(ge=1, le=MAX_TRAVELLERS)] = 2
    default_budget: Annotated[float, Field(gt=0, le=1_000_000_000)] | None = None

    @field_validator("interests")
    @classmethod
    def _interests(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for value in values:
            canonical = _INTEREST_BY_LOWER.get(value.strip().lower())
            if canonical is None:
                raise ValueError(
                    f"unknown interest {value!r}; choose from {', '.join(KNOWN_INTERESTS)}"
                )
            if canonical not in cleaned:
                cleaned.append(canonical)
        return cleaned


class UpdateMeBody(_Strict):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    profile: ProfileIn | None = None
    preferences: PreferencesIn | None = None


def profile_changes(body: UpdateMeBody) -> tuple[dict, dict]:
    """The `(profile, preferences)` field sets the request actually carries.

    Only keys the client sent are returned, so omitting `phone` leaves the stored phone
    alone while sending `phone: null` clears it.
    """
    profile: dict = {}
    if body.profile is not None:
        for key in body.profile.model_fields_set:
            value = getattr(body.profile, key)
            profile[key] = value.model_dump() if hasattr(value, "model_dump") else value
    preferences: dict = {}
    if body.preferences is not None:
        for key in body.preferences.model_fields_set:
            preferences[key] = getattr(body.preferences, key)
    return profile, preferences
