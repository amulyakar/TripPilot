"""Token primitives: JWT access tokens and opaque refresh tokens.

Access tokens are short-lived and stateless: the client holds one in memory only, so a
stolen page cannot replay it for long. Since the sessions rewrite they carry a `sid`
claim (the session id) so the API can tell which device a request comes from and can
refuse a token whose session has been revoked.

Refresh tokens are opaque random strings, not JWTs: they must be revocable and a
self-contained token cannot be taken back. Their lifecycle (create, rotate, detect reuse,
revoke) lives in `agentflow/auth/sessions.py`; the storage is
`agentflow/db/repositories/sessions.py`.
"""

from __future__ import annotations

import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from agentflow.config import get_settings
from agentflow.db.repositories.sessions import hash_token
from agentflow.errors import InvalidCredentialsError

_ALGORITHM = "HS256"
_REFRESH_BYTES = 48

__all__ = [
    "AccessClaims",
    "create_access_token",
    "decode_access_token",
    "new_refresh_token",
    "refresh_expiry",
]


@dataclass(frozen=True)
class AccessClaims:
    sub: str
    role: str
    jti: str
    exp: int
    iat: int
    #: Session id. None for a token minted without a session (old tokens, test helpers).
    sid: str | None = None


def _now_ts() -> int:
    """Current unix time. Indirected so tests can move the clock."""
    return int(time.time())


def _secret() -> str:
    """Signing secret. Indirected so tests can swap keys."""
    return get_settings().jwt_secret


def create_access_token(user_id: str, role: str, session_id: str | None = None) -> str:
    issued = _now_ts()
    expires = issued + get_settings().access_token_minutes * 60
    payload = {
        "sub": user_id,
        "role": role,
        "jti": uuid.uuid4().hex,
        "iat": issued,
        "exp": expires,
    }
    if session_id:
        payload["sid"] = str(session_id)
    return jwt.encode(payload, _secret(), algorithm=_ALGORITHM)


def decode_access_token(token: str) -> AccessClaims:
    """Verify and decode a token.

    Every failure mode (bad signature, expiry, malformed input, missing claims)
    surfaces as InvalidCredentialsError, so callers never have to distinguish "forged"
    from "stale" to return 401.
    """
    try:
        payload = jwt.decode(token, _secret(), algorithms=[_ALGORITHM])
        sid = payload.get("sid")
        return AccessClaims(
            sub=payload["sub"],
            role=payload["role"],
            jti=payload["jti"],
            exp=int(payload["exp"]),
            iat=int(payload["iat"]),
            sid=str(sid) if sid else None,
        )
    except (jwt.PyJWTError, KeyError, TypeError, ValueError) as exc:
        raise InvalidCredentialsError("Invalid or expired access token") from exc


def new_refresh_token() -> tuple[str, str]:
    """A fresh refresh token: `(raw, sha256 hash)`. Only the hash is ever stored."""
    raw = secrets.token_urlsafe(_REFRESH_BYTES)
    return raw, hash_token(raw)


def refresh_expiry() -> datetime:
    """The absolute end of a new session (also the cookie lifetime).

    Truncated to whole milliseconds, which is all MongoDB stores, so the value handed
    back to the caller equals the one read from the database.
    """
    end = datetime.now(UTC) + timedelta(days=get_settings().refresh_token_days)
    return end.replace(microsecond=end.microsecond // 1000 * 1000)
