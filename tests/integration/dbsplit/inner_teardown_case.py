"""Run BY `test_teardown.py` in a child pytest process; never collected on its own.

The file name does not match `test_*.py`, so the normal run skips it. The child is started
with a throwaway `MONGODB_PREFIX` so the real conftest (session fixture and `db` fixture) can
be watched creating the three test databases, and dropping them again at the end.
"""

from __future__ import annotations

import os


def test_a_stale_database_from_an_earlier_session_is_gone_at_session_start():
    """The session fixture dropped the stale databases, then built the schema fresh."""
    from pymongo import MongoClient

    from agentflow.config import get_settings

    with MongoClient(get_settings().mongodb_url, serverSelectionTimeoutMS=3000) as client:
        stale = client[os.environ["DBSPLIT_STALE_DB"]]
        assert "stale_marker" not in stale.list_collection_names()
        assert "users" in stale.list_collection_names()  # rebuilt, with its schema


async def test_the_three_test_databases_exist_while_the_session_runs(schema_db):
    by_database = await schema_db.collections_by_database()
    assert len(by_database) == 3 and all(by_database.values())
    assert not os.environ.get("DBSPLIT_INNER_FAIL"), "deliberate failure: the databases must still be dropped"
