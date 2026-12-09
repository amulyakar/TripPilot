"""The flight agent: search both directions and cite every price. No model.

Prices come from Google Flights (via the search provider); whether the route can
actually be booked in the sandbox is a separate question, answered by asking
the booking provider for offers. The two are reported side by side because the
sandbox's fares are not real fares and the plan must not pretend otherwise.

The task is optional. When one direction is found and the other is not, the
partial result is still useful and is returned with a warning. Only when there
is nothing at all does it fail.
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
from agentflow.travel.models import FlightLeg, ProviderResponse
from agentflow.travel.text import amount, google_flights_url, hhmm, safe_md

MAX_LEGS = 5


def as_legs(data: Any) -> list[FlightLeg]:
    """Normalise provider output (FlightLeg objects or dicts) to FlightLegs."""
    legs: list[FlightLeg] = []
    for item in data or []:
        leg = item
        if isinstance(item, dict):
            try:
                leg = FlightLeg(**{k: v for k, v in item.items() if k in FlightLeg.__dataclass_fields__})
            except TypeError:
                continue
        if not isinstance(leg, FlightLeg):
            continue
        try:
            if float(leg.price) <= 0:
                continue
        except (TypeError, ValueError):
            continue
        legs.append(leg)
    return legs[:MAX_LEGS]


def _claim_text(leg: FlightLeg) -> str:
    return (
        f"{safe_md(leg.airline, 40)} {safe_md(leg.flight_number, 12)} ({leg.origin} to "
        f"{leg.destination}) departs {hhmm(leg.departure_time)} and costs "
        f"{amount(leg.currency, leg.price)} per person"
    )


def _register(
    book: SourceBook, legs: list[FlightLeg], response: ProviderResponse, day: str
) -> list[Claim]:
    claims: list[Claim] = []
    for leg in legs:
        url = leg.source_url or response.source_url or google_flights_url(
            leg.origin, leg.destination, day
        )
        number = book.add(url, f"Google Flights: {leg.origin} to {leg.destination} on {day}")
        if number is not None:
            claims.append(Claim(text=_claim_text(leg), source_number=number, verified=True))
    return claims


async def run_flights(ctx: AgentContext) -> AgentResult:
    trip = await get_trip(ctx)
    if trip is None:
        return AgentResult(status="failed", warnings=["The trip details from intake are missing."])

    provider = ctx.travel.flight_search if ctx.travel else None
    problem = provider_problem(provider, "Flight search")
    if problem:
        return AgentResult(status="failed", warnings=[problem])
    if not trip.origin_iata or not trip.destination_iata:
        return AgentResult(
            status="failed",
            warnings=[
                "Flight search needs an airport code for both cities, and intake could "
                f"not determine one for {trip.origin_city if not trip.origin_iata else trip.destination_city}."
            ],
        )

    booking = ctx.travel.flight_booking if ctx.travel else None
    check_booking = provider_problem(booking, "Flight booking") is None

    searches = [
        call_provider(
            provider.search(trip.origin_iata, trip.destination_iata, trip.depart_date, trip.currency),
            "Outbound flight search",
        ),
        call_provider(
            provider.search(trip.destination_iata, trip.origin_iata, trip.return_date, trip.currency),
            "Return flight search",
        ),
    ]
    if check_booking:
        searches.append(
            call_provider(
                booking.find_offers(
                    trip.origin_iata,
                    trip.destination_iata,
                    trip.depart_date,
                    trip.return_date,
                    trip.travellers,
                ),
                "Sandbox availability check",
            )
        )
    results = await asyncio.gather(*searches)
    out_resp, in_resp = results[0], results[1]
    offers_resp = results[2] if check_booking else None

    warnings: list[str] = []
    outbound = as_legs(out_resp.data) if out_resp.ok else []
    inbound = as_legs(in_resp.data) if in_resp.ok else []
    for response, found, label in (
        (out_resp, outbound, "Outbound flight search"),
        (in_resp, inbound, "Return flight search"),
    ):
        warnings.extend(response.warnings if found else [])
        if not found:
            warnings.append(
                failure_reason(response, label)
                if not response.ok
                else f"{label} returned no flights."
            )

    if not outbound and not inbound:
        # Both directions usually fail for the same reason; say it once.
        details = list(
            dict.fromkeys(w for response in (out_resp, in_resp) for w in response.warnings if w)
        ) or ["no flights were returned for either direction"]
        return AgentResult(
            status="failed", warnings=[f"Flight search failed: {'; '.join(details)}"]
        )

    bookable: bool | None = None
    if offers_resp is not None:
        if offers_resp.ok:
            bookable = bool(offers_resp.data)
            if not bookable:
                warnings.append(
                    "The booking provider has no sandbox offers for this route, "
                    "so it cannot be booked there."
                )
        else:
            warnings.append(failure_reason(offers_resp, "The sandbox availability check"))

    book = SourceBook(ctx.task.task_id)
    claims = _register(book, outbound, out_resp, trip.depart_date)
    claims += _register(book, inbound, in_resp, trip.return_date)

    return AgentResult(
        status="success",
        summary=(
            f"Found {len(outbound)} outbound and {len(inbound)} return flights for "
            f"{trip.origin_iata} to {trip.destination_iata}."
        ),
        claims=claims,
        sources=book.sources,
        warnings=warnings,
        data={
            "kind": "flights",
            "outbound": [leg.to_dict() for leg in outbound],
            "inbound": [leg.to_dict() for leg in inbound],
            "bookable": bookable,
        },
    )
