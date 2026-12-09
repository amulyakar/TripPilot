"""Destination suggestions for the trip form.

Mounted by `agentflow/api/main.py` with the prefix `/api/destinations`.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agentflow.api.deps import current_user, get_database
from agentflow.db.repositories.destinations import public_destination, search_destinations

router = APIRouter()


@router.get("")
async def destinations(
    q: str = Query("", max_length=80, description="What the traveller typed; empty returns the popular cities."),
    limit: int = Query(8, ge=1, le=50),
    _user: dict = Depends(current_user),
    db: Any = Depends(get_database),
) -> dict:
    """`{ items: [ { slug, name, country, country_code, iata_codes, lat, lon, timezone, tags, popular } ] }`

    An empty `q` returns the popular destinations in `popular_rank` order. Otherwise
    matches the name, the aliases ("Bombay"), the slug and the airport codes,
    case-insensitively, best match first.
    """
    docs = await search_destinations(db, q, limit)
    return {"items": [public_destination(doc) for doc in docs]}
