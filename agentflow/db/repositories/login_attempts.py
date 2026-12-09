"""Failed-sign-in counters, one document per `email|ip` key.

The TTL index on `expires_at` is what makes the 15-minute window slide: the document
simply disappears, so no sweeper job is needed. Policy (how many failures, how long)
lives in `agentflow/auth/ratelimit.py`; this module only stores the counters.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from agentflow.db.schema._base import SCHEMA_VERSION


def _expired(doc: dict, now: datetime) -> bool:
    expires = doc.get("expires_at")
    if not isinstance(expires, datetime):
        return False
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    return expires <= now


async def get_count(db: Any, key: str) -> int:
    """Failures counted for `key` in the current window.

    A counter past its `expires_at` is ignored even if the TTL monitor (which runs about
    once a minute) has not removed it yet, so the lock ends on time.
    """
    doc = await db.login_attempts.find_one({"key": key})
    if doc is None or _expired(doc, datetime.now(UTC)):
        return 0
    return int(doc.get("count", 0))


async def increment(db: Any, key: str, *, now: datetime, expires_at: datetime) -> int:
    """Count one more failure for `key` and return the new total.

    A single upsert with `$inc`. Two first failures racing each other can both try to
    insert; the unique index refuses the second, which then retries as a plain
    increment of the document the first one created. A counter whose window already
    ended (but is not yet swept by the TTL monitor) is removed first, so the new
    failure starts a fresh window instead of joining the old one.
    """
    await db.login_attempts.delete_one({"key": key, "expires_at": {"$lte": now}})
    update = {
        "$inc": {"count": 1},
        "$set": {"expires_at": expires_at},
        "$setOnInsert": {"first_at": now, "schema_version": SCHEMA_VERSION},
    }
    for attempt in (1, 2):
        try:
            doc = await db.login_attempts.find_one_and_update(
                {"key": key}, update, upsert=True, return_document=ReturnDocument.AFTER
            )
            return int((doc or {}).get("count", 0))
        except DuplicateKeyError:
            if attempt == 2:
                raise
    return 0  # pragma: no cover


async def clear(db: Any, key: str) -> None:
    await db.login_attempts.delete_one({"key": key})
