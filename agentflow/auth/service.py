"""Registration, login, logout, password change.

The order of operations in `login_user` is deliberate: the lockout check runs before the
password is verified, so a correct guess against a locked pair reveals nothing, and
every outcome is audited.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from agentflow.auth.passwords import (
    hash_password,
    validate_password_strength,
    verify_password,
)
from agentflow.auth.ratelimit import (
    assert_not_locked,
    clear_attempts,
    record_failed_attempt,
)
from agentflow.auth.sessions import end_session, start_session
from agentflow.auth.tokens import create_access_token
from agentflow.db.repositories import sessions as session_store
from agentflow.db.repositories.audit import record_audit
from agentflow.db.repositories.users import (
    create_user,
    get_by_email,
    get_by_id,
    is_active,
    public_user,
    set_password_hash,
    touch_login,
)
from agentflow.errors import AccountLockedError, InvalidCredentialsError


@dataclass(frozen=True)
class AuthResult:
    access_token: str
    refresh_token: str
    refresh_expires: datetime
    user: dict
    session_id: str = ""


async def register_user(db: Any, name: str, email: str, password: str) -> dict:
    """Create an account. Raises ValueError for a weak password and
    EmailTakenError when the address exists."""
    validate_password_strength(password)
    doc = await create_user(
        db, name=name, email=email, password_hash=hash_password(password)
    )
    user = public_user(doc)
    await record_audit(db, "register", user_id=user["user_id"], detail=user["email"])
    return user


async def login_user(
    db: Any,
    email: str,
    password: str,
    ip: str,
    user_agent: str | None = None,
) -> AuthResult:
    """Authenticate, open a session and mint a token pair.

    Raises AccountLockedError when throttled, InvalidCredentialsError for a bad
    address, a bad password, or a suspended account: the same error for all three, so
    the response cannot be used to enumerate accounts.
    """
    try:
        await assert_not_locked(db, email, ip)
    except AccountLockedError:
        await record_audit(
            db, "login_locked", detail=email, ip=ip, user_agent=user_agent
        )
        raise

    doc = await get_by_email(db, email)
    password_ok = doc is not None and verify_password(password, doc["password_hash"])

    if not password_ok or not is_active(doc):
        await record_failed_attempt(db, email, ip)
        await record_audit(
            db,
            "login_failed",
            user_id=str(doc["_id"]) if doc else None,
            detail=email,
            ip=ip,
            user_agent=user_agent,
        )
        raise InvalidCredentialsError("Invalid email or password")

    await clear_attempts(db, email, ip)
    await touch_login(db, doc["_id"])

    user = public_user(doc)
    issued = await start_session(db, user["user_id"], ip=ip, user_agent=user_agent)
    await record_audit(
        db,
        "login_success",
        user_id=user["user_id"],
        session_id=issued.session_id,
        ip=ip,
        user_agent=user_agent,
    )

    return AuthResult(
        access_token=create_access_token(user["user_id"], user["role"], issued.session_id),
        refresh_token=issued.refresh_token,
        refresh_expires=issued.expires_at,
        user=user,
        session_id=issued.session_id,
    )


async def change_password(
    db: Any,
    user_id: str,
    current_password: str,
    new_password: str,
    *,
    keep_session_id: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> int:
    """Replace a password, then revoke the account's OTHER sessions.

    Revoking is the point: if the password was changed because it may have leaked,
    leaving other devices signed in would defeat the change. The session making the
    change (`keep_session_id`) stays, so the person is not thrown out of the screen they
    are using; with no `keep_session_id` every session is revoked. Returns how many
    sessions were revoked.
    """
    doc = await get_by_id(db, user_id)
    if doc is None or not verify_password(current_password, doc["password_hash"]):
        await record_audit(
            db,
            "password_change_failed",
            user_id=user_id,
            session_id=keep_session_id,
            ip=ip,
            user_agent=user_agent,
            detail="current password was incorrect",
        )
        raise InvalidCredentialsError("Current password is incorrect")

    validate_password_strength(new_password)

    await set_password_hash(db, doc["_id"], hash_password(new_password))
    revoked = await session_store.revoke_all_for_user(
        db, user_id, reason="password_changed", except_session_id=keep_session_id
    )
    await record_audit(
        db,
        "password_changed",
        user_id=user_id,
        session_id=keep_session_id,
        ip=ip,
        user_agent=user_agent,
        detail=f"{revoked} other session(s) revoked",
    )
    return revoked


async def logout(
    db: Any,
    raw_refresh: str | None,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Sign out the session that holds this refresh token. An unknown or already ended
    token is ignored: a logout that errors is a worse experience than one that quietly
    succeeds."""
    await end_session(db, raw_refresh, ip=ip, user_agent=user_agent)
