"""User accounts: the document shape in docs/DATABASE.md 4.1.

Duplicate registration is detected by the unique index on `email`, not by a
read-then-write check: two concurrent signups would both pass a read check and one
would fail at insert anyway, so the insert is the only honest place to decide it.

The API still exposes `is_active`; it is derived from `status == "active"`.
Documents written by the previous layout (with `is_active` instead of `status`) are
read correctly until `scripts/migrate_to_v2.py` converts them.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from agentflow.db.schema._base import SCHEMA_VERSION
from agentflow.errors import EmailTakenError

ROLES = ("user", "admin")
STATUSES = ("active", "suspended")

DEFAULT_CURRENCY = "INR"


def normalise_email(email: str) -> str:
    return email.strip().lower()


def default_profile() -> dict:
    return {"home": None, "phone": None}


def default_preferences() -> dict:
    return {
        "currency": DEFAULT_CURRENCY,
        "interests": [],
        "default_travellers": 2,
        "default_budget": None,
    }


def default_stats() -> dict:
    return {"trips": 0, "bookings": 0, "last_trip_at": None}


def status_of(doc: dict) -> str:
    """`active` or `suspended`, reading the previous layout's `is_active` if needed."""
    status = doc.get("status")
    if status in STATUSES:
        return status
    return "active" if doc.get("is_active", True) else "suspended"


def is_active(doc: dict | None) -> bool:
    return doc is not None and status_of(doc) == "active"


def public_user(doc: dict) -> dict:
    """The view safe to return over the API. Never includes the hash."""
    return {
        "user_id": str(doc["_id"]),
        "name": doc.get("name", ""),
        "email": doc.get("email", ""),
        "role": doc.get("role", "user"),
        "is_active": status_of(doc) == "active",
        "created_at": doc.get("created_at"),
    }


def profile_view(doc: dict) -> dict:
    """`profile` and `preferences` with defaults filled in (for `/api/auth/me`)."""
    profile = {**default_profile(), **(doc.get("profile") or {})}
    preferences = {**default_preferences(), **(doc.get("preferences") or {})}
    return {"profile": profile, "preferences": preferences}


def _oid(user_id: Any) -> ObjectId | None:
    if isinstance(user_id, ObjectId):
        return user_id
    try:
        return ObjectId(str(user_id))
    except Exception:
        return None


async def create_user(
    db: Any,
    *,
    name: str,
    email: str,
    password_hash: str,
    role: str = "user",
    profile: dict | None = None,
    preferences: dict | None = None,
) -> dict:
    now = datetime.now(UTC)
    doc = {
        "schema_version": SCHEMA_VERSION,
        "email": normalise_email(email),
        "name": name.strip(),
        "password_hash": password_hash,
        "role": role,
        "status": "active",
        "profile": {**default_profile(), **(profile or {})},
        "preferences": {**default_preferences(), **(preferences or {})},
        "stats": default_stats(),
        "last_login_at": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        result = await db.users.insert_one(doc)
    except DuplicateKeyError as exc:
        raise EmailTakenError("That email address is already registered") from exc
    doc["_id"] = result.inserted_id
    return doc


async def get_by_email(db: Any, email: str) -> dict | None:
    return await db.users.find_one({"email": normalise_email(email)})


async def get_by_id(db: Any, user_id: Any) -> dict | None:
    oid = _oid(user_id)
    if oid is None:
        return None
    return await db.users.find_one({"_id": oid})


async def touch_login(db: Any, user_id: Any) -> None:
    """Record a successful sign-in."""
    oid = _oid(user_id)
    if oid is not None:
        await db.users.update_one({"_id": oid}, {"$set": {"last_login_at": datetime.now(UTC)}})


async def list_users(db: Any, limit: int = 100) -> list[dict]:
    docs = await db.users.find({}).sort("created_at", -1).to_list(limit)
    return [public_user(d) for d in docs]


async def update_user(db: Any, user_id: str, changes: dict) -> dict | None:
    """Admin update of `role`, `status` (or the API's `is_active`) and `name`.

    Suspending an account revokes every session it has, so a deactivation takes effect
    on the next refresh and on the next request that carries the session id, not when
    an access token happens to expire. Returns the updated document, or None if the
    user does not exist.
    """
    oid = _oid(user_id)
    if oid is None:
        return None

    update: dict[str, Any] = {}
    if changes.get("role") in ROLES:
        update["role"] = changes["role"]
    if "status" in changes and changes["status"] in STATUSES:
        update["status"] = changes["status"]
    elif "is_active" in changes and changes["is_active"] is not None:
        update["status"] = "active" if changes["is_active"] else "suspended"
    if isinstance(changes.get("name"), str) and changes["name"].strip():
        update["name"] = changes["name"].strip()

    if not update:
        return await db.users.find_one({"_id": oid})

    update["updated_at"] = datetime.now(UTC)
    doc = await db.users.find_one_and_update(
        {"_id": oid}, {"$set": update}, return_document=ReturnDocument.AFTER
    )
    if doc is not None and update.get("status") == "suspended":
        from agentflow.db.repositories.sessions import revoke_all_for_user

        await revoke_all_for_user(db, str(oid), reason="admin")
    return doc


async def update_profile(
    db: Any,
    user_id: Any,
    *,
    name: str | None = None,
    profile: dict | None = None,
    preferences: dict | None = None,
) -> dict | None:
    """Change the traveller's own name, profile fields and preferences.

    `profile` and `preferences` are partial: each key present is set, every other key
    is left alone. Returns the updated document, or None if the user does not exist.
    """
    oid = _oid(user_id)
    if oid is None:
        return None
    fields: dict[str, Any] = {"updated_at": datetime.now(UTC)}
    if name is not None:
        fields["name"] = name.strip()
    for key, value in (profile or {}).items():
        fields[f"profile.{key}"] = value
    for key, value in (preferences or {}).items():
        fields[f"preferences.{key}"] = value
    return await db.users.find_one_and_update(
        {"_id": oid}, {"$set": fields}, return_document=ReturnDocument.AFTER
    )


async def set_password_hash(db: Any, user_id: Any, password_hash: str) -> None:
    oid = _oid(user_id)
    if oid is not None:
        await db.users.update_one(
            {"_id": oid},
            {"$set": {"password_hash": password_hash, "updated_at": datetime.now(UTC)}},
        )


async def bump_stats(
    db: Any,
    user_id: Any,
    *,
    trips: int = 0,
    bookings: int = 0,
    last_trip_at: datetime | None = None,
) -> None:
    """Adjust the denormalised counters (the trips repository calls this).

    Single atomic `$inc`, so concurrent trips cannot lose an update.
    """
    oid = _oid(user_id)
    if oid is None:
        return
    inc = {f"stats.{k}": v for k, v in (("trips", trips), ("bookings", bookings)) if v}
    update: dict[str, Any] = {}
    if inc:
        update["$inc"] = inc
    if last_trip_at is not None:
        update["$set"] = {"stats.last_trip_at": last_trip_at}
    if update:
        await db.users.update_one({"_id": oid}, update)


async def ensure_user(
    db: Any,
    *,
    name: str,
    email: str,
    password: str,
    role: str = "user",
) -> tuple[dict, bool]:
    """Create the account if the email is free. Returns `(document, created)`.

    Used by the seed so it can be re-run; an existing account is returned untouched
    (its password is never overwritten).
    """
    from agentflow.auth.passwords import hash_password

    existing = await get_by_email(db, email)
    if existing is not None:
        return existing, False
    try:
        doc = await create_user(
            db, name=name, email=email, password_hash=hash_password(password), role=role
        )
    except EmailTakenError:  # lost a race with another seeder
        return await get_by_email(db, email), False  # type: ignore[return-value]
    return doc, True
