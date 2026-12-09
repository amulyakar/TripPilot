"""Plumbing every travel agent needs: calling providers, numbering sources,
and finding the trip.

Source numbers are `task_id * 100 + i` (i from 1). The engine merges sources
by number across tasks, so two parallel tasks both numbering from 1 would
overwrite each other's citations. `SourceBook` is the one place that rule is
applied.
"""

from __future__ import annotations

import dataclasses
import re
from typing import Any

from agentflow.agents.base import AgentContext, AgentResult, SourceRef
from agentflow.db.repositories import trips as trips_repo
from agentflow.logging import get_logger
from agentflow.travel.models import ProviderResponse, TripRequest, clean_style

log = get_logger("agentflow.travel")

#: Highest `i` in `task_id * 100 + i`. A hundred sources per task is far more
#: than any travel task produces; the cap only protects the numbering scheme.
MAX_SOURCES_PER_TASK = 99


class SourceBook:
    """Allocates source numbers for one task and de-duplicates by URL."""

    def __init__(self, task_id: int) -> None:
        self.task_id = task_id
        self.sources: list[SourceRef] = []
        self._by_key: dict[tuple[str, str], int] = {}

    def add(self, url: str, title: str) -> int | None:
        """Register a source and return its number.

        The same page with the same title is one source (both flight directions
        searched on one page, say). The same URL under a different title is a
        different source: two venues that share a map link must not be cited
        under each other's name.
        """
        if not url or not url.startswith(("http://", "https://")):
            return None
        existing = self._by_key.get((url, title))
        if existing is not None:
            return existing
        if len(self.sources) >= MAX_SOURCES_PER_TASK:
            return None
        number = self.task_id * 100 + len(self.sources) + 1
        self.sources.append(SourceRef(number, title, url))
        self._by_key[(url, title)] = number
        return number

    def number_for(self, url: str, title: str) -> int | None:
        return self._by_key.get((url, title))


# --- providers ------------------------------------------------------------------


def provider_problem(provider: Any, label: str) -> str | None:
    """Why a provider cannot be used, or None when it can."""
    if provider is None:
        return f"{label} is not available, so it was skipped."
    try:
        usable = provider.available()
    except Exception:  # a fake or a buggy client must not take the task down
        usable = False
    if not usable:
        return f"{label} is not available right now, so it was skipped."
    return None


async def call_provider(awaitable: Any, label: str) -> ProviderResponse:
    """Await a provider call. Providers must not raise; if one does, say so."""
    try:
        response = await awaitable
    except Exception as exc:
        log.warning("provider_raised", provider=label, error=type(exc).__name__)
        return ProviderResponse(
            ok=False, warnings=[f"{label} failed unexpectedly ({type(exc).__name__})."]
        )
    if not isinstance(response, ProviderResponse):
        return ProviderResponse(ok=False, warnings=[f"{label} returned an unreadable response."])
    return response


def failure_reason(response: ProviderResponse, label: str) -> str:
    """One readable sentence for a failed provider call."""
    detail = "; ".join(w for w in response.warnings if w) or "no further detail"
    return f"{label} failed: {detail}"


# --- reading upstream results -----------------------------------------------------


def _trip_fields() -> set[str]:
    return {f.name for f in dataclasses.fields(TripRequest)}


def trip_from_dict(raw: Any) -> TripRequest | None:
    """Rebuild a TripRequest from its `to_dict()` form (which adds `nights`)."""
    if not isinstance(raw, dict):
        return None
    try:
        values = {k: v for k, v in raw.items() if k in _trip_fields()}
        return TripRequest(**values)
    except (TypeError, ValueError):
        return None


def trip_from_request(request: Any) -> TripRequest | None:
    """Rebuild a TripRequest from the `request` block stored on a trip document."""
    if not isinstance(request, dict):
        return None
    origin = request.get("origin") or {}
    destination = request.get("destination") or {}
    budget = request.get("budget") or {}
    try:
        return TripRequest(
            origin_city=origin["city"],
            origin_iata=origin.get("iata") or "",
            destination_city=destination["city"],
            destination_iata=destination.get("iata") or "",
            depart_date=request["depart_date"],
            return_date=request["return_date"],
            travellers=int(request["travellers"]),
            budget=float(budget["amount"]),
            currency=budget.get("currency") or "INR",
            interests=list(request.get("interests") or []),
            destination_lat=destination.get("lat"),
            destination_lon=destination.get("lon"),
            destination_country_code=destination.get("country_code"),
            style=clean_style(request.get("style")),
        )
    except (KeyError, TypeError, ValueError):
        return None


def data_of_kind(result: AgentResult | None, kind: str) -> dict | None:
    """`result.data` if it is a dict of the given kind."""
    if result is None:
        return None
    data = result.data
    if isinstance(data, dict) and data.get("kind") == kind:
        return data
    return None


def find_result(ctx: AgentContext, kind: str) -> tuple[int | None, AgentResult | None]:
    """The first upstream result whose payload has this kind (direct deps first)."""
    for pool in (ctx.dependency_results, ctx.upstream_results):
        for task_id in sorted(pool):
            if data_of_kind(pool[task_id], kind) is not None:
                return task_id, pool[task_id]
    return None, None


async def get_trip(ctx: AgentContext) -> TripRequest | None:
    """Find the validated trip.

    `dependency_results` holds direct dependencies only, and the itinerary task
    (which depends on 2, 3 and 4) is not a direct dependent of intake. So look
    at the direct dependencies, then at every finished upstream result, then at
    the request stored on the trip, in that order.
    """
    for pool in (ctx.dependency_results, ctx.upstream_results):
        for task_id in sorted(pool):
            data = pool[task_id].data
            if isinstance(data, dict) and data.get("kind") in {"trip", "itinerary"}:
                trip = trip_from_dict(data.get("trip"))
                if trip is not None:
                    return trip

    if ctx.db is not None and ctx.workflow_id:
        try:
            doc = await trips_repo.get(ctx.db, ctx.workflow_id, planning=False)
        except Exception:
            doc = None
        return trip_from_request((doc or {}).get("request"))
    return None


_RETRY_PREFIX = re.compile(r"^failed after \d+ attempt\(s\):\s*", re.I)
_ALREADY_STATED = re.compile(r"\b(failed|unavailable|not available|not configured|missing|no bookable|found no)\b", re.I)


def stated_failure(label: str, warnings: list[str]) -> str:
    """One plain sentence for a task that failed: `Hotel search failed: ...`.

    The executor wraps a task's warnings as `failed after N attempt(s): ...`, and
    the agents already word most reasons as full sentences, so the wrapper is
    stripped and the label is added only when the reason does not say it.
    """
    reason = "; ".join(w.strip() for w in warnings if w and w.strip()) or "no further detail"
    reason = _RETRY_PREFIX.sub("", reason)
    if _ALREADY_STATED.search(reason):
        return reason[:1].upper() + reason[1:]
    return f"{label} failed: {reason}"
