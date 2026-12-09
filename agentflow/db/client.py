"""MongoDB client lifecycle, and the one object the application uses as "the database".

Uses PyMongo's `AsyncMongoClient`, not Motor. Motor is deprecated and receives
only critical fixes until May 2027; `AsyncMongoClient` is its stated
replacement and the right choice for a FastAPI application.

One client per process, created lazily. The driver owns its own connection
pool, so creating a second client per request would be waste, not safety.

TripPilot keeps its data in THREE databases named from one prefix (`MONGODB_PREFIX`,
default `tp`): `{prefix}_users`, `{prefix}_travel` and `{prefix}_planner`
(`agentflow/db/layout.py`). `TripPilotDB` hides that split from every caller:

    db.users, db["sessions"]      -> the collections of `{prefix}_users`
    db.trips, db["bookings"]      -> the collections of `{prefix}_travel`
    db.runs, db["run_steps"]      -> the collections of `{prefix}_planner`

A collection is routed by NAME, and the name is looked up in the collection specs
(`agentflow/db/schema`, field `database`), so there is one place that says where a
collection lives. A name that is not a declared collection raises a clear error instead of
quietly creating a stray collection in the wrong database.
"""

from __future__ import annotations

from functools import lru_cache
from types import MappingProxyType
from typing import Any, Mapping

from pymongo import AsyncMongoClient

from agentflow.config import get_settings
from agentflow.db.layout import DATABASE_ROLES, database_names

_client: AsyncMongoClient | None = None


def get_client() -> AsyncMongoClient:
    global _client
    if _client is None:
        settings = get_settings()
        _client = AsyncMongoClient(
            settings.mongodb_url,
            serverSelectionTimeoutMS=5000,
            tz_aware=True,
        )
    return _client


class UnknownCollectionError(LookupError):
    """A collection name that no schema spec declares."""


@lru_cache(maxsize=1)
def collection_roles() -> Mapping[str, str]:
    """`{collection name: database role}`, read from the collection specs (cached)."""
    from agentflow.db.schema import load_specs

    return MappingProxyType({spec.name: spec.database for spec in load_specs(allow_missing=True)})


#: Server-level commands: they belong to no database, so they run on the admin database.
_SERVER_COMMANDS = frozenset({"ping", "buildinfo", "hello", "ismaster", "serverstatus", "listdatabases"})

#: Commands whose argument is a collection name: they run on the database that holds it.
_COLLECTION_COMMANDS = frozenset(
    {"collmod", "create", "drop", "listindexes", "createindexes", "dropindexes", "collstats", "validate"}
)


class TripPilotDB:
    """The application's database: three MongoDB databases behind one object.

    Collections are reached by name, as on a plain database, and land in the right one:

        await db.users.find_one({...})          # {prefix}_users
        await db["trips"].insert_one({...})     # {prefix}_travel
        await db.runs.count_documents({})       # {prefix}_planner

    Everything else a caller used to do on "the database" has an honest equivalent here:

    * `databases`           role (`users`, `travel`, `planner`) -> the pymongo database
    * `names`               role -> database name
    * `database_for(name)`  the pymongo database that holds one collection
    * `role_of(name)`       the role of that database
    * `list_collection_names()`  the collections that exist, across all three databases
    * `create_collection`, `drop_collection`, `get_collection`  routed by collection name
    * `command(...)`        server commands (`ping`) and collection commands (`collMod`)
    * `status()`            a read-only report on all three databases (health pages)
    * `drop_all()`          drop the three databases (tests and throwaway setups)

    Build one with `get_db()` (the configured databases), `for_prefix(client, prefix)` (any
    prefix, e.g. the test databases) or `single(database)` (the previous layout, in which
    everything lived in one database; used only by the migration).
    """

    def __init__(
        self,
        databases: Mapping[str, Any],
        *,
        roles: Mapping[str, str] | None = None,
        prefix: str | None = None,
    ) -> None:
        wrong = set(databases) ^ set(DATABASE_ROLES)
        if wrong:
            raise ValueError(
                f"TripPilotDB needs exactly one database per role ({', '.join(DATABASE_ROLES)}); "
                f"got {sorted(databases)}"
            )
        self._databases = MappingProxyType({role: databases[role] for role in DATABASE_ROLES})
        self._roles = roles
        #: The prefix the three names were derived from, or None for `single`.
        self.prefix = prefix

    # --- construction --------------------------------------------------------------------

    @classmethod
    def for_prefix(cls, client: Any, prefix: str, *, roles: Mapping[str, str] | None = None) -> TripPilotDB:
        """The three databases `{prefix}_users`, `{prefix}_travel`, `{prefix}_planner` of `client`."""
        names = database_names(prefix)
        return cls({role: client[name] for role, name in names.items()}, roles=roles, prefix=prefix)

    @classmethod
    def single(cls, database: Any, *, roles: Mapping[str, str] | None = None) -> TripPilotDB:
        """Every role in ONE database: the layout of the version before the split.

        Only the migration of that old layout should use this.
        """
        return cls({role: database for role in DATABASE_ROLES}, roles=roles)

    # --- the databases -------------------------------------------------------------------

    @property
    def databases(self) -> Mapping[str, Any]:
        """role -> pymongo `AsyncDatabase`."""
        return self._databases

    @property
    def names(self) -> dict[str, str]:
        """role -> database name."""
        return {role: database.name for role, database in self._databases.items()}

    @property
    def client(self) -> Any:
        return self._databases[DATABASE_ROLES[0]].client

    def _distinct_databases(self) -> list[Any]:
        seen: dict[str, Any] = {}
        for database in self._databases.values():
            seen.setdefault(database.name, database)
        return list(seen.values())

    # --- routing -------------------------------------------------------------------------

    def _role_map(self) -> Mapping[str, str]:
        return self._roles if self._roles is not None else collection_roles()

    def collection_names(self) -> list[str]:
        """The declared collections (all of them, whether or not they exist yet)."""
        return sorted(self._role_map())

    def role_of(self, collection: str) -> str:
        """`users`, `travel` or `planner`: which database holds `collection`."""
        try:
            return self._role_map()[collection]
        except KeyError:
            known = ", ".join(sorted(self._role_map()))
            raise UnknownCollectionError(
                f"unknown collection {collection!r}: TripPilot's collections are {known}. "
                "A new collection must be declared in agentflow/db/schema (with the database "
                "it belongs to) before it is used."
            ) from None

    def database_for(self, collection: str) -> Any:
        """The pymongo database that holds `collection`."""
        return self._databases[self.role_of(collection)]

    def __getattr__(self, name: str) -> Any:
        # Only called for names that are not real attributes. Underscore names are never
        # collections: refusing them keeps copy/pickle/inspection tools from being routed.
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self.database_for(name)[name]
        except UnknownCollectionError as exc:
            raise AttributeError(str(exc)) from None

    def __getitem__(self, name: str) -> Any:
        return self.database_for(name)[name]

    def get_collection(self, name: str, *args: Any, **kwargs: Any) -> Any:
        return self.database_for(name).get_collection(name, *args, **kwargs)

    def __repr__(self) -> str:
        return f"TripPilotDB({', '.join(f'{role}={name}' for role, name in self.names.items())})"

    # --- what callers used to do on a single database -------------------------------------

    async def list_collection_names(self) -> list[str]:
        """The collections that exist, across all three databases, sorted."""
        found: set[str] = set()
        for database in self._distinct_databases():
            found.update(await database.list_collection_names())
        return sorted(found)

    async def collections_by_database(self) -> dict[str, list[str]]:
        """`{database name: [collections that exist]}`."""
        return {
            database.name: sorted(await database.list_collection_names())
            for database in self._distinct_databases()
        }

    async def create_collection(self, name: str, **options: Any) -> Any:
        return await self.database_for(name).create_collection(name, **options)

    async def drop_collection(self, name: str) -> None:
        await self.database_for(name).drop_collection(name)

    async def command(self, command: Any, value: Any = 1, **kwargs: Any) -> Any:
        """Run a database command.

        Server commands (`ping`, `buildInfo`, ...) run on the server. Collection commands
        (`collMod`, `create`, `drop`, `listIndexes`, ...) take a collection name as their
        value and run on the database that holds it. Anything else is refused: pick the
        database yourself with `db.databases[role].command(...)`.
        """
        if isinstance(command, str):
            key = command.lower()
            if key in _SERVER_COMMANDS:
                return await self.client.admin.command(command, value, **kwargs)
            if key in _COLLECTION_COMMANDS and isinstance(value, str):
                return await self.database_for(value).command(command, value, **kwargs)
        raise ValueError(
            f"TripPilotDB.command does not route {command!r}: use a server command "
            f"({', '.join(sorted(_SERVER_COMMANDS))}), a collection command "
            f"({', '.join(sorted(_COLLECTION_COMMANDS))}) naming one of its collections, or "
            "run it on db.databases['users' | 'travel' | 'planner'] directly"
        )

    # --- inspection and teardown ----------------------------------------------------------

    async def status(self, *, counts: bool = False) -> dict[str, dict[str, Any]]:
        """A read-only report on the three databases, for the health pages. Writes nothing.

        `{role: {"name", "collections", "missing", "ready"[, "documents"]}}` where
        `collections` are the declared collections that exist, `missing` the declared ones
        that do not, and `ready` is true when none is missing. With `counts=True` each
        present collection also gets an (estimated, so cheap) document count.
        """
        roles = self._role_map()
        report: dict[str, dict[str, Any]] = {}
        for role, database in self._databases.items():
            present = set(await database.list_collection_names())
            declared = sorted(name for name, owner in roles.items() if owner == role)
            row: dict[str, Any] = {
                "name": database.name,
                "collections": [name for name in declared if name in present],
                "missing": [name for name in declared if name not in present],
            }
            row["ready"] = not row["missing"]
            if counts:
                row["documents"] = {
                    name: await database[name].estimated_document_count() for name in row["collections"]
                }
            report[role] = row
        return report

    async def drop_all(self, *, force: bool = False) -> list[str]:
        """Drop the databases this object routes to; return the names that existed.

        For tests, the end-to-end server and throwaway setups. It refuses to drop the
        application's own configured databases (`MONGODB_PREFIX`) unless `force=True`, so a
        stray call on `get_db()` cannot erase real data.
        """
        names = [database.name for database in self._distinct_databases()]
        if not force and set(names) & set(database_names(get_settings().mongodb_prefix).values()):
            raise RuntimeError(
                "refusing to drop the application's own databases "
                f"({', '.join(names)}); pass force=True if that is really what you want"
            )
        client = self.client
        existing = set(await client.list_database_names())
        dropped = [name for name in names if name in existing]
        for name in dropped:
            await client.drop_database(name)
        return dropped


def get_db() -> TripPilotDB:
    """The application database: the three databases named by `MONGODB_PREFIX`."""
    return TripPilotDB.for_prefix(get_client(), get_settings().mongodb_prefix)


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None


async def ping() -> bool:
    """True when the server answers. Used by /health/ready."""
    try:
        await get_client().admin.command("ping")
        return True
    except Exception:
        return False
