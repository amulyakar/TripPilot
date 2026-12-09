"""Provider response cache, backed by the Mongo collection `provider_cache`.

It exists for one reason: SerpApi's free plan allows 250 searches a month, so a
repeat of the same query must never reach the network. The same helper also
spares the other vendors on rehearsed demo queries.

Document shape (contract section 9):

    {schema_version, key (unique), provider, payload, created_at, expires_at (TTL index)}

`provider` is the prefix of the key (`serpapi:google_flights:...`), one of PROVIDERS; a key
with any other prefix is stored without it (the collection's validator allows that).

`expires_at` carries the TTL index with `expireAfterSeconds=0`, so Mongo removes
the document at that instant. The monitor only runs about once a minute, so a
read still checks `expires_at` itself rather than trusting the index.

The cache is an optimisation, never a dependency: with `db=None`, or when the
database errors, the call simply goes through to `fetch`.
"""

from __future__ import annotations

import asyncio
import weakref
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from agentflow.logging import get_logger

COLLECTION = "provider_cache"

#: The providers a cache entry may name (docs/DATABASE.md 4.6), matched on the key's prefix.
PROVIDERS = ("serpapi", "duffel", "liteapi", "geoapify", "open-meteo")

log = get_logger("agentflow.travel.cache")

# One lock per key while a fetch is in flight, so two identical concurrent
# requests make one network call. Weak values: a lock disappears with its last
# user, so this never grows.
_locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()


def _lock_for(key: str) -> asyncio.Lock:
    lock = _locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _locks[key] = lock
    return lock


def _aware(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


async def read_cached(db: Any, key: str) -> Any | None:
    """The cached payload for `key`, or None when absent, expired or unreadable."""
    if db is None:
        return None
    try:
        doc = await db[COLLECTION].find_one({"key": key})
    except Exception as exc:
        log.warning("provider_cache_read_failed", error=type(exc).__name__)
        return None
    if not doc or "payload" not in doc:
        return None
    expires_at = _aware(doc.get("expires_at"))
    if expires_at is not None and expires_at <= datetime.now(UTC):
        return None
    return doc["payload"]


def provider_of(key: str) -> str | None:
    """The provider a cache key belongs to: `serpapi:google_flights:...` is `serpapi`."""
    prefix = (key or "").split(":", 1)[0].strip().lower()
    return prefix if prefix in PROVIDERS else None


async def write_cached(db: Any, key: str, payload: Any, ttl_minutes: float) -> None:
    if db is None:
        return
    now = datetime.now(UTC)
    fields: dict[str, Any] = {
        "schema_version": 2,
        "key": key,
        "payload": payload,
        "created_at": now,
        "expires_at": now + timedelta(minutes=ttl_minutes),
    }
    provider = provider_of(key)
    if provider is not None:
        fields["provider"] = provider
    try:
        await db[COLLECTION].update_one({"key": key}, {"$set": fields}, upsert=True)
    except Exception as exc:  # an unwritable cache must not fail the search
        log.warning("provider_cache_write_failed", error=type(exc).__name__)


async def cached_call(
    db: Any,
    key: str,
    ttl_minutes: float,
    fetch: Callable[[], Awaitable[Any]],
    *,
    ttl_for: Callable[[Any], float] | None = None,
) -> tuple[Any, bool]:
    """Return `(payload, from_cache)`.

    `fetch` is awaited only on a miss and returns a JSON-serialisable payload,
    or None for "nothing worth keeping" (a failure). None is returned as-is and
    is never written, so one bad response cannot poison the next hour.

    `ttl_for(payload)` may shorten the lifetime of particular payloads, e.g. a
    vendor's "no results" answer, which is worth remembering briefly (a retry
    would otherwise spend another metered search) but not for hours.
    """
    if db is None:
        return await fetch(), False

    hit = await read_cached(db, key)
    if hit is not None:
        return hit, True

    async with _lock_for(key):
        # Another task may have filled the entry while this one waited.
        hit = await read_cached(db, key)
        if hit is not None:
            return hit, True
        payload = await fetch()
        if payload is not None:
            ttl = ttl_for(payload) if ttl_for else ttl_minutes
            await write_cached(db, key, payload, ttl)
        return payload, False
