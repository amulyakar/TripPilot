"""Login throttling.

Without this, a password is only as strong as the attacker's patience. Five failures
for one (email, IP) pair inside the window locks that pair out for the window's length.

Scoped per (email, IP) rather than per email alone, so one attacker cannot lock a real
user out of their own account from somewhere else: denial of service dressed as
security.

The policy is here; the counters live in `agentflow/db/repositories/login_attempts.py`
(collection `login_attempts`, docs/DATABASE.md 4.3).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from agentflow.db.repositories import login_attempts as attempts

MAX_ATTEMPTS = 5
WINDOW_MINUTES = 15


def attempt_key(email: str, ip: str) -> str:
    return f"{email.strip().lower()}|{ip}"


async def assert_not_locked(db: Any, email: str, ip: str) -> None:
    """Raise AccountLockedError when this pair has spent its attempts.

    Checked before the password is verified, so a locked pair learns nothing from a
    correct guess.
    """
    from agentflow.errors import AccountLockedError

    if await attempts.get_count(db, attempt_key(email, ip)) >= MAX_ATTEMPTS:
        raise AccountLockedError(
            f"Too many failed attempts. Try again in {WINDOW_MINUTES} minutes."
        )


async def record_failed_attempt(db: Any, email: str, ip: str) -> int:
    """Count one more failure and return the new total.

    The window slides because every failure pushes `expires_at` out and the TTL index
    deletes the counter once it passes, so no sweeper job is needed.
    """
    now = datetime.now(UTC)
    return await attempts.increment(
        db,
        attempt_key(email, ip),
        now=now,
        expires_at=now + timedelta(minutes=WINDOW_MINUTES),
    )


async def clear_attempts(db: Any, email: str, ip: str) -> None:
    await attempts.clear(db, attempt_key(email, ip))
