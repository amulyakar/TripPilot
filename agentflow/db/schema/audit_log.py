"""`audit_log`: security and booking audit trail. See docs/DATABASE.md 4.4.

`event` is a string, not an enum: the repository normalises known names and still
writes an unexpected one (an audit call must never fail), so the validator only
requires that an event name and a time exist.
"""

from __future__ import annotations

from agentflow.db.schema._base import DATE, INT, STRING, CollectionSpec, IndexSpec, nullable, obj

#: 400 days, in seconds.
AUDIT_RETENTION_SECONDS = 400 * 24 * 60 * 60

VALIDATOR = obj(
    ["event", "created_at"],
    {
        "schema_version": INT,
        "event": STRING,
        "user_id": nullable(STRING),
        "session_id": nullable(STRING),
        "trip_id": nullable(STRING),
        "ip": nullable(STRING),
        "user_agent": nullable(STRING),
        "detail": nullable(STRING),
        "created_at": DATE,
    },
)

SPEC = CollectionSpec(
    name="audit_log",
    database="users",
    description="Append-only trail of security and booking events; entries expire after 400 days.",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "audit_event_time",
            (("event", 1), ("created_at", -1)),
            why="The admin audit view filters by event and shows the newest first; health counts blocked requests.",
        ),
        IndexSpec(
            "audit_user_time",
            (("user_id", 1), ("created_at", -1)),
            why="What happened on one account, newest first.",
        ),
        IndexSpec(
            "audit_ttl",
            (("created_at", 1),),
            ttl_seconds=AUDIT_RETENTION_SECONDS,
            why="Entries are kept for 400 days, then removed.",
        ),
    ),
)
