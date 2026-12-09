"""The final answer for a trip: deterministic Markdown, no model.

Everything in the answer is read from the structured results of the tasks
before it, so a price, a date or a booking reference can only appear if a tool
returned it. A model asked to "write up the plan" can round a price, drop a
warning, or announce a booking that never happened; this cannot.

Gaps are stated where they occur ("Hotel search failed: ..."), never smoothed
over. A booking is described only from the booking task's result, and only
after confirming that a `confirmed` booking record of that kind exists for the
trip.

Citations are the source numbers of the tasks that retrieved each fact
(`[201]` for a flight, `[301]` for a hotel), so a reader can follow a figure to
its page. The Sources section lists only the numbers the text actually cites.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from agentflow.agents.base import AgentContext, AgentResult, Claim, SourceRef
from agentflow.agents.flights import _claim_text as flight_claim_text
from agentflow.agents.flights import as_legs
from agentflow.agents.hotels import as_hotels, hotel_claim_text
from agentflow.agents.places import as_places, as_weather, place_claim_text, weather_claim_text
from agentflow.db.repositories import bookings as booking_repo
from agentflow.travel.plan import title_for_task
from agentflow.travel.evidence import data_of_kind, stated_failure, trip_from_dict
from agentflow.travel.models import STYLE_LABELS, FlightLeg, HotelOption, Place, clean_style
from agentflow.travel.text import (
    amount,
    safe_md,
    fmt_date,
    fmt_duration,
    hhmm,
    money,
    stops_label,
)

_FAILED_PREFIX = re.compile(r"^failed after \d+ attempt\(s\):\s*", re.I)
_TASK_LABELS = {2: "Flight search", 3: "Hotel search", 4: "Places and weather"}
MAX_ALTERNATIVES = 3

#: One plain sentence per travel style, said in the Budget section of the answer.
STYLE_SENTENCES = {
    "cheapest": "Cheapest: the lowest-priced flights and hotel available.",
    "balanced": "Budget-friendly: good value, keeping room in the budget for food and activities.",
    "luxury": "Luxury: the best flights and hotel the budget allows.",
}


class _Citations:
    """Maps a fact to the source number of the task that retrieved it."""

    def __init__(self, ctx: AgentContext) -> None:
        self.used: set[int] = set()
        self._by_text: dict[str, int] = {}
        # The retrieving tasks only: the itinerary re-lists the same facts under
        # its own numbers, and the original page is the better citation.
        for task_id, result in sorted(ctx.dependency_results.items()):
            if data_of_kind(result, "itinerary") is not None:
                continue
            for claim in result.claims:
                if claim.source_number is not None:
                    self._by_text.setdefault(claim.text, claim.source_number)

    def mark(self, text: str | None) -> str:
        """` [201]` for the fact, or an empty string when it has no source."""
        number = self._by_text.get(text or "")
        if number is None:
            return ""
        self.used.add(number)
        return f" [{number}]"

    def mark_prefix(self, prefix: str) -> str:
        for text, number in self._by_text.items():
            if text.startswith(prefix):
                self.used.add(number)
                return f" [{number}]"
        return ""


def _reason(result: AgentResult) -> str:
    text = "; ".join(w for w in result.warnings if w) or "no further detail"
    return _FAILED_PREFIX.sub("", text)


def _day_name(iso: str) -> str:
    try:
        d = date.fromisoformat(iso)
    except (TypeError, ValueError):
        return iso
    return f"{d:%a} {d.day} {d:%b}"


def _notes(lines: list[str]) -> list[str]:
    return [f"_Note: {safe_md(line, 300)}_" for line in lines]


# --- sections ---------------------------------------------------------------------------


def _leg_line(label: str, leg: FlightLeg, cite: _Citations) -> str:
    return (
        f"- **{label}:** {safe_md(leg.airline, 40)} {safe_md(leg.flight_number, 12)}, "
        f"{leg.origin} → {leg.destination}, {_day_name(leg.departure_time[:10])}, "
        f"departs {hhmm(leg.departure_time)}, arrives {hhmm(leg.arrival_time)}, "
        f"{stops_label(leg.stops)}"
        + (f", {fmt_duration(leg.duration_minutes)}" if leg.duration_minutes else "")
        + f", {amount(leg.currency, leg.price)} per person"
        + cite.mark(flight_claim_text(leg))
    )


def _flights_section(
    itinerary: dict,
    flights: dict | None,
    flights_result: AgentResult | None,
    failures: dict[int, AgentResult],
    cite: _Citations,
) -> list[str]:
    lines = ["## Flights"]
    chosen = itinerary.get("flight") or {}
    out_leg = as_legs([chosen["outbound"]]) if chosen.get("outbound") else []
    in_leg = as_legs([chosen["inbound"]]) if chosen.get("inbound") else []

    if out_leg:
        lines.append(_leg_line("Outbound", out_leg[0], cite))
    if in_leg:
        lines.append(_leg_line("Return", in_leg[0], cite))

    if not out_leg and not in_leg:
        if 2 in failures:
            lines.append(safe_md(stated_failure("Flight search", failures[2].warnings), 400))
        else:
            lines.append("No flights could be priced in the trip's currency.")
    elif not out_leg or not in_leg:
        missing = "return" if out_leg else "outbound"
        lines.append(f"The {missing} flight could not be found, so only one direction is shown.")

    if flights:
        for key, label in (("outbound", "outbound"), ("inbound", "return")):
            chosen_leg = (out_leg if key == "outbound" else in_leg)
            others = [
                leg
                for leg in as_legs(flights.get(key))
                if not chosen_leg or leg.to_dict() != chosen_leg[0].to_dict()
            ][:MAX_ALTERNATIVES]
            if others:
                lines.append(f"- Other {label} options:")
                for leg in others:
                    lines.append(
                        f"  - {safe_md(leg.airline, 40)} {safe_md(leg.flight_number, 12)}, "
                        f"departs {hhmm(leg.departure_time)}, {stops_label(leg.stops)}, "
                        f"{amount(leg.currency, leg.price)} per person"
                        + cite.mark(flight_claim_text(leg))
                    )
        bookable = flights.get("bookable")
        lines.append(
            "- Sandbox booking availability: "
            + {True: "offers exist for this route.", False: "no offers exist for this route.", None: "not checked."}[
                bookable if bookable in (True, False) else None
            ]
        )
    if flights_result is not None:
        lines += _notes(flights_result.warnings)
    return lines


def _hotel_line(hotel: HotelOption, nights: int, cite: _Citations) -> str:
    bits = []
    if hotel.stars:
        bits.append(f"{hotel.stars:g} stars")
    if hotel.rating is not None:
        bits.append(f"guest rating {hotel.rating:g}/10")
    if hotel.board:
        bits.append(safe_md(hotel.board, 40).lower())
    if hotel.refundable is True:
        bits.append("refundable")
    elif hotel.refundable is False:
        bits.append("non-refundable")
    extra = f" ({', '.join(bits)})" if bits else ""
    return (
        f"**{safe_md(hotel.name, 80)}**{extra}, {safe_md(hotel.address, 100)}: "
        f"{amount(hotel.currency, hotel.total_price)} for {nights} night{'s' if nights != 1 else ''}"
        + cite.mark(hotel_claim_text(hotel, nights))
    )


def _hotel_section(
    itinerary: dict,
    hotels: dict | None,
    hotels_result: AgentResult | None,
    failures: dict[int, AgentResult],
    nights: int,
    cite: _Citations,
) -> list[str]:
    lines = ["## Hotel"]
    chosen = as_hotels([itinerary["hotel"]]) if itinerary.get("hotel") else []
    if chosen:
        lines.append(_hotel_line(chosen[0], nights, cite))
    elif 3 in failures:
        lines.append(safe_md(stated_failure("Hotel search", failures[3].warnings), 400))
    else:
        lines.append("No hotel could be priced in the trip's currency.")

    if hotels:
        chosen_id = chosen[0].offer_id if chosen else None
        others = [h for h in as_hotels(hotels.get("options")) if h.offer_id != chosen_id][:MAX_ALTERNATIVES]
        if others:
            lines.append("- Other options:")
            for hotel in others:
                lines.append(f"  - {_hotel_line(hotel, nights, cite)}")
    if hotels_result is not None:
        lines += _notes(hotels_result.warnings)
    return lines


def _budget_section(budget: dict | None, trip: Any) -> list[str]:
    lines = ["## Budget"]
    if not budget:
        return lines + ["No budget could be calculated."]
    style_line = STYLE_SENTENCES[clean_style(getattr(trip, "style", None))]
    cur = budget.get("currency", trip.currency)
    lines += [
        "| Item | Amount |",
        "| --- | --- |",
        f"| Total budget | {amount(cur, budget['total_budget'])} |",
        f"| Flights ({trip.travellers} traveller{'s' if trip.travellers != 1 else ''}) | {amount(cur, budget['flights'])} |",
        f"| Hotel ({trip.nights} night{'s' if trip.nights != 1 else ''}) | {amount(cur, budget['hotel'])} |",
        f"| Spent | {amount(cur, budget['spent'])} |",
        f"| Remaining | {amount(cur, budget['remaining'])} |",
        f"| Daily allowance ({trip.days} days) | {amount(cur, budget['daily_allowance'])} |",
    ]
    if budget.get("within_budget"):
        lines.append("The plan is within budget. The daily allowance is what is left for food, local transport and activities.")
    else:
        lines.append(
            f"**Over budget** by {amount(cur, abs(float(budget['remaining'])))}. "
            "Nothing is booked for a plan over budget."
        )
    lines.append(style_line)
    lines.append("Every figure above is calculated from the cited prices.")
    return lines


def _day_sections(
    itinerary: dict, cite: _Citations, flight_marks: dict[str, str], hotel_mark: str
) -> list[str]:
    lines = ["## Day-by-day plan"]
    days = itinerary.get("days") or []
    if not days:
        return lines + ["No day-by-day plan could be built."]

    total = len(days)
    for entry in days:
        lines.append(f"### Day {entry['day']} — {entry['date']} — {safe_md(entry.get('title'), 100)}")
        weather = entry.get("weather")
        if weather:
            rain = (
                f", {weather['precipitation_probability']}% chance of rain"
                if weather.get("precipitation_probability") is not None
                else ""
            )
            lines.append(
                f"_Weather: {weather['temp_min_c']:g} to {weather['temp_max_c']:g} °C{rain}_"
            )
        for item in entry.get("items") or []:
            slot = str(item.get("slot", "")).capitalize()
            title = safe_md(item.get("title"), 120)
            note = safe_md(item.get("note"), 200)
            mark = ""
            if item.get("kind") == "flight":
                mark = flight_marks["outbound" if entry["day"] == 1 else "inbound"] if total else ""
            elif item.get("kind") == "hotel":
                mark = hotel_mark
            elif item.get("place"):
                place = as_places([item["place"]])
                mark = cite.mark(place_claim_text(place[0])) if place else ""
            lines.append(f"- **{slot}:** {title}" + (f". {note}" if note else "") + mark)
    return lines


def _weather_section(
    itinerary: dict, places_result: AgentResult | None, failures: dict[int, AgentResult], cite: _Citations
) -> list[str]:
    lines = ["## Weather"]
    days = as_weather(itinerary.get("weather"))
    if not days:
        if 4 in failures:
            return lines + [safe_md(stated_failure("Places and weather search", failures[4].warnings), 400)]
        return lines + ["No weather data was available for these dates."]
    lines += ["| Date | Low | High | Rain chance |", "| --- | --- | --- | --- |"]
    for d in days:
        rain = f"{d.precipitation_probability}%" if d.precipitation_probability is not None else "n/a"
        lines.append(f"| {d.date} | {d.temp_min_c:g} °C | {d.temp_max_c:g} °C | {rain} |")
    basis = (
        "These are forecasts."
        if all(d.is_forecast for d in days)
        else "These are typical conditions from last year; no live forecast exists that far ahead."
    )
    lines.append(basis + cite.mark(weather_claim_text(days)))
    return lines


async def _booking_confirmed(ctx: AgentContext, kind: str) -> bool:
    """True when the trip has a confirmed `bookings` record of this kind."""
    if ctx.db is None or not ctx.workflow_id:
        return False
    record = await booking_repo.get(ctx.db, ctx.workflow_id, kind)
    return bool(record and record.get("status") == "confirmed")


async def _bookings_section(
    ctx: AgentContext,
    booking: dict | None,
    booking_result: AgentResult | None,
    cite: _Citations,
) -> list[str]:
    lines = ["## Bookings"]
    if booking is not None and booking.get("status") == "pending":
        # Review before booking: nothing was booked, and nothing is claimed.
        return lines + ["Not booked yet. Review the plan, then book it when you are happy."]
    if booking is None:
        reason = _reason(booking_result) if booking_result is not None else "the booking step did not run"
        return lines + [f"No bookings were made: {safe_md(reason, 300)}."]

    sandbox = bool(booking.get("sandbox"))
    status = booking.get("status")
    if sandbox:
        lines.append("**SANDBOX** — these are test bookings with the providers' sandboxes; no real money moved and no real tickets or rooms exist.")

    flight = booking.get("flight") or {}
    hotel = booking.get("hotel") or {}

    if flight.get("status") == "booked":
        if await _booking_confirmed(ctx, "flight"):
            lines.append(
                f"- **Flight: booked.** Reference {flight.get('reference')} (order {flight.get('order_id')})"
                + (f", {amount(flight['currency'], flight['total_amount'])} in the sandbox" if flight.get("total_amount") is not None and flight.get("currency") else "")
                + cite.mark_prefix("Booked flight")
            )
        else:
            lines.append("- **Flight: unconfirmed.** The booking step reported a booking, but no confirmed booking record exists for it, so it is not treated as booked.")
    else:
        lines.append(f"- **Flight: {flight.get('status', 'skipped')}.** {safe_md(flight.get('message'), 300)}")

    if hotel.get("status") == "booked":
        if await _booking_confirmed(ctx, "hotel"):
            lines.append(
                f"- **Hotel: booked.** {safe_md(hotel.get('hotel_name'), 80)}, {hotel.get('checkin')} to "
                f"{hotel.get('checkout')}, confirmation code {hotel.get('confirmation_code')}"
                + cite.mark_prefix("Booked hotel")
            )
        else:
            lines.append("- **Hotel: unconfirmed.** The booking step reported a booking, but no confirmed booking record exists for it, so it is not treated as booked.")
    else:
        lines.append(f"- **Hotel: {hotel.get('status', 'skipped')}.** {safe_md(hotel.get('message'), 300)}")

    if status == "partial":
        lines.append("**Only part of the trip was booked.** Check the failed item above before relying on this plan.")
    for note in booking.get("notes") or []:
        lines.append(f"- {safe_md(note, 200)}")
    return lines


# --- the answer's common parts -----------------------------------------------------------------


def _collect_unverified(ctx: AgentContext) -> list[Claim]:
    unverified: list[Claim] = []
    for result in ctx.dependency_results.values():
        for claim in result.claims:
            if claim.source_number is None and not claim.calculation:
                unverified.append(claim)
        report = result.data
        if report is not None and hasattr(report, "unverified_claims"):
            unverified.extend(report.unverified_claims)
    # De-duplicate on text, preserving order.
    seen: set[str] = set()
    unique: list[Claim] = []
    for claim in unverified:
        if claim.text not in seen:
            seen.add(claim.text)
            unique.append(claim)
    return unique


def _collect_warnings(ctx: AgentContext) -> list[str]:
    warnings: list[str] = []
    for task_id, result in sorted(ctx.dependency_results.items()):
        if result.status != "success":
            warnings.append(f"{title_for_task(task_id)} could not be completed; the plan may be incomplete.")
        report: Any = result.data
        if report is not None and hasattr(report, "issues"):
            for issue in report.issues:
                warnings.append(f"Verification: {issue}")
    return warnings


def _compose(
    answer: str, sources: list[SourceRef], unverified: list[Claim], missing: list[str]
) -> str:
    """The answer, then its Sources, then what is unverified, then what is not established."""
    parts = [answer.strip()]

    if sources:
        lines = [f"- [{s.source_number}] {s.title} — {s.url}" for s in sources]
        parts.append("## Sources\n" + "\n".join(lines))

    if unverified:
        lines = [f"- {c.text}" for c in unverified]
        parts.append(
            "## Unverified claims\n"
            "These could not be traced to a source or a calculation:\n"
            + "\n".join(lines)
        )

    if missing:
        parts.append("## Not established\n" + "\n".join(f"- {m}" for m in missing))

    return "\n\n".join(p for p in parts if p)


# --- the agent ---------------------------------------------------------------------------


def _is_itinerary(result: AgentResult) -> bool:
    return data_of_kind(result, "itinerary") is not None


async def run_travel_response(ctx: AgentContext) -> AgentResult:
    results = ctx.dependency_results
    itinerary: dict | None = None
    flights = hotels = booking = None
    flights_result = hotels_result = places_result = booking_result = None
    verification: AgentResult | None = None
    for task_id, result in sorted(results.items()):
        itinerary = itinerary or data_of_kind(result, "itinerary")
        if data_of_kind(result, "flights") is not None:
            flights, flights_result = data_of_kind(result, "flights"), result
        if data_of_kind(result, "hotels") is not None:
            hotels, hotels_result = data_of_kind(result, "hotels"), result
        if data_of_kind(result, "places") is not None:
            places_result = result
        if data_of_kind(result, "booking") is not None:
            booking, booking_result = data_of_kind(result, "booking"), result
        elif result.status != "success" and task_id == 6:
            booking_result = result
        if hasattr(result.data, "issues"):
            verification = result

    if itinerary is None:  # unreachable from the executor; defensive
        return AgentResult(status="failed", warnings=["There is no itinerary to write up."])

    trip = trip_from_dict(itinerary.get("trip"))
    if trip is None:
        return AgentResult(status="failed", warnings=["The itinerary has no readable trip."])

    failures = {
        task_id: result
        for task_id, result in results.items()
        if result.status != "success" and task_id in _TASK_LABELS
    }
    cite = _Citations(ctx)
    budget = itinerary.get("budget")

    chosen = itinerary.get("flight") or {}
    flight_marks = {
        "outbound": cite.mark(flight_claim_text(as_legs([chosen["outbound"]])[0]))
        if chosen.get("outbound") and as_legs([chosen["outbound"]])
        else "",
        "inbound": cite.mark(flight_claim_text(as_legs([chosen["inbound"]])[0]))
        if chosen.get("inbound") and as_legs([chosen["inbound"]])
        else "",
    }
    hotel_chosen = as_hotels([itinerary["hotel"]]) if itinerary.get("hotel") else []
    hotel_mark = cite.mark(hotel_claim_text(hotel_chosen[0], trip.nights)) if hotel_chosen else ""

    # --- the document ---------------------------------------------------------------
    parts: list[list[str]] = []
    parts.append(
        [f"# {safe_md(trip.origin_city, 60)} → {safe_md(trip.destination_city, 60)}: {trip.days}-day trip"]
    )

    summary = [
        "## Summary",
        f"- **Trip:** {safe_md(trip.origin_city, 60)} to {safe_md(trip.destination_city, 60)}, "
        f"{fmt_date(trip.depart_date)} to {fmt_date(trip.return_date)} "
        f"({trip.nights} night{'s' if trip.nights != 1 else ''}) for {trip.travellers} "
        f"traveller{'s' if trip.travellers != 1 else ''}.",
    ]
    if budget:
        cur = budget["currency"]
        if budget.get("within_budget"):
            summary.append(
                f"- **Cost:** {amount(cur, budget['spent'])} of {amount(cur, budget['total_budget'])} "
                f"for flights and hotel, leaving {amount(cur, budget['remaining'])} "
                f"({amount(cur, budget['daily_allowance'])} a day) for everything else."
            )
        else:
            summary.append(
                f"- **Cost:** {amount(cur, budget['spent'])} against a budget of "
                f"{amount(cur, budget['total_budget'])}: **over budget** by "
                f"{amount(cur, abs(float(budget['remaining'])))}."
            )
    if trip.interests:
        summary.append(f"- **Interests:** {', '.join(trip.interests)}.")
    summary.append(f"- **Travel style:** {STYLE_LABELS[clean_style(trip.style)]}.")
    if booking is not None:
        summary.append(
            "- **Bookings:** "
            + {
                "booked": "the flight and hotel are booked" + (" in the sandbox (no money moved)." if booking.get("sandbox") else "."),
                "partial": "only part of the trip is booked; see Bookings.",
                "failed": "booking failed; nothing is booked.",
                "skipped": "nothing was booked; see Bookings.",
                "pending": "not booked yet; review the plan, then book it when you are happy.",
            }.get(booking.get("status"), "see Bookings.")
        )
    parts.append(summary)

    parts.append(_flights_section(itinerary, flights, flights_result, failures, cite))
    parts.append(_hotel_section(itinerary, hotels, hotels_result, failures, trip.nights, cite))
    parts.append(_budget_section(budget, trip))
    parts.append(_day_sections(itinerary, cite, flight_marks, hotel_mark))
    parts.append(_weather_section(itinerary, places_result, failures, cite))
    parts.append(await _bookings_section(ctx, booking, booking_result, cite))

    # The itinerary's own caveats (a fallback arrangement, an over-budget plan, a
    # hotel chosen only because nothing fit). They live under Summary rather than
    # a heading of their own, and only if the sections above have not said it.
    rendered = "\n".join("\n".join(section) for section in parts).lower()
    caveats = [
        safe_md(note, 300)
        for note in itinerary.get("notes") or []
        if safe_md(note, 300).lower() not in rendered and not note.startswith("Weather for")
    ]
    summary.extend(f"- **Note:** {caveat}" for caveat in caveats)

    answer = "\n\n".join("\n".join(section) for section in parts)

    # --- what the plan could not establish ------------------------------------------------
    missing: list[str] = []
    for task_id, result in sorted(failures.items()):
        missing.append(safe_md(stated_failure(_TASK_LABELS[task_id], result.warnings), 400))
    if verification is None or verification.status != "success":
        missing.append("Verification did not complete, so the figures were not independently re-checked.")

    all_sources = {s.source_number: s for s in ctx.dependency_sources()}
    sources: list[SourceRef] = [all_sources[n] for n in sorted(cite.used) if n in all_sources]

    unverified: list[Claim] = _collect_unverified(ctx)
    warnings = _collect_warnings(ctx)
    if unverified:
        warnings.append(f"{len(unverified)} statement(s) in the trip summary could not be traced to a source.")

    return AgentResult(
        status="success",
        summary=_compose(answer, sources, unverified, missing),
        claims=[Claim(text=c.text, source_number=c.source_number, verified=False) for c in unverified],
        sources=sources,
        warnings=warnings,
        data={"missing": missing, "used_sources": sorted(cite.used)},
    )
