"""The test databases never outlive the pytest session.

`tests/conftest.py` drops `<prefix>_test_users|travel|planner` before the session and after
it, also when tests failed, so nothing lingers in MongoDB Compass. Two checks: the drop
helper does exactly that to a throwaway prefix, and a real child pytest session (with the
real conftest) leaves nothing behind, passing or failing.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from pymongo import MongoClient

from agentflow.config import get_settings
from agentflow.db.layout import database_names
from tests.support.databases import drop_trio, trio_exists

ROOT = Path(__file__).resolve().parents[3]
INNER_CASE = Path(__file__).with_name("inner_teardown_case.py")


@pytest.fixture
def throwaway() -> str:
    """A prefix of its own, with everything under it (and a bystander) dropped afterwards."""
    prefix = f"{get_settings().test_prefix}_td_{uuid.uuid4().hex[:8]}"
    url = get_settings().mongodb_url
    drop_trio(url, prefix)
    yield prefix
    drop_trio(url, prefix)
    with MongoClient(url, serverSelectionTimeoutMS=3000) as client:
        client.drop_database(f"{prefix}_bystander")


def make_databases(url: str, names) -> None:
    with MongoClient(url, serverSelectionTimeoutMS=3000) as client:
        for name in names:
            client[name].stale_marker.insert_one({"x": 1})  # a database exists once it holds a collection


# --- the drop helper -----------------------------------------------------------------------------


def test_drop_trio_drops_exactly_the_three_databases_of_a_prefix(throwaway):
    url = get_settings().mongodb_url
    trio = database_names(throwaway)
    bystander = f"{throwaway}_bystander"
    make_databases(url, [*trio.values(), bystander])
    assert trio_exists(url, throwaway) == sorted(trio.values())

    dropped = drop_trio(url, throwaway)

    assert sorted(dropped) == sorted(trio.values())
    assert trio_exists(url, throwaway) == []
    with MongoClient(url, serverSelectionTimeoutMS=3000) as client:
        assert bystander in client.list_database_names()  # not part of the trio: left alone


def test_drop_trio_is_a_no_op_when_nothing_exists(throwaway):
    assert drop_trio(get_settings().mongodb_url, throwaway) == []


def test_drop_trio_refuses_a_prefix_that_cannot_name_databases():
    with pytest.raises(ValueError):
        drop_trio(get_settings().mongodb_url, "not a prefix")


# --- a real child session ---------------------------------------------------------------------------


def run_child_session(prefix: str, *, fail: bool) -> subprocess.CompletedProcess:
    env = {**os.environ, "MONGODB_PREFIX": prefix, "DBSPLIT_STALE_DB": f"{prefix}_test_users"}
    env.pop("MONGODB_DB", None)  # the legacy name must not compete with the prefix
    if fail:
        env["DBSPLIT_INNER_FAIL"] = "1"
    else:
        env.pop("DBSPLIT_INNER_FAIL", None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", str(INNER_CASE), "-p", "no:cacheprovider", "--tb=line"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=240,
    )


@pytest.mark.parametrize("fail", [False, True], ids=["passing session", "failing session"])
def test_a_session_leaves_no_test_database_behind(throwaway, fail):
    url = get_settings().mongodb_url
    test_prefix = f"{throwaway}_test"
    # A leftover from an earlier session: the child must find it gone, and nothing may stay.
    make_databases(url, [f"{test_prefix}_users", f"{test_prefix}_travel"])
    assert trio_exists(url, test_prefix)

    child = run_child_session(throwaway, fail=fail)

    output = child.stdout + child.stderr
    if fail:
        assert child.returncode == 1 and "deliberate failure" in output, output
    else:
        assert child.returncode == 0, output
    assert trio_exists(url, test_prefix) == [], f"left behind after the session:\n{output}"
