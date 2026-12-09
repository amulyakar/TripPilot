"""Liveness and readiness.

Readiness checks MongoDB but only reports whether each external provider is
*configured*, as a boolean. A readiness probe that calls a third-party API
spends quota on every poll (SerpApi allows 250 searches a month) and makes your
health depend on theirs; the router's circuit breakers are the right place to
discover that Groq is unwell, and each provider degrades with a warning.

Nothing here ever returns a key, a token or any part of one: only whether it is
set, and whether booking is currently possible under the sandbox rule.
"""

from typing import Any

from fastapi import APIRouter, Depends

from agentflow.api.deps import get_database
from agentflow.config import Settings, get_settings
from agentflow.travel.guards import is_sandbox_duffel_token, is_sandbox_liteapi_key

router = APIRouter()


def configured_providers(settings: Settings) -> dict[str, bool]:
    """Which external providers have credentials. Booleans only."""
    return {
        "groq": bool(settings.groq_api_key),
        "serpapi": bool(settings.serpapi_api_key),
        "duffel": bool(settings.duffel_api_token),
        "liteapi": bool(settings.liteapi_api_key),
        "geoapify": bool(settings.geoapify_api_key),
    }


def booking_available(settings: Settings) -> bool:
    """True when a trip could be booked right now under the current safety rules.

    Both booking providers need credentials. With `TRAVEL_SANDBOX_ONLY` on (the
    default) both must also be sandbox credentials; otherwise the booking agent
    refuses, and reporting "available" here would be a lie.
    """
    providers = configured_providers(settings)
    if not (providers["duffel"] and providers["liteapi"]):
        return False
    if settings.travel_sandbox_only:
        return is_sandbox_duffel_token(settings.duffel_api_token) and is_sandbox_liteapi_key(
            settings.liteapi_api_key
        )
    return True


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}


async def database_readiness(db: Any, settings: Settings, *, mongodb_up: bool) -> dict[str, dict]:
    """Per database (`users`, `travel`, `planner`): its name, whether every collection of the
    schema exists in it, and which ones are missing. Names and booleans only, no data.

    When MongoDB is down, or cannot be inspected, each database is reported not ready.
    """
    report: dict[str, dict] = {}
    if mongodb_up:
        try:
            report = {
                role: {"name": row["name"], "ready": row["ready"], "missing": row["missing"]}
                for role, row in (await db.status()).items()
            }
        except Exception:
            report = {}
    if not report:
        report = {
            role: {"name": name, "ready": False, "missing": []}
            for role, name in settings.database_names.items()
        }
    return report


@router.get("/health/ready")
async def ready(db: Any = Depends(get_database)) -> dict:
    try:
        await db.command("ping")
        mongodb = True
    except Exception:
        mongodb = False

    settings = get_settings()
    providers = configured_providers(settings)
    databases = await database_readiness(db, settings, mongodb_up=mongodb)
    return {
        "status": "ready" if mongodb and all(row["ready"] for row in databases.values()) else "degraded",
        "mongodb": mongodb,
        # The three databases: users (who), travel (what), planner (how each plan was made).
        "databases": databases,
        # Kept as a top-level key: earlier clients and tests read it.
        "groq_configured": providers["groq"],
        "providers": providers,
        "sandbox_only": settings.travel_sandbox_only,
        "auto_book": settings.auto_book,
        "review_before_booking": settings.review_before_booking,
        "booking_available": booking_available(settings),
    }
