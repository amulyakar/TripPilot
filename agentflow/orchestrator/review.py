"""Review before booking: change the choice, book on demand, and re-check what depends on them.

A finished trip whose booking is `pending` (docs/TRAVEL_CONTRACT.md section 14) is shown to the
traveller before anything is booked. Two things can then happen to it, and both live here.

* `change_selection`: the traveller picks another flight or hotel from the options the plan
  already searched. The money is recomputed by `money.compute_budget`, the stored itinerary is
  updated, and `refresh_trip` re-runs the seven checks and rewrites the written plan. No model
  and no provider is involved, so it is instant and free.
* `begin_booking` / `run_booking_job`: the traveller presses Book. The state is claimed with one
  atomic update (`pending` -> `booking`), so a second click can never book twice, and the same
  booking agent that serves the pipeline's step books the stored selection, behind every refusal
  and every sandbox guard. When it ends, `refresh_trip` rebuilds the checks and the written plan
  so the trip reads exactly like one that booked during the run.

`refresh_trip` works from what is stored. The pipeline keeps claims only in memory, so it
rebuilds the results of the eight steps from the trip, the itinerary and the bookings (the same
shapes the HTTP read layer serves), then runs the real verification and answer agents over
them. What the traveller reads after a change is what a fresh run would have written.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from agentflow.agents import booking as booking_agent
from agentflow.agents.base import AgentContext, AgentResult, Claim, SourceRef
from agentflow.agents.flights import _claim_text as flight_claim_text
from agentflow.agents.flights import as_legs
from agentflow.agents.hotels import as_hotels, hotel_claim_text, hotel_url
from agentflow.agents.itinerary import plan_evidence, plan_summary
from agentflow.agents.places import (
    as_places,
    as_weather,
    place_claim_text,
    place_url,
    weather_claim_text,
)
from agentflow.agents.schemas import PlanTask
from agentflow.agents.travel_response import run_travel_response
from agentflow.agents.verification import run_verification
from agentflow.api import views
from agentflow.config import get_settings
from agentflow.db.repositories import bookings as bookings_repo
from agentflow.db.repositories import itineraries as itineraries_repo
from agentflow.db.repositories import trips as trips_repo
from agentflow.db.repositories.audit import record_audit
from agentflow.logging import get_logger
from agentflow.orchestrator import recorder as rec
from agentflow.travel import alternatives, builder, money
from agentflow.travel.evidence import trip_from_dict, trip_from_request
from agentflow.travel.models import FlightLeg, HotelOption, TripRequest
from agentflow.travel.plan import booking_timeout, title_for_task
from agentflow.travel.text import clean, google_flights_url, safe_md

log = get_logger("agentflow.review")

STEP_DESCRIPTIONS = {
    5: "Build the day-by-day itinerary and budget",
    6: "Book the selected flight and hotel",
    7: "Check prices, totals and bookings",
    8: "Write the trip plan",
}
STEP_AGENTS = {
    5: "itinerary_agent",
    6: "booking_agent",
    7: "verification_agent",
    8: "response_agent",
}

#: Notes and warnings that depend on which flight and hotel are chosen. They are dropped and
#: written again whenever the choice changes, and left alone otherwise.
CHOICE_DEPENDENT_TEXT = (
    "The plan is over budget by",
    "No hotel fits the budget after flights",
    money.LUXURY_FALLBACK_NOTE,
    "Some stops were removed because",
)

STOPS_REMOVED_NOTE = (
    "Some stops were removed because they no longer fit the times of the new flight."
)

INTERRUPTED_NOTE = (
    "The booking was interrupted by a restart; check the provider dashboard before trying again."
)


class ReviewError(Exception):
    """A request the trip cannot accept. `status_code` and `detail` go straight to the client."""

    status_code = 409

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class UnknownOption(ReviewError):
    status_code = 404


class NotAllowed(ReviewError):
    status_code = 409


# --- reading ---------------------------------------------------------------------------------


@dataclass
class Stored:
    trip: dict
    itinerary: dict
    bookings: list[dict]
    request: TripRequest


async def _load(db: Any, trip_id: str) -> Stored | None:
    trip = await trips_repo.get(db, trip_id)
    if trip is None:
        return None
    itinerary = await itineraries_repo.get_for_trip(db, trip_id) or {}
    bookings = await bookings_repo.list_for_trip(db, trip_id)
    request = trip_from_request(trip.get("request"))
    if request is None:
        return None
    return Stored(trip, itinerary, bookings, request)


# --- what depends on the choice -------------------------------------------------------------------


def _choice_free(items: list[str], add: list[str]) -> list[str]:
    """`items` without the choice-dependent texts, then `add` (no repeats)."""
    kept = [i for i in items if not str(i).startswith(CHOICE_DEPENDENT_TEXT)]
    for text in add:
        if text not in kept:
            kept.append(text)
    return kept


def patch_days(
    trip: TripRequest,
    days: list[dict],
    *,
    old_hotel: HotelOption | None,
    out: FlightLeg | None,
    back: FlightLeg | None,
    hotel: HotelOption | None,
) -> tuple[list[dict], int]:
    """The day-by-day plan for a new choice of flights and hotel. Returns `(days, removed)`.

    The text the plan was written with stays as it is. Only what the choice itself decides is
    rewritten, deterministically: the flight items, the hotel check-in and check-out, the hotel
    name wherever the plan text names it, and any stop whose slot the new flight times rule
    out (counted in `removed`).
    """
    slots = builder.available_slots(trip, out, back)
    start = date.fromisoformat(trip.depart_date)
    rank = builder._SLOT_RANK
    old_name = clean(old_hotel.name, 70) if old_hotel else ""
    new_name = clean(hotel.name, 70) if hotel else ""
    rename = bool(old_name and new_name and old_name != new_name)

    def reword(text: Any) -> Any:
        return text.replace(old_name, new_name) if rename and isinstance(text, str) else text

    removed = 0
    patched: list[dict] = []
    for entry in days:
        day = int(entry["day"])
        activities = []
        for item in entry.get("items") or []:
            if item.get("kind") in ("flight", "hotel"):
                continue
            if item.get("slot") not in slots.get(day, []):
                removed += 1
                continue
            activities.append({**item, "title": reword(item.get("title")), "note": reword(item.get("note"))})

        items: list[dict] = []
        if day == 1 and out is not None:
            items.append(builder.flight_item(out))
        body: list[tuple[int, int, dict]] = []
        if hotel is not None and day == 1:
            landed = builder._hours_between(out.arrival_time, start) if out else None
            late = landed is not None and landed >= 16.5
            body.append((rank["afternoon"], 0, builder.hotel_item(hotel, check_in=True, late=late)))
        if hotel is not None and day == trip.days:
            body.append((rank["morning"], 0, builder.hotel_item(hotel, check_in=False)))
        for order, item in enumerate(activities, start=1):
            body.append((rank.get(item.get("slot"), 0), order, item))
        items.extend(item for _r, _o, item in sorted(body, key=lambda b: (b[0], b[1])))
        if day == trip.days and back is not None:
            items.append(builder.flight_item(back))
        patched.append({**entry, "title": reword(entry.get("title")), "items": items})
    return patched, removed


# --- rebuilding the results of a stored trip --------------------------------------------------------


class _StoredSources:
    """The numbered sources stored on the itinerary, looked up the way the agents numbered them."""

    def __init__(self, sources: list[dict]) -> None:
        self.refs: dict[int, SourceRef] = {}
        for source in sources or []:
            try:
                number = int(source["n"])
            except (KeyError, TypeError, ValueError):
                continue
            self.refs[number] = SourceRef(number, str(source.get("title", "")), str(source.get("url", "")))

    def of_task(self, task_id: int) -> list[SourceRef]:
        return [self.refs[n] for n in sorted(self.refs) if n // 100 == task_id]

    def number_for(self, task_id: int, title: str, url: str | None = None) -> int | None:
        mine = [r for r in self.of_task(task_id) if r.title == title]
        if url:
            exact = [r for r in mine if r.url == url]
            if exact:
                return exact[0].source_number
        return mine[0].source_number if mine else None


def _step(trip: dict, key: str) -> dict:
    for step in (trip.get("planning") or {}).get("steps") or []:
        if isinstance(step, dict) and step.get("key") == key:
            return step
    return {}


def _step_warnings(trip: dict, key: str) -> list[str]:
    return [str(w) for w in _step(trip, key).get("warnings") or []]


def _step_failed(trip: dict, key: str) -> bool:
    return _step(trip, key).get("status") != "done"


def _failed(trip: dict, key: str) -> AgentResult:
    return AgentResult(status="failed", warnings=_step_warnings(trip, key))


def _note(trip: dict, key: str) -> str:
    return str(_step(trip, key).get("note") or "")


def rebuild_results(stored: Stored) -> dict[int, AgentResult]:
    """The in-memory results of steps 1 to 6, rebuilt from the stored trip."""
    trip_doc, itinerary, bookings, trip = stored.trip, stored.itinerary, stored.bookings, stored.request
    sources = _StoredSources(itinerary.get("sources") or [])
    options = itinerary.get("options") or {}
    results: dict[int, AgentResult] = {}

    results[1] = AgentResult(
        status="success",
        summary=_note(trip_doc, "understand"),
        sources=sources.of_task(1),
        warnings=_step_warnings(trip_doc, "understand"),
        data={"kind": "trip", "trip": trip.to_dict()},
    )

    # flights
    if _step_failed(trip_doc, "flights"):
        results[2] = _failed(trip_doc, "flights")
    else:
        flights = options.get("flights") or {}
        outbound, inbound = as_legs(flights.get("outbound")), as_legs(flights.get("inbound"))
        claims: list[Claim] = []
        for legs, day in ((outbound, trip.depart_date), (inbound, trip.return_date)):
            for leg in legs:
                title = f"Google Flights: {leg.origin} to {leg.destination} on {day}"
                url = leg.source_url or google_flights_url(leg.origin, leg.destination, day)
                number = sources.number_for(2, title, url)
                if number is not None:
                    claims.append(Claim(text=flight_claim_text(leg), source_number=number, verified=True))
        results[2] = AgentResult(
            status="success",
            summary=_note(trip_doc, "flights"),
            claims=claims,
            sources=sources.of_task(2),
            warnings=_step_warnings(trip_doc, "flights"),
            data={
                "kind": "flights",
                "outbound": [leg.to_dict() for leg in outbound],
                "inbound": [leg.to_dict() for leg in inbound],
                "bookable": flights.get("bookable"),
            },
        )

    # hotels
    if _step_failed(trip_doc, "hotels"):
        results[3] = _failed(trip_doc, "hotels")
    else:
        stays = as_hotels(options.get("hotels"))
        claims = []
        for stay in stays:
            number = sources.number_for(3, f"Map: {safe_md(stay.name, 80)}", hotel_url(stay))
            if number is not None:
                claims.append(
                    Claim(text=hotel_claim_text(stay, trip.nights), source_number=number, verified=True)
                )
        results[3] = AgentResult(
            status="success",
            summary=_note(trip_doc, "hotels"),
            claims=claims,
            sources=sources.of_task(3),
            warnings=_step_warnings(trip_doc, "hotels"),
            data={"kind": "hotels", "options": [h.to_dict() for h in stays]},
        )

    # places and weather
    weather = as_weather(itinerary.get("weather"))
    if _step_failed(trip_doc, "places"):
        results[4] = _failed(trip_doc, "places")
    else:
        stored_places = options.get("places") or {}
        food, sights = as_places(stored_places.get("food")), as_places(stored_places.get("sights"))
        claims = []
        for place in sights + food:
            number = sources.number_for(
                4, f"Map: {safe_md(place.name, 80)}", place_url(place, trip.destination_city)
            )
            if number is not None:
                claims.append(Claim(text=place_claim_text(place), source_number=number, verified=True))
        if weather:
            number = sources.number_for(4, f"Open-Meteo weather: {safe_md(trip.destination_city, 60)}")
            if number is not None:
                claims.append(Claim(text=weather_claim_text(weather), source_number=number, verified=True))
        results[4] = AgentResult(
            status="success",
            summary=_note(trip_doc, "places"),
            claims=claims,
            sources=sources.of_task(4),
            warnings=_step_warnings(trip_doc, "places"),
            data={
                "kind": "places",
                "food": [p.to_dict() for p in food],
                "sights": [p.to_dict() for p in sights],
                "weather": [w.to_dict() for w in weather],
            },
        )

    # itinerary
    data = views.itinerary_data(trip_doc, itinerary)
    if data is None:
        results[5] = _failed(trip_doc, "itinerary")
    else:
        out, back, stay = alternatives.selected(itinerary)
        budget = money.compute_budget(trip, out, back, stay)
        used: list = []
        seen: set[str] = set()
        for day in data.get("days") or []:
            for item in day.get("items") or []:
                if item.get("place"):
                    for place in as_places([item["place"]]):
                        text = place_claim_text(place)
                        if text not in seen:
                            seen.add(text)
                            used.append(place)
        claims, itinerary_sources = plan_evidence(
            5,
            [results[2], results[3], results[4]],
            outbound=out,
            inbound=back,
            hotel=stay,
            used_places=used,
            weather=weather,
            trip=trip,
            budget_claims=budget.claims,
        )
        results[5] = AgentResult(
            status="success",
            summary=plan_summary(trip, budget.block, has_flight=bool(out or back), has_hotel=stay is not None),
            claims=claims,
            sources=itinerary_sources,
            warnings=_step_warnings(trip_doc, "itinerary"),
            data=data,
        )

    # booking
    status = views.booking_status_of(trip_doc)
    if status in ("pending", "booking"):
        results[6] = booking_agent.pending_result()
    elif _step(trip_doc, "booking").get("status") != "done" or status is None:
        results[6] = _failed(trip_doc, "booking")
    else:
        payload = views.booking_data(trip_doc, itinerary, bookings) or {}
        book = _booking_sources()
        booking_claims: list[Claim] = []
        for row in sorted(bookings, key=lambda r: 0 if r.get("kind") == "flight" else 1):
            if row.get("status") != "confirmed":
                continue
            leg = booking_agent._leg_from_record(str(row.get("kind")), row)
            claim = booking_agent._claim_for(str(row.get("kind")), leg, trip, book)
            if claim is not None:
                booking_claims.append(claim)
        results[6] = AgentResult(
            status="success",
            summary=_note(trip_doc, "booking"),
            claims=booking_claims,
            sources=book.sources,
            warnings=_step_warnings(trip_doc, "booking"),
            data=payload,
        )
    return results


def _booking_sources():
    from agentflow.travel.evidence import SourceBook

    return SourceBook(6)


# --- re-checking ---------------------------------------------------------------------------------------


def _context(
    task_id: int,
    depends_on: list[int],
    results: dict[int, AgentResult],
    *,
    db: Any,
    trip_id: str,
    user_id: str,
    text: str,
    travel: Any = None,
) -> AgentContext:
    task = PlanTask(
        task_id=task_id,
        description=STEP_DESCRIPTIONS[task_id],
        assigned_agent=STEP_AGENTS[task_id],
        depends_on=depends_on,
        criticality="optional" if task_id in (6, 7) else "critical",
        timeout_seconds=booking_timeout() if task_id == 6 else 120,
        max_retries=0 if task_id == 6 else 1,
    )
    return AgentContext(
        task=task,
        user_request=text,
        db=db,
        router=None,
        dependency_results={d: results[d] for d in depends_on if d in results},
        workflow_id=str(trip_id),
        travel=travel,
        user_id=str(user_id),
        upstream_results=dict(results),
    )


async def refresh_trip(db: Any, trip_id: str, user_id: str) -> None:
    """Re-run the seven checks and rewrite the written plan from what is stored.

    Called after the traveller changes the choice and after an on-demand booking finishes. It
    stores the new verification, the new answer, the itinerary's sources, the headline and the
    trip's warnings and run state. Everything is deterministic: no model, no provider.
    """
    stored = await _load(db, trip_id)
    if stored is None:
        return
    trip_doc = stored.trip
    text = views.source_text(trip_doc)
    results = rebuild_results(stored)

    common = {"db": db, "trip_id": trip_id, "user_id": user_id, "text": text}
    results[7] = await run_verification(_context(7, [2, 3, 4, 5, 6], results, **common))
    results[8] = await run_travel_response(_context(8, [1, 2, 3, 4, 5, 6, 7], results, **common))

    # the written plan and its sources
    cited = rec.source_documents(results[8].sources) + rec.source_documents(results[6].sources)
    await itineraries_repo.upsert_for_trip(db, trip_id, user_id, {"summary_markdown": results[8].summary})
    await itineraries_repo.replace_sources(
        db, trip_id, drop_tasks=(5,), add=rec.source_documents(results[5].sources) + cited
    )

    # the checks and the step records
    verification = rec.verification_document(results[7].data)
    if verification is not None:
        await trips_repo.set_verification(db, trip_id, verification)
    for task_id, key in ((5, "itinerary"), (7, "verification"), (8, "answer")):
        result = results[task_id]
        if result.status != "success":
            continue
        changes: dict[str, Any] = {"note": rec.step_note(key, result)}
        if key in ("verification", "answer"):
            changes["warnings"] = rec.step_warnings(result)
        await trips_repo.set_step_fields(db, trip_id, key, **changes)
    if results[5].status == "success" and results[5].data:
        await trips_repo.set_headline(db, trip_id, rec.headline_from(results[5].data))

    # the trip's own warnings and run state
    await trips_repo.set_warnings(db, trip_id, _trip_warnings(trip_doc, stored.request, results))
    state = (trip_doc.get("planning") or {}).get("state")
    if state in ("completed", "completed_with_warnings"):
        from agentflow.orchestrator.executor import WorkflowExecutor

        await trips_repo.set_planning_state(
            db,
            trip_id,
            "completed_with_warnings" if WorkflowExecutor._has_unverified(results) else "completed",
        )


def _trip_warnings(
    trip_doc: dict, trip: TripRequest, results: dict[int, AgentResult]
) -> list[str]:
    """The trip's warnings after a re-check: steps 6 to 8 are rewritten, step 5's budget text too."""
    replaced = tuple(f"{title_for_task(t)}: " for t in (6, 7, 8))
    itinerary_prefix = f"{title_for_task(5)}: "
    kept = [
        str(w)
        for w in trip_doc.get("warnings") or []
        if not str(w).startswith(replaced)
        and not (
            str(w).startswith(itinerary_prefix)
            and str(w)[len(itinerary_prefix):].startswith(CHOICE_DEPENDENT_TEXT)
        )
    ]
    block = ((results[5].data or {}).get("budget")) if results[5].status == "success" else None
    if block and not block.get("within_budget", True):
        kept.append(itinerary_prefix + money.over_budget_text(trip, block["remaining"]))
    for task_id in (6, 7, 8):
        kept.extend(f"{title_for_task(task_id)}: {w}" for w in results[task_id].warnings)
    return [rec.clean(w, 500) for w in kept][: rec.MAX_TRIP_WARNINGS]


# --- changing the flight or the hotel ---------------------------------------------------------------------


async def change_selection(
    db: Any,
    trip_doc: dict,
    user_id: str,
    *,
    outbound_id: str | None = None,
    inbound_id: str | None = None,
    hotel_id: str | None = None,
) -> None:
    """Store the traveller's new choice, recompute the money, and re-check the plan.

    Raises `NotAllowed` (409) unless the run is over and nothing is booked yet, and
    `UnknownOption` (404) for an id that is not among the options. Nothing is changed when any
    id is unknown.
    """
    trip_id = str(trip_doc["_id"])
    if views.planning_state(trip_doc) not in views.FINISHED_STATES:
        raise NotAllowed("The trip is still being planned, so it cannot be changed yet.")
    status = views.booking_status_of(trip_doc)
    if status != "pending":
        raise NotAllowed(_not_pending_message(status, changing=True))

    stored = await _load(db, trip_id)
    if stored is None or not stored.itinerary:
        raise NotAllowed("This trip has no plan to change.")
    options = alternatives.Options(stored.request, stored.itinerary)
    if not (options.outbound or options.inbound or options.hotels):
        raise NotAllowed("This trip has no other flights or hotels to choose from.")

    out, back, stay = alternatives.selected(stored.itinerary)
    old_hotel = stay
    new_out, new_back, new_stay = out, back, stay
    for option_id, kind in ((outbound_id, "outbound"), (inbound_id, "inbound"), (hotel_id, "hotel")):
        if option_id is None:
            continue
        found = alternatives.find_option(options, option_id, kind)
        if found is None:
            raise UnknownOption(f"Unknown option: {option_id}")
        if kind == "outbound":
            new_out = found
        elif kind == "inbound":
            new_back = found
        else:
            new_stay = found

    trip = stored.request
    changed = (new_out, new_back, new_stay) != (out, back, stay)
    if changed:
        budget = money.compute_budget(trip, new_out, new_back, new_stay)
        days, removed = patch_days(
            trip,
            list(stored.itinerary.get("days") or []),
            old_hotel=old_hotel,
            out=new_out,
            back=new_back,
            hotel=new_stay,
        )
        add_notes: list[str] = []
        if not budget.block["within_budget"]:
            add_notes.append(money.over_budget_text(trip, budget.block["remaining"]))
        if removed:
            add_notes.append(STOPS_REMOVED_NOTE)
        notes = _choice_free([str(n) for n in stored.itinerary.get("notes") or []], add_notes)
        flight = (
            {
                "outbound": new_out.to_dict() if new_out else None,
                "inbound": new_back.to_dict() if new_back else None,
            }
            if new_out or new_back
            else None
        )
        await itineraries_repo.upsert_for_trip(
            db,
            trip_id,
            user_id,
            {
                "selection": {"flight": flight, "hotel": new_stay.to_dict() if new_stay else None},
                "budget": budget.block,
                "days": days,
                "notes": notes,
            },
        )
        step_warnings = _choice_free(
            _step_warnings(trip_doc, "itinerary"),
            [t for t in add_notes if t.startswith("The plan is over budget")],
        )
        await trips_repo.set_step_fields(db, trip_id, "itinerary", warnings=step_warnings)
        await record_audit(
            db,
            "selection_changed",
            user_id=user_id,
            trip_id=trip_id,
            detail=_audit_detail(new_out, new_back, new_stay, old=(out, back, stay)),
        )
    # Re-check and rewrite even for a no-op: it is cheap and keeps the answer in step with the data.
    await refresh_trip(db, trip_id, user_id)


def _audit_detail(out, back, stay, *, old) -> str:
    parts = []
    if out != old[0]:
        parts.append("outbound flight")
    if back != old[1]:
        parts.append("return flight")
    if stay != old[2]:
        parts.append("hotel")
    return "changed: " + ", ".join(parts)


# --- booking on demand -----------------------------------------------------------------------------------


def _not_pending_message(status: str | None, *, changing: bool = False) -> str:
    if status == "booking":
        return (
            "Booking is already in progress, so the trip cannot be changed."
            if changing
            else "Booking is already in progress."
        )
    if status in ("booked", "partial"):
        return (
            "This trip is already booked, so it cannot be changed."
            if changing
            else "This trip is already booked."
        )
    if status in ("skipped", "failed"):
        return (
            "Booking was already attempted for this trip, so it cannot be changed."
            if changing
            else "Booking was already attempted for this trip."
        )
    return (
        "This trip has no booking step to change."
        if changing
        else "This trip has no booking step to run."
    )


async def begin_booking(db: Any, trip_doc: dict, itinerary: dict | None, user_id: str) -> None:
    """Validate a press of Book and claim the booking, or raise `NotAllowed` (409).

    The refusals here are the booking agent's own (`plan_refusal`), checked before anything is
    sent to a provider; a refused press leaves the trip `pending` so the plan can be changed.
    """
    trip_id = str(trip_doc["_id"])
    if views.planning_state(trip_doc) not in views.FINISHED_STATES:
        raise NotAllowed("The trip is still being planned.")
    status = views.booking_status_of(trip_doc)
    if status != "pending":
        raise NotAllowed(_not_pending_message(status))

    data = views.itinerary_data(trip_doc, itinerary)
    trip = trip_from_dict((data or {}).get("trip"))
    if data is None or trip is None:
        raise NotAllowed("There is no plan to book yet.")
    refusal = booking_agent.plan_refusal(data, trip, get_settings())
    if refusal is not None:
        if refusal.audit:
            await record_audit(
                db, "booking_refused", user_id=user_id, trip_id=trip_id, detail=refusal.reason[:300]
            )
        raise NotAllowed(refusal.reason)

    if not await trips_repo.claim_booking(db, trip_id, user_id):
        # Someone else claimed it between the read above and now: a double click.
        fresh = await trips_repo.get(db, trip_id)
        raise NotAllowed(_not_pending_message(views.booking_status_of(fresh or {})))
    await record_audit(
        db, "booking_requested", user_id=user_id, trip_id=trip_id, detail="the traveller pressed Book"
    )


async def run_booking_job(db: Any, travel: Any, recorder: rec.TripRecorder, trip_id: str, user_id: str) -> None:
    """Book the stored selection, record the outcome, and re-check the trip.

    Runs in the background after `begin_booking` claimed the state. Whatever happens, the trip
    never stays `booking`: an unexpected error becomes a failed booking whose confirmed records
    (if the provider did book before the error) still count.
    """
    started = asyncio.get_running_loop().time()
    result: AgentResult
    try:
        stored = await _load(db, trip_id)
        if stored is None:
            raise RuntimeError("the trip vanished")
        data = views.itinerary_data(stored.trip, stored.itinerary)
        itinerary_result = AgentResult(status="success", data=data)
        ctx = _context(
            6, [5], {5: itinerary_result}, db=db, trip_id=trip_id, user_id=user_id,
            text=views.source_text(stored.trip), travel=travel,
        )
        result = await asyncio.wait_for(
            booking_agent.run_booking(ctx, on_demand=True), timeout=booking_timeout()
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.warning("on_demand_booking_failed", trip_id=trip_id, error=type(exc).__name__)
        result = AgentResult(
            status="failed",
            warnings=["Booking stopped unexpectedly; nothing further was tried. Check the provider dashboard."],
        )

    try:
        await _finish_booking(db, recorder, trip_id, user_id, result, started)
    except Exception as exc:
        log.warning("on_demand_booking_record_failed", trip_id=trip_id, error=type(exc).__name__)
        await _release_booking(db, trip_id)
        return
    try:
        await refresh_trip(db, trip_id, user_id)
    except Exception as exc:  # the booking is recorded; only the re-check failed
        log.warning("on_demand_refresh_failed", trip_id=trip_id, error=type(exc).__name__)


async def _finish_booking(
    db: Any, recorder: rec.TripRecorder, trip_id: str, user_id: str, result: AgentResult, started: float
) -> None:
    outcome = await recorder.store_late_result(trip_id, user_id, "booking", result)
    confirmed = await bookings_repo.count_confirmed(db, trip_id)
    status = trips_repo.trip_status_for("completed", outcome)
    if confirmed and not status.startswith(("booked", "partially")):
        status = "booked" if outcome == "booked" or confirmed >= 2 else "partially_booked"
    await trips_repo.set_status(db, trip_id, status)
    await trips_repo.count_user_bookings(db, user_id, confirmed)
    await trips_repo.set_step_fields(
        db,
        trip_id,
        "booking",
        status="done" if result.status == "success" else "failed",
        finished_at=datetime.now(UTC),
        duration_ms=int((asyncio.get_running_loop().time() - started) * 1000),
        note=rec.step_note("booking", result),
        warnings=rec.step_warnings(result),
    )


async def _release_booking(db: Any, trip_id: str) -> None:
    """Last resort when even recording failed: the trip must not stay `booking`."""
    await trips_repo.set_booking_failed(db, trip_id, INTERRUPTED_NOTE)


async def recover_interrupted_bookings(db: Any) -> int:
    """After a restart: a trip left `booking` becomes what its confirmed records show.

    A leg that may already have been booked is never retried; the traveller is told to check.
    """
    fixed = 0
    for row in await trips_repo.trips_booking_in_progress(db):
        trip_id, user_id = str(row["_id"]), str(row.get("user_id") or "")
        try:
            rows = {b["kind"]: b for b in await bookings_repo.list_for_trip(db, trip_id)}
            confirmed = [k for k, b in rows.items() if b.get("status") == "confirmed"]
            itinerary = await itineraries_repo.get_for_trip(db, trip_id) or {}
            selection = itinerary.get("selection") or {}
            flight = selection.get("flight") or {}
            planned = [
                k
                for k, wanted in (
                    ("flight", bool(flight.get("outbound") and flight.get("inbound"))),
                    ("hotel", bool(selection.get("hotel"))),
                )
                if wanted
            ]
            if planned and all(k in confirmed for k in planned):
                outcome = "booked"
            elif confirmed:
                outcome = "partial"
            else:
                outcome = "failed"
            legs = {
                kind: {
                    "status": "booked" if kind in confirmed else ("failed" if kind in planned else "skipped"),
                    "message": None if kind in confirmed else INTERRUPTED_NOTE,
                }
                for kind in ("flight", "hotel")
            }
            await trips_repo.set_booking(
                db,
                trip_id,
                {
                    "status": outcome,
                    "sandbox": all(b.get("sandbox", True) is not False for b in rows.values()),
                    "flight_booking_id": str(rows["flight"]["_id"]) if "flight" in confirmed else None,
                    "hotel_booking_id": str(rows["hotel"]["_id"]) if "hotel" in confirmed else None,
                    "booked_at": None,
                    "notes": [] if outcome == "booked" else [INTERRUPTED_NOTE],
                    "legs": legs,
                },
            )
            status = "booked" if outcome == "booked" else ("partially_booked" if outcome == "partial" else "planned")
            await trips_repo.set_status(db, trip_id, status)
            await trips_repo.set_step_fields(
                db, trip_id, "booking", status="done", warnings=[] if outcome == "booked" else [INTERRUPTED_NOTE]
            )
            await refresh_trip(db, trip_id, user_id)
            fixed += 1
        except Exception as exc:
            log.warning("booking_recovery_failed", trip_id=trip_id, error=type(exc).__name__)
    return fixed

