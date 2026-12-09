"""Fixtures for the API tests.

They build on the shared `db` fixture (clean `<MONGODB_PREFIX>_test_*` databases per
test) and nothing else from `tests/conftest.py`, so they do not depend on the
engine's fakes. Run with `MONGODB_PREFIX=tp_api`.
"""

import pytest_asyncio

from tests.support.api import open_stack


@pytest_asyncio.fixture
async def stack(db):
    """The real app on a real, schema-validated database; the executor and the guard are fakes."""
    stack, app = await open_stack(db)
    try:
        yield stack
    finally:
        app.dependency_overrides.clear()
        await stack.http.aclose()


@pytest_asyncio.fixture
async def alice(stack):
    return await stack.user("alice@test.com", name="Alice Rao")


@pytest_asyncio.fixture
async def bob(stack):
    return await stack.user("bob@test.com", name="Bob Iyer")


@pytest_asyncio.fixture
async def admin(stack):
    return await stack.user("admin@test.com", role="admin", name="Ada Min")
