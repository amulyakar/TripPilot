"""Open-Meteo geocoding and weather, on recorded real responses and a mock transport."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from agentflow.travel.providers.openmeteo import (
    OpenMeteoGeo,
    OpenMeteoWeather,
    _same_day_last_year,
    pick_location,
)

FIXTURES = Path(__file__).parent.parent.parent / "fixtures" / "travel" / "providers"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def client_for(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


TODAY = date(2026, 11, 15)


def make_weather(handler) -> OpenMeteoWeather:
    return OpenMeteoWeather(client_for(handler), today=lambda: TODAY, backoff=0)


# --- geocoding -------------------------------------------------------------------


def test_pick_location_prefers_the_populous_town_over_a_village():
    results = [
        {"name": "Village", "latitude": 1, "longitude": 1},
        {"name": "Town", "latitude": 2, "longitude": 2, "population": 5000},
        {"name": "City", "latitude": 3, "longitude": 3, "population": 900000},
    ]
    assert pick_location(results)["name"] == "City"


def test_pick_location_honours_a_required_admin_area_even_against_population():
    results = [
        {"name": "Manali", "latitude": 1, "longitude": 1, "population": 35248, "admin1": "Tamil Nadu"},
        {"name": "Manali", "latitude": 2, "longitude": 2, "population": 8096, "admin1": "Himachal Pradesh"},
    ]
    assert pick_location(results, "Himachal Pradesh")["latitude"] == 2
    # With no matching admin area it falls back rather than returning nothing.
    assert pick_location(results, "Kerala")["latitude"] == 1


def test_pick_location_handles_empty_and_malformed_results():
    assert pick_location([]) is None
    assert pick_location([{"name": "no coordinates"}]) is None


async def test_geocode_returns_the_contract_shape_from_a_real_response():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(dict(request.url.params))
        return httpx.Response(200, json=load("openmeteo_geocode_panjim.json"))

    geo = OpenMeteoGeo(client_for(handler))
    resp = await geo.geocode("Goa")

    assert resp.ok
    assert set(resp.data) >= {"name", "lat", "lon", "country_code", "timezone"}
    assert resp.data["name"] == "Panjim"
    assert resp.data["country_code"] == "IN"
    assert resp.data["timezone"] == "Asia/Kolkata"
    assert 15 < resp.data["lat"] < 16 and 73 < resp.data["lon"] < 74
    assert resp.source_url.startswith("https://geocoding-api.open-meteo.com/v1/search?")
    # "Goa" is aliased: the geocoder only knows villages by that name.
    assert seen["name"] == "Panjim"


async def test_geocode_strips_a_trailing_country_and_passes_the_country_filter():
    seen = {}

    def handler(request):
        seen.update(dict(request.url.params))
        return httpx.Response(200, json=load("openmeteo_geocode_panjim.json"))

    geo = OpenMeteoGeo(client_for(handler))
    resp = await geo.geocode("Panjim, India", country_code="in")

    assert resp.ok
    assert seen["name"] == "Panjim"
    assert seen["countryCode"] == "IN"


async def test_geocode_aliases_bangalore_to_bengaluru():
    seen = {}

    def handler(request):
        seen.update(dict(request.url.params))
        return httpx.Response(
            200,
            json={
                "results": [
                    {"name": "Bengaluru", "latitude": 12.97, "longitude": 77.59, "country_code": "IN",
                     "timezone": "Asia/Kolkata", "population": 8495492}
                ]
            },
        )

    resp = await OpenMeteoGeo(client_for(handler)).geocode("Bangalore")
    assert resp.ok and seen["name"] == "Bengaluru"


async def test_geocode_no_match_is_a_warning_not_an_exception():
    def handler(request):
        return httpx.Response(200, json={"generationtime_ms": 0.1})  # no "results" key at all

    resp = await OpenMeteoGeo(client_for(handler)).geocode("zzzqqq")
    assert not resp.ok and resp.data is None
    assert "zzzqqq" in resp.warnings[0]


async def test_geocode_empty_query_makes_no_request():
    def handler(request):  # pragma: no cover - must not be called
        raise AssertionError("no request expected")

    resp = await OpenMeteoGeo(client_for(handler)).geocode("   ")
    assert not resp.ok


async def test_geocode_survives_a_server_error_and_a_timeout():
    def boom(request):
        return httpx.Response(500, json={"reason": "overloaded"})

    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    resp = await OpenMeteoGeo(client_for(boom), backoff=0).geocode("Mumbai")
    assert not resp.ok and "HTTP 500" in resp.warnings[0]

    resp = await OpenMeteoGeo(client_for(slow), backoff=0).geocode("Mumbai")
    assert not resp.ok and "timed out" in resp.warnings[0]


def test_open_meteo_needs_no_key():
    assert OpenMeteoGeo().available() and OpenMeteoWeather().available()


# --- weather -----------------------------------------------------------------------


async def test_a_near_range_uses_the_forecast_api():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=load("openmeteo_forecast_goa.json"))

    resp = await make_weather(handler).daily(15.4957, 73.8262, "2026-11-20", "2026-11-23")

    assert resp.ok and len(resp.data) == 4
    assert [str(r.url).split("?")[0] for r in requests] == ["https://api.open-meteo.com/v1/forecast"]
    params = dict(requests[0].url.params)
    assert params["start_date"] == "2026-11-20" and params["end_date"] == "2026-11-23"
    assert params["timezone"] == "auto"
    first = resp.data[0]
    assert (first.date, first.temp_max_c, first.temp_min_c) == ("2026-11-20", 34.8, 23.3)
    assert first.precipitation_probability == 18 and first.is_forecast is True
    assert resp.warnings == []
    assert resp.source_url.startswith("https://api.open-meteo.com/v1/forecast?")


async def test_a_far_range_uses_last_years_archive_and_is_not_a_forecast():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=load("openmeteo_archive_goa.json"))

    resp = await make_weather(handler).daily(15.4957, 73.8262, "2026-12-20", "2026-12-23")

    assert resp.ok
    assert [str(r.url).split("?")[0] for r in requests] == [
        "https://archive-api.open-meteo.com/v1/archive"
    ]
    params = dict(requests[0].url.params)
    assert params["start_date"] == "2025-12-20" and params["end_date"] == "2025-12-23"
    # Dated as the trip's days, labelled as typical weather, no invented rain chance.
    assert [d.date for d in resp.data] == ["2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23"]
    assert all(d.is_forecast is False for d in resp.data)
    assert all(d.precipitation_probability is None for d in resp.data)
    assert resp.data[0].temp_max_c == 31.9
    assert any("typical weather" in w for w in resp.warnings)


async def test_a_range_straddling_the_horizon_is_split_per_day():
    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        start, end = date.fromisoformat(params["start_date"]), date.fromisoformat(params["end_date"])
        days = [(start.toordinal() + i) for i in range((end - start).days + 1)]
        times = [date.fromordinal(d).isoformat() for d in days]
        daily = {
            "time": times,
            "temperature_2m_max": [30.0] * len(times),
            "temperature_2m_min": [20.0] * len(times),
        }
        if "forecast" in str(request.url):
            daily["precipitation_probability_max"] = [10] * len(times)
        return httpx.Response(200, json={"daily": daily})

    # Horizon is today + 15 = 2026-11-30.
    resp = await make_weather(handler).daily(15.0, 73.0, "2026-11-28", "2026-12-02")

    assert resp.ok
    assert [(d.date, d.is_forecast) for d in resp.data] == [
        ("2026-11-28", True),
        ("2026-11-29", True),
        ("2026-11-30", True),
        ("2026-12-01", False),
        ("2026-12-02", False),
    ]


def test_29_february_maps_to_28_february_last_year():
    assert _same_day_last_year(date(2028, 2, 29)) == date(2027, 2, 28)
    assert _same_day_last_year(date(2026, 12, 20)) == date(2025, 12, 20)


async def test_null_values_in_the_payload_skip_that_day():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "daily": {
                    "time": ["2026-11-20", "2026-11-21"],
                    "temperature_2m_max": [30.0, None],
                    "temperature_2m_min": [20.0, None],
                    "precipitation_probability_max": [5, None],
                }
            },
        )

    resp = await make_weather(handler).daily(1.0, 1.0, "2026-11-20", "2026-11-21")
    assert resp.ok and [d.date for d in resp.data] == ["2026-11-20"]


@pytest.mark.parametrize(
    "start,end", [("not-a-date", "2026-11-20"), ("2026-11-20", "2026-11-19"), ("", "")]
)
async def test_bad_dates_are_rejected_without_a_request(start, end):
    def handler(request):  # pragma: no cover - must not be called
        raise AssertionError("no request expected")

    resp = await make_weather(handler).daily(1.0, 1.0, start, end)
    assert not resp.ok and "date range" in resp.warnings[0]


async def test_weather_failures_come_back_as_warnings():
    def boom(request):
        return httpx.Response(400, json={"error": True, "reason": "Latitude must be in range of -90 to 90"})

    resp = await make_weather(boom).daily(999.0, 1.0, "2026-11-20", "2026-11-21")
    assert not resp.ok and resp.data is None
    assert "Latitude must be in range" in "".join(resp.warnings)

    def slow(request):
        raise httpx.ConnectTimeout("slow", request=request)

    resp = await make_weather(slow).daily(1.0, 1.0, "2026-11-20", "2026-11-21")
    assert not resp.ok and "timed out" in resp.warnings[0]
