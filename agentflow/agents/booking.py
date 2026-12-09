"""The booking agent: book the chosen flight and hotel in the sandboxes, once.

This is the one agent that spends money, so every rule here is a refusal first.
Nothing is booked unless all of these hold:

* the keys are sandbox keys, checked here and again right before each provider
  call (the provider checks too; a guard in one place is a guard one refactor
  can remove);
* the plan is within budget, the workflow was not cancelled, and there is
  something to book;
* the leg has not been booked already: each leg is *claimed* in the `bookings`
  collection under a unique `(trip_id, kind)` index, so a retry or a
  re-delivered task cannot book twice;
* a person approved it, when `AUTO_BOOK` is off.

What it reports is what happened. Each leg is `booked`, `skipped` or `failed`,
and partial success (flight booked, hotel failed) is reported as exactly that.
A booking is only ever stated after its `bookings` record is `confirmed`; each
offer tried, and how it went, is kept in the record's `attempts`.

The task always returns `status="success"`. The executor replaces a failed
task's result with a bare failure, which would throw away the order reference
of a flight that *was* booked; the outcome lives in `data.status` instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agentflow.agents.base import AgentContext, AgentResult, Claim
from agentflow.config import get_settings
from agentflow.db.repositories import bookings as booking_repo
from agentflow.db.repositories.audit import record_audit
from agentflow.db.repositories.users import get_by_id
from agentflow.logging import get_logger
from agentflow.travel.evidence import (
    SourceBook,
    call_provider,
    data_of_kind,
    failure_reason,
    provider_problem,
    trip_from_dict,
)
from agentflow.travel.guards import is_sandbox_duffel_token, is_sandbox_liteapi_key
from agentflow.travel.models import HotelOption, Traveller
from agentflow.travel.text import amount, clean, parse_stamp, safe_md, split_name

log = get_logger("agentflow.booking")

_ORDINALS = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]


# --- guards -----------------------------------------------------------------------


def sandbox_problem(settings: Any, *, flight: bool, hotel: bool) -> str | None:
    """Why booking must be refused under TRAVEL_SANDBOX_ONLY, or None.

    Only the providers a booking would actually use are checked: a blank key for
    a provider that is not involved cannot move money. When both are involved,
    both must be sandbox keys, and one live key refuses the whole booking.
    """
    if not settings.travel_sandbox_only:
        return None
    problems: list[str] = []
    if flight and not is_sandbox_duffel_token(settings.duffel_api_token):
        problems.append("the Duffel key is not a sandbox (duffel_test_) key")
    if hotel and not is_sandbox_liteapi_key(settings.liteapi_api_key):
        problems.append("the LiteAPI key is not a sandbox key")
    if not problems:
        return None
    return (
        "Booking was refused: TRAVEL_SANDBOX_ONLY is on and "
        + " and ".join(problems)
        + ". Nothing was sent to the booking providers."
    )


def live_keys_in_play(settings: Any, *, flight: bool, hotel: bool) -> bool:
    return (flight and not is_sandbox_duffel_token(settings.duffel_api_token)) or (
        hotel and not is_sandbox_liteapi_key(settings.liteapi_api_key)
    )


# --- result shapes -----------------------------------------------------------------


def _leg(status: str, message: str, **extra: Any) -> dict:
    return {"status": status, **extra, "message": message}


def _payload(
    status: str,
    flight: dict,
    hotel: dict,
    *,
    sandbox: bool,
    notes: list[str],
) -> dict:
    return {
        "kind": "booking",
        "sandbox": sandbox,
        "status": status,
        "flight": flight,
        "hotel": hotel,
        "notes": notes,
    }


def _refusal(reason: str, *, summary_reason: str | None = None) -> AgentResult:
    """Nothing was booked, and the reason is the whole result."""
    leg = _leg("skipped", reason)
    return AgentResult(
        status="success",
        summary=f"No trip bookings were made: {summary_reason or 'see the warnings for the reason.'}",
        warnings=[reason],
        data=_payload("skipped", dict(leg), dict(leg), sandbox=True, notes=[]),
    )


PENDING_MESSAGE = "Not booked yet. Review the plan, then book it when you are happy."


def pending_result() -> AgentResult:
    """Review-before-booking: the booking step books nothing and says so, cleanly.

    No warnings, no claims: nothing happened, so there is nothing to caveat.
    """
    leg = _leg("pending", "Not booked yet.")
    return AgentResult(
        status="success",
        summary=PENDING_MESSAGE,
        data=_payload("pending", dict(leg), dict(leg), sandbox=True, notes=[]),
    )


@dataclass(frozen=True)
class Refusal:
    """Why a booking must not go ahead, before any provider is called."""

    reason: str
    summary_reason: str | None = None
    #: True for the refusals the safety rules make (written to the audit log).
    audit: bool = False


def plan_legs(itinerary: dict) -> tuple[dict | None, dict | None, HotelOption | None]:
    """`(outbound, inbound, hotel)` of the plan, each None when the plan has none."""
    flight_plan = itinerary.get("flight") or {}
    hotel = _hotel_from(itinerary["hotel"]) if itinerary.get("hotel") else None
    return flight_plan.get("outbound"), flight_plan.get("inbound"), hotel


def plan_refusal(
    itinerary: dict, trip: Any, settings: Any, *, cancelled: bool = False
) -> Refusal | None:
    """The first rule that forbids booking this plan, cheapest check first, or None.

    One function for the booking step and for `POST /api/workflows/{id}/book`, so the
    safety rules cannot differ between the two.
    """
    outbound, inbound, hotel = plan_legs(itinerary)
    want_flight = bool(outbound and inbound)
    want_hotel = hotel is not None
    budget = itinerary.get("budget") or {}

    if cancelled:
        return Refusal("The trip was cancelled before anything was booked.")
    if not want_flight and not want_hotel:
        reason = "There is no flight or hotel in the plan, so there is nothing to book."
        if outbound or inbound:
            reason += " Only one flight direction was found, and a round trip needs both."
        return Refusal(reason)
    if budget.get("within_budget") is False:
        over = abs(float(budget.get("remaining") or 0))
        return Refusal(
            f"Nothing was booked: the plan is over budget by {amount(trip.currency, over)}.",
            "the plan is over budget.",
        )
    if budget.get("within_budget") is not True:
        return Refusal(
            "Nothing was booked: the plan carries no budget check to confirm it fits.",
            "the plan's budget could not be confirmed.",
        )

    refusal = sandbox_problem(settings, flight=want_flight, hotel=want_hotel)
    if refusal:
        return Refusal(refusal, "sandbox-only mode refused it.", audit=True)
    if live_keys_in_play(settings, flight=want_flight, hotel=want_hotel):
        return Refusal(
            "Booking was refused: this app uses placeholder traveller details (date of "
            "birth and phone number), which are allowed only with sandbox keys.",
            "placeholder traveller details need sandbox keys.",
            audit=True,
        )
    return None


# --- travellers --------------------------------------------------------------------


async def build_travellers(
    ctx: AgentContext, count: int
) -> tuple[list[Traveller], list[str]]:
    """The account holder, plus placeholders for everyone else.

    Providers need a date of birth and a phone number that this app does not
    collect. In the sandbox that is acceptable and is said out loud: every
    invented value is flagged `is_placeholder` and reported as a warning.
    """
    warnings: list[str] = []
    user = await get_by_id(ctx.db, ctx.user_id) if ctx.user_id else None
    name = (user or {}).get("name") or ""
    email = (user or {}).get("email") or ""
    if not name or not email:
        warnings.append(
            "The account holder's name or email was not found, so a placeholder "
            "traveller was used (sandbox only)."
        )
    given, family = split_name(name)
    known = bool(name and (user or {}).get("email"))
    email = email or "traveller@example.com"

    travellers = [Traveller(given, family, email, is_placeholder=True, name_is_placeholder=not known)]
    warnings.append(
        f"Date of birth and phone number for {given} {family} are sandbox placeholders."
    )
    for position in range(2, count + 1):
        travellers.append(
            Traveller(
                given_name="Traveller",
                family_name=_ORDINALS[position] if position < len(_ORDINALS) else str(position),
                email=email,
                is_placeholder=True,
                name_is_placeholder=True,
            )
        )
        warnings.append(
            f"Traveller {position} is a placeholder (name, date of birth and phone number); "
            "sandbox only."
        )
    return travellers, warnings


# --- choosing the offer ---------------------------------------------------------------


def closest_offer(offers: list[dict], outbound_departure: str) -> dict | None:
    """The offer whose first slice departs closest to the chosen outbound flight.

    Ties go to the cheaper offer. Offers with no readable departure are only
    used when none has one.
    """
    target = parse_stamp(outbound_departure)
    scored: list[tuple[float, float, dict]] = []
    unreadable: list[dict] = []
    for offer in offers:
        if not isinstance(offer, dict):
            continue
        slices = offer.get("slices") or []
        departing = parse_stamp(slices[0].get("departing_at")) if slices else None
        try:
            price = float(offer.get("total_amount") or 0)
        except (TypeError, ValueError):
            price = 0.0
        if target is not None and departing is not None:
            scored.append((abs((departing - target).total_seconds()), price, offer))
        else:
            unreadable.append(offer)
    if scored:
        return min(scored, key=lambda s: (s[0], s[1]))[2]
    if unreadable:
        return min(unreadable, key=lambda o: float(o.get("total_amount") or 0))
    return None


#: How many different offers one booking may try before giving up.
MAX_OFFER_ATTEMPTS = 3


def candidate_offers(offers: list[dict], outbound_departure: str) -> list[dict]:
    """Offers to try, best first: the closest to the chosen flight, then fallbacks.

    First the offer closest to the chosen flight, then Duffel's own test airline
    when it is on offer, then the next closest. Partner-airline sandboxes are
    often down (real runs got a 60-second timeout, a 502 "airline responded with
    an internal_error", and "select another offer"), while Duffel Airways exists
    precisely so a sandbox booking can always complete. Putting it second means
    a dead partner airline costs one failed attempt, not two. Falling back to
    another offer is safe only because booking is sandbox-only; the guards above
    refuse everything else.
    """
    target = parse_stamp(outbound_departure)

    def distance(offer: dict) -> tuple[float, float]:
        slices = offer.get("slices") or []
        departing = parse_stamp(slices[0].get("departing_at")) if slices else None
        try:
            price = float(offer.get("total_amount") or 0)
        except (TypeError, ValueError):
            price = 0.0
        gap = abs((departing - target).total_seconds()) if departing and target else float("inf")
        return (gap, price)

    ranked = sorted((o for o in offers if isinstance(o, dict)), key=distance)
    chosen = ranked[:1]
    house = next(
        (o for o in ranked if "duffel airways" in str(o.get("owner", "")).lower() and o not in chosen),
        None,
    )
    if house is not None:
        chosen.append(house)
    for offer in ranked:
        if len(chosen) >= MAX_OFFER_ATTEMPTS:
            break
        if offer not in chosen:
            chosen.append(offer)
    return chosen


# --- the legs ---------------------------------------------------------------------------


def _hotel_from(data: dict) -> HotelOption | None:
    try:
        return HotelOption(
            **{k: v for k, v in data.items() if k in HotelOption.__dataclass_fields__}
        )
    except TypeError:
        return None


def _claim_for(leg: str, payload: dict, trip: Any, sources: SourceBook) -> Claim | None:
    """A claim for a booked leg, citing the provider's own record of it."""
    sandbox_text = " in the sandbox" if payload.get("sandbox_booking", True) else ""
    if leg == "flight":
        number = sources.add(payload.get("source_url", ""), f"Duffel order {safe_md(payload.get('order_id', ''), 60)}")
        if number is None:
            return None
        return Claim(
            text=(
                f"Booked flight {trip.origin_iata} to {trip.destination_iata} and back"
                f"{sandbox_text} with reference {payload.get('reference')}"
            ),
            source_number=number,
            verified=True,
        )
    number = sources.add(
        payload.get("source_url", ""), f"LiteAPI booking {safe_md(payload.get('booking_id', ''), 60)}"
    )
    if number is None:
        return None
    return Claim(
        text=(
            f"Booked hotel {safe_md(payload.get('hotel_name'), 80)} from {payload.get('checkin')} "
            f"to {payload.get('checkout')}{sandbox_text}, confirmation code "
            f"{payload.get('confirmation_code')}"
        ),
        source_number=number,
        verified=True,
    )


def _stored_travellers(travellers: list[Traveller]) -> list[dict]:
    """The people on a reservation, as the `bookings` record keeps them.

    `is_placeholder` here means the *name* was not provided by the account (a companion, or
    an unknown account holder). Date of birth and phone are placeholders for everyone in the
    sandbox, and that is said in the booking notes and warnings instead.
    """
    return [
        {
            "given_name": person.given_name,
            "family_name": person.family_name,
            "is_placeholder": bool(person.name_is_placeholder),
        }
        for person in travellers
    ]


async def _audit(ctx: AgentContext, event: str, detail: str) -> None:
    await record_audit(
        ctx.db, event, user_id=ctx.user_id, trip_id=ctx.workflow_id, detail=detail[:300]
    )


async def _book_flight(
    ctx: AgentContext,
    settings: Any,
    *,
    trip: Any,
    outbound: dict,
    travellers: list[Traveller],
) -> tuple[dict, list[str]]:
    """Fresh offers, the closest one, then the order. Returns `(payload, warnings)`."""
    warnings: list[str] = []
    provider = ctx.travel.flight_booking if ctx.travel else None

    problem = provider_problem(provider, "Flight booking")
    if problem:
        return _leg("skipped", problem), warnings

    won, record = await booking_repo.claim(
        ctx.db,
        trip_id=ctx.workflow_id,
        user_id=ctx.user_id,
        kind="flight",
        provider="duffel",
        sandbox=True,
    )
    if not won:
        return _existing_leg("flight", record), warnings

    # The second guard: right before the provider call, from fresh settings.
    refusal = sandbox_problem(get_settings(), flight=True, hotel=False)
    if refusal:
        await booking_repo.finish(
            ctx.db, trip_id=ctx.workflow_id, kind="flight", status="failed"
        )
        return _leg("skipped", refusal), warnings

    offers = await call_provider(
        provider.find_offers(
            trip.origin_iata,
            trip.destination_iata,
            trip.depart_date,
            trip.return_date,
            len(travellers),
        ),
        "Flight offer search",
    )
    candidates = (
        candidate_offers(offers.data, outbound.get("departure_time", ""))
        if offers.ok and isinstance(offers.data, list)
        else []
    )
    if not candidates:
        reason = (
            failure_reason(offers, "Flight offer search")
            if not offers.ok
            else "The booking provider has no offers for this route and date."
        )
        await booking_repo.add_attempt(
            ctx.db, trip_id=ctx.workflow_id, kind="flight", offer_id=None, outcome="error", message=reason
        )
        return await _flight_failed(ctx, reason), warnings

    order = None
    data = None
    offer_id = None
    for attempt, offer in enumerate(candidates, start=1):
        offer_id = offer.get("offer_id")
        order = await call_provider(provider.create_order(offer, travellers), "Flight order")
        data = order.data if order.ok and isinstance(order.data, dict) else None
        if data is not None:
            break
        # Each failed attempt stays on the booking record, so nothing is hidden.
        reason = failure_reason(order, "Flight order")
        await booking_repo.add_attempt(
            ctx.db,
            trip_id=ctx.workflow_id,
            kind="flight",
            offer_id=offer_id,
            outcome="error",
            message=reason,
        )
        if attempt < len(candidates):
            warnings.append(
                f"The {safe_md(offer.get('owner'), 40) or 'selected'} offer could not be booked "
                f"({reason[:140]}); trying another offer."
            )
    if data is None:
        return await _flight_failed(ctx, failure_reason(order, "Flight order")), warnings

    reference = str(data.get("booking_reference") or "")
    order_id = str(data.get("order_id") or "")
    live = bool(data.get("live_mode")) or order.sandbox is False
    stored = {
        "reference": {
            "code": reference or None,
            "provider_order_id": order_id or None,
            "confirmation_code": None,
        },
        "price": {"amount": _as_float(data.get("total_amount")), "currency": data.get("currency")},
        "travellers": _stored_travellers(travellers),
        "flight": {"slices": data.get("slices") or []},
    }
    if settings.travel_sandbox_only and live:
        # Second line of defence: the provider should never get here. If it did,
        # an order exists, so say so loudly instead of presenting it as a sandbox success.
        reason = (
            f"The provider returned a live-mode order (id {order_id}, reference {reference}) "
            "while sandbox-only mode is on. This is treated as an error; check the Duffel "
            "dashboard and cancel it."
        )
        await booking_repo.add_attempt(
            ctx.db,
            trip_id=ctx.workflow_id,
            kind="flight",
            offer_id=offer_id,
            outcome="error",
            message=reason,
        )
        await booking_repo.finish(
            ctx.db,
            trip_id=ctx.workflow_id,
            kind="flight",
            status="confirmed",
            sandbox=False,
            **stored,
        )
        await _audit(ctx, "booking_failed", reason)
        warnings.append(reason)
        return (
            _leg("failed", reason, provider="duffel", order_id=order_id, reference=reference),
            warnings,
        )

    source_url = order.source_url or f"{settings.duffel_base_url.rstrip('/')}/air/orders/{order_id}"
    payload = {
        "status": "booked",
        "provider": "duffel",
        "order_id": order_id,
        "reference": reference,
        "total_amount": data.get("total_amount"),
        "currency": data.get("currency"),
        "slices": data.get("slices") or [],
        "passengers": data.get("passengers") or [],
        "source_url": source_url,
        "message": "Booked in the Duffel sandbox. No money moved.",
    }
    await booking_repo.add_attempt(
        ctx.db, trip_id=ctx.workflow_id, kind="flight", offer_id=offer_id, outcome="ok"
    )
    await booking_repo.finish(
        ctx.db,
        trip_id=ctx.workflow_id,
        kind="flight",
        status="confirmed",
        sandbox=True,
        source_url=source_url,
        **stored,
    )
    await _audit(ctx, "booking_confirmed", f"flight {reference} (duffel sandbox)")
    return payload, warnings


async def _flight_failed(ctx: AgentContext, reason: str) -> dict:
    await booking_repo.finish(
        ctx.db, trip_id=ctx.workflow_id, kind="flight", status="failed"
    )
    await _audit(ctx, "booking_failed", f"flight: {reason}")
    return _leg("failed", reason, provider="duffel")


async def _book_hotel(
    ctx: AgentContext,
    settings: Any,
    *,
    hotel: HotelOption,
    trip: Any,
    travellers: list[Traveller],
) -> dict:
    provider = ctx.travel.hotels if ctx.travel else None
    problem = provider_problem(provider, "Hotel booking")
    if problem:
        return _leg("skipped", problem)

    won, record = await booking_repo.claim(
        ctx.db,
        trip_id=ctx.workflow_id,
        user_id=ctx.user_id,
        kind="hotel",
        provider="liteapi",
        sandbox=True,
    )
    if not won:
        return _existing_leg("hotel", record)

    refusal = sandbox_problem(get_settings(), flight=False, hotel=True)
    if refusal:
        await booking_repo.finish(
            ctx.db, trip_id=ctx.workflow_id, kind="hotel", status="failed"
        )
        return _leg("skipped", refusal)

    response = await call_provider(
        provider.book(hotel, travellers, trip.depart_date, trip.return_date), "Hotel booking"
    )
    data = response.data if response.ok and isinstance(response.data, dict) else None
    if data is None:
        reason = failure_reason(response, "Hotel booking")
        await booking_repo.add_attempt(
            ctx.db,
            trip_id=ctx.workflow_id,
            kind="hotel",
            offer_id=hotel.offer_id,
            outcome="error",
            message=reason,
        )
        await booking_repo.finish(
            ctx.db, trip_id=ctx.workflow_id, kind="hotel", status="failed"
        )
        await _audit(ctx, "booking_failed", f"hotel: {reason}")
        return _leg("failed", reason, provider="liteapi")

    sandbox = response.sandbox is not False
    booking_id = str(data.get("booking_id") or "")
    payload = {
        "status": "booked",
        "provider": "liteapi",
        "booking_id": booking_id,
        "confirmation_code": str(data.get("confirmation_code") or ""),
        "hotel_name": data.get("hotel_name") or hotel.name,
        "checkin": data.get("checkin") or trip.depart_date,
        "checkout": data.get("checkout") or trip.return_date,
        "total_amount": data.get("total_amount"),
        "currency": data.get("currency"),
        "source_url": response.source_url
        or hotel.map_url
        or f"{settings.liteapi_base_url.rstrip('/')}/bookings/{booking_id}",
        "message": (
            "Booked in the LiteAPI sandbox. No money moved."
            if sandbox
            else "Booked with LiteAPI."
        ),
        "sandbox_booking": sandbox,
    }
    await booking_repo.add_attempt(
        ctx.db, trip_id=ctx.workflow_id, kind="hotel", offer_id=hotel.offer_id, outcome="ok"
    )
    await booking_repo.finish(
        ctx.db,
        trip_id=ctx.workflow_id,
        kind="hotel",
        status="confirmed",
        reference={
            "code": booking_id or None,
            "provider_order_id": None,
            "confirmation_code": payload["confirmation_code"] or None,
        },
        price={"amount": _as_float(data.get("total_amount")), "currency": data.get("currency")},
        sandbox=sandbox,
        travellers=_stored_travellers(travellers),
        hotel={
            "hotel_id": hotel.hotel_id or None,
            "name": payload["hotel_name"],
            "address": hotel.address or None,
            "checkin": payload["checkin"],
            "checkout": payload["checkout"],
            "nights": trip.nights,
            "rooms": hotel.rooms,
            "board": hotel.board or None,
            "refundable": hotel.refundable,
            "map_url": hotel.map_url or None,
        },
        source_url=payload["source_url"],
    )
    await _audit(
        ctx,
        "booking_confirmed",
        f"hotel {booking_id} (liteapi{' sandbox' if sandbox else ''})",
    )
    return payload


def _existing_leg(kind: str, record: dict) -> dict:
    """What an earlier attempt left behind, reported as it is."""
    status = record.get("status")
    if status == "confirmed":
        payload = _leg_from_record(kind, record)
        payload["message"] = (
            "Already booked earlier for this trip; the stored booking is reported "
            "and nothing was booked again."
        )
        return payload
    return _leg(
        "skipped",
        "An earlier attempt to book this is on record without an outcome. It was not "
        "repeated, to avoid booking twice. Check the provider dashboard.",
    )


def _leg_from_record(kind: str, record: dict) -> dict:
    """A confirmed `bookings` record, in the shape of a booked leg of `sample_booking.json`."""
    reference = record.get("reference") or {}
    price = record.get("price") or {}
    if kind == "flight":
        return {
            "status": "booked",
            "provider": record.get("provider", "duffel"),
            "order_id": reference.get("provider_order_id"),
            "reference": reference.get("code"),
            "total_amount": price.get("amount"),
            "currency": price.get("currency"),
            "slices": list((record.get("flight") or {}).get("slices") or []),
            "passengers": [
                {"given_name": p.get("given_name"), "family_name": p.get("family_name")}
                for p in record.get("travellers") or []
            ],
            "source_url": record.get("source_url"),
            **({"live_mode": True} if record.get("sandbox") is False else {}),
        }
    hotel = record.get("hotel") or {}
    return {
        "status": "booked",
        "provider": record.get("provider", "liteapi"),
        "booking_id": reference.get("code"),
        "confirmation_code": reference.get("confirmation_code") or "",
        "hotel_name": hotel.get("name"),
        "checkin": hotel.get("checkin"),
        "checkout": hotel.get("checkout"),
        "total_amount": price.get("amount"),
        "currency": price.get("currency"),
        "source_url": record.get("source_url"),
        "sandbox_booking": record.get("sandbox") is not False,
    }


def _as_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# --- the agent ------------------------------------------------------------------------


async def run_booking(ctx: AgentContext, *, on_demand: bool = False) -> AgentResult:
    """Book the plan's flight and hotel, or (review mode) say that nothing is booked yet.

    `on_demand=True` is the traveller pressing Book: the same code runs, with every refusal
    and every sandbox guard, but the click is the approval, so no approval prompt is shown.
    """
    itinerary = None
    for pool in (ctx.dependency_results, ctx.upstream_results):
        for task_id in sorted(pool):
            itinerary = data_of_kind(pool[task_id], "itinerary")
            if itinerary:
                break
        if itinerary:
            break
    if itinerary is None:
        return AgentResult(status="failed", warnings=["There is no itinerary to book."])

    settings = get_settings()
    trip = trip_from_dict(itinerary.get("trip"))
    if trip is None:
        return AgentResult(status="failed", warnings=["The itinerary has no readable trip."])
    if not ctx.user_id or not ctx.workflow_id:
        return AgentResult(
            status="failed",
            warnings=["A booking belongs to a trip and to the account that asked for it, and one is missing."],
        )

    # Review before booking: the plan is shown first, and booking waits for the traveller.
    if settings.review_before_booking and not on_demand:
        return pending_result()

    outbound, inbound, hotel = plan_legs(itinerary)
    want_flight = bool(outbound and inbound)
    want_hotel = hotel is not None
    budget = itinerary.get("budget") or {}

    # --- refusals, cheapest first --------------------------------------------------
    refusal = plan_refusal(itinerary, trip, settings, cancelled=ctx.cancelled())
    if refusal is not None:
        if refusal.audit:
            await _audit(ctx, "booking_refused", refusal.reason)
        return _refusal(refusal.reason, summary_reason=refusal.summary_reason)

    # --- approval ------------------------------------------------------------------
    # The traveller's own click is the approval for an on-demand booking.
    approved = True
    if not settings.auto_book and not on_demand:
        summary_args = {
            "action": "Book this trip in the provider sandboxes",
            "flight": (
                f"{trip.origin_iata} to {trip.destination_iata}, {trip.depart_date} "
                f"(return {trip.return_date}), {trip.travellers} traveller(s)"
                if want_flight
                else "none"
            ),
            "hotel": (
                f"{hotel.name}, {trip.depart_date} to {trip.return_date}" if hotel else "none"
            ),
            "plan_total": amount(trip.currency, budget.get("spent", 0)),
            "sandbox": True,
        }
        approved = False
        if ctx.approvals is not None:
            approved = bool(await ctx.approvals.request(ctx.workflow_id, "book_trip", summary_args))
        if not approved:
            await _audit(ctx, "booking_denied", "the booking was not approved")
            return _refusal(
                "Booking was not approved, so nothing was booked.",
                summary_reason="the booking was not approved.",
            )
        if ctx.cancelled():
            return _refusal("The trip was cancelled before anything was booked.")

    # --- book ----------------------------------------------------------------------
    travellers, traveller_warnings = await build_travellers(ctx, trip.travellers)
    warnings = list(traveller_warnings)
    flight_payload = _leg("skipped", "No round-trip flight is in the plan.")
    hotel_payload = _leg("skipped", "No hotel is in the plan.")

    if want_flight:
        flight_payload, extra = await _book_flight(
            ctx, settings, trip=trip, outbound=outbound, travellers=travellers
        )
        warnings.extend(extra)
        if flight_payload["status"] == "failed":
            warnings.append(flight_payload["message"])

    if want_hotel:
        if want_flight and flight_payload["status"] != "booked":
            hotel_payload = _leg(
                "skipped",
                "The hotel was not booked because the flight could not be: a hotel "
                "without the flight would leave the trip half arranged.",
            )
        elif ctx.cancelled():
            hotel_payload = _leg("skipped", "The trip was cancelled before the hotel was booked.")
        else:
            hotel_payload = await _book_hotel(
                ctx, settings, hotel=hotel, trip=trip, travellers=travellers
            )
            if hotel_payload["status"] == "failed":
                warnings.append(hotel_payload["message"])

    # --- report only what happened -------------------------------------------------------
    planned = [k for k, wanted in (("flight", want_flight), ("hotel", want_hotel)) if wanted]
    legs = {"flight": flight_payload, "hotel": hotel_payload}
    booked = [k for k in planned if legs[k]["status"] == "booked"]
    if planned and len(booked) == len(planned):
        status = "booked"
    elif booked:
        status = "partial"
    elif any(legs[k]["status"] == "failed" for k in planned):
        status = "failed"
    else:
        status = "skipped"

    sources = SourceBook(ctx.task.task_id)
    claims: list[Claim] = []
    for kind in ("flight", "hotel"):
        if legs[kind]["status"] == "booked":
            claim = _claim_for(kind, legs[kind], trip, sources)
            if claim is not None:
                claims.append(claim)

    moved_money = any(
        legs[k].get("sandbox_booking") is False or legs[k].get("live_mode") for k in booked
    )
    live_flight = flight_payload.get("status") == "failed" and bool(flight_payload.get("order_id"))
    sandbox = not moved_money and not live_flight

    notes: list[str] = []
    if flight_payload["status"] == "booked":
        notes.append(
            "Sandbox flight prices are not real fares; the flight in the plan used "
            "Google Flights prices."
        )
    if travellers:
        notes.append("Date of birth and phone number were sandbox placeholders.")
    if len(travellers) > 1:
        notes.append(f"{len(travellers) - 1} traveller(s) beyond the account holder were placeholders.")

    for leg in (flight_payload, hotel_payload):
        leg.pop("sandbox_booking", None)

    if status == "booked":
        summary = (
            "Booked "
            + " and ".join(
                {
                    "flight": f"the flight (reference {flight_payload.get('reference')})",
                    "hotel": f"the hotel (confirmation {hotel_payload.get('confirmation_code')})",
                }[k]
                for k in booked
            )
            + (" in the sandbox; no money moved." if sandbox else ".")
        )
    elif status == "partial":
        done = booked[0]
        missing = "hotel" if done == "flight" else "flight"
        summary = (
            f"Partly done: the {done} is booked, but the {missing} could not be. "
            "See the warnings for the reason."
        )
    elif status == "failed":
        summary = "No trip bookings were made: a provider call failed. See the warnings for the reason."
    else:
        summary = "No trip bookings were made: see the warnings for the reason."

    if status != "booked":
        for kind in planned:
            if legs[kind]["status"] != "booked" and legs[kind].get("message"):
                text = legs[kind]["message"]
                if text not in warnings:
                    warnings.append(text)

    return AgentResult(
        status="success",
        summary=summary,
        claims=claims,
        sources=sources.sources,
        warnings=warnings,
        data=_payload(status, flight_payload, hotel_payload, sandbox=sandbox, notes=notes),
    )
