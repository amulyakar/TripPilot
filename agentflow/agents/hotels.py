"""The hotel agent: bookable room rates for the whole stay, each one cited. No model.

Prices are the provider's total for the full stay, so the budget arithmetic
later never has to multiply by nights and cannot get that wrong. Each hotel is
cited to its map page. The hotels task is optional: with no hotel the plan says
so rather than inventing one.
"""

from __future__ import annotations

from typing import Any

from agentflow.agents.base import AgentContext, AgentResult, Claim
from agentflow.travel.evidence import (
    SourceBook,
    call_provider,
    failure_reason,
    get_trip,
    provider_problem,
)
from agentflow.travel.models import HotelOption, ProviderResponse
from agentflow.travel.text import amount, maps_search_url, safe_md

MAX_HOTELS = 8


def as_hotels(data: Any) -> list[HotelOption]:
    hotels: list[HotelOption] = []
    for item in data or []:
        hotel = item
        if isinstance(item, dict):
            try:
                hotel = HotelOption(
                    **{k: v for k, v in item.items() if k in HotelOption.__dataclass_fields__}
                )
            except TypeError:
                continue
        if not isinstance(hotel, HotelOption):
            continue
        try:
            if float(hotel.total_price) <= 0:
                continue
        except (TypeError, ValueError):
            continue
        hotels.append(hotel)
    return hotels[:MAX_HOTELS]


def hotel_url(hotel: HotelOption) -> str:
    return hotel.map_url or maps_search_url(hotel.name, hotel.city)


def hotel_claim_text(hotel: HotelOption, nights: int) -> str:
    details: list[str] = []
    if hotel.rating is not None:
        details.append(f"guest rating {hotel.rating:g}/10")
    if hotel.stars:
        details.append(f"{hotel.stars:g} stars")
    if hotel.board:
        details.append(safe_md(hotel.board, 40).lower())
    suffix = f" ({', '.join(details)})" if details else ""
    return (
        f"{safe_md(hotel.name, 80)} costs {amount(hotel.currency, hotel.total_price)} "
        f"for {nights} night{'s' if nights != 1 else ''}{suffix}"
    )


def _register(book: SourceBook, hotels: list[HotelOption], nights: int) -> list[Claim]:
    claims: list[Claim] = []
    for hotel in hotels:
        number = book.add(hotel_url(hotel), f"Map: {safe_md(hotel.name, 80)}")
        if number is not None:
            claims.append(
                Claim(text=hotel_claim_text(hotel, nights), source_number=number, verified=True)
            )
    return claims


async def run_hotels(ctx: AgentContext) -> AgentResult:
    trip = await get_trip(ctx)
    if trip is None:
        return AgentResult(status="failed", warnings=["The trip details from intake are missing."])

    provider = ctx.travel.hotels if ctx.travel else None
    problem = provider_problem(provider, "Hotel search")
    if problem:
        return AgentResult(status="failed", warnings=[problem])
    if not trip.destination_country_code:
        return AgentResult(
            status="failed",
            warnings=[
                f"Hotel search needs the country of {trip.destination_city}, which intake "
                "could not determine."
            ],
        )

    response: ProviderResponse = await call_provider(
        provider.search(
            trip.destination_city,
            trip.destination_country_code,
            trip.depart_date,
            trip.return_date,
            trip.travellers,
            trip.currency,
            MAX_HOTELS,
        ),
        "Hotel search",
    )
    if not response.ok:
        return AgentResult(status="failed", warnings=[failure_reason(response, "Hotel search")])

    hotels = as_hotels(response.data)
    if not hotels:
        return AgentResult(
            status="failed",
            warnings=response.warnings
            + [f"Hotel search found no bookable hotels in {trip.destination_city}."],
        )

    book = SourceBook(ctx.task.task_id)
    claims = _register(book, hotels, trip.nights)
    return AgentResult(
        status="success",
        summary=(
            f"Found {len(hotels)} hotel option{'s' if len(hotels) != 1 else ''} in "
            f"{trip.destination_city} for {trip.nights} nights."
        ),
        claims=claims,
        sources=book.sources,
        warnings=list(response.warnings),
        data={"kind": "hotels", "options": [h.to_dict() for h in hotels]},
    )
