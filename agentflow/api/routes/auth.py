"""Authentication routes.

The access token is returned in the response body only; the refresh token travels in an
httpOnly cookie scoped to `/api/auth`. That split is what makes XSS unable to steal a
long-lived credential: script can read neither the cookie nor a token the page never
stores.

Every sign-in is a session (one per device). The access token carries the session id,
which is how `GET /sessions` marks the current device and how a revoked device stops
working at once. Nothing here ever returns a token hash or anything derived from one.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field

from agentflow.api.deps import client_ip, client_user_agent, current_user, get_database
from agentflow.auth.profile import UpdateMeBody, profile_changes
from agentflow.auth.service import change_password, login_user, logout, register_user
from agentflow.auth.sessions import (
    revoke_other_sessions,
    revoke_user_session,
    rotate_session,
    seconds_left,
)
from agentflow.auth.tokens import create_access_token
from agentflow.config import get_settings
from agentflow.db.repositories import sessions as session_store
from agentflow.db.repositories.audit import record_audit
from agentflow.db.repositories.users import (
    get_by_id,
    is_active,
    profile_view,
    public_user,
    update_profile,
)
from agentflow.errors import InvalidCredentialsError, TokenReuseError

router = APIRouter()

COOKIE_NAME = "refresh_token"
COOKIE_PATH = "/api/auth"


class RegisterBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class LoginBody(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


def _set_refresh_cookie(response: Response, raw: str, expires_at: datetime) -> None:
    """The cookie lives exactly as long as the session's absolute lifetime has left,
    so rotating the token never extends a session."""
    settings = get_settings()
    response.set_cookie(
        COOKIE_NAME,
        raw,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=COOKIE_PATH,
        max_age=seconds_left(expires_at),
    )


def _me_view(user: dict) -> dict:
    """`/me`: the public user plus `profile` and `preferences` (and nothing session-related)."""
    return {
        **public_user_fields(user),
        "profile": user["profile"],
        "preferences": user["preferences"],
    }


def public_user_fields(user: dict) -> dict:
    return {
        key: user[key]
        for key in ("user_id", "name", "email", "role", "is_active", "created_at")
    }


@router.post("/register", status_code=201)
async def register(body: RegisterBody, db: Any = Depends(get_database)) -> dict:
    try:
        return await register_user(db, body.name, str(body.email), body.password)
    except ValueError as exc:
        # Weak password. Caught here rather than by a blanket ValueError
        # handler, which would turn genuine bugs into 400s.
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/login")
async def login(
    body: LoginBody,
    request: Request,
    response: Response,
    db: Any = Depends(get_database),
) -> dict:
    result = await login_user(
        db,
        str(body.email),
        body.password,
        client_ip(request),
        client_user_agent(request),
    )
    _set_refresh_cookie(response, result.refresh_token, result.refresh_expires)
    return {
        "access_token": result.access_token,
        "token_type": "bearer",
        "user": result.user,
    }


@router.post("/refresh")
async def refresh(
    request: Request, response: Response, db: Any = Depends(get_database)
) -> dict:
    raw = request.cookies.get(COOKIE_NAME)
    if not raw:
        raise InvalidCredentialsError("No refresh token supplied")

    ip, agent = client_ip(request), client_user_agent(request)
    try:
        issued = await rotate_session(db, raw, ip=ip, user_agent=agent)
    except TokenReuseError as exc:
        # The session is already revoked and the incident audited by the service.
        raise InvalidCredentialsError("Refresh token replayed") from exc

    doc = await get_by_id(db, issued.user_id)
    if not is_active(doc):
        await session_store.revoke_session(db, issued.session_id, reason="admin")
        raise InvalidCredentialsError("Account is not available")

    user = public_user(doc)
    _set_refresh_cookie(response, issued.refresh_token, issued.expires_at)
    return {
        "access_token": create_access_token(user["user_id"], user["role"], issued.session_id),
        "token_type": "bearer",
        "user": user,
    }


@router.post("/logout")
async def logout_route(
    request: Request, response: Response, db: Any = Depends(get_database)
) -> dict:
    await logout(
        db,
        request.cookies.get(COOKIE_NAME),
        ip=client_ip(request),
        user_agent=client_user_agent(request),
    )
    response.delete_cookie(COOKIE_NAME, path=COOKIE_PATH)
    return {"status": "ok"}


@router.get("/me")
async def me(user: dict = Depends(current_user)) -> dict:
    return _me_view(user)


@router.patch("/me")
async def update_me(
    body: UpdateMeBody,
    request: Request,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
) -> dict:
    """Change your own name, profile and preferences. Email and role cannot be changed
    here: the body forbids unknown fields, so sending them is a 422."""
    profile, preferences = profile_changes(body)
    if body.name is None and not profile and not preferences:
        return _me_view(user)

    doc = await update_profile(
        db, user["user_id"], name=body.name, profile=profile, preferences=preferences
    )
    if doc is None:
        raise InvalidCredentialsError("Account is not available")

    changed = [
        *(["name"] if body.name is not None else []),
        *(f"profile.{key}" for key in sorted(profile)),
        *(f"preferences.{key}" for key in sorted(preferences)),
    ]
    await record_audit(
        db,
        "profile_updated",
        user_id=user["user_id"],
        session_id=user.get("session_id"),
        ip=client_ip(request),
        user_agent=client_user_agent(request),
        # Field names only: a phone number or a budget is not audit material.
        detail=", ".join(changed),
    )
    return _me_view({**public_user(doc), **profile_view(doc)})


class ChangePasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


@router.post("/password")
async def change_password_route(
    body: ChangePasswordBody,
    request: Request,
    response: Response,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
) -> dict:
    keep = user.get("session_id")
    try:
        await change_password(
            db,
            user["user_id"],
            body.current_password,
            body.new_password,
            keep_session_id=keep,
            ip=client_ip(request),
            user_agent=client_user_agent(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if keep is None:
        # The token is not tied to a session, so every session was revoked, this one too.
        response.delete_cookie(COOKIE_NAME, path=COOKIE_PATH)
        return {
            "status": "ok",
            "message": "Password changed. Sign in again with your new password.",
        }
    return {
        "status": "ok",
        "message": "Password changed. Your other devices have been signed out.",
    }


# --- sessions ("my devices") -----------------------------------------------------------


@router.get("/sessions")
async def list_sessions(
    user: dict = Depends(current_user), db: Any = Depends(get_database)
) -> dict:
    docs = await session_store.list_for_user(db, user["user_id"])
    current = user.get("session_id")
    return {"items": [session_store.public_session(d, current_id=current) for d in docs]}


@router.post("/sessions/revoke-others")
async def revoke_others(
    request: Request,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
) -> dict:
    current = user.get("session_id")
    if current is None:
        raise HTTPException(
            status_code=400,
            detail="This access token is not tied to a session; sign in again first.",
        )
    revoked = await revoke_other_sessions(
        db,
        user["user_id"],
        current,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
    )
    return {"revoked": revoked}


@router.delete("/sessions/{session_id}")
async def revoke_session_route(
    session_id: str,
    request: Request,
    response: Response,
    user: dict = Depends(current_user),
    db: Any = Depends(get_database),
) -> dict:
    revoked = await revoke_user_session(
        db,
        user["user_id"],
        session_id,
        ip=client_ip(request),
        user_agent=client_user_agent(request),
    )
    if not revoked:
        # Unknown, somebody else's and already ended look the same on purpose.
        raise HTTPException(status_code=404, detail="Session not found")
    if session_id == user.get("session_id"):
        response.delete_cookie(COOKIE_NAME, path=COOKIE_PATH)
    return {"status": "revoked"}
