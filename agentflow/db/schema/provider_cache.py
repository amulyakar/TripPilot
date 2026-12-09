"""`provider_cache`: cached third-party API responses. See docs/DATABASE.md 4.6.

SerpApi searches are cached for 12 hours to protect the 250-per-month quota. A response
past its `expires_at` is useless (yesterday's flight price is not better than nothing),
so the TTL index runs on `expires_at` itself.
"""

from __future__ import annotations

from agentflow.db.schema._base import DATE, INT, STRING, CollectionSpec, IndexSpec, enum, obj

PROVIDERS = ("serpapi", "duffel", "liteapi", "geoapify", "open-meteo")

VALIDATOR = obj(
    ["key", "payload", "created_at", "expires_at"],
    {
        "schema_version": INT,
        "key": STRING,
        # Optional while older writers do not set it; when present it must be known.
        "provider": enum(*PROVIDERS),
        "created_at": DATE,
        "expires_at": DATE,
    },
)

SPEC = CollectionSpec(
    name="provider_cache",
    database="travel",
    description="Cached provider responses (SerpApi, Duffel, LiteAPI, Geoapify, Open-Meteo) that expire on their own.",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "provider_cache_key_unique",
            (("key", 1),),
            unique=True,
            why="One entry per request key, so a repeat of the same search is a cache hit and never a second paid call.",
        ),
        IndexSpec(
            "provider_cache_ttl",
            (("expires_at", 1),),
            ttl_seconds=0,
            why="Entries are removed at their own expiry time.",
        ),
    ),
)
