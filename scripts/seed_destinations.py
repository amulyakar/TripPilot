"""Seed (and optionally re-verify) the curated destinations.

    python -m scripts.seed_destinations                 # upsert into <MONGODB_PREFIX>_travel
    python -m scripts.seed_destinations --prefix NAME   # the databases of an explicit prefix
    python -m scripts.seed_destinations --verify        # re-check the JSON against live sources

The data is `agentflow/travel/data/destinations.json`. Seeding upserts by slug, so it is
safe to run any number of times; `created_at` is kept and `updated_at` moves.

`--verify` is the check that was used to write the file, kept so it can be repeated: for
every destination it asks Open-Meteo geocoding for the place (by name, then by alias,
accepting a result in the same country within a few kilometres of the stored point, with
the same time zone) and asks Duffel place suggestions for every airport code (same code,
same country, same name). It calls two external APIs and uses the Duffel sandbox token
from the workspace `.env`; the token is never printed. Exit status 1 on any mismatch.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OPEN_METEO_URL = "https://geocoding-api.open-meteo.com/v1/search"

#: A verified point may differ from Open-Meteo's by this much (rounding, a re-indexed place).
MAX_POINT_DRIFT_KM = 5.0


def say(text: str = "") -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(encoding, "replace").decode(encoding))


async def seed_destinations(db: Any) -> dict[str, int]:
    """Upsert the curated destinations by slug. Returns `{total, inserted, updated}`."""
    from agentflow.db.repositories.destinations import seed_curated

    return await seed_curated(db)


# --- verification against live sources -----------------------------------------------------


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(a))


async def _open_meteo_candidates(http: Any, term: str, country_code: str) -> list[dict]:
    response = await http.get(
        OPEN_METEO_URL,
        params={"name": term, "count": 10, "language": "en", "format": "json", "countryCode": country_code},
    )
    if response.status_code != 200:
        return []
    return list(response.json().get("results") or [])


async def verify_location(http: Any, dest: dict) -> list[str]:
    """Problems with a destination's coordinates, country and time zone (empty = verified)."""
    lon, lat = dest["location"]["coordinates"]
    code = dest["country"]["code"]
    terms = [dest["name"], *dest.get("aliases", [])]
    nearest: tuple[float, dict] | None = None
    for term in terms:
        for candidate in await _open_meteo_candidates(http, term, code):
            if str(candidate.get("country_code", "")).upper() != code:
                continue
            distance = haversine_km(lat, lon, candidate["latitude"], candidate["longitude"])
            if nearest is None or distance < nearest[0]:
                nearest = (distance, candidate)
        if nearest is not None and nearest[0] <= MAX_POINT_DRIFT_KM:
            break
    if nearest is None:
        return [f"{dest['slug']}: Open-Meteo found nothing for {terms} in {code}"]
    distance, match = nearest
    problems = []
    if distance > MAX_POINT_DRIFT_KM:
        problems.append(
            f"{dest['slug']}: nearest Open-Meteo place '{match.get('name')}' is {distance:.1f} km "
            f"from the stored point"
        )
    elif match.get("timezone") != dest.get("timezone"):
        problems.append(
            f"{dest['slug']}: time zone {dest.get('timezone')} != Open-Meteo {match.get('timezone')}"
        )
    return problems


async def verify_airports(http: Any, dest: dict, base_url: str, headers: dict[str, str]) -> list[str]:
    """Problems with a destination's airport codes (empty = every code verified)."""
    problems = []
    code = dest["country"]["code"]
    for airport in dest.get("airports", []):
        response = await http.get(
            f"{base_url}/places/suggestions", params={"query": airport["iata"]}, headers=headers
        )
        if response.status_code != 200:
            problems.append(f"{dest['slug']}: Duffel answered {response.status_code} for {airport['iata']}")
            continue
        hits = [
            p
            for p in response.json().get("data", [])
            if p.get("type") == "airport" and str(p.get("iata_code", "")).upper() == airport["iata"]
        ]
        if not hits:
            problems.append(f"{dest['slug']}: Duffel does not list airport {airport['iata']}")
            continue
        hit = hits[0]
        if hit.get("iata_country_code") != code:
            problems.append(f"{dest['slug']}: {airport['iata']} is in {hit.get('iata_country_code')}, not {code}")
        if hit.get("name") != airport.get("name"):
            problems.append(f"{dest['slug']}: {airport['iata']} is named '{hit.get('name')}' by Duffel")
    return problems


async def verify_all(
    destinations: list[dict],
    http: Any,
    *,
    duffel_token: str,
    duffel_base_url: str = "https://api.duffel.com",
    pause: float = 0.25,
) -> dict[str, list[str]]:
    """Verify every destination. Returns `{slug: [problems]}` for those with problems."""
    headers = {
        "Authorization": f"Bearer {duffel_token}",
        "Duffel-Version": "v2",
        "Accept": "application/json",
    }
    failures: dict[str, list[str]] = {}
    for dest in destinations:
        problems = await verify_location(http, dest)
        await asyncio.sleep(pause)
        problems += await verify_airports(http, dest, duffel_base_url, headers)
        await asyncio.sleep(pause)
        if problems:
            failures[dest["slug"]] = problems
    return failures


async def run_verify() -> int:
    import httpx

    from agentflow.config import get_settings
    from agentflow.db.repositories.destinations import load_curated

    settings = get_settings()
    if not settings.duffel_api_token:
        say("FAILED: DUFFEL_API_TOKEN is empty, so airport codes cannot be verified.")
        return 1
    destinations = load_curated()
    say(f"Verifying {len(destinations)} destinations against Open-Meteo and Duffel ...")
    async with httpx.AsyncClient(timeout=20) as http:
        failures = await verify_all(
            destinations,
            http,
            duffel_token=settings.duffel_api_token,
            duffel_base_url=settings.duffel_base_url,
        )
    if failures:
        for problems in failures.values():
            for problem in problems:
                say(f"  MISMATCH {problem}")
        say(f"FAILED: {len(failures)} destination(s) did not verify.")
        return 1
    say("All destinations verified.")
    return 0


async def run_seed(db_name: str | None) -> int:
    from pymongo import AsyncMongoClient

    from agentflow.config import get_settings
    from agentflow.db.client import TripPilotDB
    from agentflow.db.schema import ensure_collection
    from agentflow.db.schema.destinations import SPEC

    settings = get_settings()
    name = db_name or settings.mongodb_prefix
    client = AsyncMongoClient(settings.mongodb_url, serverSelectionTimeoutMS=5000, tz_aware=True)
    try:
        db = TripPilotDB.for_prefix(client, name)
        await ensure_collection(db, SPEC)
        result = await seed_destinations(db)
        say(
            f"seed_destinations: '{name}' - {result['total']} destinations "
            f"({result['inserted']} inserted, {result['updated']} updated)"
        )
        return 0
    except Exception as exc:
        say(f"FAILED: {type(exc).__name__}: {exc}")
        return 1
    finally:
        await client.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Seed or verify the curated destinations.")
    parser.add_argument("--prefix", help="seed the databases of this prefix instead of MONGODB_PREFIX")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="re-check the JSON against Open-Meteo and Duffel (network; nothing is written)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    args = parse_args(argv)
    return asyncio.run(run_verify() if args.verify else run_seed(args.prefix))


if __name__ == "__main__":
    sys.exit(main())
