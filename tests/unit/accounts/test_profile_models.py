import pytest
from pydantic import ValidationError

from agentflow.auth.profile import (
    CURRENCIES,
    KNOWN_INTERESTS,
    HomeIn,
    PreferencesIn,
    UpdateMeBody,
    profile_changes,
)


def test_home_iata_must_be_three_letters_and_is_uppercased():
    assert HomeIn(city="Delhi", iata="del").iata == "DEL"
    for bad in ("DE", "DELH", "D3L", "", "12A"):
        with pytest.raises(ValidationError):
            HomeIn(city="Delhi", iata=bad)


def test_home_country_code_is_two_letters_or_absent():
    assert HomeIn(city="Delhi", iata="DEL", country_code="in").country_code == "IN"
    assert HomeIn(city="Delhi", iata="DEL").country_code is None
    with pytest.raises(ValidationError):
        HomeIn(city="Delhi", iata="DEL", country_code="IND")


@pytest.mark.parametrize("currency", CURRENCIES)
def test_supported_currencies(currency):
    assert PreferencesIn(currency=currency).currency == currency


@pytest.mark.parametrize("currency", ["JPY", "inr", "", "RUPEES"])
def test_unsupported_currencies_are_refused(currency):
    with pytest.raises(ValidationError):
        PreferencesIn(currency=currency)


def test_interests_are_checked_against_the_known_list_and_canonicalised():
    prefs = PreferencesIn(interests=["beaches", "FOOD", "Beaches"])
    assert prefs.interests == ["Beaches", "Food"]
    with pytest.raises(ValidationError):
        PreferencesIn(interests=["Skydiving"])


def test_all_known_interests_are_accepted_together():
    assert PreferencesIn(interests=list(KNOWN_INTERESTS)).interests == list(KNOWN_INTERESTS)


@pytest.mark.parametrize("n", [0, 10, -1])
def test_default_travellers_range(n):
    with pytest.raises(ValidationError):
        PreferencesIn(default_travellers=n)


def test_default_budget_must_be_positive_or_null():
    assert PreferencesIn(default_budget=None).default_budget is None
    assert PreferencesIn(default_budget=50000).default_budget == 50000
    for bad in (0, -5):
        with pytest.raises(ValidationError):
            PreferencesIn(default_budget=bad)


def test_phone_is_light_validated_and_blank_clears_it():
    from agentflow.auth.profile import ProfileIn

    assert ProfileIn(phone="+91 98765 43210").phone == "+91 98765 43210"
    assert ProfileIn(phone="").phone is None
    with pytest.raises(ValidationError):
        ProfileIn(phone="call me maybe")


@pytest.mark.parametrize("forbidden", [{"email": "x@y.com"}, {"role": "admin"}, {"user_id": "1"}])
def test_email_role_and_unknown_fields_are_refused(forbidden):
    with pytest.raises(ValidationError):
        UpdateMeBody(**forbidden)


def test_name_must_not_be_blank():
    with pytest.raises(ValidationError):
        UpdateMeBody(name="   ")


def test_profile_changes_carries_only_what_was_sent():
    body = UpdateMeBody(profile={"phone": None}, preferences={"currency": "EUR"})
    profile, preferences = profile_changes(body)
    assert profile == {"phone": None}
    assert preferences == {"currency": "EUR"}


def test_profile_changes_serialises_home_and_allows_clearing_it():
    body = UpdateMeBody(profile={"home": {"city": "Delhi", "iata": "del", "country_code": "in"}})
    profile, _ = profile_changes(body)
    assert profile == {"home": {"city": "Delhi", "iata": "DEL", "country_code": "IN"}}
    cleared, _ = profile_changes(UpdateMeBody(profile={"home": None}))
    assert cleared == {"home": None}


def test_empty_body_changes_nothing():
    assert profile_changes(UpdateMeBody()) == ({}, {})
