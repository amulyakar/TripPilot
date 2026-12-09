"""Which databases TripPilot uses, and how they are named.

Three MongoDB databases, all derived from ONE prefix (`MONGODB_PREFIX`, default `tp`):

    {prefix}_users    who:  users, sessions, login_attempts, audit_log
    {prefix}_travel   what: destinations, provider_cache, trips, itineraries, bookings
    {prefix}_planner  how each plan was made: runs, run_steps

Nothing in `{prefix}_planner` is about models, tokens or prompts (docs/DATABASE.md): it
records which steps ran, in what order, how long each took and how it ended.

Which collection lives in which database is declared by each collection's spec
(`agentflow/db/schema/*.py`, field `database`); this module only knows the three roles and
how to turn a prefix into names. It imports nothing from the rest of the application, so
configuration, the schema and the scripts can all use it.
"""

from __future__ import annotations

import re

#: The three databases, by role. The database name is `{prefix}_{role}`.
DATABASE_ROLES: tuple[str, ...] = ("users", "travel", "planner")

#: One line per role, for init_db and the docs.
DATABASE_PURPOSE: dict[str, str] = {
    "users": "who: accounts, sign-in sessions, login throttling and the audit trail",
    "travel": "what: destinations, provider cache, trips, itineraries and bookings",
    "planner": "how each plan was made: one run per planning attempt, one step per stage",
}

DEFAULT_PREFIX = "tp"

#: The single database of the previous layout (the old default `MONGODB_DB`). It is never
#: read or written by the application any more; init_db only mentions it when it exists.
LEGACY_DB_NAME = "travel_planner"

#: Leaves room for the longest suffix we add (`_scratch_xxxxxxxx`) and the role (`_planner`)
#: inside MongoDB's 63-character limit on a database name.
MAX_PREFIX_LENGTH = 40

_PREFIX = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def check_prefix(prefix: str) -> str:
    """Return `prefix` if it can safely name three databases, else raise `ValueError`.

    Letters, digits, `_` and `-`, starting with a letter or digit. MongoDB forbids
    `/ \\ . " $ * < > : | ?` and spaces in a database name (Windows is the strictest), and
    a prefix that merely looks harmless today ("my.travel") would fail on one platform.
    """
    if not isinstance(prefix, str) or not prefix:
        raise ValueError("the database prefix must not be empty")
    if len(prefix) > MAX_PREFIX_LENGTH:
        raise ValueError(f"the database prefix is limited to {MAX_PREFIX_LENGTH} characters")
    if not _PREFIX.fullmatch(prefix):
        raise ValueError(
            f"invalid database prefix {prefix!r}: use letters, digits, '_' and '-', "
            "starting with a letter or digit"
        )
    return prefix


def database_names(prefix: str) -> dict[str, str]:
    """`{"users": "<prefix>_users", "travel": "<prefix>_travel", "planner": "<prefix>_planner"}`."""
    check_prefix(prefix)
    return {role: f"{prefix}_{role}" for role in DATABASE_ROLES}
