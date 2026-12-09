"""Launch the real backend with every external provider faked.

The Playwright suite drives the actual FastAPI application, the actual
orchestrator and three real MongoDB databases (`<MONGODB_PREFIX>_e2e_users`,
`..._e2e_travel`, `..._e2e_planner`). Only the outside
world is replaced: Groq and the travel providers (SerpApi, Duffel, LiteAPI,
Geoapify, Open-Meteo), all served from canned data.

That split is the point: the browser exercises genuine auth, sessions, SSE, the DAG
executor, the booking idempotency guard, the read layer and PDF rendering, while a
run is deterministic, finishes in seconds and spends none of any quota. The
production code is untouched; the doubles are injected through FastAPI's dependency
overrides from here, so nothing test-shaped ships in `agentflow/`.

    python -m scripts.e2e_server            # serves on 127.0.0.1:8001

Safety:

* Every provider key is *overwritten* with an obvious fake and every provider
  base URL points at a closed local port, so even a code path that bypasses the
  fakes cannot reach a real API or spend real quota.
* The database PREFIX always ends in `_e2e`, and exactly the three databases
  `<prefix>_users`, `<prefix>_travel` and `<prefix>_planner` are dropped and
  rebuilt (collections, validators, indexes, demo accounts, destinations) on every
  start. Your development databases are never touched. Set E2E_KEEP_DB=1 to keep
  the data. `python -m scripts.e2e_cleanup` removes every e2e database afterwards.
"""

import asyncio
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


#: The setting that names the databases, and its legacy name (still accepted, see config.py).
_PREFIX_VARIABLES = ("MONGODB_PREFIX", "MONGODB_DB")


def _base_prefix() -> str:
    """The development database prefix, so the e2e one can be derived from it.

    Taken from the environment (`MONGODB_PREFIX`, else the legacy `MONGODB_DB`), else
    from the same two lines of `.env` (only those lines are read), else the project
    default.
    """
    for name in _PREFIX_VARIABLES:
        explicit = os.environ.get(name)
        if explicit:
            return explicit
    env_file = ROOT / ".env"
    if env_file.exists():
        lines = env_file.read_text(encoding="utf-8").splitlines()
        for name in _PREFIX_VARIABLES:
            for line in lines:
                match = re.match(rf"\s*{name}\s*=\s*([^\s#]+)", line)
                if match:
                    return match.group(1).strip("\"'")
    return "tp"


def _e2e_prefix() -> str:
    base = _base_prefix()
    return base if base.endswith("_e2e") else f"{base}_e2e"


# --- environment: must be set before agentflow.config is imported -------------

os.environ.setdefault("GROQ_API_KEY", "gsk_e2e_not_real")
os.environ.setdefault("JWT_SECRET", "e" * 48)
os.environ["ENVIRONMENT"] = "e2e"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["MONGODB_PREFIX"] = _e2e_prefix()
os.environ.pop("MONGODB_DB", None)  # the legacy name of the same setting: never let it compete
os.environ.setdefault("APPROVAL_TIMEOUT_SECONDS", "20")

os.environ["TRAVEL_SANDBOX_ONLY"] = "true"
os.environ.setdefault("AUTO_BOOK", "true")
# The existing Playwright stacks (MAIN and GATED) exercise booking during the run, so review
# mode is off by default here. Set REVIEW_BEFORE_BOOKING=true to start a review-mode stack
# (the plan is shown first and booking happens on POST /api/workflows/{id}/book).
os.environ.setdefault("REVIEW_BEFORE_BOOKING", "false")
# Overwritten, never setdefault: a real key left in the shell must not leak in.
# The Duffel and LiteAPI values have the sandbox prefixes so the booking safety
# guard passes, which is the path the e2e suite needs to exercise.
os.environ["SERPAPI_API_KEY"] = "serp_e2e_not_real"
os.environ["DUFFEL_API_TOKEN"] = "duffel_test_e2e_not_real"
os.environ["LITEAPI_API_KEY"] = "sand_e2e_not_real"
os.environ["GEOAPIFY_API_KEY"] = "geo_e2e_not_real"
# Port 9 (discard) is closed: a stray real call fails instantly and harmlessly.
os.environ["DUFFEL_BASE_URL"] = "http://127.0.0.1:9"
os.environ["LITEAPI_BASE_URL"] = "http://127.0.0.1:9"

PORT = int(os.environ.get("E2E_PORT", "8001"))


async def _reset_database() -> None:
    """Drop and rebuild the three e2e databases (schema, demo accounts, destinations)."""
    from pymongo import AsyncMongoClient

    from agentflow.config import get_settings
    from agentflow.db.client import TripPilotDB
    from scripts.init_db import bootstrap

    settings = get_settings()
    prefix = settings.mongodb_prefix
    assert prefix.endswith("_e2e"), f"refusing to reset non-e2e databases of prefix {prefix!r}"

    client = AsyncMongoClient(
        settings.mongodb_url, serverSelectionTimeoutMS=5000, tz_aware=True
    )
    try:
        # Exactly <prefix>_users, <prefix>_travel and <prefix>_planner, and nothing else.
        database = TripPilotDB.for_prefix(client, prefix)
        if os.environ.get("E2E_KEEP_DB") != "1":
            await database.drop_all(force=True)
        result = await bootstrap(database, seed_accounts=True, quiet=True)
        for problem in result.get("problems") or []:
            print(f"WARNING: database bootstrap: {problem}", flush=True)
    finally:
        await client.close()


def build_app():
    from agentflow.api.deps import get_database, get_executor, get_router
    from agentflow.api.main import app
    from agentflow.db.client import get_db
    from tests.fakes.stack import make_fake_stack

    database = get_db()
    router, executor = make_fake_stack(database, approval_timeout_seconds=20)

    app.dependency_overrides[get_database] = lambda: database
    app.dependency_overrides[get_router] = lambda: router
    app.dependency_overrides[get_executor] = lambda: executor
    return app


def main() -> None:
    import uvicorn

    asyncio.run(_reset_database())
    print(
        f"e2e backend on http://127.0.0.1:{PORT} "
        f"(databases {os.environ['MONGODB_PREFIX']}_users|travel|planner, faked providers)",
        flush=True,
    )
    uvicorn.run(build_app(), host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
