"""Drop the databases the end-to-end server leaves behind.

    python -m scripts.e2e_cleanup              # drop them
    python -m scripts.e2e_cleanup --dry-run    # only list them

`scripts/e2e_server.py` builds three databases per start, `<prefix>_e2e_users`,
`<prefix>_e2e_travel` and `<prefix>_e2e_planner`, and keeps them after the run so a failed
test can be inspected. This removes every database whose name matches exactly
`*_e2e_users`, `*_e2e_travel` or `*_e2e_planner`, and nothing else: not your development
databases, not the test databases, not the single `*_e2e` database of the previous layout.
It prints each database it dropped.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

#: `<anything>_e2e_<role>`: the three databases of an e2e prefix (a prefix ends in `_e2e`).
E2E_DATABASE = re.compile(r".+_e2e_(users|travel|planner)")


def mongodb_url() -> str:
    """`MONGODB_URL` from the environment, else from `.env` (only that line is read), else the
    default. Settings are not used: cleaning up must not need the app's secrets."""
    explicit = os.environ.get("MONGODB_URL")
    if explicit:
        return explicit
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            match = re.match(r"\s*MONGODB_URL\s*=\s*([^\s#]+)", line)
            if match:
                return match.group(1).strip("\"'")
    return "mongodb://localhost:27017"


def e2e_databases(names: list[str]) -> list[str]:
    """The names, sorted, that are databases of an e2e run. Everything else is ignored."""
    return sorted(name for name in names if E2E_DATABASE.fullmatch(name))


async def cleanup(url: str, *, dry_run: bool = False) -> list[str]:
    """Drop (or, with `dry_run`, only find) the e2e databases. Returns their names."""
    from pymongo import AsyncMongoClient

    client = AsyncMongoClient(url, serverSelectionTimeoutMS=5000, tz_aware=True)
    try:
        found = e2e_databases(await client.list_database_names())
        if not dry_run:
            for name in found:
                await client.drop_database(name)
        return found
    finally:
        await client.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Drop every *_e2e_users|travel|planner database.")
    parser.add_argument("--dry-run", action="store_true", help="list them, drop nothing")
    args = parser.parse_args(argv)

    try:
        found = asyncio.run(cleanup(mongodb_url(), dry_run=args.dry_run))
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    verb = "would drop" if args.dry_run else "dropped"
    for name in found:
        print(f"{verb} {name}")
    if not found:
        print("no e2e databases found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
