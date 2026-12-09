"""`TripRecorder`: what the executor persists, and the only place that knows where it goes.

The executor used to write a workflow record, a task record per step, an event log and token
totals. It now tells the recorder what happened, and the recorder writes the *travel* result:

* the `trips` document: the request intake extracted, one compact record per planning step
  (key, status, attempts, timestamps, duration, a short note and warnings), the headline
  numbers, the booking summary, the verification result and the final state;
* the `itineraries` document: the options considered (a snapshot with the prices seen), the
  choices, the budget, the weather, the day-by-day plan, the notes, the numbered sources and
  the written answer.

The bookings themselves are written by the booking agent, in the same idempotent claim that
guards against double booking; the recorder only summarises them on the trip.

What is **not** written, by design: tokens, model names, prompts, claims, raw provider
payloads, tool-call logs, events. The in-memory `AgentResult` objects (claims, sources) keep
flowing between agents inside a run exactly as before; only what is persisted changed.

Task id to step key is fixed by the trip plan (`agentflow/travel/plan.py`):
1 understand, 2 flights, 3 hotels, 4 places, 5 itinerary, 6 booking, 7 verification, 8 answer.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from agentflow.agents.base import AgentResult, SourceRef, to_storable
from agentflow.agents.schemas import Plan, PlanTask
from agentflow.db.repositories import bookings as bookings_repo
from agentflow.db.repositories import itineraries as itineraries_repo
from agentflow.db.repositories import trips as trips_repo
from agentflow.db.repositories.users import get_by_id
from agentflow.llm.models import MODELS
from agentflow.logging import get_logger
from agentflow.travel.evidence import data_of_kind, stated_failure
from agentflow.travel.models import clean_style
from agentflow.travel.plan import STEP_BY_TASK_ID, STEP_TITLES, title_for_task  # noqa: F401
from agentflow.travel.text import clean as _clean

log = get_logger("agentflow.recorder")

CHECK_LABELS: dict[str, str] = {
    "has_material_to_verify": "There was something to verify",
    "sources_valid": "Every source is a real link",
    "upstream_ok": "No earlier step failed",
    "citations_resolve": "Every citation points to a listed source",
    "all_claims_cited": "Every fact has a source or a calculation",
    "calculations_consistent": "Every calculation re-checks",
    "claimed_actions_have_tool_results": "Every booking mentioned is confirmed in the booking record",
}

MAX_STEP_WARNINGS = 20
MAX_TRIP_WARNINGS = 200
NOTE_LIMIT = 240


def clean(text: Any, limit: int = 120) -> str:
    """`travel.text.clean`, and never a model's name: an error that happened to quote the
    model chain must not carry it into the database."""
    out = _clean(text, limit)
    for spec in MODELS:
        out = out.replace(spec.id, "the model")
    return out


def step_key_for(task: PlanTask | int) -> str | None:
    task_id = task if isinstance(task, int) else task.task_id
    return STEP_BY_TASK_ID.get(task_id)


# --- mapping agent payloads to stored shapes (pure) ----------------------------------------


def _number(value: Any) -> float | int | None:
    if isinstance(value, bool) or value is None:
        return None
    return value if isinstance(value, (int, float)) else None


def request_fields(trip: dict, places: dict | None = None) -> dict:
    """The intake result as the `request` block of a trip (minus `source_text`).

    `places` is what the destinations table added beside the trip: the origin's country
    and the destination's timezone.
    """
    places = places or {}
    return {
        "origin": {
            "city": trip.get("origin_city"),
            "iata": trip.get("origin_iata") or None,
            "country_code": (places.get("origin") or {}).get("country_code"),
        },
        "destination": {
            "city": trip.get("destination_city"),
            "iata": trip.get("destination_iata") or None,
            "country_code": trip.get("destination_country_code"),
            "lat": trip.get("destination_lat"),
            "lon": trip.get("destination_lon"),
            "timezone": (places.get("destination") or {}).get("timezone"),
        },
        "depart_date": trip.get("depart_date"),
        "return_date": trip.get("return_date"),
        "nights": trip.get("nights"),
        "travellers": trip.get("travellers"),
        "budget": {"amount": trip.get("budget"), "currency": trip.get("currency")},
        "interests": list(trip.get("interests") or []),
        "style": clean_style(trip.get("style")),
    }


def route_title(trip: dict) -> str | None:
    origin, destination = clean(trip.get("origin_city", ""), 60), clean(trip.get("destination_city", ""), 60)
    return f"{origin} → {destination}" if origin and destination else None


def headline_from(itinerary: dict) -> dict:
    """The extended-reference summary the trip list reads, from the itinerary payload."""
    flight = itinerary.get("flight") or {}
    outbound, inbound = flight.get("outbound"), flight.get("inbound")
    budget = itinerary.get("budget") or {}
    hotel = itinerary.get("hotel")

    summary: dict[str, Any] = {"flight": None, "hotel": None}
    if outbound or inbound:
        first = outbound or inbound
        summary["flight"] = {
            "airline": first.get("airline"),
            "outbound_departure": (outbound or {}).get("departure_time"),
            "return_departure": (inbound or {}).get("departure_time"),
            "total": budget.get("flights"),
            "currency": budget.get("currency"),
        }
    if hotel:
        summary["hotel"] = {
            "name": hotel.get("name"),
            "stars": hotel.get("stars"),
            "total": hotel.get("total_price"),
            "currency": hotel.get("currency"),
        }
    for key in ("spent", "remaining"):
        if _number(budget.get(key)) is not None:
            summary[key] = budget[key]
    if isinstance(budget.get("within_budget"), bool):
        summary["within_budget"] = budget["within_budget"]
    return summary


def source_documents(sources: list[SourceRef]) -> list[dict]:
    return [{"n": s.source_number, "title": s.title, "url": s.url} for s in sources]


def verification_document(data: Any) -> dict | None:
    """The verification report as the trip's `verification` block."""
    report = to_storable(data)
    if not isinstance(report, dict) or "checks" not in report:
        return None
    checks = report.get("checks") or {}
    issues = [str(i) for i in report.get("issues") or []]
    return {
        "passed": bool(checks) and all(checks.values()) and not issues,
        "checks": [
            {"key": key, "label": CHECK_LABELS.get(key, key), "passed": bool(passed)}
            for key, passed in checks.items()
        ],
        "issues": issues,
        "review": report.get("review"),
        "checked_at": datetime.now(UTC),
    }


def step_note(key: str, result: AgentResult) -> str | None:
    """One short line for the step. The answer's text is the document itself, not a note."""
    if result.status != "success":
        if not any(w for w in result.warnings):
            return None
        return clean(stated_failure(STEP_TITLES.get(key, key), result.warnings), NOTE_LIMIT) or None
    if key == "answer":
        count = len((result.data or {}).get("used_sources") or []) if isinstance(result.data, dict) else 0
        return f"Wrote your trip summary, citing {count} source{'s' if count != 1 else ''}."
    if key == "verification":
        report = verification_document(result.data)
        if report is None:
            return None
        failed = [c for c in report["checks"] if not c["passed"]]
        if not failed and not report["issues"]:
            return "All checks passed."
        return f"{len(failed)} check(s) failed, {len(report['issues'])} issue(s) found."
    return clean(result.summary, NOTE_LIMIT) or None


def step_warnings(result: AgentResult) -> list[str]:
    return [clean(w, 300) for w in result.warnings if w][:MAX_STEP_WARNINGS]


def leg_summary(leg: dict | None) -> dict:
    leg = leg or {}
    return {"status": leg.get("status", "skipped"), "message": clean(leg.get("message", ""), 300) or None}


# --- the recorder ---------------------------------------------------------------------------------


class _Run:
    """What the recorder remembers about one run between calls."""

    def __init__(self, user_id: str) -> None:
        self.user_id = user_id
        self.started = time.perf_counter()
        self.step_started: dict[str, float] = {}
        self.booking_outcome: str | None = None


class TripRecorder:
    """Writes a run's travel record. Safe to share between concurrent runs."""

    def __init__(self, db: Any) -> None:
        self.db = db
        self._runs: dict[str, _Run] = {}
        #: Failures while recording, newest last. Recording never fails a run; tests read this.
        self.errors: list[str] = []

    # --- helpers --------------------------------------------------------------------

    def _run(self, trip_id: str, user_id: str | None = None) -> _Run:
        run = self._runs.get(trip_id)
        if run is None:
            run = _Run(str(user_id or ""))
            self._runs[trip_id] = run
        elif user_id and not run.user_id:
            run.user_id = str(user_id)
        return run

    def _failed(self, where: str, exc: Exception) -> None:
        message = f"{where}: {type(exc).__name__}: {exc}"
        self.errors.append(message[:300])
        del self.errors[:-50]
        log.warning("recorder_failed", where=where, error=type(exc).__name__)

    # --- run lifecycle ------------------------------------------------------------------

    async def plan_ready(self, trip_id: str, user_id: str, plan: Plan, user_request: str) -> None:
        """The plan exists and the run starts: initialise the title and the eight steps."""
        run = self._run(trip_id, user_id)
        run.started = time.perf_counter()
        labels = {
            STEP_BY_TASK_ID[task.task_id]: task.description
            for task in plan.tasks
            if task.task_id in STEP_BY_TASK_ID
        }
        title = trips_repo.provisional_title(user_request)
        try:
            await trips_repo.begin_planning(
                self.db, trip_id, title=title if title != "New trip" else None, labels=labels
            )
        except Exception as exc:
            self._failed("plan_ready", exc)

    async def task_started(self, trip_id: str, task: PlanTask, attempt: int) -> None:
        key = step_key_for(task)
        if key is None:
            return
        run = self._run(trip_id)
        if attempt <= 1:
            run.step_started[key] = time.perf_counter()
        try:
            await trips_repo.step_started(self.db, trip_id, key, attempt=attempt)
        except Exception as exc:
            self._failed(f"task_started {key}", exc)

    async def task_retrying(self, trip_id: str, task: PlanTask, attempt: int, error: str) -> None:
        key = step_key_for(task)
        if key is None:
            return
        try:
            await trips_repo.step_retrying(self.db, trip_id, key, attempt=attempt, error=error)
        except Exception as exc:
            self._failed(f"task_retrying {key}", exc)

    async def task_finished(
        self, trip_id: str, user_id: str, task: PlanTask, result: AgentResult, *, attempts: int | None = None
    ) -> None:
        """A task ended: record its step, then store what it found."""
        key = step_key_for(task)
        if key is None:
            return
        run = self._run(trip_id, user_id)
        began = run.step_started.pop(key, None)
        duration = int((time.perf_counter() - began) * 1000) if began is not None else None
        try:
            await trips_repo.step_finished(
                self.db,
                trip_id,
                key,
                status="done" if result.status == "success" else "failed",
                note=step_note(key, result),
                warnings=step_warnings(result),
                attempts=attempts,
                duration_ms=duration,
            )
        except Exception as exc:
            self._failed(f"step_finished {key}", exc)
        try:
            await self._store(trip_id, run, key, result)
        except Exception as exc:
            self._failed(f"store {key}", exc)

    async def finish(
        self, trip_id: str, user_id: str | None, *, state: str, warnings: list[str]
    ) -> None:
        """The run is over: final state, trip status, duration, warnings and user counters."""
        run = self._runs.pop(trip_id, None)
        duration = int((time.perf_counter() - run.started) * 1000) if run is not None else None
        try:
            confirmed = await bookings_repo.count_confirmed(self.db, trip_id)
            outcome = run.booking_outcome if run is not None else None
            status = trips_repo.trip_status_for(state, outcome)
            if confirmed and not status.startswith(("booked", "partially")):
                # Real reservations exist whatever else went wrong (a crash after booking,
                # a cancel that arrived late): the trip must say so.
                status = "booked" if outcome == "booked" or confirmed >= 2 else "partially_booked"
            await trips_repo.finalise(
                self.db,
                trip_id,
                state=state,
                status=status,
                duration_ms=duration,
                warnings=[clean(w, 500) for w in warnings][:MAX_TRIP_WARNINGS],
                confirmed_bookings=confirmed,
            )
        except Exception as exc:
            self._failed("finish", exc)

    async def finish_without_running(self, trip_id: str, state: str, reason: str) -> None:
        """A run that never reached the executor (a planning failure) ends here."""
        if state not in trips_repo.PLANNING_STATES or state in trips_repo.ACTIVE_STATES:
            state = "failed"
        await self.finish(trip_id, None, state=state, warnings=[reason])

    # --- storing what a task found -----------------------------------------------------------

    async def _store(self, trip_id: str, run: _Run, key: str, result: AgentResult) -> None:
        if result.status != "success":
            if key == "booking":
                run.booking_outcome = "failed"
                await trips_repo.set_booking(
                    self.db,
                    trip_id,
                    {
                        "status": "failed",
                        "sandbox": True,
                        "flight_booking_id": None,
                        "hotel_booking_id": None,
                        "booked_at": None,
                        "notes": [clean(w, 300) for w in result.warnings[:3]],
                    },
                )
            return

        sources = source_documents(result.sources)
        upsert = itineraries_repo.upsert_for_trip
        data = result.data

        if key == "understand":
            found = data_of_kind(result, "trip")
            if found is None:
                return
            trip = found.get("trip") or {}
            await trips_repo.set_request(
                self.db, trip_id, request_fields(trip, found.get("places")), title=route_title(trip)
            )
            await upsert(self.db, trip_id, run.user_id, {"currency": trip.get("currency")}, sources=sources)

        elif key == "flights":
            found = data_of_kind(result, "flights")
            if found is None:
                return
            await upsert(
                self.db,
                trip_id,
                run.user_id,
                {
                    "options.flights": {
                        "outbound": found.get("outbound") or [],
                        "inbound": found.get("inbound") or [],
                        "bookable": found.get("bookable"),
                    }
                },
                sources=sources,
            )

        elif key == "hotels":
            found = data_of_kind(result, "hotels")
            if found is None:
                return
            await upsert(
                self.db, trip_id, run.user_id, {"options.hotels": found.get("options") or []}, sources=sources
            )

        elif key == "places":
            found = data_of_kind(result, "places")
            if found is None:
                return
            await upsert(
                self.db,
                trip_id,
                run.user_id,
                {
                    "options.places": {"food": found.get("food") or [], "sights": found.get("sights") or []},
                    "weather": found.get("weather") or [],
                },
                sources=sources,
            )

        elif key == "itinerary":
            found = data_of_kind(result, "itinerary")
            if found is None:
                return
            budget = found.get("budget") or {}
            fields: dict[str, Any] = {
                "selection": {"flight": found.get("flight"), "hotel": found.get("hotel")},
                "budget": budget,
                "days": found.get("days") or [],
                "weather": found.get("weather") or [],
                "notes": [str(n) for n in found.get("notes") or []],
            }
            if budget.get("currency"):
                fields["currency"] = budget["currency"]
            await upsert(self.db, trip_id, run.user_id, fields, sources=sources)
            await trips_repo.set_headline(self.db, trip_id, headline_from(found))

        elif key == "booking":
            await self._store_booking(trip_id, run, result)

        elif key == "verification":
            document = verification_document(data)
            if document is not None:
                await trips_repo.set_verification(self.db, trip_id, document)

        elif key == "answer":
            await upsert(
                self.db, trip_id, run.user_id, {"summary_markdown": result.summary}, sources=sources
            )

    async def store_late_result(
        self, trip_id: str, user_id: str, key: str, result: AgentResult
    ) -> str | None:
        """Record a step result produced after the run (the traveller pressed Book).

        Writes what the pipeline would have written for that step (for `booking`: `trips.booking`
        and the travellers) and returns the booking outcome (`booked | partial | skipped | failed`).
        """
        run = _Run(str(user_id))
        await self._store(trip_id, run, key, result)
        return run.booking_outcome

    async def _store_booking(self, trip_id: str, run: _Run, result: AgentResult) -> None:
        found = data_of_kind(result, "booking")
        if found is None:
            return
        outcome = (
            found.get("status")
            if found.get("status") in ("booked", "partial", "skipped", "failed", "pending")
            else "failed"
        )
        run.booking_outcome = outcome

        rows = {row["kind"]: row for row in await bookings_repo.list_for_trip(self.db, trip_id)}
        confirmed = {kind: row for kind, row in rows.items() if row.get("status") == "confirmed"}
        booked_times = [row["booked_at"] for row in confirmed.values() if row.get("booked_at")]
        legs = {"flight": leg_summary(found.get("flight")), "hotel": leg_summary(found.get("hotel"))}
        # When something was not booked, why comes first: the read side shows the first note as
        # the reason for a skipped or failed leg. A fully booked trip keeps only its own notes.
        reasons = (
            []
            if outcome in ("booked", "pending")
            else [legs[k]["message"] for k in ("flight", "hotel") if legs[k]["status"] != "booked" and legs[k]["message"]]
        )
        notes = list(dict.fromkeys(reasons + [clean(n, 300) for n in found.get("notes") or []]))
        await trips_repo.set_booking(
            self.db,
            trip_id,
            {
                "status": outcome,
                "sandbox": bool(found.get("sandbox", True)),
                "flight_booking_id": str(confirmed["flight"]["_id"]) if "flight" in confirmed else None,
                "hotel_booking_id": str(confirmed["hotel"]["_id"]) if "hotel" in confirmed else None,
                "booked_at": max(booked_times) if booked_times else None,
                "notes": notes,
                "legs": legs,
            },
        )

        # Who travels, from the reservation itself. The lead's email is the account's own.
        source = next((row for row in (rows.get("flight"), rows.get("hotel")) if row and row.get("travellers")), None)
        if source is not None:
            lead_email = None
            account = await get_by_id(self.db, run.user_id) if run.user_id else None
            if account:
                lead_email = account.get("email")
            travellers = []
            for position, person in enumerate(source["travellers"]):
                lead = position == 0
                travellers.append(
                    {
                        "role": "lead" if lead else "companion",
                        "given_name": person.get("given_name", ""),
                        "family_name": person.get("family_name", ""),
                        "email": lead_email if lead and not person.get("is_placeholder") else None,
                        "is_placeholder": bool(person.get("is_placeholder")),
                    }
                )
            await trips_repo.set_travellers(self.db, trip_id, travellers)
