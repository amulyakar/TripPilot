"""Shared FastAPI dependencies.

`get_database` exists as an injectable rather than being called directly so
tests can substitute a test database. Without that seam a test run would
write to the developer's real data.

`current_user` is the only place a user identity enters a request. v2 took
`user_id` from the request body, which let any caller act as any user.
"""

from typing import Any

from fastapi import Depends, HTTPException, Request

from agentflow.auth.tokens import decode_access_token
from agentflow.db.client import get_db
from agentflow.db.repositories.sessions import session_is_live
from agentflow.db.repositories.users import get_by_id, is_active, profile_view, public_user
from agentflow.errors import InvalidCredentialsError


def get_database() -> Any:
    return get_db()


def client_ip(request: Request) -> str:
    """Best-effort source address, for throttling and audit."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def client_user_agent(request: Request) -> str | None:
    """The caller's User-Agent header, for the device shown in "my devices" and audit."""
    return request.headers.get("user-agent") or None


async def current_user(
    request: Request, db: Any = Depends(get_database)
) -> dict:
    """The signed-in user, from the bearer access token.

    Returns the public user fields plus `profile`, `preferences` and `session_id` (the
    device this request comes from; None for a token minted without a session).

    A token carrying a `sid` is only honoured while that session is live, so signing a
    device out, revoking it, or suspending the account takes effect on the very next
    request instead of when the 15-minute access token expires.
    """
    header = request.headers.get("authorization") or ""
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise InvalidCredentialsError("Missing bearer token")

    claims = decode_access_token(token.strip())
    doc = await get_by_id(db, claims.sub)
    if not is_active(doc):
        # Deactivation must take effect before the token expires.
        raise InvalidCredentialsError("Account is not available")
    if claims.sid is not None and not await session_is_live(db, claims.sid, user_id=claims.sub):
        raise InvalidCredentialsError("Session has ended; sign in again")
    return {**public_user(doc), **profile_view(doc), "session_id": claims.sid}


async def require_admin(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return user


# --- long-lived singletons ---------------------------------------------------
#
# The router holds rate-limit buckets and circuit-breaker state, and the
# executor holds the approval registry and the event bus. Both must outlive a
# request: rebuilding them per call would discard the measured headroom that
# makes failover work, and would lose a pending approval. They are exposed as
# dependencies purely so tests can substitute instances bound to the test
# database and the fake transport.

_router_instance: Any = None
_executor_instance: Any = None


def get_router() -> Any:
    global _router_instance
    if _router_instance is None:
        from agentflow.llm.router import ModelRouter

        _router_instance = ModelRouter(get_db())
    return _router_instance


def get_executor() -> Any:
    global _executor_instance
    if _executor_instance is None:
        from agentflow.orchestrator.approvals import approvals
        from agentflow.orchestrator.events import bus
        from agentflow.orchestrator.executor import WorkflowExecutor

        _executor_instance = WorkflowExecutor(
            db=get_db(),
            router=get_router(),
            bus=bus,
            approvals=approvals,
            travel=_build_travel_providers(),
        )
    return _executor_instance


def _build_travel_providers() -> Any:
    """The real provider clients, or an empty set if they are not ready.

    Imported lazily so the generic engine never depends on the travel
    providers module. An empty `TravelProviders` makes every travel agent
    report "not configured" instead of crashing the application at startup.
    """
    from agentflow.travel.providers.base import TravelProviders

    try:
        from agentflow.travel.providers import default_travel_providers

        return default_travel_providers(get_db())
    except ImportError:
        return TravelProviders()
    except Exception as exc:  # a broken client must not stop the API starting
        from agentflow.logging import get_logger

        get_logger("agentflow.deps").warning(
            "travel_providers_failed", error=type(exc).__name__
        )
        return TravelProviders()
