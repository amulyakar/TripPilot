"""The fixed trip-planning DAG (docs/TRAVEL_CONTRACT.md section 1).

The generic engine asks a model to plan a task graph. A trip needs the same
eight tasks every time, in the same order, with the same timeouts, so planning
here is plain code: it cannot produce a cycle, a missing response task, or a
booking task with retries that could double-book.

The text is read only to label the tasks. Nothing here validates the trip;
that is intake's job, and it fails loudly.
"""

from __future__ import annotations

from agentflow.agents.schemas import Plan
from agentflow.travel.text import clean, quick_parse

#: The fixed trip plan's task ids, and the step each one is on a trip (`trips.planning.steps`).
STEP_BY_TASK_ID: dict[int, str] = {
    1: "understand",
    2: "flights",
    3: "hotels",
    4: "places",
    5: "itinerary",
    6: "booking",
    7: "verification",
    8: "answer",
}

#: How a step is named to a traveller (in warnings and in a failed step's note).
STEP_TITLES: dict[str, str] = {
    "understand": "Request",
    "flights": "Flights",
    "hotels": "Hotels",
    "places": "Places and weather",
    "itinerary": "Itinerary",
    "booking": "Booking",
    "verification": "Checks",
    "answer": "Summary",
}


def title_for_task(task_id: int) -> str:
    """"Hotels" for task 3: how a traveller sees the step, never "task 3"."""
    return STEP_TITLES.get(STEP_BY_TASK_ID.get(task_id, ""), f"Step {task_id}")


#: Longer than `approval_timeout_seconds` (300 by default), because a task's
#: timeout wraps the whole agent including the wait for a human to approve the
#: booking. 360 unless the approval wait is configured longer than that.
BOOKING_TIMEOUT_SECONDS = 360
MAX_TASK_TIMEOUT_SECONDS = 600  # PlanTask's own ceiling


def booking_timeout() -> int:
    from agentflow.config import get_settings

    wait = get_settings().approval_timeout_seconds
    return min(MAX_TASK_TIMEOUT_SECONDS, max(BOOKING_TIMEOUT_SECONDS, wait + 60))


def _label(parsed: dict) -> tuple[str, str, str]:
    """(route, destination, goal) from whatever the request sentence said."""
    origin = clean(parsed.get("origin_city", ""), 60)
    destination = clean(parsed.get("destination_city", ""), 60)
    route = f"{origin} → {destination}" if origin and destination else ""

    pieces: list[str] = []
    if route:
        pieces.append(route)
    if parsed.get("depart_date") and parsed.get("return_date"):
        pieces.append(f"{parsed['depart_date']} to {parsed['return_date']}")
    travellers = parsed.get("travellers")
    if travellers:
        pieces.append(f"{travellers} traveller{'s' if travellers != 1 else ''}")
    if parsed.get("budget"):
        pieces.append(f"{parsed.get('currency', 'INR')} {parsed['budget']:g} budget")
    return route, destination, ("Trip plan: " + ", ".join(pieces)) if pieces else ""


def build_trip_plan(text: str) -> Plan:
    """The eight-task travel plan, labelled from the request where possible."""
    if not text or not text.strip():
        raise ValueError("User request cannot be empty")

    parsed = quick_parse(text)
    route, destination, goal = _label(parsed)
    if not goal:
        goal = "Trip plan: " + clean(text, 160)

    where = f" in {destination}" if destination else ""
    flights_label = f"Search flights {route}" if route else "Search flights"

    def task(
        task_id: int,
        description: str,
        agent: str,
        depends_on: list[int],
        *,
        priority: int,
        criticality: str,
        timeout: int,
        retries: int,
    ) -> dict:
        return {
            "task_id": task_id,
            "description": description,
            "assigned_agent": agent,
            "priority": priority,
            "depends_on": depends_on,
            "criticality": criticality,
            "timeout_seconds": timeout,
            "max_retries": retries,
        }

    return Plan.model_validate(
        {
            "goal": goal,
            "tasks": [
                task(1, "Understand the trip request", "intake_agent", [],
                     priority=1, criticality="critical", timeout=60, retries=1),
                task(2, flights_label, "flight_agent", [1],
                     priority=2, criticality="optional", timeout=90, retries=1),
                task(3, f"Find hotels{where}", "hotel_agent", [1],
                     priority=2, criticality="optional", timeout=90, retries=1),
                task(4, f"Find restaurants, sights and weather{where}", "places_agent", [1],
                     priority=2, criticality="optional", timeout=90, retries=1),
                task(5, "Build the day-by-day itinerary and budget", "itinerary_agent", [2, 3, 4],
                     priority=3, criticality="critical", timeout=120, retries=1),
                # No retries: a timeout must never lead to a second booking.
                task(6, "Book the selected flight and hotel", "booking_agent", [5],
                     priority=3, criticality="optional", timeout=booking_timeout(), retries=0),
                task(7, "Check prices, totals and bookings", "verification_agent", [2, 3, 4, 5, 6],
                     priority=4, criticality="optional", timeout=120, retries=1),
                task(8, "Write the trip plan", "response_agent", [1, 2, 3, 4, 5, 6, 7],
                     priority=5, criticality="critical", timeout=60, retries=1),
            ],
        }
    )
