"""The audit trail: security and booking events, one document each.

Nothing written here may contain a credential. Callers pass a short reason, never a
submitted password or token.

Two rules shape `record_audit`:

* **It never raises.** An audit write that fails (database hiccup, validator refusal)
  must not turn a login, a logout or a booking into an error, so failures are logged
  and swallowed.
* **It accepts old names.** Other modules still emit the previous event names
  (`injection_blocked`, `source_quarantined`, `guard_degraded`, ...). They are mapped to
  the travel vocabulary below, so the stored trail uses one name per meaning. An event
  that is neither current nor a known old name is logged as a warning and still written.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from agentflow.db.schema._base import SCHEMA_VERSION
from agentflow.logging import get_logger

log = get_logger("agentflow.audit")

#: The event vocabulary (docs/DATABASE.md 4.4), plus `screening_degraded` and
#: `password_change_failed` (a failed attempt to change a password is a security event
#: worth keeping apart from a failed sign-in).
EVENTS: tuple[str, ...] = (
    "register",
    "login_success",
    "login_failed",
    "login_locked",
    "logout",
    "session_revoked",
    "token_reuse_detected",
    "password_changed",
    "password_change_failed",
    "profile_updated",
    "trip_requested",
    "trip_blocked",
    "selection_changed",
    "booking_requested",
    "booking_confirmed",
    "booking_failed",
    "booking_refused",
    "booking_denied",
    "content_quarantined",
    "screening_degraded",
    "admin_user_updated",
)

#: Old event name -> current event name. Kept so code written against the previous
#: layout keeps working during the transition. The first three are the aliases the
#: restructure promised; the rest are the old auth and approval names.
ALIASES: dict[str, str] = {
    "injection_blocked": "trip_blocked",
    "source_quarantined": "content_quarantined",
    "guard_degraded": "screening_degraded",
    "login_ok": "login_success",
    "account_locked": "login_locked",
    "tool_denied": "booking_denied",
}

_DETAIL_LIMIT = 1000
_USER_AGENT_LIMIT = 300


def canonical_event(event: str) -> str:
    """The current name for `event` (unchanged when it is already current or unknown)."""
    return ALIASES.get(event, event)


def event_names(event: str) -> list[str]:
    """Every stored spelling of an event: the current name and the old names mapped to
    it. Used so filtering by an old name still finds the entries written under it."""
    name = canonical_event(event)
    return [name, *sorted(old for old, new in ALIASES.items() if new == name)]


def _clip(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _hex_id(value: Any) -> str | None:
    """Ids cross collections as hex strings; accept an ObjectId too."""
    return None if value is None else str(value)


async def record_audit(
    db: Any,
    event: str,
    *,
    user_id: str | None = None,
    detail: str | None = None,
    ip: str | None = None,
    session_id: str | None = None,
    trip_id: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Append one audit entry. Never raises."""
    try:
        name = canonical_event(event)
        if name not in EVENTS:
            log.warning("audit_unknown_event", audit_event=event)
        await db.audit_log.insert_one(
            {
                "schema_version": SCHEMA_VERSION,
                "event": name,
                "user_id": _hex_id(user_id),
                "session_id": _hex_id(session_id),
                "trip_id": _hex_id(trip_id),
                "ip": _clip(ip, 100),
                "user_agent": _clip(user_agent, _USER_AGENT_LIMIT),
                "detail": _clip(detail, _DETAIL_LIMIT),
                "created_at": datetime.now(UTC),
            }
        )
    except Exception as exc:  # an audit failure must never break the action being audited
        try:
            log.warning("audit_write_failed", audit_event=event, error=type(exc).__name__)
        except Exception:  # not even a logging problem may escape
            pass


async def recent_audit(
    db: Any, limit: int = 100, event: str | None = None, user_id: str | None = None
) -> list[dict]:
    """Newest entries first. `event` may be an old name; entries stored under it match too."""
    query: dict[str, Any] = {}
    if event:
        query["event"] = {"$in": event_names(event)}
    if user_id:
        query["user_id"] = user_id
    docs = await db.audit_log.find(query).sort("created_at", -1).to_list(limit)
    for doc in docs:
        doc["_id"] = str(doc["_id"])
    return docs


async def count_events(db: Any, event: str) -> int:
    """How many entries exist for an event, counting entries stored under its old names."""
    return await db.audit_log.count_documents({"event": {"$in": event_names(event)}})
