"""The session lifecycle: sign in, rotate, detect reuse, sign out, revoke.

How refresh works, exactly:

1. The browser presents the refresh cookie. Its SHA-256 is `presented`.
2. `rotate` runs ONE `find_one_and_update`: match the session whose CURRENT hash is
   `presented`, not revoked, not expired; set the new hash, move `presented` onto
   `previous_token_hashes` (last 5 kept), stamp `rotated_at` and `last_seen_at`.
   Absolute expiry never moves: a session lasts `REFRESH_TOKEN_DAYS` from the sign-in.
3. If nothing matched, find out why, without revealing it to the caller:
   * `presented` is in some session's `previous_token_hashes`  -> REUSE: that token was
     already spent, so either it was stolen or the client is broken. The session is
     revoked (`reuse_detected`), `token_reuse_detected` is audited, `TokenReuseError`
     is raised.
   * the session exists but is revoked or expired                -> InvalidCredentialsError
   * no session knows the hash                                   -> InvalidCredentialsError

Two simultaneous refreshes with the same token: the database serialises the two updates;
the first moves the hash, the second no longer matches, finds its token among the
previous hashes and is treated as reuse. Exactly one request succeeds. (A client must
therefore not fire concurrent refreshes with one cookie; the frontend single-flights it.)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from agentflow.auth.devices import device_info
from agentflow.auth.tokens import new_refresh_token, refresh_expiry
from agentflow.db.repositories import sessions as store
from agentflow.db.repositories.audit import record_audit
from agentflow.errors import InvalidCredentialsError, TokenReuseError


@dataclass(frozen=True)
class IssuedSession:
    session_id: str
    user_id: str
    refresh_token: str
    expires_at: datetime


async def start_session(
    db: Any, user_id: str, *, ip: str | None = None, user_agent: str | None = None
) -> IssuedSession:
    """Create the session for a new sign-in and return its first refresh token."""
    raw, token_hash = new_refresh_token()
    doc = await store.create_session(
        db,
        user_id=str(user_id),
        token_hash=token_hash,
        expires_at=refresh_expiry(),
        device=device_info(user_agent, ip),
    )
    return IssuedSession(
        session_id=str(doc["_id"]),
        user_id=str(user_id),
        refresh_token=raw,
        expires_at=doc["expires_at"],
    )


async def rotate_session(
    db: Any, raw: str, *, ip: str | None = None, user_agent: str | None = None
) -> IssuedSession:
    """Spend a refresh token and return its successor (see the module docstring).

    Raises TokenReuseError when a spent token is presented (the session is revoked and
    audited first) and InvalidCredentialsError for an unknown, revoked or expired token.
    """
    presented = store.hash_token(raw)
    new_raw, new_hash = new_refresh_token()

    session = await store.rotate(db, presented_hash=presented, new_hash=new_hash, ip=ip)
    if session is not None:
        return IssuedSession(
            session_id=str(session["_id"]),
            user_id=session["user_id"],
            refresh_token=new_raw,
            expires_at=session["expires_at"],
        )

    # Not rotated: work out why. Order matters: reuse is checked first because a spent
    # token is the dangerous case.
    spent = await store.find_by_previous_hash(db, presented)
    if spent is not None:
        # Revoke only if still alive; a replay against an already-ended session
        # is just a refused token and must not be reported as a fresh incident.
        if await store.revoke_session(db, spent["_id"], reason="reuse_detected"):
            await record_audit(
                db,
                "token_reuse_detected",
                user_id=spent["user_id"],
                session_id=str(spent["_id"]),
                ip=ip,
                user_agent=user_agent,
                detail="a rotated refresh token was presented again; session revoked",
            )
            raise TokenReuseError("Refresh token replayed; the session has been revoked")
        raise InvalidCredentialsError("Refresh token has been revoked")

    current = await store.find_by_current_hash(db, presented)
    if current is None:
        raise InvalidCredentialsError("Unknown refresh token")
    if current.get("revoked_at") is not None:
        raise InvalidCredentialsError("Refresh token has been revoked")
    raise InvalidCredentialsError("Refresh token has expired")


async def end_session(
    db: Any,
    raw_refresh: str | None,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> str | None:
    """Sign out: revoke the session that holds this refresh token. Returns its id, or
    None when no live session held it (unknown token, already signed out): logging out
    twice is not an error."""
    if not raw_refresh:
        return None
    session = await store.revoke_by_token_hash(db, store.hash_token(raw_refresh), reason="logout")
    if session is None:
        return None
    await record_audit(
        db,
        "logout",
        user_id=session["user_id"],
        session_id=str(session["_id"]),
        ip=ip,
        user_agent=user_agent,
    )
    return str(session["_id"])


async def revoke_user_session(
    db: Any,
    user_id: str,
    session_id: str,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> bool:
    """Revoke one of the user's own sessions ("sign this device out").

    Returns False if the id is unknown, belongs to somebody else or has already ended
    (the API answers 404 for all three, so ids cannot be probed).
    """
    revoked = await store.revoke_session(db, session_id, user_id=user_id, reason="user_revoked")
    if revoked:
        await record_audit(
            db,
            "session_revoked",
            user_id=user_id,
            session_id=session_id,
            ip=ip,
            user_agent=user_agent,
            detail="revoked by the user",
        )
    return revoked


async def revoke_other_sessions(
    db: Any,
    user_id: str,
    keep_session_id: str | None,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> int:
    """Sign out every device except the current one. Returns how many were revoked."""
    count = await store.revoke_all_for_user(
        db, user_id, reason="user_revoked", except_session_id=keep_session_id
    )
    if count:
        await record_audit(
            db,
            "session_revoked",
            user_id=user_id,
            session_id=keep_session_id,
            ip=ip,
            user_agent=user_agent,
            detail=f"revoked {count} other session(s)",
        )
    return count


def seconds_left(expires_at: datetime) -> int:
    """Whole seconds until a session's absolute expiry (cookie `max_age`), never negative."""
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return max(0, int((expires_at - datetime.now(UTC)).total_seconds()))
