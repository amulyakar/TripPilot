"""Sessions: one document per signed-in device (docs/DATABASE.md 4.2).

Only the SHA-256 of a refresh token is ever stored, so a database leak does not hand
over usable sessions, and no function here returns a hash to the API layer.

`rotate` is the load-bearing piece. It swaps the current token hash for a new one in a
single `find_one_and_update` whose filter *is* the check ("this hash is the current one
and the session is alive"). A standalone mongod has no multi-document transaction, so
that atomic filter-and-update is what makes two simultaneous refreshes with the same
token produce exactly one winner: the loser's filter no longer matches because the hash
it presented has already been moved into `previous_token_hashes`.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument

from agentflow.db.schema._base import SCHEMA_VERSION
from agentflow.db.schema.sessions import MAX_PREVIOUS_HASHES

#: Fields that must never leave this module toward the API.
_SECRET_FIELDS = ("token_hash", "previous_token_hashes")


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _oid(value: Any) -> ObjectId | None:
    if isinstance(value, ObjectId):
        return value
    try:
        return ObjectId(str(value))
    except Exception:
        return None


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


async def create_session(
    db: Any,
    *,
    user_id: str,
    token_hash: str,
    expires_at: datetime,
    device: dict | None = None,
) -> dict:
    """Insert the session for a new login. Returns the stored document."""
    now = _now()
    doc = {
        "schema_version": SCHEMA_VERSION,
        "user_id": str(user_id),
        "token_hash": token_hash,
        "previous_token_hashes": [],
        "device": device or {},
        "created_at": now,
        "last_seen_at": now,
        "rotated_at": None,
        "expires_at": expires_at,
        "revoked_at": None,
        "revoked_reason": None,
    }
    result = await db.sessions.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


async def rotate(
    db: Any, *, presented_hash: str, new_hash: str, ip: str | None = None
) -> dict | None:
    """Atomically replace the current token hash. Returns the updated session or None.

    One `find_one_and_update`: the filter requires the presented hash to be the session's
    CURRENT hash, and the session to be neither revoked nor expired. On a match the old
    hash is pushed onto `previous_token_hashes` (keeping the last five, newest last) and
    the new hash becomes current. A concurrent second call with the same presented hash
    finds no match, so at most one caller gets a document back.
    """
    now = _now()
    update: dict[str, Any] = {
        "$set": {"token_hash": new_hash, "rotated_at": now, "last_seen_at": now},
        "$push": {
            "previous_token_hashes": {
                "$each": [presented_hash],
                "$slice": -MAX_PREVIOUS_HASHES,
            }
        },
    }
    if ip:
        update["$set"]["device.ip"] = ip
    return await db.sessions.find_one_and_update(
        {"token_hash": presented_hash, "revoked_at": None, "expires_at": {"$gt": now}},
        update,
        return_document=ReturnDocument.AFTER,
    )


async def find_by_previous_hash(db: Any, token_hash: str) -> dict | None:
    """The session that once held this token, if any (proof the token was rotated away)."""
    return await db.sessions.find_one({"previous_token_hashes": token_hash})


async def find_by_current_hash(db: Any, token_hash: str) -> dict | None:
    return await db.sessions.find_one({"token_hash": token_hash})


async def get_session(db: Any, session_id: Any) -> dict | None:
    oid = _oid(session_id)
    if oid is None:
        return None
    return await db.sessions.find_one({"_id": oid})


def is_live(session: dict | None) -> bool:
    """Not revoked and not past its absolute expiry."""
    if not session or session.get("revoked_at") is not None:
        return False
    expires = _aware(session.get("expires_at"))
    return expires is not None and expires > _now()


async def session_is_live(db: Any, session_id: Any, user_id: str | None = None) -> bool:
    """Is this session id a live session (optionally: one of this user's)?"""
    oid = _oid(session_id)
    if oid is None:
        return False
    query: dict[str, Any] = {"_id": oid, "revoked_at": None, "expires_at": {"$gt": _now()}}
    if user_id is not None:
        query["user_id"] = str(user_id)
    return await db.sessions.count_documents(query, limit=1) == 1


def public_session(doc: dict, *, current_id: str | None = None) -> dict:
    """The view returned by `GET /api/auth/sessions`. Never a token or a hash."""
    device = doc.get("device") or {}
    session_id = str(doc["_id"])
    return {
        "session_id": session_id,
        "current": current_id is not None and session_id == str(current_id),
        "device": {
            "user_agent": device.get("user_agent"),
            "browser": device.get("browser"),
            "os": device.get("os"),
            "ip": device.get("ip"),
        },
        "created_at": doc.get("created_at"),
        "last_seen_at": doc.get("last_seen_at"),
        "expires_at": doc.get("expires_at"),
    }


async def list_for_user(db: Any, user_id: str) -> list[dict]:
    """A user's live sessions, most recently used first (secrets are not even fetched)."""
    cursor = db.sessions.find(
        {"user_id": str(user_id), "revoked_at": None, "expires_at": {"$gt": _now()}},
        projection={field: 0 for field in _SECRET_FIELDS},
    ).sort("last_seen_at", -1)
    return await cursor.to_list(200)


async def revoke_session(
    db: Any, session_id: Any, *, user_id: str | None = None, reason: str
) -> bool:
    """End one live session. With `user_id`, only if it belongs to that user.

    Returns True when a live session was revoked, False when there was none (unknown,
    somebody else's, or already ended), which is what lets the API answer 404.
    """
    oid = _oid(session_id)
    if oid is None:
        return False
    query: dict[str, Any] = {"_id": oid, "revoked_at": None}
    if user_id is not None:
        query["user_id"] = str(user_id)
    result = await db.sessions.update_one(
        query, {"$set": {"revoked_at": _now(), "revoked_reason": reason}}
    )
    return result.modified_count == 1


async def revoke_by_token_hash(db: Any, token_hash: str, *, reason: str) -> dict | None:
    """End the live session that holds this token, as its current OR a superseded token.

    Accepting a superseded token is deliberate for logout: signing out with a stale
    cookie should still sign the device out. Returns the session (before the update) or
    None when no live session matched.
    """
    return await db.sessions.find_one_and_update(
        {
            "revoked_at": None,
            "$or": [{"token_hash": token_hash}, {"previous_token_hashes": token_hash}],
        },
        {"$set": {"revoked_at": _now(), "revoked_reason": reason}},
        return_document=ReturnDocument.BEFORE,
    )


async def revoke_all_for_user(
    db: Any, user_id: str, *, reason: str, except_session_id: Any = None
) -> int:
    """End every live session of a user, optionally sparing one. Returns how many."""
    query: dict[str, Any] = {"user_id": str(user_id), "revoked_at": None}
    keep = _oid(except_session_id) if except_session_id is not None else None
    if keep is not None:
        query["_id"] = {"$ne": keep}
    result = await db.sessions.update_many(
        query, {"$set": {"revoked_at": _now(), "revoked_reason": reason}}
    )
    return result.modified_count


async def count_live(db: Any, user_id: str | None = None) -> int:
    query: dict[str, Any] = {"revoked_at": None, "expires_at": {"$gt": _now()}}
    if user_id is not None:
        query["user_id"] = str(user_id)
    return await db.sessions.count_documents(query)
