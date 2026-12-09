"""Curated destinations: search, name resolution and nearby lookup.

Reference data, read by the trip form (city suggestions) and the geocoder (aliases live
in data, not code). The documents come from `agentflow/travel/data/destinations.json`,
loaded by `seed_curated`.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pymongo import UpdateOne
from pymongo.collation import Collation

from agentflow.db.schema._base import SCHEMA_VERSION

DATA_FILE = Path(__file__).resolve().parents[2] / "travel" / "data" / "destinations.json"

#: Case-insensitive comparison for exact-name matching (strength 2 ignores case only).
_CI = Collation(locale="en", strength=2)

_UNRANKED = 10_000
_MAX_LIMIT = 50


# --- the curated file ----------------------------------------------------------------


def load_curated(path: Path | None = None) -> list[dict]:
    """The curated destinations from the JSON seed file (without timestamps)."""
    payload = json.loads((path or DATA_FILE).read_text(encoding="utf-8"))
    return list(payload["destinations"])


async def seed_curated(db: Any, destinations: list[dict] | None = None) -> dict[str, int]:
    """Upsert the curated destinations by slug. Safe to re-run.

    `created_at` is set once; every run refreshes `updated_at` and the curated fields,
    so an edit to the JSON reaches the database on the next seed. Destinations that are
    in the database but not in the file are left alone.
    Returns `{"total": n, "inserted": n, "updated": n}`.
    """
    docs = destinations if destinations is not None else load_curated()
    now = datetime.now(UTC)
    ops = []
    for doc in docs:
        fields = {**doc, "schema_version": SCHEMA_VERSION, "updated_at": now}
        ops.append(
            UpdateOne(
                {"slug": doc["slug"]},
                {"$set": fields, "$setOnInsert": {"created_at": now}},
                upsert=True,
            )
        )
    if not ops:
        return {"total": 0, "inserted": 0, "updated": 0}
    result = await db.destinations.bulk_write(ops, ordered=False)
    inserted = result.upserted_count
    return {"total": len(ops), "inserted": inserted, "updated": len(ops) - inserted}


# --- API view ------------------------------------------------------------------------


def public_destination(doc: dict) -> dict:
    """The shape returned by `GET /api/destinations` (docs/DATABASE.md section 7)."""
    country = doc.get("country") or {}
    coordinates = (doc.get("location") or {}).get("coordinates") or [None, None]
    return {
        "slug": doc["slug"],
        "name": doc.get("name", ""),
        "country": country.get("name"),
        "country_code": country.get("code"),
        "iata_codes": [a["iata"] for a in doc.get("airports") or [] if a.get("iata")],
        "lat": coordinates[1],
        "lon": coordinates[0],
        "timezone": doc.get("timezone"),
        "tags": list(doc.get("tags") or []),
        "popular": doc.get("popular_rank") is not None,
    }


# --- queries -------------------------------------------------------------------------


def _clamp(limit: int) -> int:
    return max(1, min(int(limit), _MAX_LIMIT))


def _rank_key(doc: dict) -> tuple[int, str]:
    return (doc.get("popular_rank") or _UNRANKED, doc.get("name", ""))


def _relevance(doc: dict, needle: str) -> int:
    """Lower is better: exact name or alias, then a prefix, then a word prefix, then a
    substring, with the airport code and slug as exact matches."""
    names = [doc.get("name", ""), *(doc.get("aliases") or [])]
    lowered = [n.casefold() for n in names]
    codes = [a.get("iata", "").casefold() for a in doc.get("airports") or []]
    if needle in lowered or needle in codes or needle == doc.get("slug", ""):
        return 0
    if any(n.startswith(needle) for n in lowered):
        return 1
    if any(re.search(rf"\b{re.escape(needle)}", n) for n in lowered):
        return 2
    return 3


async def search_destinations(db: Any, q: str | None, limit: int = 8) -> list[dict]:
    """Destinations matching what the traveller typed, best match first.

    An empty `q` returns the popular destinations ordered by `popular_rank`. Otherwise
    the text is matched case-insensitively against the name, the aliases, the slug and
    the airport codes (anywhere in the text); results are ordered exact match, prefix,
    word prefix, substring, and within each of those by `popular_rank` then name.
    Returns raw documents; use `public_destination` for the API shape.
    """
    limit = _clamp(limit)
    text = (q or "").strip()
    if not text:
        cursor = (
            db.destinations.find({"popular_rank": {"$exists": True}})
            .sort("popular_rank", 1)
            .limit(limit)
        )
        return await cursor.to_list(limit)

    needle = text.casefold()
    pattern = re.escape(text)
    flags = "i"
    query = {
        "$or": [
            {"name": {"$regex": pattern, "$options": flags}},
            {"aliases": {"$regex": pattern, "$options": flags}},
            {"slug": {"$regex": pattern, "$options": flags}},
            {"airports.iata": {"$regex": f"^{pattern}$", "$options": flags}},
        ]
    }
    docs = await db.destinations.find(query).to_list(200)
    docs.sort(key=lambda d: (_relevance(d, needle), *_rank_key(d)))
    return docs[:limit]


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


async def resolve_destination(db: Any, name: str | None) -> dict | None:
    """The destination whose slug, name or alias equals `name` (case-insensitive).

    "Goa, India" is tried as given and then as "Goa". Returns the document or None;
    never a partial match (use `search_destinations` for that).
    """
    if not name or not name.strip():
        return None
    candidates = [name.strip()]
    head = name.split(",")[0].strip()
    if head and head != candidates[0]:
        candidates.append(head)

    for text in candidates:
        doc = await db.destinations.find_one(
            {"$or": [{"slug": _slugify(text)}, {"name": text}, {"aliases": text}]},
            collation=_CI,
        )
        if doc is not None:
            return doc
    return None


async def nearby(db: Any, lon: float, lat: float, max_km: float, limit: int = 10) -> list[dict]:
    """Destinations within `max_km` of a point, nearest first, each with `distance_km`.

    Uses the `2dsphere` index through `$geoNear`.
    """
    pipeline = [
        {
            "$geoNear": {
                "near": {"type": "Point", "coordinates": [float(lon), float(lat)]},
                "distanceField": "distance_m",
                "maxDistance": float(max_km) * 1000.0,
                "spherical": True,
            }
        },
        {"$limit": _clamp(limit)},
    ]
    docs = await (await db.destinations.aggregate(pipeline)).to_list(_clamp(limit))
    for doc in docs:
        doc["distance_km"] = round(doc.pop("distance_m") / 1000.0, 1)
    return docs
