"""`sessions`: one record per signed-in device. See docs/DATABASE.md 4.2.

Replaces the per-token `refresh_tokens`. Raw tokens are never stored: only the
SHA-256 of the current token and of the last few previous ones, which is what makes
reuse detection possible without keeping a record per token.
"""

from __future__ import annotations

from agentflow.db.schema._base import (
    DATE,
    INT,
    STRING,
    CollectionSpec,
    IndexSpec,
    nullable,
    obj,
)

#: Why a session ended. `None` means it is still alive.
REVOKED_REASONS = ("logout", "reuse_detected", "password_changed", "admin", "user_revoked")

#: How many superseded hashes a session remembers (newest last).
MAX_PREVIOUS_HASHES = 5

# No required fields: `obj([], ...)` would emit an empty `required`, which MongoDB refuses.
_DEVICE = {
    "bsonType": "object",
    "properties": {
        "user_agent": nullable(STRING),
        "browser": nullable(STRING),
        "os": nullable(STRING),
        "ip": nullable(STRING),
    },
}

VALIDATOR = obj(
    ["user_id", "token_hash", "previous_token_hashes", "created_at", "expires_at"],
    {
        "schema_version": INT,
        "user_id": STRING,
        "token_hash": STRING,
        "previous_token_hashes": {
            "bsonType": "array",
            "items": STRING,
            "maxItems": MAX_PREVIOUS_HASHES,
        },
        "device": _DEVICE,
        "created_at": DATE,
        "last_seen_at": DATE,
        "rotated_at": nullable(DATE),
        "expires_at": DATE,
        "revoked_at": nullable(DATE),
        "revoked_reason": {
            "bsonType": ["string", "null"],
            "enum": [*REVOKED_REASONS, None],
        },
    },
)

SPEC = CollectionSpec(
    name="sessions",
    database="users",
    description="One record per signed-in device: current refresh-token hash, device, expiry, revocation.",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "sessions_token_hash",
            (("token_hash", 1),),
            unique=True,
            why="Refresh and logout find the session by the hash of the presented token; unique so a hash maps to one session.",
        ),
        IndexSpec(
            "sessions_prev_hashes",
            (("previous_token_hashes", 1),),
            why="Reuse detection: a presented token that matches a superseded hash proves it was replayed.",
        ),
        IndexSpec(
            "sessions_user_active",
            (("user_id", 1), ("revoked_at", 1), ("last_seen_at", -1)),
            why="'My devices' lists a user's live sessions by recent use; revoke-all-others scans the same keys.",
        ),
        IndexSpec(
            "sessions_expiry_ttl",
            (("expires_at", 1),),
            ttl_seconds=0,
            why="The record disappears at its absolute expiry, so no cleanup job is needed.",
        ),
    ),
)
