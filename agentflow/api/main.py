"""The TripPilot FastAPI application.

Domain exceptions are mapped to statuses once, here, so route code raises
meaning rather than status codes and no handler has to remember that a
replayed refresh token is a 401.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from agentflow import __version__
from agentflow.config import get_settings
from agentflow.db.repositories import trips as trips_repo
from agentflow.errors import (
    AccountLockedError,
    AllModelsUnavailableError,
    EmailTakenError,
    GuardBlockedError,
    InvalidCredentialsError,
    ToolNotApprovedError,
)
from agentflow.logging import configure_logging, get_logger, new_correlation_id
from agentflow.api.routes import admin as admin_routes
from agentflow.api.routes import analytics as analytics_routes
from agentflow.api.routes import approvals as approval_routes
from agentflow.api.routes import auth as auth_routes
from agentflow.api.routes import destinations as destination_routes
from agentflow.api.routes import health as health_routes
from agentflow.api.routes import stream as stream_routes
from agentflow.api.routes import workflows as workflow_routes

_STATUS_BY_ERROR: list[tuple[type[Exception], int]] = [
    (EmailTakenError, 409),
    (InvalidCredentialsError, 401),
    (AccountLockedError, 429),
    (GuardBlockedError, 400),
    (ToolNotApprovedError, 403),
    (AllModelsUnavailableError, 503),
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    log = get_logger()

    from agentflow.db.client import close_client, get_db
    from agentflow.db.schema import ensure_schema

    database = get_db()
    await ensure_schema(database)

    # Execution state is in-process (spec 5.6), so any trip still queued or
    # running belongs to a process that no longer exists.
    recovered = await trips_repo.mark_interrupted_on_startup(database)
    # A booking the traveller started (review before booking) that a restart cut short: it
    # becomes what its confirmed records show, and is never retried.
    from agentflow.orchestrator.review import recover_interrupted_bookings

    recovered_bookings = await recover_interrupted_bookings(database)
    from agentflow.api.routes.health import configured_providers

    log.info(
        "startup",
        version=__version__,
        interrupted_trips=recovered,
        interrupted_bookings=recovered_bookings,
        review_before_booking=settings.review_before_booking,
        sandbox_only=settings.travel_sandbox_only,
        providers=configured_providers(settings),
    )

    try:
        yield
    finally:
        await close_client()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "TripPilot: an autonomous travel planner. Describe a trip in a "
            "sentence; a pipeline of eight agents searches flights, hotels and "
            "places, builds a budget-checked day-by-day itinerary, verifies every "
            "claim against its source and, when booking is on, books in the "
            "providers' SANDBOXES only (no real money moves by default)."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def correlate(request: Request, call_next):
        cid = new_correlation_id()
        response = await call_next(request)
        response.headers["x-correlation-id"] = cid
        return response

    for error_type, status in _STATUS_BY_ERROR:
        app.add_exception_handler(error_type, _handler_for(status))

    app.include_router(health_routes.router, tags=["health"])
    app.include_router(auth_routes.router, prefix="/api/auth", tags=["auth"])
    app.include_router(
        workflow_routes.router, prefix="/api/workflows", tags=["workflows"]
    )
    app.include_router(
        approval_routes.router, prefix="/api/workflows", tags=["approvals"]
    )
    app.include_router(
        stream_routes.router, prefix="/api/workflows", tags=["stream"]
    )
    app.include_router(
        analytics_routes.router, prefix="/api/analytics", tags=["analytics"]
    )
    app.include_router(admin_routes.router, prefix="/api/admin", tags=["admin"])
    app.include_router(
        destination_routes.router, prefix="/api/destinations", tags=["destinations"]
    )

    @app.get("/")
    async def root() -> dict:
        return {
            "name": settings.app_name,
            "version": __version__,
            "status": "running",
        }

    return app


def _handler_for(status: int):
    async def handler(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status, content={"detail": str(exc)})

    return handler


app = create_app()
