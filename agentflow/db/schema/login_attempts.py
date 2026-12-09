"""`login_attempts`: brute-force throttle counters. See docs/DATABASE.md 4.3.

One document per `email|ip` key. Five failures in 15 minutes lock that pair out; the
TTL index is the sliding window, so the document simply disappears.
"""

from __future__ import annotations

from agentflow.db.schema._base import DATE, INT, STRING, CollectionSpec, IndexSpec, obj

VALIDATOR = obj(
    ["key", "count", "first_at", "expires_at"],
    {
        "schema_version": INT,
        "key": STRING,
        "count": INT,
        "first_at": DATE,
        "expires_at": DATE,
    },
)

SPEC = CollectionSpec(
    name="login_attempts",
    database="users",
    description="Failed-sign-in counters per email and IP (expire on their own).",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "login_attempts_key",
            (("key", 1),),
            unique=True,
            why="One counter per email+IP pair; unique so concurrent failures increment the same document.",
        ),
        IndexSpec(
            "login_attempts_ttl",
            (("expires_at", 1),),
            ttl_seconds=0,
            why="The 15-minute window slides by deleting the counter at its expiry.",
        ),
    ),
)
