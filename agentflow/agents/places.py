"""The places agent: restaurants, sights and weather near the destination. No model.

Weather is fetched here too, because the day-by-day plan wants to know which
days are wet and the same coordinates serve both calls. Either half can fail on
its own; the task only fails when both do. Every place is cited to its map page
and the weather to the forecast URL, so nothing in the final plan is uncited.
"""

from __future__ import annotations

import asyncio
from typing import Any

from agentflow.agents.base import AgentContext, AgentResult, Claim
from agentflow.travel.evidence import (
    SourceBook,
    call_provider,
    failure_reason,
    get_trip,
    provider_problem,
)
from agentflow.travel.models import Place, WeatherDay
from agentflow.travel.text import maps_search_url, osm_url, safe_md

MAX_FOOD = 8
MAX_SIGHTS = 12

#: Cited when the weather provider returned data but no page to link to.
OPEN_METEO_URL = "https://open-meteo.com/"


def as_places(data: Any) -> list[Place]:
    places: list[Place] = []
    for item in data or []:
        place = item
        if isinstance(item, dict):
            try:
                place = Place(**{k: v for k, v in item.items() if k in Place.__dataclass_fields__})
            except TypeError:
                continue
        if isinstance(place, Place) and safe_md(place.name):
            places.append(place)
    return places


def as_weather(data: Any) -> list[WeatherDay]:
    days: list[WeatherDay] = []
    for item in data or []:
        day = item
        if isinstance(item, dict):
            try:
                day = WeatherDay(
                    **{k: v for k, v in item.items() if k in WeatherDay.__dataclass_fields__}
                )
            except TypeError:
                continue
        if isinstance(day, WeatherDay):
            days.append(day)
    return days


def place_url(place: Place, city: str = "") -> str:
    return place.map_url or osm_url(place.lat, place.lon) or maps_search_url(place.name, city)


def place_claim_text(place: Place) -> str:
    what = " ".join(p for p in (safe_md(place.cuisine, 30), safe_md(place.category, 30)) if p) or place.kind
    where = f" at {safe_md(place.address, 100)}" if place.address else ""
    article = "an" if what[:1].lower() in "aeiou" else "a"
    return f"{safe_md(place.name, 80)} is {article} {what}{where}"


def weather_claim_text(days: list[WeatherDay]) -> str:
    low = min(d.temp_min_c for d in days)
    high = max(d.temp_max_c for d in days)
    basis = (
        "forecast"
        if all(d.is_forecast for d in days)
        else "typical conditions from last year, as no live forecast reaches that far ahead"
    )
    return (
        f"Weather from {days[0].date} to {days[-1].date}: between {low:g} and {high:g} "
        f"degrees C ({basis})"
    )


async def run_places(ctx: AgentContext) -> AgentResult:
    trip = await get_trip(ctx)
    if trip is None:
        return AgentResult(status="failed", warnings=["The trip details from intake are missing."])
    if trip.destination_lat is None or trip.destination_lon is None:
        return AgentResult(
            status="failed",
            warnings=[
                f"Places and weather need the location of {trip.destination_city}, which "
                "intake could not determine."
            ],
        )

    places_provider = ctx.travel.places if ctx.travel else None
    weather_provider = ctx.travel.weather if ctx.travel else None
    places_problem = provider_problem(places_provider, "Place search")
    weather_problem = provider_problem(weather_provider, "Weather")

    calls = []
    if places_problem is None:
        calls.append(
            call_provider(
                places_provider.nearby(
                    trip.destination_lat,
                    trip.destination_lon,
                    list(trip.interests),
                    MAX_FOOD,
                    MAX_SIGHTS,
                ),
                "Place search",
            )
        )
    if weather_problem is None:
        calls.append(
            call_provider(
                weather_provider.daily(
                    trip.destination_lat, trip.destination_lon, trip.depart_date, trip.return_date
                ),
                "Weather",
            )
        )
    responses = list(await asyncio.gather(*calls)) if calls else []
    places_resp = responses.pop(0) if places_problem is None else None
    weather_resp = responses.pop(0) if weather_problem is None else None

    warnings: list[str] = []
    food: list[Place] = []
    sights: list[Place] = []
    if places_problem:
        warnings.append(places_problem)
    elif places_resp is not None and places_resp.ok:
        found = as_places(places_resp.data)
        food = [p for p in found if p.kind == "food"][:MAX_FOOD]
        sights = [p for p in found if p.kind != "food"][:MAX_SIGHTS]
        warnings.extend(places_resp.warnings)
        if not found:
            warnings.append(f"Place search found nothing near {trip.destination_city}.")
    elif places_resp is not None:
        warnings.append(failure_reason(places_resp, "Place search"))

    weather: list[WeatherDay] = []
    if weather_problem:
        warnings.append(weather_problem)
    elif weather_resp is not None and weather_resp.ok:
        weather = as_weather(weather_resp.data)
        warnings.extend(weather_resp.warnings)
        if not weather:
            warnings.append("The weather provider returned no days.")
    elif weather_resp is not None:
        warnings.append(failure_reason(weather_resp, "Weather"))

    if not food and not sights and not weather:
        return AgentResult(status="failed", warnings=warnings)

    book = SourceBook(ctx.task.task_id)
    claims: list[Claim] = []
    for place in sights + food:
        number = book.add(place_url(place, trip.destination_city), f"Map: {safe_md(place.name, 80)}")
        if number is not None:
            claims.append(Claim(text=place_claim_text(place), source_number=number, verified=True))
    if weather:
        number = book.add(
            (weather_resp.source_url if weather_resp else None) or OPEN_METEO_URL,
            f"Open-Meteo weather: {safe_md(trip.destination_city, 60)}",
        )
        if number is not None:
            claims.append(
                Claim(text=weather_claim_text(weather), source_number=number, verified=True)
            )

    return AgentResult(
        status="success",
        summary=(
            f"Found {len(sights)} sights, {len(food)} restaurants and "
            f"{len(weather)} days of weather for {trip.destination_city}."
        ),
        claims=claims,
        sources=book.sources,
        warnings=warnings,
        data={
            "kind": "places",
            "food": [p.to_dict() for p in food],
            "sights": [p.to_dict() for p in sights],
            "weather": [w.to_dict() for w in weather],
        },
    )
