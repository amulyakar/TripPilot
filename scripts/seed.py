"""Create the demo accounts and, optionally, a few demo trips.

    python -m scripts.seed                # accounts only
    python -m scripts.seed --with-runs    # accounts + two demo trips, planned for real

The demo trips are **genuine runs of the pipeline**, not inserted rows: each one goes
through `trips_repo.create_trip` and `WorkflowExecutor.run`, so it ends with the same
`trips`, `itineraries` and `bookings` documents a traveller's own request would. Inventing
plausible-looking trips or analytics would contradict the one thing this product is built
to guarantee, so the dashboard is only ever filled by running the pipeline.

What is faked is the outside world: the model router answers from recorded Groq responses
and the six travel providers are the scriptable fakes in `tests/fakes/travel.py`. A run
therefore takes seconds, is deterministic and spends no quota of any provider (SerpApi,
Duffel, LiteAPI, Geoapify, Groq). That is also why the trips are off by default: a plain
seed gives a clean account, and `--with-runs` is the explicit request for sample history.

Idempotent: accounts are created only when missing (`scripts.init_db.seed_users`), and the
demo trips are made only when the demo account has no trips yet.
"""

import argparse
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentflow.db.client import close_client, get_db  # noqa: E402
from agentflow.db.repositories import trips as trips_repo  # noqa: E402
from agentflow.db.schema import ensure_schema  # noqa: E402
from agentflow.logging import configure_logging  # noqa: E402

# The accounts live with the database bootstrap; they are re-exported here because the
# seed is where people (and the tests) look for them.
from scripts.init_db import (  # noqa: E402,F401
    ACCOUNTS,
    ADMIN_PASSWORD,
    DEMO_EMAIL,
    DEMO_PASSWORD,
    say,
    seed_users,
)

# (origin, destination, nights, travellers, budget in INR, interests)
_TRIPS = [
    ("Delhi", "Goa", 4, 2, 60000, ["beaches", "seafood"]),
    ("Mumbai", "Jaipur", 3, 2, 45000, ["forts", "street food"]),
]
# Demo trips depart this far in the future, so intake never rejects them as being in
# the past however long ago this file was last edited.
_DEPART_IN_DAYS = 45


def trip_sample_requests(today: date | None = None) -> list[str]:
    """Trip requests phrased exactly as the frontend trip form composes them."""
    base = (today or date.today()) + timedelta(days=_DEPART_IN_DAYS)
    requests: list[str] = []
    for offset, (origin, destination, nights, travellers, budget, interests) in enumerate(_TRIPS):
        depart = base + timedelta(days=offset * 7)
        back = depart + timedelta(days=nights)
        who = f"{travellers} traveller{'s' if travellers != 1 else ''}"
        requests.append(
            f"Plan a trip from {origin} to {destination}, departing {depart.isoformat()} "
            f"and returning {back.isoformat()}, for {who} with a total budget of "
            f"INR {budget}. Interests: {', '.join(interests)}."
        )
    return requests


async def upsert_accounts(db, *, quiet: bool = False) -> dict[str, str]:
    """Create any missing demo account; return `{email: user_id}` for all of them."""
    return await seed_users(db, quiet=quiet)


async def run_sample_trips(db, user_id: str, *, executor=None, quiet: bool = False) -> int:
    """Plan each demo trip through the real pipeline. Returns how many ran to an end.

    `executor` defaults to the real executor on the test fakes (`tests/fakes/stack.py`).
    """
    from agentflow.travel.plan import build_trip_plan

    if executor is None:
        from tests.fakes.stack import make_fake_stack

        # Nobody is watching a seed run, so an approval request would only time out;
        # a short window keeps AUTO_BOOK=false from stalling it.
        _router, executor = make_fake_stack(db, approval_timeout_seconds=5)

    completed = 0
    for request in trip_sample_requests():
        if not quiet:
            say(f"\n  planning: {request[:70]}...")
        trip_id = await trips_repo.create_trip(db, user_id, request)
        try:
            outcome = await executor.run(trip_id, build_trip_plan(request), request, user_id)
        except Exception as exc:
            if not quiet:
                say(f"    FAILED: {exc}")
            await executor.finish_without_running(trip_id, "failed", f"Execution error: {exc}")
            continue

        # Reporting happens outside the try: a problem while printing must never
        # mark a trip that really completed as failed.
        completed += 1
        if not quiet:
            say(f"    {outcome.status}")
            if outcome.final_answer:
                say(f"    plan: {' '.join(outcome.final_answer.split())[:160]}...")
    return completed


async def seed(
    db,
    *,
    with_runs: bool = False,
    executor=None,
    quiet: bool = False,
) -> dict:
    """Seed accounts, and demo trips when asked.

    `with_runs` defaults to False: sample history is something to ask for, not a side
    effect of creating the accounts.
    """
    await ensure_schema(db, allow_missing=True)

    if not quiet:
        say("Accounts:")
    ids = await upsert_accounts(db, quiet=quiet)
    demo_id = ids[DEMO_EMAIL]

    existing = await db.trips.count_documents({"user_id": demo_id})
    ran = 0
    if with_runs and existing == 0:
        if not quiet:
            say("\nDemo trips (real pipeline runs on faked providers):")
        ran = await run_sample_trips(db, demo_id, executor=executor, quiet=quiet)
    elif with_runs and existing and not quiet:
        say(f"\n= demo account already has {existing} trip(s); skipping runs")

    return {"accounts": len(ids), "trips_run": ran}


async def main() -> int:
    parser = argparse.ArgumentParser(description="Seed TripPilot demo data")
    parser.add_argument(
        "--with-runs",
        action="store_true",
        help="also plan two demo trips through the real pipeline (faked providers, no quota)",
    )
    args = parser.parse_args()

    # Trip answers contain arrows and other typographic characters that a Windows cp1252
    # console cannot encode, and an exception raised while *printing* an error hides the
    # error itself.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

    configure_logging("WARNING")
    db = get_db()
    say(f"Seeding databases {', '.join(db.names.values())}\n")
    try:
        summary = await seed(db, with_runs=args.with_runs)
    finally:
        await close_client()

    say(f"\nDone. {summary['accounts']} accounts, {summary['trips_run']} demo trip(s) planned.")
    if not args.with_runs:
        say("(No demo trips were made. Pass --with-runs to plan them.)")
    say("\nSign in with:")
    say(f"  admin@trippilot.app / {ADMIN_PASSWORD}")
    say(f"  demo@trippilot.app  / {DEMO_PASSWORD}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
