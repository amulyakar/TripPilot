"""Build a database in the OLD (engine-shaped) layout, for the migration tests.

Documents and index names follow the previous `agentflow/db/indexes.py` and the
repositories that wrote them: users with `is_active` and `last_login`, one
`refresh_tokens` row per token, `workflows` and friends, and `bookings` keyed by
`workflow_id`. No validators, as before.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pymongo import ASCENDING, DESCENDING

NOW = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)

DEMO_PASSWORD = "AgentFlowDemo2026"

#: The migration must keep whatever hash is there, so recognisable strings are enough for
#: the other two accounts and let the tests assert they survived byte for byte. The demo
#: account gets a real argon2id hash so the test can sign in after the migration.
HASH_B = "$argon2id$v=19$m=65536,t=3,p=4$legacyB$hashB"
HASH_C = "$argon2id$v=19$m=65536,t=3,p=4$legacyC$hashC"


async def build_legacy_database(db: Any) -> dict[str, Any]:
    """Create the old collections, indexes and documents. Returns the user ids."""
    from agentflow.auth.passwords import hash_password

    demo_hash = hash_password(DEMO_PASSWORD)

    # --- users (unique email under its old name) ---------------------------------------
    await db.users.create_index([("email", ASCENDING)], unique=True, name="email_unique")
    users = await db.users.insert_many(
        [
            {"name": "Demo User", "email": "demo@trippilot.app", "password_hash": demo_hash,
             "role": "user", "is_active": True, "created_at": NOW, "last_login": NOW + timedelta(days=1)},
            {"name": "Platform Administrator", "email": "admin@trippilot.app", "password_hash": HASH_B,
             "role": "admin", "is_active": True, "created_at": NOW, "last_login": None},
            {"name": "Suspended Person", "email": "gone@trippilot.app", "password_hash": HASH_C,
             "role": "user", "is_active": False, "created_at": NOW, "last_login": NOW},
        ]
    )

    # --- refresh_tokens ------------------------------------------------------------------
    await db.refresh_tokens.create_index([("token_hash", ASCENDING)], unique=True, name="token_hash_unique")
    await db.refresh_tokens.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0, name="refresh_ttl")
    await db.refresh_tokens.create_index([("family_id", ASCENDING)], name="family_lookup")
    await db.refresh_tokens.insert_many(
        [
            {"token_hash": f"h{i}", "user_id": str(users.inserted_ids[0]), "family_id": "f1",
             "used": i < 2, "revoked": False, "created_at": NOW,
             "expires_at": datetime.now(UTC) + timedelta(days=5)}
            for i in range(3)
        ]
    )

    # --- the engine's collections -----------------------------------------------------------
    await db.workflows.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_history")
    await db.workflows.create_index([("status", ASCENDING)], name="status_lookup")
    await db.workflows.insert_many(
        [{"user_id": str(users.inserted_ids[0]), "user_request": f"Plan trip {i}", "status": "completed",
          "created_at": NOW} for i in range(4)]
    )
    await db.workflow_tasks.create_index(
        [("workflow_id", ASCENDING), ("task_id", ASCENDING)], unique=True, name="workflow_task_unique"
    )
    await db.workflow_tasks.insert_many(
        [{"workflow_id": "w1", "task_id": i, "agent": "flight_agent"} for i in range(1, 9)]
    )
    await db.agent_events.create_index([("workflow_id", ASCENDING), ("seq", ASCENDING)], name="event_sequence")
    await db.agent_events.insert_many([{"workflow_id": "w1", "seq": i, "type": "task_started"} for i in range(5)])
    await db.llm_calls.create_index([("workflow_id", ASCENDING)], name="calls_by_workflow")
    await db.llm_calls.insert_many([{"workflow_id": "w1", "model": "m", "total_tokens": 100} for _ in range(6)])
    await db.research_raw.create_index([("workflow_id", ASCENDING)], name="research_by_workflow")
    await db.research_raw.insert_one({"workflow_id": "w1", "text": "raw"})
    await db.search_cache.create_index([("query_hash", ASCENDING)], unique=True, name="query_hash_unique")
    await db.search_cache.insert_one({"query_hash": "q", "results": []})
    await db.tool_invocations.create_index([("workflow_id", ASCENDING)], name="tools_by_workflow")
    await db.tool_invocations.insert_one({"workflow_id": "w1", "tool": "calculator"})

    # --- bookings keyed by workflow ------------------------------------------------------------
    await db.bookings.create_index(
        [("workflow_id", ASCENDING), ("kind", ASCENDING)], unique=True, name="booking_workflow_kind_unique"
    )
    await db.bookings.create_index([("user_id", ASCENDING)], name="bookings_by_user")
    await db.bookings.insert_many(
        [
            {"workflow_id": "w1", "user_id": str(users.inserted_ids[0]), "kind": "flight",
             "status": "confirmed", "reference": "YK2QYW"},
            {"workflow_id": "w1", "user_id": str(users.inserted_ids[0]), "kind": "hotel",
             "status": "confirmed", "reference": "H123"},
        ]
    )

    # --- kept in place: audit_log, login_attempts, provider_cache ---------------------------------
    await db.audit_log.create_index([("created_at", DESCENDING)], name="audit_recent")
    await db.audit_log.create_index([("user_id", ASCENDING)], name="audit_by_user")
    await db.audit_log.create_index([("event", ASCENDING)], name="audit_by_event")
    await db.audit_log.insert_many(
        [
            {"event": "login_ok", "user_id": str(users.inserted_ids[0]), "detail": None, "ip": "1.1.1.1", "created_at": NOW},
            {"event": "injection_blocked", "user_id": str(users.inserted_ids[0]), "detail": "score=0.9", "ip": None, "created_at": NOW},
            {"event": "account_locked", "user_id": None, "detail": "x@y.com", "ip": "2.2.2.2", "created_at": NOW},
        ]
    )
    await db.login_attempts.create_index([("key", ASCENDING)], unique=True, name="attempt_key_unique")
    await db.login_attempts.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0, name="attempt_ttl")
    await db.login_attempts.insert_one(
        {"key": "demo@trippilot.app|1.1.1.1", "count": 2, "expires_at": datetime.now(UTC) + timedelta(minutes=10)}
    )
    await db.provider_cache.create_index([("key", ASCENDING)], unique=True, name="provider_cache_key_unique")
    await db.provider_cache.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0, name="provider_cache_ttl")
    await db.provider_cache.insert_one(
        {"key": "serpapi:x", "payload": {"a": 1}, "created_at": NOW, "expires_at": datetime.now(UTC) + timedelta(hours=3)}
    )

    return {"user_ids": [str(i) for i in users.inserted_ids], "demo_hash": demo_hash}
