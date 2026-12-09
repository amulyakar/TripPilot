"""Sandbox guards.

Real tickets cost real money, and this is a student project, so the booking
path is locked to provider sandboxes by default. The check is made twice — in
the provider and again in the booking agent — because a guard that lives in one
place is a guard that one refactor can remove.

Deploying with live keys is a deliberate act: set TRAVEL_SANDBOX_ONLY=false
*and* replace the keys.
"""

from __future__ import annotations

DUFFEL_SANDBOX_PREFIX = "duffel_test_"
LITEAPI_SANDBOX_PREFIXES = ("sand_", "sandbox_")


def is_sandbox_duffel_token(token: str) -> bool:
    return bool(token) and token.startswith(DUFFEL_SANDBOX_PREFIX)


def is_sandbox_liteapi_key(key: str) -> bool:
    return bool(key) and key.startswith(LITEAPI_SANDBOX_PREFIXES)
