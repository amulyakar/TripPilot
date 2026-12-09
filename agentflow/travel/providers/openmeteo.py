"""Open-Meteo: place lookup and daily weather. No API key.

* Geocoding  https://geocoding-api.open-meteo.com/v1/search
* Forecast   https://api.open-meteo.com/v1/forecast        (today .. today + 15 days)
* Archive    https://archive-api.open-meteo.com/v1/archive (what the weather was)

Weather beyond the forecast horizon is answered with the same calendar dates one
year earlier and flagged `is_forecast=False`, so the itinerary can say "typical
weather" instead of pretending to know.

Open-Meteo is free for non-commercial use and asks for attribution
("Weather data by Open-Meteo.com", CC BY 4.0) — see docs/PROVIDERS.md.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx

from agentflow.logging import get_logger
from agentflow.travel.models import ProviderResponse, WeatherDay
from agentflow.travel.providers._http import (
    DEFAULT_BACKOFF_S,
    DEFAULT_TIMEOUT_S,
    HttpResult,
    OwnedClient,
    error_message,
    send,
)

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

#: Open-Meteo serves 16 forecast days: today plus 15.
FORECAST_HORIZON_DAYS = 15

log = get_logger("agentflow.travel.openmeteo")

# --- geocoding quirks ---------------------------------------------------------
#
# Observed against the live API: "Goa" returns villages named Goa in Rajasthan
# and the Philippines (the state is not a populated place), "Panaji" returns a
# village in Gujarat, "Bangalore" returns a suburb in Pakistan and "Manali"
# ranks a Tamil Nadu suburb above the hill station. The people planning trips
# with this tool mean the famous place, so a short alias table maps what they
# type to what the geocoder indexes: (search name, required admin1 or None).
_ALIASES: dict[str, tuple[str, str | None]] = {
    "goa": ("Panjim", "Goa"),
    "panaji": ("Panjim", "Goa"),
    "bangalore": ("Bengaluru", None),
    "bombay": ("Mumbai", None),
    "calcutta": ("Kolkata", None),
    "madras": ("Chennai", None),
    "gurgaon": ("Gurugram", None),
    "pondicherry": ("Puducherry", None),
    "manali": ("Manali", "Himachal Pradesh"),
    "shimla": ("Shimla", "Himachal Pradesh"),
    "ooty": ("Ooty", "Tamil Nadu"),
    "kochi": ("Kochi", "Kerala"),
    "cochin": ("Kochi", "Kerala"),
}


def _clean_query(query: str) -> str:
    """'Goa, India' -> 'Goa'. The search endpoint matches the name only, and a
    trailing country or state makes it return nothing at all."""
    return query.split(",")[0].strip()


def pick_location(
    results: list[dict[str, Any]], admin1: str | None = None
) -> dict[str, Any] | None:
    """Choose the most plausible match: required admin1 first, then population.

    Open-Meteo already orders by relevance, but villages without a population
    figure can outrank towns, so prefer the most populous entry and keep the
    API's order as the tiebreak.
    """
    pool = [r for r in results if isinstance(r, dict) and "latitude" in r and "longitude" in r]
    if admin1:
        narrowed = [r for r in pool if str(r.get("admin1", "")).lower() == admin1.lower()]
        pool = narrowed or pool
    if not pool:
        return None
    return max(pool, key=lambda r: r.get("population") or 0)


class OpenMeteoGeo:
    name = "open-meteo-geocoding"

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT_S,
        backoff: float = DEFAULT_BACKOFF_S,
    ) -> None:
        self._http = OwnedClient(client)
        self._timeout = timeout
        self._backoff = backoff

    def available(self) -> bool:
        return True

    async def aclose(self) -> None:
        await self._http.aclose()

    async def geocode(
        self, query: str, country_code: str | None = None
    ) -> ProviderResponse:
        term = _clean_query(query or "")
        if not term:
            return ProviderResponse(ok=False, warnings=["Geocoding needs a place name."])

        search_name, admin1 = _ALIASES.get(term.lower(), (term, None))
        params: dict[str, Any] = {
            "name": search_name,
            "count": 10,
            "language": "en",
            "format": "json",
        }
        if country_code:
            params["countryCode"] = country_code.upper()

        result = await send(
            self._http.get(),
            "GET",
            GEOCODING_URL,
            provider=self.name,
            params=params,
            timeout=self._timeout,
            backoff=self._backoff,
        )
        url = f"{GEOCODING_URL}?{urlencode(params)}"
        if not result.ok:
            return ProviderResponse(
                ok=False,
                warnings=[f"Place lookup failed: {error_message(result)}"],
                source_url=url,
            )

        data = result.data if isinstance(result.data, dict) else {}
        best = pick_location(data.get("results") or [], admin1)
        if best is None:
            where = f" in {country_code.upper()}" if country_code else ""
            return ProviderResponse(
                ok=False,
                warnings=[f"No place found for '{term}'{where}."],
                source_url=url,
                raw=data,
            )

        return ProviderResponse(
            ok=True,
            data={
                "name": best.get("name") or term,
                "lat": float(best["latitude"]),
                "lon": float(best["longitude"]),
                "country_code": str(best.get("country_code") or "").upper(),
                "timezone": best.get("timezone") or "",
                "admin1": best.get("admin1") or "",
            },
            source_url=url,
            raw=data,
        )


# --- weather -------------------------------------------------------------------


def _parse_day(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _same_day_last_year(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year - 1, day=28)


def _rows(payload: Any) -> list[tuple[str, Any, Any, Any]]:
    """(date, tmax, tmin, rain_probability_or_None) from a daily payload."""
    daily = payload.get("daily") if isinstance(payload, dict) else None
    if not isinstance(daily, dict):
        return []
    times = daily.get("time") or []
    tmax = daily.get("temperature_2m_max") or []
    tmin = daily.get("temperature_2m_min") or []
    prob = daily.get("precipitation_probability_max") or []
    out = []
    for i, day in enumerate(times):
        out.append(
            (
                day,
                tmax[i] if i < len(tmax) else None,
                tmin[i] if i < len(tmin) else None,
                prob[i] if i < len(prob) else None,
            )
        )
    return out


class OpenMeteoWeather:
    name = "open-meteo-weather"

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        today: Callable[[], date] = date.today,
        timeout: float = DEFAULT_TIMEOUT_S,
        backoff: float = DEFAULT_BACKOFF_S,
    ) -> None:
        self._http = OwnedClient(client)
        self._today = today
        self._timeout = timeout
        self._backoff = backoff

    def available(self) -> bool:
        return True

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _fetch(self, url: str, params: dict[str, Any]) -> HttpResult:
        return await send(
            self._http.get(),
            "GET",
            url,
            provider=self.name,
            params=params,
            timeout=self._timeout,
            backoff=self._backoff,
        )

    async def daily(
        self, lat: float, lon: float, start_date: str, end_date: str
    ) -> ProviderResponse:
        start, end = _parse_day(start_date), _parse_day(end_date)
        if start is None or end is None or end < start:
            return ProviderResponse(
                ok=False,
                warnings=[f"Weather needs a valid date range, got {start_date} to {end_date}."],
            )

        horizon = self._today() + timedelta(days=FORECAST_HORIZON_DAYS)
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        forecast_days = [d for d in days if d <= horizon]
        typical_days = [d for d in days if d > horizon]

        forecast_task = self._forecast(lat, lon, forecast_days) if forecast_days else None
        typical_task = self._typical(lat, lon, typical_days) if typical_days else None
        parts = await asyncio.gather(*(t for t in (forecast_task, typical_task) if t))

        weather: list[WeatherDay] = []
        warnings: list[str] = []
        source_url: str | None = None
        raw: list[Any] = []
        any_ok = False
        for part_days, part_warnings, part_url, part_raw in parts:
            weather.extend(part_days)
            warnings.extend(part_warnings)
            source_url = source_url or part_url
            raw.append(part_raw)
            any_ok = any_ok or bool(part_days)

        weather.sort(key=lambda w: w.date)
        if not any_ok:
            return ProviderResponse(
                ok=False,
                warnings=warnings or ["The weather service returned no data."],
                source_url=source_url,
                raw=raw,
            )
        return ProviderResponse(
            ok=True,
            data=weather,
            warnings=warnings,
            source_url=source_url,
            raw=raw,
        )

    async def _forecast(
        self, lat: float, lon: float, days: list[date]
    ) -> tuple[list[WeatherDay], list[str], str | None, Any]:
        params = {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "auto",
            "start_date": days[0].isoformat(),
            "end_date": days[-1].isoformat(),
        }
        url = f"{FORECAST_URL}?{urlencode(params)}"
        result = await self._fetch(FORECAST_URL, params)
        if not result.ok:
            return [], [f"Weather forecast failed: {error_message(result)}"], url, None
        out = []
        for day, tmax, tmin, prob in _rows(result.data):
            if tmax is None or tmin is None:
                continue
            out.append(
                WeatherDay(
                    date=day,
                    temp_max_c=round(float(tmax), 1),
                    temp_min_c=round(float(tmin), 1),
                    precipitation_probability=int(prob) if prob is not None else None,
                    is_forecast=True,
                )
            )
        warnings = [] if out else ["The forecast response had no usable days."]
        return out, warnings, url, result.data

    async def _typical(
        self, lat: float, lon: float, days: list[date]
    ) -> tuple[list[WeatherDay], list[str], str | None, Any]:
        """Same calendar dates, one year earlier, labelled as not a forecast."""
        shifted = {_same_day_last_year(d): d for d in days}
        first, last = min(shifted), max(shifted)
        params = {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lon:.4f}",
            "daily": "temperature_2m_max,temperature_2m_min",
            "timezone": "auto",
            "start_date": first.isoformat(),
            "end_date": last.isoformat(),
        }
        url = f"{ARCHIVE_URL}?{urlencode(params)}"
        result = await self._fetch(ARCHIVE_URL, params)
        if not result.ok:
            return [], [f"Typical-weather lookup failed: {error_message(result)}"], url, None
        out = []
        for day, tmax, tmin, _prob in _rows(result.data):
            original = shifted.get(_parse_day(day) or date.min)
            if original is None or tmax is None or tmin is None:
                continue
            out.append(
                WeatherDay(
                    # The trip's date, not last year's: the caller lays these
                    # over the itinerary. The archive reports rainfall in mm,
                    # not a probability, so no probability is claimed.
                    date=original.isoformat(),
                    temp_max_c=round(float(tmax), 1),
                    temp_min_c=round(float(tmin), 1),
                    precipitation_probability=None,
                    is_forecast=False,
                )
            )
        warnings = (
            ["No live forecast exists that far ahead; showing typical weather from the same dates last year."]
            if out
            else ["The weather archive had no usable days."]
        )
        return out, warnings, url, result.data
